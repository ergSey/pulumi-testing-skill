# Item checks and journal

Read this when you prepare, verify, clean up, or report a test-change item — adding,
strengthening, refactoring, or removing tests. It covers the temporary worktree workflow,
test runs, expectation corruption, manual breaks of production code (the single table of
break classes used across the skill), removal proofs, probes, `TEST_CASES.md` link checks,
defect recording, journal format, proof rules, and plain-language reporting. For test norms
and mock rules, see [conventions.md](conventions.md). For branch coverage and mutation
testing with `mutmut`, see [coverage-mutation.md](coverage-mutation.md).

## Contents

- [Conventions](#conventions)
- [One item at a time and temporary worktree](#one-item-at-a-time-and-temporary-worktree)
- [Item checks checklist](#item-checks-checklist)
- [Test runs](#test-runs)
- [Corrupting expectations](#corrupting-expectations)
- [Manual breaks of production code](#manual-breaks-of-production-code)
- [Held-out exam](#held-out-exam)
- [Removing and merging tests](#removing-and-merging-tests)
- [Node IDs before and after](#node-ids-before-and-after)
- [Table data before and after](#table-data-before-and-after)
- [Probing invalid data](#probing-invalid-data)
- [Graph probe](#graph-probe)
- [Rehearsal on real configurations](#rehearsal-on-real-configurations)
- [Ask the provider](#ask-the-provider)
- [Style rules](#style-rules)
- [Warnings](#warnings)
- [TEST_CASES.md links](#test_casesmd-links)
- [Found production defects](#found-production-defects)
- [Journal and working files](#journal-and-working-files)
- [Proof before claims](#proof-before-claims)
- [Plain-language reports](#plain-language-reports)

## Conventions

- Paths such as `scripts/breaks.py`, `templates/...`, and `references/...` are relative to
  the skill folder; in shell commands `<skill>` stands for its absolute path.
- `$SCRATCH` is a temporary directory outside the main checkout (for example `mktemp -d`).
  Keep temporary files and worktrees there so the main checkout stays clean.
- `$NOTES` is the working-notes folder the user names (default `.test-notes/` at the repo
  root, kept out of git). Store journals, patches, review prompts, and analyses there.
- Run commands with `python` (the project's interpreter) from the repo root or worktree
  root. Do not install packages without the user's agreement.
- Follow the project's own instructions (`AGENTS.md`, `CONTRIBUTING.md`, `pyproject.toml`),
  if present; they take priority over defaults in this skill.

## One item at a time and temporary worktree

Run expectation corruption, production breaks, `mutmut`, probes, and prototypes only inside
a temporary `git worktree`, because they edit files on disk and must not corrupt the main
checkout. Show verified results before asking the user to approve an item: strengthen a weak
test before presenting before/after results, not after applying it.

1. Prepare the item inside the temporary worktree.
2. Run every check from [Item checks checklist](#item-checks-checklist) there.
3. Save the item's patch in `$NOTES` before presenting results, because temporary
   directories can be cleaned between sessions.
4. Show the before/after summary and check results; wait for the user's decision.
5. After approval, apply the patch to the main checkout with `git apply`, compare each
   changed file against the worktree with `cmp`, and run the full tests folder in the main
   checkout.
6. Append the item section to the journal and wait for the user to commit.

Create the worktree and record a synthetic base commit (only inside the detached worktree;
the main checkout and its index are untouched). A worktree needs at least one commit: in a
repository without one, ask the user to make it first. Without `rsync`, copy the listed
untracked files with `cp` one by one, keeping their paths:

```bash
git worktree add --detach "$SCRATCH/wt-<task>" HEAD
git diff --quiet HEAD -- <paths> || \
    git diff HEAD --binary -- <paths> | git -C "$SCRATCH/wt-<task>" apply
git ls-files --others --exclude-standard <paths> | \
    rsync -R --files-from=- . "$SCRATCH/wt-<task>"
git -C "$SCRATCH/wt-<task>" add -A
git -C "$SCRATCH/wt-<task>" -c user.name=tmp -c user.email=tmp@invalid \
    commit -q --no-verify --allow-empty -m base
BASE=$(git -C "$SCRATCH/wt-<task>" rev-parse HEAD)
```

- Pass the relevant source, tests, and config paths as `<paths>` (for example
  `server_group tests pytest.ini`). Skip the diff copy when `git diff --quiet` succeeds.
- The second and third commands carry over uncommitted edits and new untracked files from
  the main checkout, including an earlier unapplied or uncommitted item. `--allow-empty`
  still creates a base commit on a clean checkout.
- Save `$BASE` in the journal. Start editing only after creating `$BASE`, because item
  patches and temporary breaks are measured against it.
- Plain `git diff` ignores untracked files (producing a 0-byte patch for new files). Mark
  new files intent-to-add first:

  ```bash
  git -C "$SCRATCH/wt-<task>" add -N <new-files>
  git -C "$SCRATCH/wt-<task>" diff --binary "$BASE" > "$NOTES/<component>-tests-<N>.patch"
  git apply --check "$NOTES/<component>-tests-<N>.patch"
  ```

- If a worktree disappears (`git worktree list` marks it `prunable`), restore it from
  `$BASE` and the saved patch: `git worktree prune`,
  `git worktree add --detach <dir> "$BASE"`, `git apply <patch>`, then rerun all checks.
- Compare before/after using two worktrees rather than `git stash`: `git stash` without
  `-u` drops untracked files and can report a false match.
- Do not make any other commits in the worktree. When finished, run
  `git worktree remove --force "$SCRATCH/wt-<task>"` and confirm with `git worktree list`.

## Item checks checklist

Use the same checklist for full, compact, and short cycles:

1. **Test runs** ([Test runs](#test-runs)): full tests folder, reverse order, each changed
   test file alone, `compileall`, `git diff --check`, and trailing-space scan on new
   untracked files.
2. **Expectation corruption** ([Corrupting expectations](#corrupting-expectations)) on
   changed tests using `scripts/corrupt_tests.py`.
3. **Manual breaks** ([Manual breaks of production code](#manual-breaks-of-production-code))
   on the touched production code using `scripts/breaks.py`.
4. **Removal check** ([Removing and merging tests](#removing-and-merging-tests)), if the
   item deletes or merges tests or table rows.
5. **Node IDs before and after** ([Node IDs before and after](#node-ids-before-and-after)),
   if test names or membership changed.
6. **Rule check** ([Style rules](#style-rules)): 0 violations from `scripts/check_rules.py`
   in new and changed files.
7. **`TEST_CASES.md` links** ([TEST_CASES.md links](#test_casesmd-links)) updated for
   changed tests.
8. **Shared test infrastructure edits** (`pulumi_test_mocks.py`, `pytest_levels.py`,
   `pytest.ini`, root `conftest.py`, layout, or shared fixtures): run every tests folder
   as its own `pytest` process and every test file alone.

At the end of a component's cycle, run every test file alone and measure branch coverage
([coverage-mutation.md](coverage-mutation.md)). Run `mutmut` once at the end of the plan
as an informational check, not after each item.

## Test runs

```bash
python -m pytest <tests> -v -p no:cacheprovider
PYTHONPATH=<skill>/scripts python -m pytest <tests> -q -p no:cacheprovider -p reverse_order
python -m pytest <changed-test-file.py> -q -p no:cacheprovider
python -m compileall -q <package> <tests>
git diff --check
! grep -nE ' +$' <new-untracked-files>   # only if there are new files; no output means clean
```

- Run the component's entire tests folder (including subfolders) in one process so name
  collisions (`import file mismatch`) surface; see [conventions.md](conventions.md#layout).
- `--lf` and selecting individual node IDs do not replace a full tests-folder run.
- In mock graph tests, `--tb=line` points at a Pulumi SDK frame (such as
  `pulumi/runtime/stack.py`) rather than the `assert` inside `apply` (checked with pulumi
  3.271.0, Python 3.10). Use
  `--tb=long` to find the failing line and read the first `E` line for the assertion.
- `pytest -v` truncates long list assertions. Pass an explicit message to print every
  item, for example `assert broken == [], "\n".join(broken)`.
- Copy the exact pytest summary lines into the journal.

## Corrupting expectations

Every new or reworked test must fail when its expectation is corrupted.

```bash
cd "$SCRATCH/wt-<task>"
CHANGED=$(python <skill>/scripts/changed_tests.py "$BASE" <tests>/test_<component>.py) || exit 1
[ -n "$CHANGED" ] && python <skill>/scripts/corrupt_tests.py $CHANGED
```

If `CHANGED` is empty (only a fixture or helper changed), pass the test files that use it
instead. `--all` corrupts every test file under `--tests` except an `integration/` folder;
without targets or `--all` the script refuses to run.

- `scripts/corrupt_tests.py` corrupts one expectation per test function: `match=` or the
  exception type of the first `pytest.raises`, or otherwise the last expectation (including
  an `assert` inside an `apply` callback). Corrupting the last expectation proves only
  that execution reached it (for a mock graph test, that `apply` ran) and reacted to that
  check; it does not prove earlier assertions or catch every realistic regression.
- For a new file, `scripts/changed_tests.py` prints every test in it. If a fixture or
  helper changed, pass the entire test file path instead, because `changed_tests.py`
  compares only test function sources.
- If a test stays green after corruption, it is weak: strengthen it before showing
  before/after results.
- If the script reports no expectation (a test without `assert`, checking only that no
  exception is raised), break production code in the worktree so the exception fires,
  confirm the test fails, and restore the file with `git checkout -- <file>`.
- Collection, setup, or teardown errors and pytest exit codes other than 0 or 1 count as
  `ERROR` (the tail of stdout/stderr goes to stderr). `OK` means every non-xfail case
  failed in the call phase; any non-`OK` result exits non-zero.
- `xfail(strict=True)` cases already fail before corruption, so they are excluded from the
  count. The script reports their count, and a function with only xfail cases gets
  `XFAIL ONLY`; a function whose cases were all skipped gets `SKIPPED`. Both make the exit
  code non-zero even when every other test is `OK`: read the table, not only the exit code.
- Corruption does not catch an "empty loop pass" (an `assert` inside a `for` loop passes
  when the loop runs zero times). `scripts/check_rules.py` catches that pattern.
- Manual corruption changes only the expectation. Changing an input alongside the
  expectation is not corruption (for example, changing `'t3.small'` to `'m5.large'` in
  both input data and expected message, or replacing `None` with `''` in a list of empty
  values); a green test there is legitimate.
- Record the script's output table in the journal.

## Manual breaks of production code

Corrupting expectations proves a test can fail. Manual breaks prove the reverse: at least
one test catches a broken piece of production code. Run this on every item, because
`mutmut` is not run per item (the only exception is mass deletion in
[Removing and merging tests](#removing-and-merging-tests)).

In the temporary worktree, introduce one break at a time into the production code covered
by the new or changed tests, covering every applicable class from this table:

| Break class | Example break |
| --- | --- |
| Wrong constant or argument | `ignore_changes=["ami"]` -> `["amix"]`; `instance_type="t3.small"` -> `"t3.micro"` |
| Wrong or inverted branch | `if alias:` -> `if not alias:` |
| Dropped side effect | remove a resource creation call or an external notification call |
| Empty or default return value | `return resources` -> `return {}` |
| Dropped validation check | remove a `raise` for a boundary or empty value |
| Configured value ignored | branch uses a default or wrong config level, or bypasses a helper with a direct field read (dropping inheritance or normalisation); e.g. `disk_gb = alias.min_disk_gb` instead of `max(config.disk_gb, alias.min_disk_gb)` |
| First item only | `for index in range(1, config.count + 1):` -> `range(1, 2)`; `for item in items:` -> `items[:1]`; early `return` inside a loop |
| `parent` in only one branch | `parent=self` -> `parent=self if alias else None`; a second resource or mode built without `parent` |
| Value from a neighbouring field | `subnet_id=config.subnet_id` -> `subnet_id=config.image`; any adjacent field of the same type |
| Rule-table row altered | drop a required field from a schema or rule table, add a forbidden field to allowed fields, or remove a format check |
| Shared validator argument dropped | remove one argument from a shared helper call, e.g. `require_fields(raw, "name", "image")` -> `require_fields(raw, "name")` |
| Extra field in `ignore_changes` | `ignore_changes=["ami"]` -> `["ami", "instanceType"]` |
| Extra resource option | add `replace_on_changes=["*"]`, `delete_before_replace=True`, `retain_on_delete=True`, `aliases`, or `ignore_changes` to a resource that should not have it |
| Value ignored in one config form | one input shape stops reading a field (single vs. multi-item group, explicit vs. automatic index): `has_idx = any(...)` -> `has_idx = config.count > 1 and any(...)` |
| List truncated before provider | `subnet_ids=config.subnet_ids` -> `config.subnet_ids[:1]` or `[-1:]`; `for p in config.ports:` -> `config.ports[:1]` |
| Validator checks only first item | `for addr in self.addresses:` -> `for addr in self.addresses[:1]:` |
| Lookup outside the component | `get_ami_output(..., opts=InvokeOutputOptions(parent=self))` -> no `opts`: the lookup goes to the default region or account, while the resources go to the component's provider |
| Missing config read as empty | `config.require_object("groups")` -> `config.get_object("groups") or []`: a lost key gives an empty program, and `pulumi up` deletes everything |
| Mutated input | code mutates the passed-in config (`config.disk_gb = 8`) and returns it |
| Ownership checked on one side only | check inspects only the rule source, or only one way of finding the owner (static input or computed output) |

Define the breaks in `$SCRATCH/breaks.py` as `BREAKS = [(id, path, old, new), ...]` (where
`old` matches exactly once in `path`) and run:

```bash
python <skill>/scripts/breaks.py "$SCRATCH/breaks.py" "$SCRATCH/wt-<task>"
```

`scripts/breaks.py` applies each break one at a time, runs the tests folder, restores the
file (checking its hash), and prints a table of `break | worktree | failed | failing tests`
with the first line of each failure message. Exit codes: `0` when every break fails at
least one test in every worktree, `1` when any `(break, worktree)` pair has no failing
tests, `2` on launch or break-file error.

- Apply "configured value ignored" (including "helper bypassed by a direct read") to every
  field that drives logical names, URNs, or the set of resources, and to every branch that
  reads it. `mutmut` does not generate these breaks because its operators do not substitute
  another value source for a field read.
- `mutmut` also does not generate the classes from "first item only" through "validator
  checks only first item" (see [coverage-mutation.md](coverage-mutation.md#what-mutmut-cannot-generate)).
  Build protection into the test data and assertions up front (see
  [conventions.md](conventions.md#what-to-test)): at least two resources per type in
  graph tests, two distinct elements in every list sent to the provider, full URNs for all
  created resources, distinct values for same-typed fields, one row per rule in rule tables,
  a wiring case with all required fields empty, exact `ignore_changes` lists, resource
  options checked with `options_by_name`, an invalid item placed second in a list, every
  config shape handled by its own branch, literal expectations, and negative ownership
  cases covering both target objects and computed owners.
- Leave a break green intentionally only when no realistic regression corresponds to it (for
  example, removing an allowed enum value that fails loudly at `preview`, or a path unused
  by any real stack config). Record the reason in the journal.
- `mutmut` does not mutate module constants or dataclass definitions: break minimum/maximum
  values, allowed sets, and newly added field defaults manually.
- Every other break must turn at least one test red. If none fails, there is a gap:
  strengthen the test or propose a new scenario.
- A launch error (the break broke imports or collection) is not a caught break: rewrite it.
- Record the script's output table in the journal.

## Held-out exam

"Every break fails a test" holds only for the list the author wrote: tests are written
with that list in mind. An exam uses a list the author has never seen. In the example of this
skill the author's own list gave 12 of 12, two unseen lists gave 22 of 30 and 33 of 40.

1. At the end of a full cycle, offer the user an exam. If they agree, another agent or
   person writes the breaks in the `BREAKS` format. Give them the production files and the
   break-class table; do not show them the tests, the journal, or your own breaks.
2. Run `scripts/breaks.py` first and write "caught N of M" to the journal. Read the list and
   the names of the missed breaks only after that.
3. Triage every miss: close the gap with better test data or a new scenario (ask the user),
   or leave it on purpose with a reason. An equivalent break (behaviour does not change) is
   removed from M and named in the journal.
4. The score on the same list after the fixes is no longer an exam. A new score needs a new
   list.

## Removing and merging tests

An item that deletes or merges tests or table rows must prove nothing needed was lost.
Expectation corruption cannot help here, because a deleted test cannot be corrupted.

1. For each removed check, name the regression it caught and the test that still catches
   it. If you cannot name a test, it is a loss: keep the check or ask the user. For removed
   accessor, helper, or spy tests, always check "configured value ignored" and "helper
   bypassed by a direct read (inheritance or normalisation lost)" on every branch.
2. Inject that regression into production in the temporary worktree with the new tests and
   confirm the named test fails.
3. Run the same `BREAKS` file against the old tests (a worktree at `$BASE`) and the new
   tests:

   ```bash
   python <skill>/scripts/breaks.py "$SCRATCH/breaks.py" \
       "$SCRATCH/wt-base" "$SCRATCH/wt-<task>"
   ```

   Record a `break | failed before | failed after` table in the journal. Any row with
   `before >= 1, after == 0` is a loss: restore the row, close the gap by strengthening an
   existing test's data, or justify it and ask the user. Exit code `1` flags a
   `(break, worktree)` pair with no failures; exit code `2` flags a launch error.
4. If the item removes many tests from one validator or file (for example, collapsing to
   one row per rule), also run `mutmut` on the affected production file before and after
   and compare survivors name by name (see [coverage-mutation.md](coverage-mutation.md)).
   A hand-written break list for a dense validator is rarely complete. Classify every new
   survivor as a loss, equivalent, or unreachable from public config, and close losses by
   updating test data.

## Node IDs before and after

```bash
python -m pytest <tests> --collect-only -q | grep '::' | sort > "$SCRATCH/ids-<side>.txt"
diff "$SCRATCH/ids-before.txt" "$SCRATCH/ids-after.txt"
```

Collect `before` in the worktree at `$BASE` and `after` in the item worktree. Split output
by line, not whitespace, because parametrize IDs can contain spaces. If node IDs changed,
record a table in the journal: `old node ID -> new node ID` or
`removed, covered by <node ID>`.

## Table data before and after

When restructuring parametrize tables (for example, plain columns to `namedtuple` cases,
or extracting a builder), prove that the collected inputs did not change:

```bash
DUMP_PARAMS_FILE="$SCRATCH/params-<side>.json" PYTHONPATH=<skill>/scripts \
    python -m pytest <tests> --collect-only -q -p dump_params
diff "$SCRATCH/params-before.json" "$SCRATCH/params-after.json"
```

## Probing invalid data

If tests call internal methods directly and bypass public validation, check whether public
parsing would accept those inputs. Copy `templates/probe_plugin.py` to `$SCRATCH`, set
`TARGET` to the internal method and write the predicate `is_rejected_by_production`. Run it
only in the worktree; the run must stay as green as without the probe:

```bash
PROBE_REPORT="$SCRATCH/probe.txt" PYTHONPATH="$SCRATCH" \
    python -m pytest <tests> -q -p probe_plugin
```

Record the count of flagged tests before and after fixing the test data (target: `0`). Do
not commit the probe plugin to the repo.

## Graph probe

A graph probe shows what a break does to the resource graph: which resources disappear,
appear, or change logical name or URN. Use it to prove severity when triaging review
findings and when closing such a regression.

1. In the temporary worktree, place the probe test inside the project's tests folder
   (`<tests>/`) so it inherits `conftest.py` mock setup and any collection guard. (A
   standalone script outside pytest fails with missing-config errors unless `PULUMI_CONFIG`
   is set and `install_mocks(...)` is called before importing the code under test.)
2. Build the graph through the component's public entry point (for example,
   `ServerGroup(config)`) using the finding's data, wait for IDs with `when_created(...)`,
   and write JSON containing `type::name` from `pulumi_mocks.resources`, created resource
   URNs, and key inputs.
3. Run the probe without and with the break (`PROBE_OUT=... python -m pytest <probe-file>`)
   and compare the JSON files: disappeared or new `type::name` entries, changed URNs, and
   changed inputs.
4. Delete the probe file and confirm `git status` in the worktree is clean.

Record a `resource | before | after` table in the journal. A logical name change without an
alias means delete-and-create. Mocks cannot prove whether the provider performs an update
or a replace when an input changes: see [Ask the provider](#ask-the-provider).

## Rehearsal on real configurations

Shows what a change of production code does to the stacks that exist today: the program runs
under the recording mocks once per `Pulumi.<stack>.yaml`, before and after the change. Use
it for a defect fix, a refactoring, or a review of someone else's branch. A change that
touches only tests does not need it.

```bash
python <skill>/scripts/graph_rehearsal.py "$SCRATCH/wt-base" "$SCRATCH/wt-<task>" \
    --project <folder of Pulumi.yaml>
```

- Explain every disappeared, new, and changed resource in the journal. A URN that
  disappears without an alias means the resource is deleted.
- Identical code must give no differences (exit code `0`). If it does not, the graph is not
  deterministic, which is a defect of its own.
- The script answers invokes itself. When the code reads more than `id`, or parses the
  answer, prepare `ANSWERS` (see `--help`).
- Network connections from Python are refused, but files and subprocesses are not: read the
  program before the first run.
- It does not replace tests: it sees only the combinations that occur in the configs today.
- Put counts and types in the journal. Resource names, addresses, and `--save` files come
  from real configs: keep them out of prompts, issues, and public texts.

## Ask the provider

Mocks do not know what the provider does when an input changes. The provider plugin does:
`Check` validates the inputs and fills in defaults, `Diff` says whether the change needs a
replacement. No cloud, stack, or credentials are needed, and `pulumi preview` does not run.

```bash
python <skill>/scripts/ask_provider.py \
    ~/.pulumi/plugins/resource-<name>-v<version>/pulumi-resource-<name> "$SCRATCH/question.json"
```

- Use it for before → after scenarios and for every field added to or removed from
  `ignore_changes`. Use the plugin version from the project's requirements; if it is not
  installed, ask the user to install it.
- Take the inputs from the recording mocks (`inputs_by_name()`), without secrets.
- The first line is a control with nothing changed. If it reports a replacement, the old
  state misses fields that the cloud fills in: add the fields it names to `state`. The
  script gives no answers until the control passes.
- Some providers need `providerConfig` to answer `Diff`. Put only made-up credentials there.
- In the journal and `TEST_CASES.md` write "replace according to provider <version>", not
  "checked in the cloud". Whether `preview` is empty and whether the cloud accepts the change
  is shown only by an integration test.
- Checked with pulumi-aws 7.58.0 (`aws:ec2/instance:Instance`, needs `providerConfig` and
  `"state": {"securityGroups": []}`) and pulumi-random 4.21.6. A provider may still refuse to
  answer; then `pulumi preview --diff`, run by the user, remains.
- The plugin opens a port on localhost; a sandbox may forbid that.

## Style rules

```bash
python <skill>/scripts/check_rules.py <changed-files>
python <skill>/scripts/check_rules.py <tests>
```

Pass `--style` to check the optional style defaults described in
[conventions.md](conventions.md#style-default-configurable).

- Target 0 violations in new and changed files. Justify any intentional exception in the
  journal.
- Running against the whole tests folder surfaces pre-existing debt in untouched files.
  List that debt in the journal and do not fix it without the user's decision.
- Confirm the reported file count matches the number of test files in the folder.
- `scripts/check_rules.py` does not judge Arrange/Act/Assert readability, naming quality,
  or test data quality.

## Warnings

During an audit, run:

```bash
python -m pytest <tests> -q -p no:cacheprovider -rw
```

- Warnings coming from the production package (for example, `invalid escape sequence`) are
  candidate defects: record them in the journal and leave production code untouched.
- Ignore warnings from third-party dependencies.
- Do not enable permanent `-W error` if third-party warnings break collection.

## TEST_CASES.md links

For what belongs in `TEST_CASES.md`, see [conventions.md](conventions.md#test_casesmd).
Reference the test function without a parametrize case ID (for example,
`` `test_lifecycle.py::test_alias_moving_to_new_ami_changes_only_ignored_input` ``).

Scenario statuses:

- **implemented**: a mock test of two runs verifies the lifecycle transition, or a unit
  test verifies a transition that stops at a config error.
- **rules**: the full transition is not verified by a mock test, but its underlying rules
  are verified by linked unit tests; the full transition stays an integration-test case.
- **not implemented**: no tests exist yet.

After renaming, merging, or deleting a test, confirm every referenced function still exists:

```bash
grep -rn '<function_name>' <tests> --include=TEST_CASES.md
grep -rn 'def <function_name>' <tests>
```

- Every `implemented` or `rules` row links at least one test function.
- Numbers and names in `TC-NNN` rows match the test data, or any discrepancy is noted once
  in the file (the scenario is an integration-test specification).
- Known-defect rows stay current: point to the condition line rather than the error text,
  and confirm the scenario is still possible under current validation. Remove entries made
  impossible by validation or docs.
- Record updated links in the journal.

## Found production defects

Policy lives in [conventions.md](conventions.md#known-defects-and-strict-xfail): do not
silently fix production code; ask the user first. Once the user decides to record it:

1. **Journal entry**: scenario, root cause, `file:line`, how it was found (coverage,
   `mutmut`, probe, warning), and whether it exists on the default branch.
2. **`TEST_CASES.md` row**: use the project's own ID (for example `BUG-001` in
   `examples/aws-server-group/TEST_CASES.md`) in the Known Defects section, linking the
   related `TC-NNN` if any.
3. **Strict `xfail` case** only when the desired behavior is obvious (for example, an
   unreachable check with an existing message, or neighbouring fields already reject the
   same value). If fixing it requires a public API decision or undecided error wording,
   keep only the journal entry and `TEST_CASES.md` row without a test case, so the test
   does not freeze a guess as a contract.

Example from `examples/aws-server-group/tests/test_config.py`:

```python
@pytest.mark.unit
@pytest.mark.xfail(
    strict=True,
    raises=pytest.fail.Exception,
    reason="BUG-001: an unknown image name is passed to AWS as an AMI ID (see TEST_CASES.md)",
)
def test_rejects_image_that_is_neither_alias_nor_ami_id():
    """A misspelled alias must fail validation, not the deployment."""
    with pytest.raises(ValueError, match="image"):
        parse_config({"name": "web", "image": "UBUNTU_DEFAULT"})
```

- Use `raises=pytest.fail.Exception` when `pytest.raises` did not catch an exception
  ("DID NOT RAISE"). Use `raises=AssertionError` when a value or `match` fails. Any other
  error stays red; after the fix, `strict=True` turns XPASS red so the marker gets removed.
- A new `xfail` case goes through `TEST_CASES.md` and the plan like any other scenario.
- Track candidate defects and open bug IDs in `$NOTES/defects.md` (kept out of git):
  `file:line` and commit, current behavior, fix sketch, whether the fix would reject
  existing stack configs, how found, and status. When a candidate receives an ID, add the ID
  there. Keep disputed items only in `$NOTES/defects.md` without a bug ID or `xfail`.

## Journal and working files

Store working files in `$NOTES` (default `.test-notes/`, kept out of git). In chat, send
only a short summary: what changed, exact pytest summary lines, and what needs a decision.

| Artifact | File |
| --- | --- |
| Component journal (audit, plan, items, short-cycle fixes, summary) | `<component>-tests-log.md` |
| Item patch | `<component>-tests-<N>.patch` |
| Independent review prompt | `<component>-tests-review-prompt.md` |
| Reviewer verdict (written by reviewer) | `<component>-tests-review-verdict.md` |
| Pre-merge critical review prompt and bundle | `<component>-tests-critical-prompt.md`, `<component>-tests-critical-bundle.md` |
| Triage analysis of reviewer answers | `<component>-tests-review-analysis.md`, `<component>-tests-critical-analysis.md` |
| Candidate defects (outside git) | `defects.md` |

Append new sections to the journal; do not rewrite past sections.

- **Audit**: audit findings, baseline test runs, and production code size.
- **Plan**: baseline, accepted decisions, size estimate, and for each test to remove, which
  test still catches its regression.
- **Item N**: what changed and why, link to patch, before/after, "verified in worktree"
  summary table, corruption and manual-break tables, removal table (and `mutmut`
  name-by-name diff if run), before/after metrics (lines, functions, collected tests, test
  lines per production line), node IDs, updated `TEST_CASES.md` links, `check_rules.py`
  output, exact pytest summary lines (including final main-checkout run), anything left
  undone, and a line stating whether real `pulumi preview` was run.
- **Summary**: items with commit hashes from `git log`, start/end metrics (explaining any
  ratio above the guideline), coverage with reasons for uncovered lines, `mutmut` vs.
  baseline name by name with survivor triage, defects, deviations from plan, docs updated,
  remaining items, and an offer to draft an independent review prompt.
- **Short-cycle fix**: what and why, before/after, item-check outcomes, exact pytest
  summary lines, updated `TEST_CASES.md` links, and the `pulumi preview` note.

## Proof before claims

- Do not state a test result, count, coverage figure, or pass/fail claim without running
  the command and citing its output or `file:line`.
- Copy exact pytest summary lines into the journal instead of paraphrasing them.
- Always state explicitly when real `pulumi preview` or `pulumi up` was not run, because
  mock tests cannot prove provider schema or engine behavior.
- Verify every claimed fix against the break list and worktree diff before writing the
  report.

## Plain-language reports

Write plans, audits, journal item summaries, and chat replies for a reader who does not
keep the skill's terms in memory.

- Start with plain text: what the component does, what changes in the repository, what each
  new test checks, and why. Use one thought per sentence.
- Replace or explain internal terms on first use (for example: "a test that builds
  resources through Pulumi mocks and checks what would be sent to the provider" instead of
  bare "graph test"; "breaking one line of production code at a time and checking that a
  test fails" instead of bare "mini-mutation").
- Always pair a defect ID (for example `BUG-001`) with a short description of the problem.
- When asking a question, state what needs to be decided and what happens under each option.
- Use tables only where prose would be harder to scan. Keep technical verification details
  (commands, break IDs, uncovered line numbers) in the journal; put a one-sentence result
  in chat.
- Accompany every before/after with plain words: which bug the old tests missed and which
  test now fails.
