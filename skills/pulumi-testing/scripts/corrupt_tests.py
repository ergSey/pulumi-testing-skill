#!/usr/bin/env python3
"""Corrupt one expectation per test and verify that the test fails.

Run from the root of a temporary linked git worktree (the script refuses to run
in the main working tree):

    python scripts/corrupt_tests.py tests/test_server_group.py
    python scripts/corrupt_tests.py tests/test_server_group.py::test_shrinking_group_keeps_lowest_numbers
    python scripts/corrupt_tests.py --tests tests

Targets are files (all module-level ``test_*`` functions) or
``file::function``. When no targets are given, all ``test_*.py`` files under
``--tests`` (default ``tests``) are checked. For each function, one expectation
is corrupted:

1. ``match=`` of the first ``pytest.raises`` -> ``"__corrupted_match__"``;
2. otherwise the exception type of the first ``pytest.raises`` -> ``_CorruptedError``;
3. otherwise the last expectation (including nested functions such as checks
   inside ``apply``):
   - single comparison: ``assert a == b`` -> ``assert (a) != (b)``,
     ``in`` -> ``not in``, ``is`` -> ``is not``, and vice versa (parentheses
     keep operand grouping); chained comparisons are negated as a whole with
     each operand parenthesized;
   - any other ``assert x`` -> ``assert not (x)``;
   - ``m.assert_called*()``, ``assert_has_calls``, ``assert_any_call`` ->
     ``m.assert_not_called()``; ``m.assert_not_called()`` -> ``m.assert_called()``.

Pytest runs only for that function (all of its cases), then the file is
restored with a SHA-256 check. A function with no expectation is marked
``CHECK``: verify it with a manual production break.

A corrupted expectation proves sensitivity only to that check, not to earlier
asserts or every realistic regression. Strict xfail cases fail even without
corruption, so they are excluded from the total: the table shows their count,
and an xfail-only function gets the verdict ``XFAIL ONLY``. A function whose
cases were all skipped (for example an integration test without its opt-in
environment variable) gets ``SKIPPED``: run it with that variable set.

AST offsets are UTF-8 byte offsets, so files are processed as ``bytes``.
Exit code: 0 if every function failed in every non-xfail case; 1 if any
function did not get ``OK`` (including ``ERROR``, ``XFAIL ONLY`` and ``SKIPPED``); 2 on
argument errors.
"""

import argparse
import ast
import hashlib
import re
import subprocess
import sys
from pathlib import Path

DEFAULT_PYTHON = sys.executable
CORRUPTED_MATCH = b'"__corrupted_match__"'
CORRUPTED_ERROR = b"_CorruptedError"
# An exception class that production code never raises: pytest.raises with it
# will not catch the real exception, so the test must fail.
CORRUPTED_ERROR_DEFINITION = b"\n\nclass _CorruptedError(Exception):\n    pass\n"
NEGATED_OPERATORS = {
    ast.Eq: b"!=", ast.NotEq: b"==",
    ast.In: b"not in", ast.NotIn: b"in",
    ast.Is: b"is not", ast.IsNot: b"is",
    ast.Lt: b">=", ast.GtE: b"<", ast.Gt: b"<=", ast.LtE: b">",
}
CALLED_ASSERTS = {
    "assert_called", "assert_called_once", "assert_called_with",
    "assert_called_once_with", "assert_has_calls", "assert_any_call",
}
SUMMARY_COUNT = re.compile(r"(\d+) (failed|passed|error|errors|xfailed|xpassed|skipped)")


def fail(message):
    print(f"corrupt_tests: {message}", file=sys.stderr)
    sys.exit(2)


def ensure_linked_worktree(repo):
    """Refuse to run in the main working tree: corruption belongs in a linked worktree."""
    def git(*args):
        return subprocess.run(
            ["git", "-C", str(repo), "rev-parse", *args], capture_output=True, text=True, check=True,
        ).stdout.strip()

    try:
        git_dir = Path(repo, git("--git-dir")).resolve()
        common_dir = Path(repo, git("--git-common-dir")).resolve()
    except subprocess.CalledProcessError:
        fail(f"{repo} is not a git repository")
    if git_dir == common_dir:
        fail(
            "this is the main working tree. Create a temporary worktree: "
            "git worktree add --detach <dir-in-notes> HEAD, copy your modified "
            "files there, and run the script from its root."
        )


