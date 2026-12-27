# Test setup

Read this when setting up unit and mock tests in a Pulumi Python project for the first time, or adding the helper
files to an existing `tests/` directory. See [conventions.md](conventions.md) ("Layout", "Level markers") and the
working setup in `examples/aws-server-group/`.

## 1. Install pytest and copy the helpers

Check that `pytest` (and `coverage`, if you will measure it) is importable with the project's `python`. If it is not,
do not install it yourself: tell the user what to add to the project's dev dependencies, for example
`python -m pip install pytest coverage`. Ask them to pin `pulumi` too, because `RecordingMonitor` subclasses
`MockMonitor`, which is not a documented API (checked with pulumi 3.271.0, Python 3.10).

Copy `templates/pulumi_test_mocks.py` and `templates/pytest_levels.py` from the skill folder into `tests/`. Copy them
unchanged, so a later version of the skill can replace them as a whole.

## 2. Create `tests/conftest.py`

Start from `templates/conftest.py`. Call `install_mocks()` before importing any code under test, because modules that
call `pulumi.Config()` or register resources bind to the active runtime on import. Re-export `pulumi_mocks` so pytest
discovers the fixture. Assign `PULUMI_CONFIG` rather than `setdefault`, so a value from the user's shell cannot leak
into the tests.

```python
import json
import os

os.environ["PULUMI_CONFIG"] = json.dumps({"my-project:region": "eu-west-1"})

from pulumi_test_mocks import install_mocks, pulumi_mocks  # noqa: F401, E402

install_mocks(project="my-project", stack="unit")
```

`pulumi.Config()` without a name reads `<project>:<key>`, and the project is the one passed to `install_mocks`: use
the same name in both places (the `name` in `Pulumi.yaml`), or every `require` fails with `ConfigMissingError`. With
the default `install_mocks()` the project is `unit-project`. Find required config keys by searching the project for
`pulumi.Config(` and `.require(`. Set `PULUMI_CONFIG` before
`install_mocks()`, using values that satisfy lookup tables in the project. Omit the `PULUMI_CONFIG` line when the code
under test does not read config (as in `examples/aws-server-group/tests/conftest.py`). When a single test needs a
value, set it there with `pulumi.runtime.set_all_config` (`tests/test_program.py` in the same example). `preview`
defaults to `False`; see [mocks.md](mocks.md) for switching to `preview=True`.

## 3. Configure `pytest.ini`

Start from `templates/pytest.ini`. Enable `-p pytest_levels` and `--strict-markers`, register the three level markers, and set `xfail_strict = true` so
fixed defects fail as `XPASS` instead of passing silently:

```ini
[pytest]
testpaths = tests
pythonpath = . tests
addopts = --strict-markers -p pytest_levels
xfail_strict = true
markers =
    unit: plain Python logic, no Pulumi runtime
    mock: Pulumi program run against recording mocks, no cloud
    integration: real pulumi operations on a dedicated stack
```

`pythonpath = . tests` fits a project with the code at the root. For a `src/` layout add `src`; for a tests folder
deeper in the tree, point `testpaths` and `pythonpath` at it.

## 4. Run tests by level

```bash
python -m pytest -m "not integration"
python -m pytest -m unit
python -m pytest -m mock
```

For integration tests, see [integration.md](integration.md) and
`examples/aws-server-group/tests/integration/test_local_stack.py` (`PULUMI_ITEST=1 python -m pytest -m integration`).
