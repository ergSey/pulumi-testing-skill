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

And on top of the levels:

- **strict recording mocks** (`templates/pulumi_test_mocks.py`): every resource
  with its exact inputs and resource options, every invoke; an invoke without a
  prepared answer fails the test instead of returning empty data;
- **proof that tests catch something**: corrupt one expectation per test, break
  production code one line at a time in a temporary worktree, run mutation
  testing; coverage is a floor, not the goal;
- **"record it, don't fix it"**: a production bug found while writing tests
  becomes a strict `xfail` and a row in `TEST_CASES.md`, so the suite documents
  the defect and turns red when someone fixes it;
- **a reviewer prompt** for an independent second review of the suite.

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

Expected: 14 passed, 1 skipped (integration), 1 xfailed (a known defect,
`BUG-001` in `TEST_CASES.md`). Run the integration test with
`PULUMI_ITEST=1 venv/bin/python -m pytest -m integration`; it needs the
`pulumi` CLI.

Each of 12 deliberate one-line breaks of the component's code fails at least
one test: dropping `ignore_changes`, numbering servers from 0, sending only the
first server, ignoring the subnet, accepting `count: true`, and so on.

## What is inside

```
skills/pulumi-testing/
├── SKILL.md            the workflow: levels, hard rules, audit → plan → items, response format
├── references/         conventions, test levels, mocks, item checks, coverage and mutation, review, integration, setup
├── scripts/            corrupt expectations, apply production breaks, check test rules, reverse order, dump params
└── templates/          recording mocks, level-marker plugin, conftest.py, pytest.ini, test skeleton, TEST_CASES.md, mutmut config
examples/aws-server-group/   a component with unit, mock and integration tests
```

Requirements: Python 3.10+, pytest 8.4+, `pulumi` 3.x (checked with 3.271.0).
Mutation testing needs mutmut 3.x. The scripts use only the standard library
and do not touch the network.

## Where the rules come from

Every rule here was added after a test passed while the code under it was
broken. The process is opinionated on purpose: the style
rules are defaults, and your project's own conventions win.

## License

[Apache-2.0](LICENSE)
