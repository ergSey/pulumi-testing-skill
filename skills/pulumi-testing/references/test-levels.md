# Test levels, test data, and what to assert

Read this when deciding what to test, choosing the right test level and file, designing test data, or avoiding empty
loops, masking code, weak assertions, and redundant `parametrize` rows.

## Table of contents

- [What to test](#what-to-test)
- [Levels](#levels)
- [Choosing a file](#choosing-a-file)
- [Test data](#test-data)
- [What a test must catch](#what-a-test-must-catch)
- [Empty loop](#empty-loop)
- [Always-green checks](#always-green-checks)
- [Masking code](#masking-code)
- [Skip and xfail](#skip-and-xfail)
- [Parametrize tables](#parametrize-tables)
- [Reference tests](#reference-tests)

For minimum sufficiency, the test-to-production size guide, default style rules, known defects, and level markers, see
[conventions.md](conventions.md) ("What to test", "Style (default, configurable)", "Known defects and strict xfail",
"Level markers"). This file covers how to apply those norms.

## What to test

- Before adding a test, name the regression it catches and verify that no existing test already catches it. When
  deleting a test, name the test that continues to catch that regression (see [item-checks.md](item-checks.md),
  "Removing and merging tests").
- Keep a `parametrize` row only if it catches its own mutation (see [Parametrize tables](#parametrize-tables)).
- Compute the test-to-production ratio as `.py` lines in the test folder divided by `.py` lines in the module under
  test. If you exceed the target in [conventions.md](conventions.md) ("What to test"), record the reason in your notes
  folder (`.test-notes/` by default): which tests are long and why they cannot be shorter.

Additions to the level norms:

- **Graph (mock level):** when a module nests resources deeper than one level, assert the full URN of the deepest
  resource (for example, component → child component → leaf resource), because a shallow resource cannot reveal a
  broken parent chain.
- **Resource options:** compare `pulumi_mocks.options_by_name(resource_type)` exactly for every created resource,
  including `{}` when no options are set. Exact comparison catches missing or extra `ignoreChanges`,
  `replaceOnChanges`, `deleteBeforeReplace`, `retainOnDelete`, `protect`, `deletedWith`, `aliases`, `dependsOn`, and
  explicit `provider` (recorded as `<provider URN>::<ID>`; see [mocks.md](mocks.md), "Explicit `provider`"). `parent`
  appears in the URN. Use a constructor spy only for isolated steps without a full graph, where you can also verify
  Python object identity with `is`.
- **Lifecycle:** if `ignore_changes` lists only fields that the module never sets, record the check scope as an open
  question in the plan.
- **Logic and orchestration:** cover only what graph tests cannot see — branching calculations, stopping before
  resources are created, and duplicate-name checks across configurations.

Test boundary values on the boundary itself, not only on either side. For example, without a `count == 1` case, a
mutant that turns `count < 1` into `count <= 1` survives.

Do not duplicate the same assertion across multiple levels. Separate tests are justified when each catches a distinct
regression, such as computing a value in logic and passing it into a provider input in a graph test.

## Levels

Each level answers one question so that a failure points straight to the broken layer. A graph test sees recorded
options (`options_by_name`) but not Python object identity (`opts.parent is parent_res`); a spy test does not see
camelCase serialization of inputs. Example paths below are relative to `examples/aws-server-group/`.

| Level | Marker | Question | Technique | Example |
| --- | --- | --- | --- | --- |
| config | `unit` | raw mapping → dataclass: normalization, defaults, errors | direct call to `*Config(**raw)` or parser; assert `ERROR_PREFIX` and field name; check full text in one test per error class | `tests/test_config.py::test_parses_full_config_without_defaults`, `tests/test_config.py::test_rejects_invalid_config` |
| registration | `unit` | module wired into project registry, config root, and entrypoint | direct assertions against the registry and exported factory | standalone components do not need one |
| logic | `unit` | result of one helper or method without building the graph | direct call, or `object.__new__` to bypass a component constructor | neutral example: test a pure alias-lookup or disk-size helper directly |
| orchestration | `unit` | stops before creating resources; cross-config checks | table of invalid configs with a fixture patching creation steps | neutral example: patch resource-creation helpers and assert none ran |
| resources | `unit` | `ResourceOptions` of one step without a full graph (`parent`, `depends_on` objects, `ignore_changes`) | constructor spy plus `types.SimpleNamespace(id=..., urn=...)` or a real resource; check identity with `is` | neutral example: hooks and transforms are not recorded by the helper, so spy if used |
| lifecycle | `mock` | before → after on the same resources: what changes and whether `ignore_changes` covers it | run twice sequentially under mocks, compare `inputs_by_name` without assuming subset checks, verify exact `options_by_name` | `tests/test_lifecycle.py::test_alias_moving_to_new_ami_changes_only_ignored_input`, `tests/test_lifecycle.py::test_new_plain_ami_reaches_the_provider` |
| graph | `mock` | full component or program call under `pulumi_mocks`: types, logical names, exact inputs, options, invokes, URNs | `@pytest.mark.mock`, `@pulumi.runtime.test`, `inputs_by_name()`, `names()`, `options_by_name()`, `invokes`, `when_created(...)`, full URN | `tests/test_server_group.py::test_alias_group_uses_looked_up_ami_and_ignores_its_changes`, `tests/test_server_group.py::test_plain_ami_group_makes_no_lookup_and_follows_ami_changes` |
| integration | `integration` | real `pulumi up`, `preview`, and `destroy` on a throwaway stack | Automation API with `test_stack` fixture and stack-name allowlist | `tests/integration/test_local_stack.py::test_second_preview_after_up_is_empty` |

A lifecycle test can also use a constructor spy when you only need to compare Python kwargs without `opts` across two
calls (and verify that changed keys are covered by `ignore_changes`). When running twice under `pulumi_mocks`, start
the second run only after `when_created(...)` resolves for the first run (as `run_twice` does in
`tests/test_lifecycle.py`), because starting both runs together interleaves async registrations across invokes and pairs
records from different resources.

A spy that does not need a registered component can patch `pulumi.ComponentResource.__init__`.

A graph test waits for the ID of every resource whose record it reads via `when_created(*resources)`. If a resource is
not returned by the function under test, collect it with a small wrapper fixture around its constructor.

## Choosing a file

- For a small module or single component, use one test file per concern as in `examples/aws-server-group/tests/`
  (`test_config.py`, `test_server_group.py`, `test_lifecycle.py`).
- For a large module, split by subject: `test_config.py`, `test_logic.py`, `test_orchestration.py`,
  `test_resources.py`, `test_lifecycle.py`, `test_graph.py`. Give a separate submodule its own test file even when
  the main module calls it.
- When a scenario spans multiple levels, pick the file matching its primary assertion: full graph → resources/options
  → lifecycle → orchestration → config → local logic.
- Follow [conventions.md](conventions.md) ("Layout") and the project's own instructions (`AGENTS.md`,
  `CONTRIBUTING.md`, `pyproject.toml`), if present.

## Test data

Apply these rules when writing new tests:

- **Non-default values.** See [conventions.md](conventions.md). Pick values that differ both from dataclass defaults
  and from test-environment defaults after normalization. Pass non-default values through every branch that reads the
  field, not only in one config test; otherwise a branch that stops reading the field passes because the default fills
  in the same value (for example, `instance_type="t3.small"` and `disk_gb=4` in
  `test_alias_group_uses_looked_up_ami_and_ignores_its_changes` differ from defaults `"t3.micro"` and `0`). Prioritize
  fields that control logical names, URNs, parents, and the resource set. Cover each structural shape the code handles
  with its own branch (such as alias vs plain AMI ID, or single instance vs group).
- **Compare meaningful strings in full.** Compare commands, scripts, or URLs as complete strings (`==` or
  `expected in script.splitlines()`), not substring markers, because a substring check passes when the rest of a
  command is broken.
- **Data that production would accept.** Calling an internal helper directly bypasses validation, so do not feed it
  combinations that the public entrypoint rejects. When unsure whether a config is accepted, check it with
  `templates/probe_plugin.py` (see [item-checks.md](item-checks.md), "Probing invalid data").
- **Literals, not production constants.** Write inputs and expectations as literals or test constants, not imported
  from production constants or computed by the code under test, because imported constants move together with a
  regression (changing a minimum from `8` to `4` or dropping an allowed option would stay green). Long shared
  environment lists are an exception when importing them avoids noisy duplication.
- **Repeated values become test constants.** Lift values used in several tests into constants with distinct names (such
  as `UBUNTU_PATTERN` in `tests/test_server_group.py`). Use `frozenset` when comparing with `set(...)` of a result, so
  tests cannot mutate the constant and comparison runs element-by-element.
- **Check the error message prefix.** For errors shaped like `<prefix> '<name>': <text>`, assert the prefix and
  resource name together with the message using a test constant (matching only the trailing fragment misses a lost
  resource name such as `'?'` or `None`; compare `tests/test_config.py::test_rejects_invalid_config`, which matches
  `'.*'`). For nested objects, check the owner name at each level. Assert unprefixed messages as printed.
- **Keep error text plain in `parametrize`.** Write expected error messages in the table exactly as production prints
  them, and escape them in `match=` with `re.escape(...)` (as in `tests/test_config.py::test_rejects_invalid_config`),
  because raw regex treats `.` as any character and `[1, 3]` as a character class.
- **Anchor enumeration expectations with `$`.** `match=` searches anywhere in the string, so
  `"required fields are empty: name"` also matches `"required fields are empty: name, image"`. Anchor the start with
  `^` and the end with `$` when the expectation lists items through the end of the message.
- **Exact provider inputs dict.** Compare small provider input dicts in full to catch camelCase keys, units, and extra
  fields (`tests/test_server_group.py`). When one field is generated (such as a user-data script), assert the full set
  of keys and exact values for every other field.
- **Secret inputs.** When the provider SDK wraps a schema-secret input in `Output.secret`, mocks record a wrapper dict
  (`{"4dabf...": "1b47...", "value": ...}`) instead of the plain value. Set the expectation with
  `pulumi.runtime.rpc.wrap_rpc_secret(value)`, which also catches lost secrecy. `Output.is_secret()` checks the
  resource output, not what was sent to the provider.
- **Two resources of each type in graph tests.** With a single resource, a loop that processes only the first item
  passes while later items silently disappear (`count=2` in
  `test_alias_group_uses_looked_up_ami_and_ignores_its_changes`).
- **Two items in every list sent to the provider.** For any list field in provider inputs (subnets, security groups,
  CIDRs, ports, rules), give at least one resource in the graph test two distinct elements and assert the entire list,
  because a single-element list hides `[:1]` or `[-1:]` truncation bugs.
- **Distinct values for same-typed fields.** Give sibling fields of the same type different values (for example,
  distinct source and destination CIDRs, or distinct algorithms), because equal values hide swapped fields.
- **URNs of every created resource.** Assert the full URN of every resource in a graph test, not only one selected
  resource, because losing `parent` in a single branch changes that resource's URN and causes replacement (`urns` in
  `tests/test_server_group.py`).
- **Resource references in inputs.** Mocks disable resource references and return `<logical name>-id` as each
  resource's ID (`templates/pulumi_test_mocks.py`, `new_resource`), so reference inputs contain that ID string.

Do not add comments explaining routine data choices required by these rules or by [conventions.md](conventions.md)
("Style (default, configurable)").

## What a test must catch

Before writing the test body, name the production change that would make the test fail and confirm that it is a bug.
Record that answer in the "Catches" column of your plan table and in your notes, not in the test docstring or
comments.

Docstrings and comments follow [conventions.md](conventions.md) ("Style (default, configurable)"): describe the
scenario and data, not test mechanics — which bug the test catches, what breaks if a field is swapped, or why an
`assert` fails. Avoid mutation terms ("mutant", "field swap") in test code; saying that a patch fixture replaces a
collaborator is fine.

Signs that a test checks the wrong thing:

- You cannot name a bug it catches → restate the test around observable behavior.
- Another test already catches the same bug → the test is redundant.
- It fails only on intentional changes (cosmetic text, mere handler registration) → it is a change detector; test the
  behavior that depends on it instead.
- Tautology: `record.type == TYPE` after filtering with `by_type(TYPE)`, checking a key exists after comparing the
  full key set, or asserting a value that the test itself put into a mock.

An exact provider input dict is not a change detector — it is the module's contract with the provider. Literal minimums
and allowed-value lists are contracts with the user.

Two more tautologies hide regressions:

- Comparing the result against the same mutable objects the test passed into production code (`result == {"a": first}`):
  if the code mutates the object, the expectation changes with it. Write expectations as literals.
- Checking containment where the contract is an exact list: `changed <= set(ignore_changes)` hides an extra field added
  to `ignore_changes` that stops updates from reaching the provider. Compare `options_by_name` and `changed_inputs`
  exactly (as in `tests/test_lifecycle.py`).

Ownership or membership checks (verifying that a referenced resource belongs to the same account, VPC, or group) need
a negative test for every role, including objects whose owner comes from a computed provider output rather than an
input.

## Empty loop

Assertions solely inside a loop (or `assert all(...)`) over production output pass when the collection is empty.
Assert the collection's contents before iterating:

```python
assert sorted(runs) == ["web-1", "web-2"]
for old, new in runs.values():
    assert changed_inputs(old, new) == {"ami"}
```

- Valid emptiness guards compare the collection (`==`, `>`, `>=`, `in`), check truthiness, or call `len`/`bool`/`any`
  on it. Checking another attribute on the same object or calling `isinstance` does not check membership.
- Inverting assertions inside the loop (as `scripts/corrupt_tests.py` does) does not catch an empty loop, because with
  populated data the loop still runs and fails. Static checks (`scripts/check_rules.py`) catch it.
- Iterating over a literal or `parametrize` data does not need a guard, because the test author fixed the collection.

## Always-green checks

A check that cannot fail is worse than no check: it looks like protection. Do not write these, and look for them when
reviewing tests, especially tests written by an agent:

- `ANY` in `assert`; in `assert_called_once_with` only for an argument the test leaves out on purpose;
- `except` or `suppress` around a check: `pytest.raises` expects errors, `finally` cleans up;
- a value compared with itself, `or True`, `assert` on a constant;
- a hook in `conftest.py` that changes test results;
- an expectation imported from production code (`COMPONENT_TYPE`): the break changes both sides. Write the literal. The
  shared error prefix is the exception: its wording is not a contract.

`scripts/check_rules.py` finds all but the last (rule `always-green`). It knows only these tricks, so the final word
belongs to a break of production code: such a check stays green. A failing test is fixed by correcting its data or
reported as a defect, never by weakening the expectation.

## Masking code

When production code passes a value through a mask, checking only the final result misses bugs before the mask.
Common masks include:

- `except` returning a default value;
- `or default` or `.get(key, default)`;
- `max`/`min` or range clamping.

- During an audit, locate masking code on the scenario's path.
- Test the value before the mask (a separate helper test) or the error itself, not only the post-mask result. An
  `except` around an invoke also masks an unexpected invoke (see [mocks.md](mocks.md), "`except` around invoke").
- When the mask is an intentional fallback (such as `disk_gb = max(config.disk_gb, alias.min_disk_gb)` in
  `ServerGroup`), test both branches: below the floor (`disk_gb=4` resolves to `8`) and above it (plain or larger disk
  keeps the requested value).

## Skip and xfail

A skipped test checks nothing while looking harmless in reports. See [conventions.md](conventions.md) ("Known defects
and strict xfail") and [item-checks.md](item-checks.md) ("Found production defects") for documenting defects.

- Avoid unconditional `@pytest.mark.skip` and top-level `pytest.skip()` in test bodies. Delete tests that cannot run
  (ask the user first) or track them as unimplemented in `TEST_CASES.md`.
- Use `@pytest.mark.skipif` only with a real condition and `reason=`, so the reason appears in `-ra`.
- Mark known defects with `@pytest.mark.xfail(strict=True, raises=..., reason="<ID>: ...")`. Write `strict=True` on the
  decorator even when `xfail_strict = true` is in `pytest.ini`, because the marker is the test's own contract (see
  `tests/test_config.py::test_rejects_image_that_is_neither_alias_nor_ami_id`). Do not call imperative `pytest.xfail()`.
- When you find a production bug during test writing or audit, record it as a strict `xfail` and a row in
  `TEST_CASES.md`. Do not silently fix it; ask the user before changing production code.

## Parametrize tables

Table formatting follows [conventions.md](conventions.md) ("Style (default, configurable)").

**Keep a row only if it catches its own mutation.** Name the production bug that only this row catches; if you cannot,
drop the row. When unsure, apply the break and rerun the table without that row (see [item-checks.md](item-checks.md),
"Manual breaks of production code"). Examples:

- Four unsupported enum values going through one `not in ALLOWED` check collapse to one row.
- Empty string and whitespace-only string stay as two rows when one hits `not value` and the other hits `strip()`.
- In `tests/test_config.py::test_rejects_invalid_config`, `zero-count`, `bool-count`, and `string-count` stay separate:
  in Python `bool` subclasses `int`, so dropping `bool-count` hides a missing `isinstance(value, bool)` guard.

Table shape examples:

- One or two columns: `tests/test_config.py::test_rejects_invalid_config`.
- Wide tables: a `namedtuple` row class is fine when it improves clarity, though not required.
- Factories instead of objects: pass factory callables rather than pre-built objects, because `parametrize` evaluates
  at collection time while objects should be built inside the test.

**Put the invalid element second in a list.** When a validator loops over a list (CIDRs, ports, subnets, tags), place
a valid value first and the invalid value second: `{"cidrs": ["192.0.2.0/24", "0.0.0.0/0"]}`. The expected error stays
the same, and a bug that inspects only the first element fails.

**Shared required-fields validator call site:** use one row where **all** required fields at that call site are empty
and assert the full list of missing fields, because removing any argument changes the message. Leave out fields that
an earlier check rejects.

**Module-specific rule table:** when a module has its own mode matrix (required fields, forbidden fields, format
rules), keep one row per rule. Put all forbidden fields for a mode in a single row and assert the exact list, which
catches permitting any single forbidden field.

Keep case IDs short and stable (`id="bool-count"`): they appear in pytest output, and duplicate IDs stop collection
when strict IDs are enabled. `TEST_CASES.md` references the test function name without the parametrize ID.

## Reference tests

Read the matching test in `examples/aws-server-group/tests/` before writing tests at that level:

- `test_server_group.py::test_alias_group_uses_looked_up_ami_and_ignores_its_changes` — exact provider inputs dict,
  non-default values, argument-dependent `invoke_answers`, `invokes` assertion, exact `options_by_name`, full URNs, and
  `when_created`.
- `test_server_group.py::test_plain_ami_group_makes_no_lookup_and_follows_ami_changes` — asserting zero invokes and an
  empty options dict `{}`.
- `test_lifecycle.py::test_alias_moving_to_new_ami_changes_only_ignored_input` — sequential before → after comparison
  (`run_twice`), empty-loop guard, exact `changed_inputs`, and exact `options_by_name`.
- `test_lifecycle.py::test_new_plain_ami_reaches_the_provider` — proving an intentional change is not hidden by
  `ignore_changes`.
- `test_server_group.py::test_group_provider_serves_both_the_lookup_and_the_servers` — an explicit provider in
  `invokes` and in `options_by_name`.
- `test_server_group.py::test_settings_left_out_do_not_reach_the_provider` — fields left out of the config are absent
  from the inputs, not empty.
- `test_program.py::test_program_stops_when_the_groups_are_missing` — a lost config key stops the program.
- `test_program.py::test_program_creates_and_exports_every_configured_group` — running `__main__.py` with a stack
  config of two groups.
- `test_config.py::test_rejects_invalid_config` — parametrized validation errors with `ERROR_PREFIX`, `re.escape`,
  anchors, and short case IDs.
- `test_config.py::test_rejects_image_that_is_neither_alias_nor_ami_id` — known defect recorded as strict `xfail`
  (`BUG-001`).
- `integration/test_local_stack.py::test_second_preview_after_up_is_empty` — Automation API test with a private
  `PULUMI_HOME`, stack allowlist, and `destroy` in `finally`.
