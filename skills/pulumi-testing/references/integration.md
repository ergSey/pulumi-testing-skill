# Integration tests

Read this when you are planning, writing, or running integration tests that execute real `pulumi`
operations against a dedicated or throwaway stack. Integration tests prove what mock tests cannot:
how a real provider and the Pulumi engine respond to the resource graph your program builds. The
specification lives in the "Trust gaps" and lifecycle tables of `TEST_CASES.md` (see
[conventions.md](conventions.md)). For a complete working example without a cloud account, see
[test_local_stack.py](https://github.com/ergSey/pulumi-testing-skill/blob/main/examples/aws-server-group/tests/integration/test_local_stack.py).

## Stack model and isolation

Pick one of two models, depending on whether the test needs a real cloud environment:

- **Throwaway local stack** (like
  [test_local_stack.py](https://github.com/ergSey/pulumi-testing-skill/blob/main/examples/aws-server-group/tests/integration/test_local_stack.py)):
  uses a local file backend under `tmp_path`, creates a random stack name matching an allowlist
  (such as `itest-[0-9a-f]{8}`), runs `up` and `preview`, and destroys resources and removes the
  stack in `finally`.
- **Dedicated cloud test stack**: a separate isolated stack in the same environment as production
  (same config mapping, provider, backend, and secrets provider). Only the user creates and deletes
  the stack itself, so the agent does not run `stack init`, `stack rm`, `state delete`, `import`,
  or state export/import.

Rules for dedicated cloud test stacks:

- Store the allowed test stack name in `conftest.py` as the only permitted value, so a test given
  any other stack name fails before touching the cloud.
- Keep only integration-test resources in this stack, with a shared name prefix so they are easy to
  spot and clean up.
- Keep networks, subnets, and IP ranges disjoint from production stacks in the same account,
  region, or VPC, because overlapping names or CIDR blocks conflict with real resources. Ask
  the user for free ranges before configuring them.

## Layout and private `PULUMI_HOME`

Follow the test layout in [conventions.md](conventions.md) ("Layout" and "Level markers"), keeping
integration tests under `tests/integration/`:

```text
tests/integration/
  README.md            # what it checks, how to run it, what failures mean, cleanup
  conftest.py          # stack allowlist, env var gate, fixture with private PULUMI_HOME
  config/              # example-object configuration for the test stack (if needed)
  test_<topic>.py      # integration tests marked @pytest.mark.integration
```

For the harness, invoke the real program through the Pulumi Automation API with a local workspace
and the project's config directory (or pass a `program` callable for self-contained tests, as in
[test_local_stack.py](https://github.com/ergSey/pulumi-testing-skill/blob/main/examples/aws-server-group/tests/integration/test_local_stack.py)).

Give the Automation API workspace a private `PULUMI_HOME` inside `tmp_path`
(`LocalWorkspaceOptions(pulumi_home=str(pulumi_home))`). Symlink `plugins` inside that directory
to the user's plugins directory (`$PULUMI_HOME/plugins` if set, otherwise `~/.pulumi/plugins`) when
it exists, so installed provider plugins are reused instead of re-downloaded.

Use a private `PULUMI_HOME` because Automation API `preview` and `up` do not pass `--stack` to the
CLI: `auto.select_stack` runs `pulumi stack select`, which switches the user's active stack under
`~/.pulumi/workspaces` and would send a later manual `pulumi up` without `-s` to the test stack.
Add a unit test for the harness verifying that `pulumi_home` is passed and that `plugins` symlinks
to the user's plugins directory.

## Test cycle

1. **Guard with a verdict function.** Check the stack allowlist and required environment variables
   in a pure helper function (like `stack_verdict(name)` in
   [test_local_stack.py](https://github.com/ergSey/pulumi-testing-skill/blob/main/examples/aws-server-group/tests/integration/test_local_stack.py))
   that returns `None` when allowed or a verdict such as `("skip" | "fail", reason)` (or a reason
   string when only failing). Let only the `conftest.py` fixture call `pytest.skip` or
   `pytest.fail`. Separate the verdict from `pytest.skip`/`pytest.fail` because a `Skipped`
   exception raised inside a helper bypasses `pytest.raises(Failed)`, causing a unit test of the
   guard to skip instead of fail and letting a broken stack-name check go unnoticed. Missing env
   vars skip; a disallowed stack name fails before any cloud call.
2. **Clean up leftovers before `up`.** For a pre-created dedicated stack, check whether resources
   remain from an earlier run; if so, run `refresh` and `destroy`, and record the leftovers in the
   notes log as a signal that cleanup failed previously.
3. **Run `up`.** Apply the test-stack configuration and assert the summary result succeeded.
4. **Run `preview --refresh` for an empty diff.** Run `preview --refresh` against the same
   configuration with a strict expectation: only `same` may appear in the change summary. Any
   `create`, `update`, `replace`, or `delete` fails the test with the list of URNs and changed
   fields. ([test_local_stack.py](https://github.com/ergSey/pulumi-testing-skill/blob/main/examples/aws-server-group/tests/integration/test_local_stack.py)
   uses `test_stack.preview(expect_no_changes=True)` and asserts `change_summary == {"same": 2}`.)
5. **Clean up in `finally`.** Always run `stack.destroy()` in `finally`, whether steps 3 and 4
   passed or failed. For a throwaway stack created by the fixture itself, also call
   `stack.workspace.remove_stack(name)` in `finally`. Treat a `destroy` error as a separate failure
   and report every remaining URN.

Lifecycle tests ("before -> after": `up` config A, then `preview` config B) are a separate layer
above the empty-preview check; add them as their own task once step 1-5 works reliably.

## Read-only `preview --refresh` of existing stacks

Read-only preview complements the dedicated test stack by checking real URNs and real production
configs that a synthetic stack cannot replicate. For DIY backends (such as S3 or local files),
`preview --refresh` does not write state or history (checked with `pulumi` CLI v3.261; confirm your
backend's behavior before enabling this mode and re-check after upgrading Pulumi).

- **Separate gate and allowlist.** Use a dedicated environment variable and a separate list of
  allowed existing stack names in the harness. An unlisted stack fails before touching the cloud;
  missing credentials skip. The harness never calls `up` or `destroy` on these stacks.
- **Preview the whole stack.** Do not filter by resource type, because filtering hides drift in
  neighboring resources managed by the same program.
- **Two-way allowlist in YAML.** Record acknowledged differences keyed by stack name. Each entry
  specifies `urn`, `op`, `paths` (keys from `detailedDiff`, or `diffs` when `detailedDiff` is
  absent), and a required `reason` (defect ID or explanation). An entry covers a step with the same
  `urn` and `op` when all of the step's changed paths appear in `paths`.
- **Fail in both directions.** Fail if a change has no matching allowlist entry, and fail if an
  allowlist entry matches no change. The second check prevents stale entries from lingering after a
  defect or drift is fixed.
- **Extra pre-run checks.** Apply the approval checklist below with these adjustments: the stack
  is an existing one but only `preview --refresh` runs; confirm the program performs no external
  writes during preview (guard HTTP calls with a dry-run check and use read-only secret-store
  access); confirm the local config matches what is currently applied, or differences will appear
  as changes.
- **Explicit user approval.** Read-only preview of an existing stack requires explicit approval
  from the user for each run, just like any other integration run.

## Planning example objects

- Include one example object per configuration shape that adds new coverage (for example: single
  instance vs. group, image alias vs. explicit AMI ID, optional disk or subnet, non-contiguous
  indexes).
- Write a planning table with three columns: object, configuration shape, and the "Trust gaps" or
  lifecycle row in `TEST_CASES.md` it closes. Do not add an object without a row; merge two objects
  that map to the same row.
- Compare shapes against real project configs before finalizing the plan so uncovered shapes are
  included.
- Reference only images, regions, accounts, or networks that actually exist in the test
  environment.

## Running integration tests

The agent runs an integration test only after the user explicitly approves that specific run.
Approval never carries over to the next run.

1. **Write a safety checklist to the notes log:**
   - the target stack is the allowlisted test stack (not a production stack, unless the user
     specifically approved a read-only preview);
   - the test config holds only prefixed example objects;
   - networks, subnets, and IP ranges do not collide with existing stacks;
   - `destroy` (and `remove_stack` for throwaway stacks) is inside `finally`, and timeouts are set;
   - output does not expose secrets (tokens, keys, passwords);
   - production code and production configs are unchanged.
2. **Ask the user for approval.** State the exact command, the stack name, what will be created
   and deleted (or previewed), and the expected duration. Run only after an explicit "yes" for this
   run.
3. **Verify cleanup after the run.** Confirm the stack is empty (or removed for a throwaway stack).
   If anything remains, list the leftover URNs and stop until the user decides how to handle them.

No approval is needed for offline checks that do not touch a cloud or backend: pytest collection,
skip when the gate env var is unset, fail on a disallowed stack name, and preview-summary parsing
against a saved sample fixture.

## Checking that the test catches bugs

- Introduce one manual break in a temporary linked git worktree: change the module so desired state
  differs for an existing resource (for example, a logical name, an input, or `ignore_changes`).
  Expect step 4 to fail with a clear list of URNs and diffs. Run it under the approval rules above.
- Do not run `scripts/breaks.py` or `scripts/corrupt_tests.py` against cloud integration tests,
  because each run creates and destroys real resources.

## Recording findings and log

- When a run diverges from expectations, re-run on a clean stack first to rule out drift or
  leftovers. If it still fails, record a defect ID in `TEST_CASES.md` (see
  [conventions.md](conventions.md), "Known defects and strict xfail") and add an item to your notes
  file; follow the project's own instructions (AGENTS.md, CONTRIBUTING.md, pyproject.toml), if
  present, before changing production code.
- Link closed "Trust gaps" rows in `TEST_CASES.md` to the integration test function name.
- Keep a running log in the notes folder the user names (default `.test-notes/<name>-integration-log.md`,
  kept out of git): decisions, safety checklists, exact commands, durations, outcomes, leftovers,
  and cleanup steps.
