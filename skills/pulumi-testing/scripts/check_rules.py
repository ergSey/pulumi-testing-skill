#!/usr/bin/env python3
"""AST check for Pulumi test correctness rules and optional style rules.

    python scripts/check_rules.py tests
    python scripts/check_rules.py --style tests
    python scripts/check_rules.py --defect-id 'BUG-\\d+' tests

Arguments are test directories or individual Python files. Directories are
walked recursively (``__pycache__`` is skipped); ``test_*.py``, ``conftest.py``,
and helper files matching ``_*.py`` (except ``__init__.py``) are checked.
``pulumi_test_mocks.py`` and ``pytest_levels.py`` are skipped during directory
walks because their names do not match those patterns.

Bug rules (always enabled):
- vacuous pass: ``assert`` inside a ``for`` loop or ``assert all(...)`` over a
  collection whose composition was not checked earlier in the test (on an empty
  collection the assertion passes without checking anything). Composition means
  an earlier ``assert`` where the collection appears directly, inside ``len``,
  ``bool``, or ``any``, or in a ``==``, ``>``, ``>=``, or ``in`` comparison.
  Literal collections and ``parametrize`` parameters are excluded;
- skip and xfail hygiene: unconditional ``pytest.mark.skip`` or top-level
  ``pytest.skip()`` in a test body; ``skipif`` without ``reason=``; ``xfail``
  without ``strict=True``, without ``raises=``, or with a ``reason=`` that does
  not start with an ID matching ``--defect-id`` (default ``[A-Z]+-\\d+``);
  imperative ``pytest.xfail()``;
- always green: a check that cannot fail: ``ANY`` in ``assert``, a value compared
  with itself, ``or`` with a truthy constant, ``assert`` on a constant;
  ``suppress`` or an ``except`` that does not end with ``raise`` in a test body
  (``try/finally`` is fine); a pytest hook that changes test results
  (``RESULT_HOOKS``) in tests or ``conftest.py``;
- ``@pulumi.runtime.test`` placed farther from the function than
  ``@pytest.mark.parametrize``;
- branching (``if``, ternary, ``match``, ``while``) or fallback ``or`` over a
  ``parametrize`` parameter in the test body;
- ``parametrize`` row length mismatch and Pulumi resource calls inside tables;
- ``pulumi_test_mocks`` usage: do not import ``MOCKS`` (or access
  ``pulumi_test_mocks.MOCKS``) in tests, use the ``pulumi_mocks`` fixture; do
  not call ``reset()`` manually on the recorder.

Style rules (enabled only with ``--style``):
- test classes, type annotations, ``NamedTuple``, and ``dataclass``;
- ``autouse``, ``monkeypatch``, ``mocker``, and ``pytest_mock``;
- imports from ``test_*.py``;
- ``assert`` inside helpers and fixtures;
- resource type literals (``pkg:module:Type``) inside test bodies;
- ``parametrize`` formatting: non-literal column names, non-literal
  multi-column tables, ``pytest.param`` without ``id=``, multi-column rows or
  non-simple single-column values not wrapped in ``pytest.param(..., id=...)``.

Not checked (review manually): clarity of Arrange/Act/Assert, quality of names
and test data, whether a docstring or comment is needed, and config-builder
usage. Violations in files untouched by your task are existing debt: record
them in your notes instead of changing unrelated files without approval.

Exit code: 0 if no violations, 1 if violations were found, 2 on usage or syntax
errors.
"""

import argparse
import ast
import re
import sys
from pathlib import Path

RESOURCE_TYPE = re.compile(r"^[a-z][a-z0-9_-]*:[A-Za-z0-9_./-]+(:[A-Za-z0-9_./-]+)+$")
FORBIDDEN_FIXTURE_ARGS = {"monkeypatch", "mocker"}
RESULT_HOOKS = {
    "pytest_pyfunc_call", "pytest_report_teststatus", "pytest_runtest_call", "pytest_runtest_logreport",
    "pytest_runtest_makereport", "pytest_runtest_protocol",
}
DEFAULT_DEFECT_ID = r"[A-Z]+-\d+"


def collect_files(paths):
    files = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            files += sorted(
                file for file in path.rglob("*.py")
                if "__pycache__" not in file.parts and (
                    file.name.startswith("test_") or file.name == "conftest.py"
                    or (file.name.startswith("_") and file.name != "__init__.py")
                )
            )
        elif path.is_file():
            files.append(path)
        else:
            print(f"check_rules: path not found: {path}", file=sys.stderr)
            sys.exit(2)
    return files


