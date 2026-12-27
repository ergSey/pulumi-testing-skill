---
name: pulumi-testing
description: >-
  Write, audit and strengthen automated tests for Pulumi Python programs and ComponentResource classes:
  unit tests, mock tests with pulumi.runtime.set_mocks (strict recording mocks that fail on unexpected invokes and
  check resource options such as ignore_changes, aliases, protect, parent), before/after lifecycle tests, integration
  tests with the Automation API on a throwaway stack, coverage, mutation testing and proving that tests catch real
  breaks. Use when the user asks to write, review, audit or fix tests of Pulumi infrastructure code, add pytest to a
  Pulumi project, mock a Pulumi invoke, test ignore_changes or replacements, or set up Pulumi integration tests.
  Do not use to deploy (pulumi up/preview on real stacks), for application tests
  unrelated to Pulumi, or for writing policy packs.
license: Apache-2.0
---

# Pulumi testing

Tests for Pulumi infrastructure code fail differently from application tests:
a green suite can still let `pulumi up` replace a production server, because
nothing checked the resource options, or because a mock quietly answered a
lookup with empty data. This skill builds a minimal but sufficient suite in
three levels and proves that every test catches a named break.

Paths below are relative to this skill's folder: `references/`, `scripts/`,
`templates/`. References also cite a complete example with all levels,
`examples/aws-server-group`: it lives in the repository that ships this skill
(https://github.com/ergSey/pulumi-testing-skill), not in the skill folder, so
it may be missing locally. Read it there when a reference points to it.

## Read first

1. The project's own instructions: AGENTS.md, CONTRIBUTING.md, pyproject.toml,
   an existing `tests/` folder and its conftest.py. They win over this skill;
   if a rule here contradicts them or the code, tell the user and ask.
2. `TEST_CASES.md` of the component, if present: lifecycle scenarios, trust
   gaps, known defects.
3. The production code under test, all of it: config parsing, components,
   helpers it calls.
4. [references/conventions.md](references/conventions.md): what a test must
   earn its place with, layout, level markers, mocks, defects, style.

## Levels

| Level | Runs | Proves | Cannot prove |
|---|---|---|---|
| `unit` | plain Python, no Pulumi runtime | validation, normalisation, helpers, constructor arguments via spies | anything about the resource graph |
| `mock` | the program against recording mocks (`templates/pulumi_test_mocks.py`) | exact provider inputs, resource options, names, URNs, invoke arguments, before → after diffs | update vs replace, real IDs, provider-computed values, engine behaviour of `ignore_changes` |
| `integration` | real `pulumi up` / `preview` / `destroy` with the Automation API on a dedicated stack | what the provider and engine actually do | only what you deploy; slow, costs money |

Policy packs check properties of a whole stack at preview time; they
complement these levels and are out of scope here.

Every test function carries exactly one level marker
(`@pytest.mark.unit|mock|integration`); `templates/pytest_levels.py` enforces it.

## Hard rules

- **Do not change production code during test work.** A found bug becomes a
  row in `TEST_CASES.md` and, when the desired behaviour is obvious, a strict
  xfail ([conventions.md](references/conventions.md), "Known defects and strict
  xfail"). Tell the user and change production code only when they ask: a fix
  made in passing hides the defect from the people who own the code.
- **Unit and mock tests never reach the network, a cloud, a secret store or a
  real stack, and you do not run `pulumi up` or `pulumi preview` for them.**
  They must run anywhere, fast, with no credentials.
- **Integration tests run only on a throwaway stack that matches an allowlist,
  and only after the user approves each run**: they create and destroy real
  resources ([references/integration.md](references/integration.md)).
- **Do not install packages or download tools yourself.** If pytest, mutmut or
  a provider SDK is missing, tell the user what to install.
- **Experiments happen in a temporary git worktree**: corrupted expectations,
  production breaks, mutation runs, probes. The working tree gets only accepted
  changes, so a failed experiment can never leak into a commit.
- **Do not commit or push.** The user reviews and commits.
- **Proof before claims.** Write "tests pass", "fixed", "covered" or any number
  only after fresh command output from this step. Otherwise call it a
  hypothesis. Output of another agent or an earlier step is not proof: re-run.

## What you decide and what you ask

Decide yourself: test names, case IDs, splitting tests between files by
subject, helpers and data in `_<component>_fixtures.py`.

Ask the user, inside the plan: new lifecycle scenarios (`TC-NNN`), changes to
conftest.py, pytest.ini or the helper, deleting or merging tests, changing the
expectation of an existing test, every production defect, every deviation from
the project's instructions.

## Choose the cycle

| Task | Cycle |
|---|---|
| New suite for code without invokes, provider-computed outputs, explicit providers, lifecycle scenarios or external effects | compact |
| New suite for anything else; audit and strengthening of an existing suite | full |
| Change 1–3 tests in one file | short |
| Independent review prompt, critical-only review before merge, triage of reviewer answers | [references/review.md](references/review.md) |
| Integration tests: throwaway stack, up → preview → destroy, read-only preview of existing stacks | [references/integration.md](references/integration.md) |

Working notes (journal, audit, plan, patches) go to a notes folder the user
names; default `.test-notes/` at the repository root. Before creating it, make
sure git ignores it: add it to `.git/info/exclude`, which stays local, unless
the user prefers `.gitignore`. In chat give only a summary.

## Full cycle

Copy this checklist into your answer and tick it off:

```
- [ ] 1. Read: project instructions, TEST_CASES.md, production code
- [ ] 2. Audit → journal "Audit"; no code changes
- [ ] 3. Plan with a "Catches" column and TC rows → journal "Plan"; wait for approval
- [ ] 4. Each item: prepare and check in a worktree → patch → before/after → user decision → apply, cmp, final run → journal → wait for the user's commit
- [ ] 5. Result: each test file on its own; coverage (~90 % guideline, reason for every uncovered line); one mutation run for information; with the user's consent, a held-out exam
- [ ] 6. Summary → journal; offer an independent review prompt
```

### Audit

Change no code. Collect facts with commands and by reading code; mark guesses
as hypotheses.

- **Config:** fields, defaults, every error branch.
- **Resources:** types (tokens) and logical names, components, `parent`,
  `depends_on`, `ignore_changes`, explicit `provider=`, aliases.
- **External calls** ([references/mocks.md](references/mocks.md)): invokes and
  what an `except` around them does (raise or fall back to a value); HTTP,
  file writes, secret stores; provider outputs the code reads; branches on
  `pulumi.runtime.is_dry_run()` or the stack name.
- **`apply` on computed fields:** a check or a resource inside `apply` on an
  output the provider fills in does not run at the first `preview`
  ([references/mocks.md](references/mocks.md), "Unknown values").
- **Masking code:** `except` → default, `or default`, `.get(key, default)`,
  `max`/`min`. A check behind a mask cannot see a break
  ([references/test-levels.md](references/test-levels.md)).
- **Trust gaps:** what mock tests of this code cannot prove → `TEST_CASES.md`.
- **Existing suite:** lines, functions and collected tests; tests whose
  regression another test already catches; tests with data production would
  reject (`templates/probe_plugin.py`); `scripts/check_rules.py` findings.
- **Real configurations**, if the user points to them: which forms of
  identity fields occur. Each form must pass a mock test with a non-default value.
- **Production defect candidates**, only with proof or marked as hypotheses.

### Plan

- A table of new tests and table rows with a **Catches** column: which change
  of production code fails this test, and no other test catches it. If you
  cannot name the break, another test catches it, or the "break" is an
  intended decision, the test is not needed or checks the wrong thing. For
  deleted tests: who catches their regression from now on.
- TC rows only for before → after lifecycle (`ignore_changes`, identity
  changes): the spec for integration tests. A new row has status
  "not implemented"; after implementation it links to the test function.
- Numbered items: what changes, which files, the measurable effect (estimates
  are marked and based on a prototype), risks.

Typical order for a new component: setup (tests folder, conftest.py,
pytest.ini, TEST_CASES.md) → config validation, one row per rule → mock test
with exact inputs and non-default values → resource options in the same test
→ before → after lifecycle only where `ignore_changes` or identity is at stake
→ logic that the graph does not show.

Coverage and mutation testing come at the end and are not plan items
([references/coverage-mutation.md](references/coverage-mutation.md)).

### Item

Order and commands: [references/item-checks.md](references/item-checks.md).

1. Prepare the item in a temporary worktree and run all item checks there.
2. Save a patch, new files included, to the notes folder.
3. Show before/after on 1–2 real tests (for a new test, an example of it) and
   the check results. Wait for the decision.
4. Apply the patch to the working tree, compare with `cmp`, run the final pass.
5. Add the item's section to the journal. Stop and wait for the user's commit.

## Compact cycle

For new tests of simple code (see the cycle table), usually under ~250 lines:
read → audit and plan as one journal section, wait for approval → one item
with the same checks → result and summary. If the audit finds anything from
the full-cycle list, switch to the full cycle.

## Short cycle

For 1–3 tests in one file: item checks in a worktree on the changed tests and
the production code they touch → before/after and the user's decision →
apply, `cmp`, final run → a "Change: <subject>" section in the journal. No
audit or plan.

## Item checks

One list for every cycle: [references/item-checks.md](references/item-checks.md).
It covers runs (also in reverse order and file by file), corrupting one
expectation per test, manual breaks of production code from the break-class
table, checks before deleting tests, node IDs, `scripts/check_rules.py` and
TEST_CASES.md links. The break classes matter most: mutation tools do not
generate breaks such as "only the first list item reaches the provider" or
"an extra field in `ignore_changes`", and these are the ones that reach
production.

On top of the list, when it applies:

- a lifecycle scenario: ask the provider plugin whether the change replaces the
  resource (item-checks.md, "Ask the provider");
- production code of a project with real stack configs changes: a rehearsal on
  those configs (item-checks.md, "Rehearsal on real configurations");
- the end of a full cycle: an exam on breaks listed by someone other than the
  author of the tests (item-checks.md, "Held-out exam").

## Response format

After each step, report in this order:

1. What changed: files and tests, in plain words; explain terms the first time.
2. What each new or changed test checks, and which break it catches.
3. Evidence: the commands you ran and their last lines (passed, failed, xfailed;
   coverage; caught breaks "N of M").
4. Open questions and defects found, each with its proposed handling.

Keep the journal for details; in chat, give the summary.

## Scripts

Run them rather than read them. The command-line scripts take paths as
arguments and print `--help`; `reverse_order.py` and `dump_params.py` are pytest
plugins loaded with `PYTHONPATH=<skill>/scripts python -m pytest -p <name>`. The
scripts that modify files work only in a linked git worktree and refuse to run
elsewhere; they select `-m "not integration"` by default, so they never touch a
real stack.

| Script | Purpose |
|---|---|
| `scripts/corrupt_tests.py` | corrupts one expectation in each test, checks that it fails, restores the file; shows xfail cases separately |
| `scripts/changed_tests.py` | tests changed between a git revision and the working tree: input for corruption |
| `scripts/check_rules.py` | "vacuous pass", checks that cannot fail, skip/xfail hygiene and other bug rules; `--style` adds the default style rules |
| `scripts/reverse_order.py` | pytest plugin: runs tests in reverse order to find hidden coupling |
| `scripts/dump_params.py` | pytest plugin: dumps case parameters to JSON to compare before and after |
| `scripts/breaks.py` | applies production breaks one at a time in temporary worktrees and shows what failed |
| `scripts/graph_rehearsal.py` | runs the program on every `Pulumi.<stack>.yaml` under mocks in two worktrees: which resources disappear, appear or change |
| `scripts/ask_provider.py` | asks the provider plugin "replace or not" for a changed input, with and without `ignoreChanges`; no cloud, no credentials |

## Templates

| Template | Use |
|---|---|
| `templates/pulumi_test_mocks.py` | recording mocks: resources, options, invokes, URNs; fixture `pulumi_mocks` |
| `templates/pytest_levels.py` | pytest plugin that enforces one level marker per test |
| `templates/conftest.py`, `templates/pytest.ini` | test setup: config and mocks before imports, markers, strict xfail |
| `templates/test_component.py`, `templates/_my_component_fixtures.py` | skeleton of tests and shared data |
| `templates/TEST_CASES.md` | lifecycle scenarios, trust gaps, known defects |
| `templates/setup.cfg` | mutmut configuration, only in a worktree |
| `templates/probe_plugin.py` | temporary probe for tests that pass data production would reject |

## References

Read a reference when its topic comes up; skip the rest.

- [references/conventions.md](references/conventions.md): what to test, layout, level markers, mocks boundaries,
  TEST_CASES.md, defects and strict xfail, default style. Read before writing tests.
- [references/setup.md](references/setup.md): installing the helper, conftest.py, `PULUMI_CONFIG`, pytest.ini.
  Read when a project has no tests yet.
- [references/test-levels.md](references/test-levels.md): applying the norms per level, test data, what a test must
  catch, vacuous passes, always-green checks, masking code, skip and xfail, tables. Read when planning or writing tests.
- [references/mocks.md](references/mocks.md): invokes and `except` around them, external calls, preview mode, unknown values, URNs
  and parents, explicit providers, computed outputs, caches. Read when a mock test behaves unexpectedly or the code
  calls out.
- [references/item-checks.md](references/item-checks.md): worktree, corruption, manual breaks and the break-class
  table, held-out exam, deletions, rehearsal on real configs, asking the provider, journal. Read for every item.
- [references/coverage-mutation.md](references/coverage-mutation.md): coverage and mutmut. Read at the end of a cycle.
- [references/review.md](references/review.md): what to look at in review, prompts for an independent reviewer,
  triage of answers. Read when the user asks for a review.
- [references/integration.md](references/integration.md): throwaway stacks, guardrails, up → preview → destroy,
  read-only preview of existing stacks. Read before any integration work.