def target_path(repo, relative_path):
    """Allow only a relative path inside the resolved worktree root (no symlink escapes)."""
    path = Path(relative_path)
    if path.is_absolute() or ".." in path.parts:
        fail(f"{relative_path}: expected a relative path without '..'")
    resolved = (repo / path).resolve()
    if not resolved.is_relative_to(repo):
        fail(f"{relative_path}: path is outside worktree {repo}")
    return resolved


def byte_offset(line_starts, lineno, col):
    return line_starts[lineno - 1] + col


def node_span(line_starts, node):
    return (
        byte_offset(line_starts, node.lineno, node.col_offset),
        byte_offset(line_starts, node.end_lineno, node.end_col_offset),
    )


def is_pytest_raises(node):
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "raises"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "pytest"
    )


def expectation_assert_call(node):
    """Return the call node for a standalone ``mock.assert_*(...)`` statement."""
    if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)):
        return None
    func = node.value.func
    if isinstance(func, ast.Attribute) and (func.attr in CALLED_ASSERTS or func.attr == "assert_not_called"):
        return node.value
    return None


def plan_corruption(source, line_starts, function):
    """Return ``(start, end, replacement, description)`` or ``None`` if no expectation is found."""
    nodes = sorted(
        (node for node in ast.walk(function) if hasattr(node, "lineno")),
        key=lambda node: (node.lineno, node.col_offset),
    )
    raises = [node for node in nodes if is_pytest_raises(node)]
    if raises:
        first = raises[0]
        for keyword in first.keywords:
            if keyword.arg == "match":
                start, end = node_span(line_starts, keyword.value)
                return start, end, CORRUPTED_MATCH, f"pytest.raises: match={source[start:end].decode()[:60]}"
        if first.args:
            start, end = node_span(line_starts, first.args[0])
            return start, end, CORRUPTED_ERROR, f"pytest.raises: {source[start:end].decode()} -> _CorruptedError"

    candidates = [node for node in nodes if isinstance(node, ast.Assert) or expectation_assert_call(node)]
    if not candidates:
        return None
    last = max(candidates, key=lambda node: (node.end_lineno, node.end_col_offset))

    if isinstance(last, ast.Assert):
        test = last.test
        start, end = node_span(line_starts, test)
        if isinstance(test, ast.Compare) and len(test.ops) == 1 and type(test.ops[0]) in NEGATED_OPERATORS:
            left_start, left_end = node_span(line_starts, test.left)
            right_start, right_end = node_span(line_starts, test.comparators[0])
            replacement = (
                b"(" + source[left_start:left_end] + b") " + NEGATED_OPERATORS[type(test.ops[0])] + b" ("
                + source[right_start:right_end] + b")"
            )
            return start, end, replacement, f"last assert: operator -> {NEGATED_OPERATORS[type(test.ops[0])].decode()}"
        if isinstance(test, ast.Compare) and len(test.ops) > 1:
            replacement = source[start:end]
            for operand in reversed([test.left, *test.comparators]):
                operand_start, operand_end = node_span(line_starts, operand)
                replacement = (
                    replacement[:operand_start - start] + b"(" + source[operand_start:operand_end] + b")"
                    + replacement[operand_end - start:]
                )
            return start, end, b"not (" + replacement + b")", "last assert: -> not (...)"
        return start, end, b"not (" + source[start:end] + b")", "last assert: -> not (...)"

    call = expectation_assert_call(last)
    start, end = node_span(line_starts, call)
    value_start, value_end = node_span(line_starts, call.func.value)
    target = source[value_start:value_end]
    if call.func.attr == "assert_not_called":
        return start, end, target + b".assert_called()", "last assert: assert_not_called -> assert_called"
    return start, end, target + b".assert_not_called()", f"last assert: {call.func.attr} -> assert_not_called"


def run_pytest(python, repo, node_id, marker):
    result = subprocess.run(
        [python, "-m", "pytest", node_id, "-q", "-p", "no:cacheprovider", "--no-header", "-rfE"]
        + (["-m", marker] if marker else []),
        cwd=repo, capture_output=True, text=True,
    )
    counts = {}
    for line in reversed(result.stdout.splitlines()):
        found = SUMMARY_COUNT.findall(line)
        if found:
            for number, kind in found:
                counts[kind.rstrip("s") if kind == "errors" else kind] = int(number)
            break
    return result.returncode, counts, (result.stdout + result.stderr)[-2000:]


def parse_targets(targets):
    """Return ``{path: set of names or None (all test_*)}`` in order of appearance."""
    selected = {}
    for target in targets:
        path, _, name = target.partition("::")
        name = name.split("[", 1)[0]
        names = selected.setdefault(path, set())
        if names is None:
            continue
        if name:
            names.add(name)
        else:
            selected[path] = None
    return selected