def dotted(node):
    """Return 'pytest.mark.parametrize' for an attribute chain, else None."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def decorator_name(decorator):
    return dotted(decorator.func if isinstance(decorator, ast.Call) else decorator)


def is_fixture(function):
    return any(decorator_name(decorator) in {"pytest.fixture", "fixture"} for decorator in function.decorator_list)


def call_root(node):
    """Return root name of a call: f(...) -> f, a.b.C(...) -> a."""
    func = node.func
    while isinstance(func, ast.Attribute):
        func = func.value
    return func.id if isinstance(func, ast.Name) else None


def call_name(node):
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    return func.id if isinstance(func, ast.Name) else None


def is_simple_value(node):
    if isinstance(node, (ast.Constant, ast.Name, ast.Attribute)):
        return True
    if isinstance(node, ast.UnaryOp):
        return is_simple_value(node.operand)
    if isinstance(node, ast.BinOp):
        return is_simple_value(node.left) and is_simple_value(node.right)
    return False


def argnames_of(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [name.strip() for name in node.value.split(",") if name.strip()]
    if isinstance(node, (ast.Tuple, ast.List)):
        return [element.value for element in node.elts if isinstance(element, ast.Constant)]
    return None


def names_used(node):
    return {child.id for child in ast.walk(node) if isinstance(child, ast.Name)}


def starts_with_defect_id(node, defect_id_pattern):
    """Return True if ``reason`` is a string or f-string starting with the defect ID pattern."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return bool(defect_id_pattern.match(node.value))
    if isinstance(node, ast.JoinedStr) and node.values:
        first = node.values[0]
        return isinstance(first, ast.Constant) and isinstance(first.value, str) and bool(
            defect_id_pattern.match(first.value)
        )
    return False


def composition_checked(test, target):
    """Return True if an assert checks the collection itself (==, >, >=, in, truthiness, len/bool/any)."""
    if ast.dump(test) == target:
        return True
    if isinstance(test, ast.Call) and isinstance(test.func, ast.Name) and test.func.id in {"len", "bool", "any"}:
        return any(ast.dump(child) == target for child in ast.walk(test))
    if not (isinstance(test, ast.Compare) and any(isinstance(op, (ast.Eq, ast.Gt, ast.GtE, ast.In)) for op in test.ops)):
        return False
    return any(ast.dump(child) == target for child in ast.walk(test))


def always_true_reason(test):
    """Why the assert condition can never be false, or None."""
    if isinstance(test, (ast.Constant, ast.JoinedStr)) or (isinstance(test, ast.Tuple) and test.elts):
        return "assert on a constant"
    for node in ast.walk(test):
        if (isinstance(node, ast.Name) and node.id == "ANY") or (isinstance(node, ast.Attribute) and node.attr == "ANY"):
            return "ANY equals every value"
        if isinstance(node, ast.Compare):
            operands = [ast.dump(operand) for operand in (node.left, *node.comparators)]
            if any(
                left == right and isinstance(op, (ast.Eq, ast.Is, ast.LtE, ast.GtE))
                for left, op, right in zip(operands, node.ops, operands[1:])
            ):
                return "a value is compared with itself"
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or) and any(
            isinstance(value, ast.Constant) and value.value for value in node.values
        ):
            return "'or' with a truthy constant"
    return None


