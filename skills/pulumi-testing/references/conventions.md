# Test conventions

Read this when you write, review or delete tests: it defines what a test must
earn its place with, where files go, how mocks are used and how found defects
are recorded. The project's own instructions (AGENTS.md, CONTRIBUTING.md,
pyproject.toml) win over this file; when they disagree, tell the user and ask.

Contents: [What to test](#what-to-test) · [Layout](#layout) ·
[Level markers](#level-markers) · [Mocks boundaries](#mocks-boundaries) ·
[TEST_CASES.md](#test_casesmd) · [Known defects and strict xfail](#known-defects-and-strict-xfail) ·
[Style (default, configurable)](#style-default-configurable) · [Before you report](#before-you-report)

## What to test

Keep the suite minimal but sufficient: someone has to maintain it, and every
test that catches nothing slows the next change down.

- Keep a test only if it catches a named, realistic regression that no other
  test catches: a changed provider input, a lost `ignore_changes`, a wrong
  parent or URN, a config error that would otherwise reach `pulumi up`.
- Graph tests: one test per resource type and per independent branch of
  inputs. Use a valid config with non-default values, compare exact provider
  inputs, and the full URN of every resource a branch creates. Build the graph
  once per scenario. Write expectations as data, not through the production
  helper under test and not with the same objects the test passed in — or the
  test agrees with any bug.
- Loops over config items: at least two resources, and different values for
  fields of the same kind. With one item or equal values, "only the first item
  is used" and "a field swapped with its neighbour" pass.
- A non-default value differs from the default of the dataclass and of the
  test environment after normalisation. If names, URNs or the resource set
  depend on a field, every code branch that reads it gets such a value.
- Compare resource options exactly with `pulumi_mocks.options_by_name(type)`,
  empty options as `{}`, and `ignore_changes` as a list, not by membership:
  an extra field in `ignore_changes` silently freezes it in production.
- Validation: one case per rule and per place the validator is wired in.
  Test `bool` and string values only if the code checks the type. Match the
  part of the message that names the object and the field; check the full
  text once per error class.
- Do not test that a dataclass stores a value, private getters, or the order of
  mock calls. Normalisation, fallbacks and computations are behaviour: test them.
- Lifecycle "before → after" tests only where `ignore_changes` or resource
  identity (name, parent, alias) is at stake, and only until an integration
  test covers the same contract.
- Parse configs for real. Put stubs at external boundaries only (secret stores,
  HTTP APIs, provider constructors). Replace an internal step only to isolate
  the path under test, for example to prove that nothing is created after a
  validation error.
- Size: about 1.5 lines of tests per line of production code is a guideline,
  not a limit; explain a larger suite in your report. Aim for about 90 %
  branch coverage of production files together with integration tests, and
  explain what stays uncovered. Never write a test for the percentage alone.
  Mutation testing is a one-off diagnosis, not a gate.

## Layout

- Tests live in the project's tests folder (`tests/` by default). A component
  with several test files may get a subfolder with its own `conftest.py` and
  `TEST_CASES.md`.
- Test files are imported by name, so names must be unique across the tests
  folder (`test_<subject>.py`, `_<component>_fixtures.py`); otherwise pytest
  stops with `import file mismatch`.
- `conftest.py` installs the mocks and nothing else; fixtures used by one file
  stay in that file. Shared test data goes to `_<component>_fixtures.py`;
  never import from `test_*.py`.
- The code under test often reads Pulumi config at import time. Install mocks
  and set `PULUMI_CONFIG` in `conftest.py` before anything imports it.
- If one process cannot hold two configs (a monorepo of components with
  different config), run each tests folder as its own `pytest` process.

## Level markers

Every `test_` function has exactly one level marker, topmost, above
`parametrize` and `@pulumi.runtime.test`; no file-wide `pytestmark`, because a
test moved between files would silently change level.

| Marker | Means | Recognised by |
|---|---|---|
| `unit` | plain Python: validation, helpers, constructor spies with `unittest.mock` | no fixture below |
| `mock` | the Pulumi program runs against recording mocks | `pulumi_mocks` fixture |
| `integration` | real `pulumi` operations on a dedicated stack | `test_stack` fixture |

The `pytest_levels` plugin (`templates/pytest_levels.py`) stops collection when
a marker is missing, duplicated, file-wide or contradicts the fixtures. Fast
run: `pytest -m "not integration"`.

## Mocks boundaries

- Find resources by type (a constant in the test file) and logical name:
  `names()`, `inputs_by_name()`. Registration order is not a contract.
- Give every invoke an answer in the test:
  `pulumi_mocks.invoke_answers[token] = function(args) -> result fields`.
  Take the token from the `Unexpected Pulumi invoke` error and the fields from
  the SDK result class, in camelCase. Build the answer from `args`, so that a
  wrong argument gives a wrong answer.
- Every invoke is recorded in `pulumi_mocks.invokes`, answered or not: an
  `except` that swallows the error still leaves the record.
- Mock inputs are camelCase (what the provider receives); constructor-spy
  kwargs are snake_case (what the code passed).
- A resource used as an input is recorded as its ID (`<name>-id`), the way the
  provider receives it.
- Outputs the provider computes (`arn`, `ownerId`, ...) are unknown in mocks.
  If the code reads them, answer with
  `pulumi_mocks.computed_outputs[type] = function(inputs) -> fields`.
- `@pulumi.runtime.test` goes closer to the function than `parametrize`. The
  test returns an `Output`; an `assert` inside `apply` fails the test. Wait for
  IDs with `when_created(...)` before reading records, or the test may check an
  empty list and pass.
- Hooks and transforms are run by the engine, which mocks do not have: the
  helper does not support them.

## TEST_CASES.md

Keep only what test names cannot say: agreed lifecycle scenarios (`TC-NNN`,
the spec for integration tests), trust gaps (what mocks cannot prove and how to
check it), and known defects. A new scenario gets the next ID and status
"not implemented", then a link to the test function. Example:
`examples/aws-server-group/TEST_CASES.md`.

## Known defects and strict xfail

When a test finds a production bug during test work, do not silently fix it
and do not pin the wrong behaviour in a test. Record it: a row in
`TEST_CASES.md` with the project's own ID, and tell the user. Change
production code only when the user asks: a "fix" made in passing hides the
defect from the people who own the code.

Add `@pytest.mark.xfail(strict=True, raises=..., reason="<ID>: ...")` only if
the desired behaviour is obvious (neighbouring fields already reject the same
value, the check simply is not reached). With `strict=True` the test turns red
as soon as the bug is fixed, so the record cannot go stale.

- The code does not raise ("DID NOT RAISE"): `raises=pytest.fail.Exception`.
- A value or message does not match: `raises=AssertionError`.

## Style (default, configurable)

These defaults keep tests easy to read for people who do not write Python every
day. Follow the project's style where it has one; `scripts/check_rules.py`
checks these only with `--style`.

- Plain `test_*` functions, no test classes; the name describes behaviour; a
  docstring only where the name cannot explain the scenario.
- Docstrings describe the scenario and data, not which bug the test catches:
  that goes to the plan and the journal.
- Arrange, act and assert are visible in the test body; fixtures take the
  noise, expectations stay in the body.
- `parametrize` with values or `pytest.param(..., id=...)`; a wide table may
  use `namedtuple`. The expectation is a column; the body does not branch.
- Mocks from `unittest.mock`, plain `assert`. No `autouse`, no `monkeypatch`,
  no type annotations in tests.

## Before you report

- Changes stay inside the tests folder unless the user agreed otherwise.
- Run the tests and `python -m compileall -q <production package> <tests>`,
  then `git diff --check`. Report the number of tests and whether any `pulumi`
  command touched a real stack.