def discover_tests(repo, tests_dir):
    root = target_path(repo, tests_dir)
    if not root.is_dir():
        fail(f"tests directory not found: {root}")
    found = sorted(
        str(path.relative_to(repo))
        for path in root.rglob("test_*.py")
        if "__pycache__" not in path.parts and "integration" not in path.relative_to(root).parts
    )
    if not found:
        fail(f"no test_*.py files found under {root}")
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "targets", nargs="*",
        help="file or file::function relative to the worktree root",
    )
    parser.add_argument(
        "--tests", default="tests",
        help="tests directory relative to the worktree root, used with --all (default: tests)",
    )
    parser.add_argument(
        "--all", action="store_true",
        help="corrupt every test_*.py under --tests, except an integration/ folder",
    )
    parser.add_argument("--python", default=DEFAULT_PYTHON, help="Python interpreter to run pytest with")
    parser.add_argument(
        "--marker", default="not integration",
        help='pytest -m expression (default: "not integration": never touch real stacks; "" selects all)',
    )
    parser.add_argument("--repo", default=".", help="root of the temporary linked worktree (default: current directory)")
    args = parser.parse_args()

    repo = Path(args.repo).resolve()
    ensure_linked_worktree(repo)

    if args.targets and args.all:
        fail("pass targets or --all, not both")
    if not args.targets and not args.all:
        fail("no targets: pass files or file::function (for example from changed_tests.py), or --all")
    raw_targets = args.targets or discover_tests(repo, args.tests)
    targets = parse_targets(raw_targets)
    paths = {relative_path: target_path(repo, relative_path) for relative_path in targets}
    rows, bad = [], 0
    for relative_path, names in targets.items():
        path = paths[relative_path]
        if not path.is_file():
            fail(f"file not found: {path}")
        original = path.read_bytes()
        original_hash = hashlib.sha256(original).digest()
        tree = ast.parse(original)
        line_starts, position = [], 0
        for line in original.splitlines(keepends=True):
            line_starts.append(position)
            position += len(line)
        functions = [
            node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
            and (names is None or node.name in names)
        ]
        missing = (names or set()) - {function.name for function in functions}
        if missing:
            fail(f"{relative_path}: functions not found: {sorted(missing)}")

        try:
            for function in functions:
                plan = plan_corruption(original, line_starts, function)
                if plan is None:
                    rows.append((function.name, "no expectation found: verify with a manual break", "-", "CHECK"))
                    bad += 1
                    continue
                start, end, replacement, description = plan
                corrupted = original[:start] + replacement + original[end:]
                if replacement == CORRUPTED_ERROR:
                    corrupted += CORRUPTED_ERROR_DEFINITION
                path.write_bytes(corrupted)
                try:
                    code, counts, tail = run_pytest(args.python, repo, f"{relative_path}::{function.name}", args.marker)
                finally:
                    path.write_bytes(original)
                failed = counts.get("failed", 0)
                total = failed + counts.get("passed", 0) + counts.get("skipped", 0) + counts.get("xpassed", 0)
                xfailed = counts.get("xfailed", 0)
                fallen = f"{failed} of {total}" + (f"; xfail skipped: {xfailed}" if xfailed else "")
                if code not in (0, 1) or counts.get("error", 0) or total == 0 and xfailed == 0:
                    print(f"{relative_path}::{function.name}: ERROR, pytest exit {code}\n{tail}", file=sys.stderr)
                    verdict = "ERROR"
                elif total == 0:
                    verdict = "XFAIL ONLY"
                elif counts.get("skipped", 0) == total:
                    # Skipped cases prove nothing; e.g. integration tests without their opt-in variable.
                    verdict = "SKIPPED"
                else:
                    verdict = "OK" if code == 1 and failed > 0 and failed == total else "DID NOT FAIL"
                bad += verdict != "OK"
                rows.append((function.name, description.replace("|", "\\|"), fallen, verdict))
        finally:
            path.write_bytes(original)
            if hashlib.sha256(path.read_bytes()).digest() != original_hash:
                fail(f"{relative_path}: file was not restored; check git diff")

    print("| Test | Corrupted | Cases failed | Verdict |")
    print("| --- | --- | --- | --- |")
    for name, description, fallen, verdict in rows:
        print(f"| `{name}` | {description} | {fallen} | {verdict} |")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
