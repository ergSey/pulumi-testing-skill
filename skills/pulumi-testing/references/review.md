# Independent review and pre-merge critical review

Read this when you audit an existing test suite, prepare an independent-review prompt for a
second agent, run a blocker-only pre-merge review (including with two reviewers in separate
clients), or triage reviewer findings. Norms live in [conventions.md](conventions.md).
Break classes, worktree rules, and probes live in [item-checks.md](item-checks.md).
Coverage and `mutmut` details live in [coverage-mutation.md](coverage-mutation.md).

## What to check during review

Both a suite auditor and an independent reviewer verify these points hands-on instead of
trusting the author's journal:

- **Tests can fail.** Run selective expectation corruption in a temporary worktree
  ([item-checks.md](item-checks.md#corrupting-expectations)). In mock graph tests, confirm
  assertions run inside `apply` after `when_created(...)`.
- **Identity protection.** For every field driving logical names, URNs, or the resource
  set, break "configured value ignored" and "helper bypassed by a direct read" on every
  branch reading it; prove destructiveness with a graph probe
  ([item-checks.md](item-checks.md#graph-probe)).
- **Required break classes.** Run every applicable class from the break-class table in
  [item-checks.md](item-checks.md#manual-breaks-of-production-code). The author's own
  break list may have omitted classes: "every break fails a test" holds only for the list
  that was actually run. Write your own list from the production code before reading the
  journal, and record "caught N of M" first
  ([item-checks.md](item-checks.md#held-out-exam)).
- **Removals.** Every removed check names the test that catches its regression now; the
  `break | failed before | failed after` table shows no losses
  ([item-checks.md](item-checks.md#removing-and-merging-tests)).
- **Isolation.** Run tests in reverse order, each file alone, and with
  `-p no:cacheprovider`.
- **Mocks.** Check that collection/init guards run before mock installation, `except`
  around invokes (custom error vs. fallback value), external side effects patched at the
  module's import name (HTTP APIs, notification/email clients, secret stores, file
  writes), and effects gated by `is_dry_run` tested in preview mode too. Note that
  `templates/pulumi_test_mocks.py` does not support hooks or transforms
  ([conventions.md](conventions.md#mocks-boundaries)).
- **Test data.** Non-default values on every branch; literals instead of production
  constants; error prefix constant; `re.escape` and `$` in `match`; full URNs; every
  resource's options verified through `options_by_name`, including explicit `provider`; no
  empty-loop pass and no always-green checks
  ([test-levels.md](test-levels.md#always-green-checks)).
- **Value.** Every test and table row catches a distinct regression; no change-detectors or
  tautologies; test lines per production line near the guideline or explained; every
  uncovered coverage line has a reason.
- **Docs.** `TEST_CASES.md` links and statuses match the code; known-defect entries stay
  current; `xfail` follows [conventions.md](conventions.md#known-defects-and-strict-xfail);
  the project's own instructions (`AGENTS.md`, `CONTRIBUTING.md`, `pyproject.toml`) do not
  contradict the code; every journal number is backed by a command; existing test
  expectations changed only after user approval.

## When to write the review prompt

At the end of a full cycle, in the summary, offer to draft an independent-review prompt.
Write it only after the user agrees, to `$NOTES/<component>-tests-review-prompt.md`
(default `.test-notes/`). The user runs the review in a separate session; the author agent
does not review its own work.

## Independent review prompt skeleton

Replace angle brackets with measured facts and commit hashes recorded when writing the
prompt. Paste the applicable break classes from
[item-checks.md](item-checks.md#manual-breaks-of-production-code) into section 3.

```text
You are an independent reviewer. Review the tests for <component> in <repository>.
Another agent did the work; do not trust its conclusions. Verify every important claim
from the journal yourself.

Goal: find embarrassing mistakes, missed defects, suboptimal choices, and deviations from
pytest and Pulumi Python unit-testing best practices (cite source or version).

Do not fix code. Return a verdict backed by evidence.

## Scope
Branch <branch>, base <commit>. Ranges: <table of range -> what it covers>.
Production code: <unchanged | changed files>. Changed files: <list>.

Read: the project's own instructions (AGENTS.md, CONTRIBUTING.md, pyproject.toml),
references/conventions.md, TEST_CASES.md, and $NOTES/<component>-tests-log.md.

## Environment and constraints
- Use `python` (the project's interpreter); do not install packages.
- Run each tests folder in its own process: <command>.
- Do not contact cloud APIs, secret stores, or the network; do not run `pulumi up` or
  `pulumi preview`.
- Do not edit tracked files, commit, or push. Do not switch branches in the main checkout.
  Run experiments only in `git worktree add --detach <dir> <commit>`; run
  `git worktree remove` when done.
- Run `mutmut` only in a worktree with `process_isolation = forkserver` and
  `forkserver_warmup = none`; `setup.cfg`: <settings>. Claimed result: <numbers>.

## User decisions
These may be challenged separately from defects, with cost and benefit: <list>.

## What to check
1. Correctness and isolation: vacuous tests, order dependence, patch leaks; reverse order,
   per-file, per-node-ID, `-p no:cacheprovider`; production warnings under `-rw`;
   selective expectation corruption in a worktree.
2. External calls: invokes and mock answers, `except` around invokes, HTTP/email/secret
   stores, file writes, preview mode.
3. Value: redundant tests or table rows (another test catches their regression), missed
   regressions, resource options via `options_by_name` (`ignore_changes`, `provider`,
   unexpected `replace_on_changes` or `delete_before_replace`), non-default and literal
   data, error message prefixes (object type and name), full URNs for `parent`, and test
   lines per production line. Check the applicable break classes often missing from author
   lists: <applicable classes from item-checks.md#manual-breaks-of-production-code>.
   Branch coverage guideline is ~90%: any uncovered line without a journal reason is a
   finding.
4. Architecture: boundaries between the mock helper, `conftest.py`, shared fixture helpers,
   and test files.
5. Docs: `TEST_CASES.md` links point to existing functions; project instructions match code.
Known defects — do not re-report these: <list of bug IDs>.

## Finding requirements
Back each finding with proof (command output or `file:line`); otherwise label it a
hypothesis. Separate fact from opinion. Include a concrete fix for every finding.

## Output
Write the verdict to `$NOTES/<component>-tests-review-verdict.md` as the only new file.
Structure: one-line verdict; findings table (ID, severity: blocker/major/minor, category,
location, summary, proof, fix, effort); decision reconsiderations; checked and OK; not
checked and why; suggested fix order. In chat: verdict, finding counts by severity, and
the three most important findings.
```

After receiving the verdict, triage every finding ([Triaging reviewer answers](#triaging-reviewer-answers))
and propose follow-up items. The user decides what to apply.

## Critical-only pre-merge review

Before merging a test branch, the user may ask for a blocker-only review. Usually two
reviewers in different AI clients receive the same prompt and their answers are compared,
so the output format is strict. Save the prompt to
`$NOTES/<component>-tests-critical-prompt.md`.

If a reviewer has no access to the repository, attach a bundle at
`$NOTES/<component>-tests-critical-bundle.md` containing: changed and new branch files,
CI and dependency manifest diffs, the list of deleted files, and the production code under
test.

Blockers are typically found by a reviewer who actually breaks identity across branches —
not by one who only corrupts assertions inside `apply`. A reviewer can also accidentally
switch branches in the main checkout. Include the category-4 recipe and an explicit ban on
branch switching in the main checkout.

```text
You are an independent reviewer. A second reviewer in another AI client receives this same
prompt and your answers will be compared: follow the "Output format" section strictly.
Do not edit files.

## Task
Branch <branch> (commit <commit>) is about to merge into <base>. Scope: <what it does>.
Production code: <unchanged | changed files>.
Find only critical problems that must block merging. An empty list is a valid result. Do
not report non-critical comments.

## What counts as critical
1. Breaks or fools verification: tests fail to start, fail on a clean machine, pass
   vacuously, or depend on order, environment, or time; the CI test stage silently skips
   tests or ignores a failing exit code.
2. Side effects: cloud APIs, secret stores, network, email/notifications, writes to
   tracked files, or state outside the process.
3. Changes `pulumi preview` or `pulumi up`: edits to the Pulumi program, its runtime
   dependencies (dependency manifest, importing the test helper or `pytest` from
   production, stack config / `Pulumi.yaml`), or non-test CI stages.
4. Missing protection against a destructive regression: a realistic production edit makes
   <component resources> get recreated, deleted, or lose data (logical name, `parent` or
   URN, `ignore_changes`, `provider`, size, or type) while all tests stay green.
5. Misleading doc: a command or path in the project's instructions or `TEST_CASES.md`
   does not work; a mock test is presented as proof of provider behavior.
Not critical: style, naming, duplication, length, `mutmut` and coverage ratios, extra tests
"for completeness", refactoring.

## Decisions not reopened
<list with reasons>. Raise these only if they trigger categories 1-5.

## Already verified
<commit, versions; commands and summaries; what cannot be verified from the repo>.
Re-check if doubtful, but do not repeat as a finding.

## Access and constraints
- Run commands from the repo root, one process per tests folder: <commands>.
- Do not switch branches (`git checkout`, `git switch`) in the main checkout. Inject
  production breaks only in a detached `git worktree add --detach <dir> <commit>`; run
  `git worktree remove` when done. Do not edit tracked files or commit.
- Do not contact cloud APIs, secret stores, or the network; do not run `pulumi up` or
  `pulumi preview`.
- Without repo access, read the attached bundle `<file>`.

## Where to look
1. CI: which tests folders run for which changes; how pytest exit codes are handled.
2. Test helper (`pulumi_test_mocks.py`): launch guards, shared `MOCKS` recorder, leaks
   between tests.
3. Mock graph tests: whether they return an `Output` and wait for resource creation
   (`when_created(...)`).
4. Resource options via `options_by_name` in graph tests (or spy in lifecycle tests):
   `ignore_changes`, `depends_on`, `provider`, unexpected `replace_on_changes` and
   `delete_before_replace`; `parent` verified through full URN; checks exercise the real
   production path.
5. Category 4: for every field driving logical names, URNs, or the resource set and every
   branch reading it, inject the applicable breaks from
   `references/item-checks.md#manual-breaks-of-production-code` — especially "configured
   value ignored" (including bypassing a helper), "first item only", and "`parent` in only
   one branch". Prove destructiveness with a graph probe (resources and URNs before and
   after).

## Finding requirements
Category 1-5; `file:line`; post-merge harm scenario; proof — command output, and for
category 4 the break diff, green pytest summary, and graph probe; minimal fix. Anything
without proof goes under "Hypotheses". Maximum five findings.

## Output format
0. Client and model; repo access (yes/no); commands run.
1. One-line verdict: "No critical problems" or "Critical problems: N, do not merge until
   fixed."
2. Findings table: ID; category; location; harm scenario; proof; fix. If none: "None".
3. Hypotheses (at most three); each with how to verify it.
4. Questions that cannot be answered from the code.
5. What was not checked and why.
```

## Triaging reviewer answers

Do not trust reviewer conclusions or evidence at face value. Verify every finding,
hypothesis, and question yourself:

1. Reproduce the finding with your own command: apply the break in a temporary worktree,
   run `scripts/breaks.py`, and prove destructiveness with a graph probe
   ([item-checks.md](item-checks.md#graph-probe)).
2. Add a control break nearby: injecting the same defect inside a helper instead of
   bypassing it shows what is protected and what is exposed.
3. Inject the same break on the base branch and pre-change commit to check whether old
   tests caught it. If they did, the branch introduced the gap; bisect across commits
   (running `scripts/breaks.py` in a worktree per commit) to find where protection disappeared.
4. For identity issues, measure blast radius: run a graph probe (what disappears or gets
   renamed) and, if stack configs exist locally, count affected resources across real configs.
5. Search for the same class nearby: other fields and branches that a removed test used to
   cover the same way.
6. Assign each finding a verdict: `confirmed, critical`, `confirmed, non-critical`,
   `not confirmed`, or `outside repo — check manually`. Build a summary table with ID,
   reviewer, category, verdict, proof, and proposed fix; note disagreements between
   reviewers.
7. Prototype the fix in a worktree: verify each break is caught by its own check (first line
   of message in `scripts/breaks.py`), without growing the test count unnecessarily. Apply
   changes only after user approval, one item at a time.

Save the analysis to `$NOTES/<component>-tests-review-analysis.md` or
`$NOTES/<component>-tests-critical-analysis.md`. In chat, summarize briefly whether the
branch is ready to merge.
