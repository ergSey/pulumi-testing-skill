# pulumi-testing

An agent skill for testing Pulumi infrastructure code written in Python:
unit tests, mock tests, before/after lifecycle tests and integration tests,
plus the checks that prove the tests catch real breaks.

A green test suite for infrastructure can still let `pulumi up` replace a
production server: nothing checked `ignore_changes`, or a mock quietly
answered a lookup with empty data. This skill makes the agent build a minimal
but sufficient suite and prove that every test catches a named break.

Works with Claude Code, Codex, Cursor, Gemini CLI and other tools that read
[Agent Skills](https://agentskills.io).

## What each level catches

| Level | Runs | Catches |
|---|---|---|
| `unit` | plain Python | broken validation, normalisation and helpers; config errors that would otherwise reach `pulumi up` |
| `mock` | your program against strict recording mocks | changed provider inputs, lost or extra `ignore_changes`, wrong parent, URN or alias, unexpected lookups, an input that changes after a config change |
| `integration` | real `pulumi up` / `preview` / `destroy` on a throwaway stack | update vs replace, what the engine does with `ignore_changes`, a non-empty preview right after `up` |

## What it gives you

- **Fewer tests that catch more.** Every test is planned together with the break
  it catches; a test that catches nothing new is not written.
- **Proof instead of a green check mark.** The agent breaks your code on purpose
  and shows which breaks the tests noticed.
- **Protection against surprise replacements.** `ignore_changes`, names, URNs,
  parents and providers are checked, not only inputs.
- **No cloud account for everyday tests.** Unit and mock tests run in seconds
  without credentials; real resources appear only on a throwaway stack and only
  after you approve the run.
- **A list of defects instead of silent fixes.** The agent does not change
  production code while it writes tests.

A small comparison: one model wrote tests for the same small AWS module twelve
times, six with the first version of this skill and six without it, and was
then graded on 30 breaks it had not seen.

| | Tests written | Unseen breaks caught |
|---|---|---|
| without the skill | 59 to 79 | 26 to 27 of 30 |
| with the skill | 24 to 31 | 27 to 30 of 30 |

An extra resource option such as `delete_before_replace` was noticed by all six
suites written with the skill and by none of the others. One module, one model,
and the breaks were written by people who know the skill: a hint, not a
benchmark.

## Practices inside

| Practice | Why | Where |
|---|---|---|
| **Strict recording mocks** | an invoke without a prepared answer fails the test instead of returning empty data; every resource is recorded with its inputs and options | `templates/pulumi_test_mocks.py` |
| **Before → after tests** | run the program twice and compare: which inputs changed, and does `ignore_changes` cover them | `references/test-levels.md` |
| **A level marker on every test** | `unit`, `mock` or `integration` is explicit, so a slow or cloud test never slips into the fast run | `templates/pytest_levels.py` |
| **Corrupted expectations** | a test that stays green with a wrong expectation checks nothing | `scripts/corrupt_tests.py` |
| **Deliberate breaks** | one-line breaks typical for infrastructure code, which mutation tools do not generate: only the first server is created, `parent` is lost, an extra field in `ignore_changes` | `scripts/breaks.py`, `references/item-checks.md` |
| **Held-out exam** | the last list of breaks is written by someone who has not seen the tests | `references/item-checks.md` |
| **No fake green** | finds checks that cannot fail: `ANY` in `assert`, a swallowed exception, `or True`, a hook that rewrites results | `scripts/check_rules.py` |
| **Unknown values** | at the first `preview` the fields the cloud fills in are unknown, and a check inside `apply` silently does not run | `references/mocks.md` |
| **Rehearsal on real configs** | runs the program on every `Pulumi.<stack>.yaml` before and after a change and shows which resources disappear | `scripts/graph_rehearsal.py` |
| **Ask the provider** | the provider plugin itself says whether a change replaces the resource; no cloud, no real credentials | `scripts/ask_provider.py` |
| **Record it, don't fix it** | a bug found on the way becomes a strict `xfail` and a row in `TEST_CASES.md`; the test turns red when someone fixes the bug | `references/conventions.md` |
| **Coverage and mutation testing** | coverage is a floor, not the goal; surviving mutants show what is missing | `references/coverage-mutation.md` |
| **Throwaway stacks** | integration tests run `up`, an empty `preview` and `destroy` on a stack whose name must match an allowlist | `references/integration.md` |
| **Independent review** | a prompt for a second agent that rechecks the suite by hand | `references/review.md` |

## Install

Claude Code:

```bash
/plugin marketplace add ergSey/pulumi-testing-skill
/plugin install pulumi-testing
```

Codex:

```bash
codex plugin marketplace add ergSey/pulumi-testing-skill
```

Then run `codex`, open `/plugins` and install `pulumi-testing`.

Any agent that supports the `skills` CLI:

```bash
npx skills add ergSey/pulumi-testing-skill
```

Then ask your agent, for example: "Write tests for this Pulumi component",
"Audit the tests of this project", "Set up an integration test with the
Automation API".

## Try the example

`examples/aws-server-group` is a small component (a group of EC2 instances
with an image alias) with tests at all three levels. It needs no AWS account:
mock tests answer the AMI lookup themselves, and the integration test uses the
random provider on a local file backend.

```bash
cd examples/aws-server-group
python -m venv venv && venv/bin/pip install -r requirements.txt
venv/bin/python -m pytest
```

Expected: 21 passed, 1 skipped (integration), 1 xfailed (a known defect,
`BUG-001` in `TEST_CASES.md`). Run the integration test with
`PULUMI_ITEST=1 venv/bin/python -m pytest -m integration`; it needs the
`pulumi` CLI.

How good are these tests? The first version caught 12 of 12 breaks from its
author's own list and 22 of 30 from a list its author had not seen. After
the gaps were closed, a second unseen list gave 33 of 40. One of the misses:
a lost config key turned into an empty list, and an empty list deletes every
server. Now 37 of those 40 fail a test, and three are left on purpose (the
wording of the error prefix, a dataclass that is no longer frozen, aliases that
ignore case). That is why the skill ends a cycle with a held-out exam.

See what a change does to the two stack configs of the example (from the
repository root, with the example's Python):

```bash
python skills/pulumi-testing/scripts/graph_rehearsal.py <worktree before> <worktree after> \
    --project examples/aws-server-group
```

## What is inside

```
skills/pulumi-testing/
├── SKILL.md            the workflow: levels, hard rules, audit → plan → items, response format
├── references/         conventions, test levels, mocks, item checks, coverage and mutation, review, integration, setup
├── scripts/            corrupt expectations, apply production breaks, check test rules, rehearse on real configs, ask the provider, ...
└── templates/          recording mocks, level-marker plugin, conftest.py, pytest.ini, test skeleton, TEST_CASES.md, mutmut config
examples/aws-server-group/   a component with unit, mock and integration tests
```

Requirements: Python 3.10+, pytest 8.4+, `pulumi` 3.x (checked with 3.271.0).
Mutation testing needs mutmut 3.x. The scripts themselves do not touch the network.
`graph_rehearsal.py` and `ask_provider.py` need the `pulumi` package, the rest
use only the standard library.

## Where the rules come from

Most rules were added after a test passed while the code under it was broken.
The process is opinionated on purpose: the style rules are defaults, and your
project's own conventions win.

## License

[Apache-2.0](LICENSE)
