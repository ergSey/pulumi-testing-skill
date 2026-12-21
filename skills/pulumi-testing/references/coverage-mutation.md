# Branch coverage and mutation testing

Read this when you finish a component's test cycle and want to measure branch coverage,
when you run the one-off `mutmut` 3.x check at the end of a plan, or when you remove many
tests from a single validator or file and need a before/after survivor comparison. For
per-item checks and the single canonical table of break classes, see
[item-checks.md](item-checks.md). For coverage and mutation-testing norms, see
[conventions.md](conventions.md#what-to-test).

## Branch coverage

Run branch coverage at the end of a component's cycle using the component's full tests
folder. Measure shared helpers at the end of the whole plan.

Aim for roughly 90% branch coverage (`--branch`, `Cover` column) of production files
together with future integration tests ([conventions.md](conventions.md#what-to-test)).
Treat that as a guideline, not a gate: do not write a test solely for the percentage
without naming a realistic regression.

```bash
COVERAGE_FILE="$SCRATCH/.coverage" python -m coverage run --branch --source=<package> \
    -m pytest <tests> -q -p no:cacheprovider
COVERAGE_FILE="$SCRATCH/.coverage" python -m coverage report -m \
    --include="<package>/<file>.py,..."
```

- When the tests folder sits inside `--source`, pass `--omit='<tests>/*'` so test code
  does not inflate the reported percentage.
- Record a `file | statements | branches | cover` table in the journal.
- Give a reason for every uncovered line or branch:
  - unreachable under the unit/mock stack name (for example, stack-gated code);
  - defensive branch unreachable through public parsing;
  - dead code (candidate production defect);
  - integration-test path (linked `TC-NNN` or trust gap);
  - unit/mock test gap (add to the plan only if you can name the regression).

Coverage shows execution, not verification: a line can execute without any assertion
checking its effect. Mutation testing checks whether tests actually detect breaks.

## Mutation testing with mutmut 3.x

When to run:

- Once at the end of a plan as an informational summary check. If a comparable baseline run
  exists for the same file, compare survivors name by name; otherwise this run becomes the
  baseline. Do not run `mutmut` during an initial audit.
- Before and after an item only when removing many tests from a single validator or file
  ([item-checks.md](item-checks.md#removing-and-merging-tests)).

`mutmut` and the kill ratio are one-off diagnostics, not a target or completion gate.

Before launching:

- Run the cheaper checks first: expectation corruption and manual breaks
  ([item-checks.md](item-checks.md)). Use `mutmut` when they cannot answer whether tests
  catch a break.
- Scope `only_mutate` to the task's production files only, without shared helpers.
- Estimate duration empirically: start `mutmut run`, wait about 30 seconds, read the
  measured rate (`checked / total`) from the progress line, and report `total / rate` to
  the user. The formula `test_suite_time * mutants / cores` underestimates and is not an
  upper bound.

### Setup (forkserver required)

Copy `templates/setup.cfg` only into the root of the temporary `git worktree` — never into the
main checkout or git — and replace the paths. Never copy `mutants/` or `setup.cfg` back into the main checkout.

```ini
[mutmut]
source_paths = <package>
only_mutate =
    <package>/<file>.py
also_copy =
    pytest.ini
    <extra files imported by tests outside source_paths>
pytest_add_cli_args_test_selection = <tests>
process_isolation = forkserver
forkserver_warmup = none
```

- Set `process_isolation = forkserver` and `forkserver_warmup = none`: in `fork` mode,
  `mutmut` calls `pytest.main()` repeatedly inside one process, re-importing `conftest.py`
  and tripping initialization guards (checked with `mutmut` 3.8.0: mutants stay
  `not checked`, and earlier versions could report false 100% kill rates).
- List every file imported by tests that sits outside `source_paths` in `also_copy` (for
  example `pytest.ini`, helper modules in `tests/`, or shared config modules).
- If every mutant is reported `not checked` or the run finishes suspiciously fast with a
  100% kill rate, check `process_isolation` and rerun.

### Running and reading results

Run inside the temporary worktree:

```bash
cd "$SCRATCH/wt-<task>"
python -m mutmut run
python -m mutmut results --all true | awk -F': ' '{print $NF}' | sort | uniq -c
python -m mutmut results | grep -E ': (survived|no tests)$' | sort \
    > "$SCRATCH/survivors-<item>.txt"
python -m mutmut show <mutant-name>
```

- Kill ratio = `killed / (total - no_tests)`. Treat it as a reference figure only: it can
  drop without losing protection when direct internal-method tests are replaced by
  public-path tests, leaving mutants unreachable from public config alive.
- Compare survivor lists **name by name** (`diff`), not just by counts. Measure an item's
  effect with its own run against the previous step's survivor list; attributing survivors
  by line annotations is only an estimate.
- Criterion: **no new meaningful survivors** against the baseline, not a percentage.

## Classifying survivors

Classify every survivor into one row and act on it:

| Class | Signal | Action |
| --- | --- | --- |
| Test gap | default value in test data, missing boundary case, marker-only check, unchecked object/resource prefix before a matched substring, `parent` without checking the full URN | first try updating data or expectations in an existing test (prefix constant, full URN); if that is not enough, propose a new scenario |
| Equivalent | behavior does not change for any valid input | record a one-line justification |
| Dead code | line cannot be reached through the public path | candidate production defect or defensive branch; log it |
| Masked | break is hidden by `except` returning a default, `or default`, or `max`/`min` | assert the value before the mask, or consciously accept it |
| Irrelevant operator | wording or casing of an error message when the test matches the meaningful fragment (does not apply to the object type or resource name prefix at the start of the message) | consciously accept it |

Do not claim "only new scenarios can close this" until you have checked whether adjusting
existing test data closes it.

## What mutmut cannot generate

Do not rely on `mutmut` alone to catch every class of missing test. The canonical table of
break classes lives in
[item-checks.md](item-checks.md#manual-breaks-of-production-code); run those breaks
manually, because `mutmut` does not generate:

- substituting another value source for a field read ("configured value ignored", "helper
  bypassed by a direct read", or "value from a neighbouring field");
- truncating loops or lists to the first element ("first item only", "list truncated before
  provider", or "validator checks only first item");
- dropping `parent` in one branch, adding extra entries to `ignore_changes`, adding extra
  resource options, mutating the passed-in config, checking ownership on one side only, or
  dropping an argument from a shared validator call;
- mutations to module constants and dataclass definitions (for example, minimum/maximum
  bounds, allowed value sets, and newly added field defaults).