class FileChecker:
    def __init__(self, path, resource_names, pulumi_roots, defect_id_pattern, check_style):
        self.path = path
        self.resource_names = resource_names
        self.pulumi_roots = pulumi_roots
        self.defect_id_pattern = defect_id_pattern
        self.check_style = check_style
        self.violations = []

    def report(self, node, rule, message):
        self.violations.append(f"{self.path}:{getattr(node, 'lineno', 0)}: {rule}: {message}")

    def check(self, tree):
        self.check_skip_marks(tree)
        for node in ast.walk(tree):
            self.check_any_node(node)
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and self.check_style:
                self.check_class(node)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.check_function(node)
        return self.violations

    def check_any_node(self, node):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in RESULT_HOOKS:
            self.report(node, "always-green", f"hook '{node.name}' changes test results")
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            if not self.check_style:
                return
            arguments = node.args
            for argument in arguments.posonlyargs + arguments.args + arguments.kwonlyargs + [
                arguments.vararg, arguments.kwarg,
            ]:
                if argument is not None and getattr(argument, "annotation", None) is not None:
                    self.report(node, "annotations", f"argument '{argument.arg}' has a type annotation")
                if argument is not None and argument.arg in FORBIDDEN_FIXTURE_ARGS:
                    self.report(node, "tools", f"fixture '{argument.arg}': use unittest.mock instead")
            if not isinstance(node, ast.Lambda) and node.returns is not None:
                self.report(node, "annotations", f"'{node.name}' has a return type annotation")
        elif isinstance(node, ast.AnnAssign):
            if self.check_style:
                self.report(node, "annotations", "annotated assignment")
        elif isinstance(node, ast.Name) and node.id in {"NamedTuple", "dataclass"}:
            if self.check_style:
                self.report(node, "annotations", f"'{node.id}' requires annotations: use collections.namedtuple")
        elif isinstance(node, ast.Attribute):
            if self.check_style and node.attr in {"NamedTuple", "dataclass"}:
                self.report(node, "annotations", f"'{node.attr}' requires annotations: use collections.namedtuple")
            if node.attr == "MOCKS" and isinstance(node.value, ast.Name) and node.value.id == "pulumi_test_mocks":
                self.report(node, "mocks", "use the pulumi_mocks fixture instead of pulumi_test_mocks.MOCKS")
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if any(alias.name == "MOCKS" for alias in node.names):
                self.report(node, "mocks", "use the pulumi_mocks fixture instead of importing MOCKS")
            if self.check_style:
                if module.split(".")[-1].startswith("test_"):
                    self.report(node, "imports", f"import from test file '{module}'")
                if module == "pytest_mock":
                    self.report(node, "tools", "pytest-mock is not used; use unittest.mock")
                for alias in node.names:
                    if alias.name in {"NamedTuple", "dataclass"}:
                        self.report(
                            node, "annotations", f"import '{alias.name}': use collections.namedtuple",
                        )
        elif isinstance(node, ast.Import):
            if not self.check_style:
                return
            for alias in node.names:
                if alias.name.split(".")[-1].startswith("test_"):
                    self.report(node, "imports", f"import of test file '{alias.name}'")
                if alias.name == "pytest_mock":
                    self.report(node, "tools", "pytest-mock is not used; use unittest.mock")
        elif isinstance(node, ast.Call):
            if self.check_style and decorator_name(node) in {"pytest.fixture", "fixture"}:
                for keyword in node.keywords:
                    if keyword.arg == "autouse" and not (
                        isinstance(keyword.value, ast.Constant) and keyword.value.value is False
                    ):
                        self.report(node, "tools", "autouse is not used: list the fixture in the test signature")
            if (
                isinstance(node.func, ast.Attribute) and node.func.attr == "reset"
                and isinstance(node.func.value, ast.Name) and node.func.value.id in {"pulumi_mocks", "MOCKS"}
            ):
                self.report(node, "mocks", "the pulumi_mocks fixture resets the recorder; do not call reset() manually")

    def check_skip_marks(self, tree):
        """Allow skip only with a condition and reason; require strict xfail with raises and defect ID."""
        call_funcs = {id(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
        pattern_text = self.defect_id_pattern.pattern
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = dotted(node.func)
                keywords = {keyword.arg: keyword.value for keyword in node.keywords}
                if name == "pytest.mark.skip":
                    self.report(
                        node, "skip", "unconditional skip: use skipif with a condition and reason=",
                    )
                elif name == "pytest.mark.skipif" and "reason" not in keywords:
                    self.report(node, "skip", "skipif without reason=: the skip reason is hidden in reports")
                elif name == "pytest.mark.xfail":
                    strict = keywords.get("strict")
                    if not (isinstance(strict, ast.Constant) and strict.value is True):
                        self.report(node, "xfail", "xfail without strict=True: a fixed defect stays green")
                    if "raises" not in keywords:
                        self.report(node, "xfail", "xfail without raises=: the mark hides unrelated failures")
                    if not starts_with_defect_id(keywords.get("reason"), self.defect_id_pattern):
                        self.report(
                            node, "xfail",
                            f"xfail reason does not start with an ID matching /{pattern_text}/",
                        )
                elif name == "pytest.xfail":
                    self.report(node, "xfail", "imperative pytest.xfail(): use the xfail(strict=True) mark")
            elif isinstance(node, ast.Attribute) and id(node) not in call_funcs:
                if dotted(node) == "pytest.mark.skip":
                    self.report(
                        node, "skip", "unconditional skip: use skipif with a condition and reason=",
                    )
                elif dotted(node) == "pytest.mark.xfail":
                    self.report(
                        node, "xfail",
                        f"xfail without strict=True, raises=, and /{pattern_text}/ ID in reason=",
                    )

    def check_class(self, node):
        if node.name.startswith("Test") or any(
            isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test_")
            for item in node.body
        ):
            self.report(node, "classes", f"test class '{node.name}': write module-level test_* functions")

    def check_function(self, function):
        is_test = function.name.startswith("test_")
        kind = "test" if is_test else "fixture" if is_fixture(function) else "helper"
        if not is_test:
            if not self.check_style:
                return
            for child in ast.walk(function):
                if isinstance(child, ast.Assert):
                    self.report(child, "helpers", f"assert inside {kind} '{function.name}': assert in the test body")
            return

        parameters = set()
        runtime_test_index = None
        for index, decorator in enumerate(function.decorator_list):
            name = decorator_name(decorator)
            if name == "pulumi.runtime.test":
                runtime_test_index = index
            elif name == "pytest.mark.parametrize" and isinstance(decorator, ast.Call):
                if runtime_test_index is not None:
                    self.report(
                        decorator, "pulumi", "@pulumi.runtime.test must be closer to the function than parametrize",
                    )
                parameters |= self.check_parametrize(decorator)
        self.check_test_body(function, parameters)

    def check_parametrize(self, decorator):
        if len(decorator.args) < 2:
            return set()
        names = argnames_of(decorator.args[0])
        values = decorator.args[1]
        self.check_table_calls(values)
        if names is None:
            if self.check_style:
                self.report(decorator, "table-style", "parametrize column names are not a literal")
            return set()
        if not isinstance(values, (ast.List, ast.Tuple)):
            if self.check_style and len(names) > 1:
                self.report(
                    decorator, "table-style", "multi-column table is not a literal: use pytest.param rows with id=",
                )
            return set(names)
        for row in values.elts:
            if isinstance(row, ast.Call) and decorator_name(row) == "pytest.param":
                if self.check_style and not any(keyword.arg == "id" for keyword in row.keywords):
                    self.report(row, "table-style", "pytest.param without id=")
                if len(row.args) != len(names):
                    self.report(row, "parametrize", f"{len(row.args)} values for {len(names)} columns")
            elif self.check_style and len(names) > 1:
                self.report(row, "table-style", "multi-column table row must use pytest.param(..., id=...)")
            elif self.check_style and not is_simple_value(row):
                self.report(row, "table-style", "non-simple single-column value must use pytest.param(..., id=...)")
        return set(names)

    def check_table_calls(self, values):
        for child in ast.walk(values):
            if not isinstance(child, ast.Call) or decorator_name(child) == "pytest.param":
                continue
            name, root = call_name(child), call_root(child)
            if name in self.resource_names or root in self.pulumi_roots:
                self.report(
                    child, "parametrize", f"'{name}(...)' inside table: create resources in the test or a fixture",
                )

    def check_vacuous_pass(self, function, parameters):
        """Flag asserts in a loop or all(...) over a collection without a prior composition check.

        Iterating directly over parametrize data is skipped because the test
        author defines those rows rather than the code under test.
        """
        asserts = [node for node in ast.walk(function) if isinstance(node, ast.Assert)]
        for node in ast.walk(function):
            if isinstance(node, ast.For) and any(isinstance(child, ast.Assert) for child in ast.walk(node)):
                iterable, kind = node.iter, "assert inside loop"
            elif (
                isinstance(node, ast.Assert) and isinstance(node.test, ast.Call)
                and call_name(node.test) == "all" and node.test.args
                and isinstance(node.test.args[0], (ast.GeneratorExp, ast.ListComp))
            ):
                iterable, kind = node.test.args[0].generators[0].iter, "assert all(...)"
            else:
                continue
            if isinstance(iterable, (ast.List, ast.Tuple, ast.Set, ast.Dict, ast.Constant)):
                continue
            iterable_names = names_used(iterable)
            if iterable_names <= parameters:
                continue
            targets = {ast.dump(iterable)}
            # A loop over mapping.values()/.items()/.keys() is safe once the mapping itself is checked.
            if (
                isinstance(iterable, ast.Call)
                and not iterable.args
                and isinstance(iterable.func, ast.Attribute)
                and iterable.func.attr in {"values", "items", "keys"}
            ):
                targets.add(ast.dump(iterable.func.value))
            checked_before = any(
                other.lineno < node.lineno
                and other is not node
                and any(composition_checked(other.test, target) for target in targets)
                for other in asserts
            )
            if iterable_names and not checked_before:
                collection = ", ".join(sorted(iterable_names))
                self.report(
                    node, "vacuous-pass",
                    f"{kind} over '{collection}' without checking its composition first: passes on empty collection",
                )

    def check_always_green(self, function):
        """Checks that cannot fail, and failures caught inside the test."""
        hidden = "in a test hides the failure: expect errors with pytest.raises"
        for node in ast.walk(function):
            if isinstance(node, ast.Assert):
                reason = always_true_reason(node.test)
                if reason:
                    self.report(node, "always-green", f"{reason}: the check cannot fail")
            elif isinstance(node, ast.ExceptHandler) and not isinstance(node.body[-1], ast.Raise):
                self.report(node, "always-green", f"except {hidden}")
            elif isinstance(node, ast.With) and any(
                isinstance(item.context_expr, ast.Call) and call_name(item.context_expr) == "suppress"
                for item in node.items
            ):
                self.report(node, "always-green", f"suppress {hidden}")

    def check_test_body(self, function, parameters):
        self.check_vacuous_pass(function, parameters)
        self.check_always_green(function)
        body = function.body[1:] if ast.get_docstring(function) is not None else function.body
        for statement in body:
            if (
                isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call)
                and dotted(statement.value.func) == "pytest.skip"
            ):
                self.report(statement, "skip", "unconditional pytest.skip() in test body: the test never runs")
        for statement in body:
            for child in ast.walk(statement):
                if (
                    self.check_style
                    and isinstance(child, ast.Constant)
                    and isinstance(child.value, str)
                    and RESOURCE_TYPE.match(child.value)
                ):
                    self.report(child, "types", f"resource type literal '{child.value}': use a module-level constant")
                elif isinstance(child, (ast.If, ast.IfExp, ast.While)) and names_used(child.test) & parameters:
                    self.report(child, "branching", "branching on a parametrize parameter: pass the expected value")
                elif isinstance(child, ast.Match) and names_used(child.subject) & parameters:
                    self.report(child, "branching", "match on a parametrize parameter: pass the expected value")
                elif isinstance(child, ast.BoolOp) and isinstance(child.op, ast.Or) and names_used(child) & parameters:
                    self.report(child, "branching", "fallback using 'or' on a parametrize parameter")


def resource_context(trees):
    """Collect resource class names and imported ``pulumi*`` roots from the checked files."""
    resource_names, pulumi_roots = set(), set()
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and any(
                (dotted(base) or "").startswith("pulumi") or (dotted(base) or "").endswith("Resource")
                for base in node.bases
            ):
                resource_names.add(node.name)
            elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0].startswith("pulumi"):
                for alias in node.names:
                    if alias.name[:1].isupper():
                        resource_names.add(alias.asname or alias.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0].startswith("pulumi"):
                        pulumi_roots.add((alias.asname or alias.name).split(".")[0])
    return resource_names, pulumi_roots


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="+", help="test directories or Python files to check")
    parser.add_argument("--style", action="store_true", help="also run style rules (classes, annotations, tools, ...)")
    parser.add_argument(
        "--defect-id", default=DEFAULT_DEFECT_ID,
        help=f"regex that xfail reason= must start with (default: '{DEFAULT_DEFECT_ID}')",
    )
    args = parser.parse_args()

    try:
        defect_id_pattern = re.compile(args.defect_id)
    except re.error as error:
        print(f"check_rules: invalid --defect-id regex '{args.defect_id}': {error}", file=sys.stderr)
        sys.exit(2)

    files = collect_files(args.paths)
    trees = {}
    for file in files:
        try:
            trees[file] = ast.parse(file.read_bytes(), filename=str(file))
        except SyntaxError as error:
            print(f"check_rules: {file}: {error}", file=sys.stderr)
            sys.exit(2)
    resource_names, pulumi_roots = resource_context(trees.values())

    violations = []
    for file, tree in trees.items():
        violations += FileChecker(file, resource_names, pulumi_roots, defect_id_pattern, args.style).check(tree)
    for violation in violations:
        print(violation)
    mode = "bug + style rules" if args.style else "bug rules only; pass --style for style rules"
    print(f"Files: {len(files)}, violations: {len(violations)} ({mode})")
    sys.exit(1 if violations else 0)


if __name__ == "__main__":
    main()
