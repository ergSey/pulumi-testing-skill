# Pulumi mocks and external calls

Read this when running Pulumi code under `RecordingMocks`, answering provider invokes or computed outputs, patching
external I/O, verifying URNs or explicit providers, or switching between `preview=False` and `preview=True`.

## Table of contents

- [What the helper gives you](#what-the-helper-gives-you)
- [Gate before adding a mock](#gate-before-adding-a-mock)
- [Answering invokes (data sources)](#answering-invokes-data-sources)
- [`except` around invoke](#except-around-invoke)
- [HTTP, email, API clients, and files](#http-email-api-clients-and-files)
- [Mock mode: `preview=False` and stack name](#mock-mode-previewfalse-and-stack-name)
- [Unknown values](#unknown-values)
- [URNs and `parent`](#urns-and-parent)
- [Explicit `provider`](#explicit-provider)
- [Computed resource outputs](#computed-resource-outputs)
- [Pytest plugins and import order](#pytest-plugins-and-import-order)
- [Production-code caches](#production-code-caches)

Base mocking boundaries live in [conventions.md](conventions.md) ("Mocks boundaries"); API details live in
`templates/pulumi_test_mocks.py`. Behavior below is checked with pulumi 3.271.0, Python 3.10.

## What the helper gives you

- `RecordingMocks` records every registered resource in `.resources` as `ResourceRecord(type, name, inputs)`. Query
  helpers: `.by_type(resource_type)`, `.names(resource_type)`, `.inputs_by_name(resource_type)`, and
  `.options_by_name(resource_type)`.
- **Invokes (data sources and provider functions):** prepare answers explicitly in the test with
  `pulumi_mocks.invoke_answers[token] = fn(args) -> dict`. Every call is recorded in `.invokes` as
  `InvokeRecord(token, args, provider)`, even when no answer is registered; a missing answer raises `AssertionError` starting
  with `UNEXPECTED_INVOKE` (`"Unexpected Pulumi invoke '<token>' with args ..."`).
- **Provider-computed outputs** (for example, `arn`, `ownerId`, `privateIp`): prepare them with
  `pulumi_mocks.computed_outputs[resource_type] = fn(inputs) -> dict`. Resource records store only inputs.
- **Resource options:** `RecordingMonitor.RegisterResource` captures options via `registered_options()` into
  `.options_by_name(resource_type)` as `{logical_name: {option: value}}`, using engine (camelCase) names: `ignoreChanges`, `replaceOnChanges`, `dependsOn`
  (sorted logical names of explicit dependencies not already implied by inputs), `protect`, `deleteBeforeReplace`,
  `retainOnDelete`, `deletedWith`, `provider`, and `aliases` (integer count of `aliases` plus `aliasURNs`). Unset
  options are omitted from the inner dict (`{}` when none are set). `parent` is visible in the URN. Options set
  internally by the provider SDK (such as `additionalSecretOutputs`) are not recorded, but aliases the SDK class adds
  itself are: for example `aws.s3.Bucket` in pulumi-aws 7.58.0 records `"aliases": 2` with no `aliases=` in your code.
  Take the expected options from a probe run, not from memory.
- **Unsupported features:** hooks and transforms are not supported by `pulumi_test_mocks.py`. Checked with pulumi
  3.271.0, Python 3.10: `MockResourceArgs` has no resource options (only `typ`, `name`, `inputs`, `provider`,
  `resource_id`, `custom`, `transforms`), so options are read in `RecordingMonitor.RegisterResource` — an undocumented
  extension point. Pin `pulumi` in test dependencies and re-run the example tests after upgrading.
- `pulumi_mocks` fixture runs `finish_pending_tasks()` and `MOCKS.reset()`, clearing `resources`, `invokes`, `options`,
  `invoke_answers`, and `computed_outputs`.
- Resource references are disabled in `RecordingMonitor`, so a resource passed as an input arrives as its ID
  (`<logical name>-id`), matching what the provider receives.
- Secret inputs wrapped by the provider SDK in `Output.secret` are recorded as
  `{"4dabf...": "1b47...", "value": ...}`. Build the expectation with `pulumi.runtime.rpc.wrap_rpc_secret(value)` (see
  [test-levels.md](test-levels.md), "Test data").
- `inputs_by_name()` assumes unique logical names within each resource type. If names repeat, inspect `.by_type()`
  count or iterate over `.by_type()` directly.
- Numbers in recorded inputs arrive as `float` (for example, `prefix_length=24` → `24.0`). Dict equality against `24`
  passes (`24 == 24.0`), but type checks, `repr`, and string formatting see `float`.
- An input with value `None` is omitted from the recorded dict instead of stored as `None`.

## Gate before adding a mock

Answer three questions before introducing any fake or patch, and record them in your plan or notes folder:

1. **What are you replacing, and why?**
   - List the real method's side effects. If the test depends on an effect, keep the real method.
   - Follow [conventions.md](conventions.md) ("Mocks boundaries"): stub external boundaries, and isolate an internal
     step only when testing a fail-fast path or step-level options. Do not mock the code under test or its pure
     helpers.
2. **Does the answer match reality?**
   - Take the response shape from a real source, not memory: for data sources, inspect the result class in the
     installed provider SDK; for HTTP, use the API docs or a captured response.
   - A stub returning only `id` and `name` when the real result has many fields hides code that reads the other fields.
   - List the fields of an SDK invoke result class. Top-level results live in the provider module, nested types in
     its `outputs` module; property names are snake_case and arrive in the mock as camelCase:
     ```bash
     python -c "import inspect, pulumi_aws.ec2 as m; print([n for n, v in inspect.getmembers(m.GetAmiResult) if isinstance(v, property)])"
     ```
   - When the real response depends on its arguments, make the mock answer depend on them too.
3. **Is the test just checking the mock?**
   - Asserting a value that the test itself put into the mock is a tautology.
   - Assert how production code transforms the value (filtering, selection, copying into another input) and assert the
     arguments passed to the mock.

Example: suppose production code asks `getAmi` for the wrong owner. If the mock returns one fixed AMI for every
call, the test passes. An answer built from the `owners` and `filters` arguments, plus an exact check of
`pulumi_mocks.invokes`, exposes the bug immediately (`answer_ami` in
`examples/aws-server-group/tests/test_server_group.py`).

`unittest.mock` tips:

- Pass `autospec=True` when patching a module function (`patch("my_pkg.notifier.send_alert", autospec=True)`), so a
  wrong call signature fails instead of being swallowed by a plain `Mock`.
- Limitation (checked with Python 3.10): `patch.object(SomeClass, "some_classmethod", autospec=True)` does not check
  the classmethod signature. Assert arguments explicitly with `assert_called_once_with(...)`.
- Pulumi resource constructors accept `*args, **kwargs`, so `autospec` does not catch bad provider argument names
  there.
- For a spy (real call plus recorded calls), use `patch.object(obj, "method", wraps=obj.method)`.

## Answering invokes (data sources)

When auditing a module, search for provider `get_*` calls and secret-store lookups.

Give every invoked token an explicit entry in `pulumi_mocks.invoke_answers`; undeclared tokens raise `AssertionError`
with `UNEXPECTED_INVOKE`.

- Copy the token string from the `"Unexpected Pulumi invoke '<token>'"` error rather than typing it from memory (for
  example, `aws:ec2/getAmi:getAmi` in `examples/aws-server-group/tests/test_server_group.py`).
- Use camelCase field names matching the SDK result class (see question 2 in the gate above). Verify the shape with a
  quick probe run before committing to the fixture.
- Make the answer depend on invoke arguments the way the provider does: known test objects resolve, and unknown ones
  raise a provider-like error. That error branch fires only when production code breaks the arguments, so it is not
  dead code.
- Assert both the result and the recorded call arguments via `pulumi_mocks.invokes` (`InvokeRecord(token, args)`). An
  explicit provider is the third field, empty for the default one: a component that accepts `providers=` must send its
  lookups there too (`tests/test_server_group.py::test_group_provider_serves_both_the_lookup_and_the_servers`).
- Distinguish a production error from a mock failure by checking `UNEXPECTED_INVOKE not in str(exc_info.value)`.
- Prefer `invoke_answers` over patching wrapper helpers in new tests, so the real provider lookup path stays tested.

## `except` around invoke

A mock failure is a normal exception (`AssertionError`), so production `except` blocks can catch it.

**`except` → custom error.** Code such as `except Exception as e: raise ValueError(f"Lookup failed: {e}")` wraps
`Unexpected Pulumi invoke ...` in the exception type the test expects. A test calling
`pytest.raises(ValueError, match="Lookup failed")` passes even though the invoke was never answered.

- On any path that expects an error with `pytest.raises`, assert that the error came from production code, not from an
  unexpected invoke:

  ```python
  with pytest.raises(ValueError, match=re.escape(expected_message)) as exc_info:
      ...
  assert UNEXPECTED_INVOKE not in str(exc_info.value)
  ```

- If production code drops the original message (`raise ValueError("Lookup failed") from e` without `{e}`), text
  matching cannot distinguish the two causes. Register an `invoke_answers` handler and assert `pulumi_mocks.invokes`.

**`except` → fallback value.** A bare `except` or `except Exception` that returns a default (such as `None`), logs a
warning, or calls `continue` swallows the unexpected invoke completely, letting the test pass silently. Register an
`invoke_answers` handler and assert `pulumi_mocks.invokes` on every such path.

Tests that do not expect an error on an unguarded path do not need the `UNEXPECTED_INVOKE` check, because an
unexpected invoke fails them directly.

During audit, find every `except` block around code that can reach an invoke and classify it as one of the two cases
above.

## HTTP, email, API clients, and files

- During audit, search for `requests`, `urllib`, `smtplib`, gRPC or HTTP clients, notification
  helpers, other API clients that make HTTP requests, and file writes (`open(..., "w")`,
  `os.remove`).
- Patch the **name in the module that calls it** using an explicit fixture in the test signature — for example,
  `patch("my_pkg.users.send_email", autospec=True)` rather than `requests.post`.
- Assert call arguments or non-invocation (`assert_called_once_with`, `assert_not_called`).
- Under `preview=False`, side effects guarded by `if not pulumi.runtime.is_dry_run():` inside `.apply(...)` really run.
  Without a patch, the test hits the network or sends email.
- When production code writes temporary files into the current working directory and removes
  them in `.apply(...)`, patch the file write, or change into `tmp_path` in an explicit fixture that changes back.

## Mock mode: `preview=False` and stack name

- `install_mocks(project=DEFAULT_PROJECT, stack=DEFAULT_STACK, preview=False)` defaults to `project="unit-project"`,
  `stack="unit"`, and `preview=False`, and attaches `RecordingMonitor`.
- Because `preview=False`, `pulumi.runtime.is_dry_run()` is `False`: code branches that run only during `pulumi up`
  execute.
- `pulumi.get_stack()` returns `"unit"`, so branches keyed to other stack names (such as production-only exclusions)
  are unreachable under the default stack. Note those lines in coverage analysis as unreachable under `"unit"`, not as a
  missing test.
- When verifying that a side effect guarded by `if not pulumi.runtime.is_dry_run():` stays quiet during preview, switch
  modes with `install_mocks` and restore in `finally`. Do not patch `is_dry_run()` directly. Pass your project and
  stack names, read back with `pulumi.get_project()` and `pulumi.get_stack()`:

  ```python
  project, stack = pulumi.get_project(), pulumi.get_stack()
  install_mocks(project=project, stack=stack, preview=True)
  try:
      ...  # create resources; assert side-effect mock was not called
  finally:
      install_mocks(project=project, stack=stack, preview=False)
  ```

- Preview mode alone does not make values unknown: the test sets them (see [Unknown values](#unknown-values)).

## Unknown values

At the first `preview`, fields the cloud fills in are unknown and `apply` on them does not run. A check inside such an
`apply` is silently skipped, and a resource created inside it is missing from the plan. A test with a known answer cannot
see that, and an `assert` inside the skipped `apply` leaves the test green even under `@pulumi.runtime.test`.

1. During the audit, find `apply` and `Output.all` over fields that are not inputs, with a check or a resource inside.
2. Try it in a prototype: answer with an unknown value.

   ```python
   from pulumi.runtime import rpc

   pulumi_mocks.computed_outputs[SECURITY_GROUP] = lambda inputs: {"ownerId": rpc.UNKNOWN}
   ```

3. Assert "ran or did not run" outside `apply`: on the calls of a patched function or on `pulumi_mocks.names(<type>)`.
4. If the check is skipped, that is a "Trust gaps" row ("works only during `up`") or a defect candidate: show it to the
   user. Add a permanent test only when it is known what must happen with an unknown value.

`rpc.UNKNOWN` is an internal constant of the SDK (checked with pulumi 3.271.0, in both preview modes).

## URNs and `parent`

`RecordingMocks` does not include `parent` in `ResourceRecord` or `options_by_name`: removing `parent=...` survives
input-only assertions. Because `parent` is part of the URN, graph tests compare the full URN of every created
resource:

```python
def check(urns):
    assert urns == [
        f"urn:pulumi:{pulumi.get_stack()}::{pulumi.get_project()}::{COMPONENT_TYPE}${INSTANCE}::web-{index}"
        for index in (1, 2)
    ]

urns = pulumi.Output.all(*[instance.urn for instance in group.instances])
return pulumi.Output.all(when_created(*group.instances), urns).apply(lambda args: check(args[1]))
```

- `RecordingMonitor.make_urn` builds URNs with the engine rules: `stack` and `project` from `install_mocks`, and a
  `$`-joined chain of all parent types excluding the root `pulumi:pulumi:Stack`.
- Why the SDK's `MockMonitor.make_urn` is not used (checked with pulumi 3.271.0, Python 3.10):
  - `MockMonitor.make_urn` still keeps only the last parent type in 3.271.0;
  - stack and project come from a `ContextVar` that is empty on the `run_in_executor` worker thread where `make_urn`
    runs, and the root `pulumi:pulumi:Stack` type can appear on top-level resources.
- Check the URN of at least one nested resource (deeper than one level) so that a monitor regression keeping only the
  last parent type fails the test.
- A constructor spy (`opts.parent is parent_res`) remains useful at the `resources` level, but it checks the Python
  argument rather than the built URN.

## Explicit `provider`

When a module passes an explicit `provider=` (for example, to target a second cluster or database), losing `provider=`
sends resources to the default provider while leaving inputs unchanged.

- `RecordingMonitor` stores an explicit provider in `options_by_name` as `<provider URN>::<ID>`:

  ```python
  assert pulumi_mocks.options_by_name(RESOURCE_TYPE) == {
      "my-res": {
          "provider": f"urn:pulumi:{pulumi.get_stack()}::{pulumi.get_project()}::pulumi:providers:aws::alt-aws::alt-aws-id",
      },
  }
  ```

- A resource using the default provider has no `provider` key in `options_by_name`, so exact dict comparison catches
  both a dropped `provider=` and an unexpected one. Put that check next to inputs and URNs in the graph test; use a
  spy (`opts.provider is provider`) only when the step is tested without a full graph.

## Computed resource outputs

`new_resource` returns the input dict as state and `<logical name>-id` as the ID. Attributes computed by the provider
(absent from inputs) remain unset unless supplied.

- When code reads a computed output, populate `pulumi_mocks.computed_outputs[resource_type] = fn(inputs) -> dict` from
  an explicit test fixture. Probe first to see what the module receives without an answer. Because a fake computed
  output is a test assumption, list it under "Trust gaps" in `TEST_CASES.md` (see [conventions.md](conventions.md),
  "TEST_CASES.md").
- An `.apply(...)` check on a computed output does not run during `preview` of a new resource, because the value is
  still unknown. Mocks return known values by default (see [Unknown values](#unknown-values)).
- For generated values like `RandomPassword.result`, leaving `computed_outputs` unset drops a consumer's
  `password=pw.result` input key and turns `Output.json_dumps(...)` into `null`, which would lock in a missing
  password. Provide a non-default `result` for `random:index/randomPassword:RandomPassword` and assert that it
  reaches the consumer. Do not install global automatic answers for all resource types.
- Mocks do not model output secrecy: `Output.is_secret` on a computed `result` stays `False` even when answered. Note
  that as a trust gap instead of asserting secrecy on it.

## Pytest plugins and import order

Any pytest plugin loaded with `-p` (such as `-p pytest_levels`, `-p reverse_order`, `-p dump_params`, or a probe
plugin) loads before `conftest.py`. Do not import code under test at module level inside a plugin, because modules
that read `pulumi.Config` or register resources before `install_mocks()` runs fail or bind to the wrong runtime.
Import target modules lazily inside hooks.

## Production-code caches

Class attributes and module-level dicts that cache lookup results live for the whole pytest process. If one test
answers an invoke and populates a cache, a later test can read the cached value without calling invoke. Running tests
in reverse order (`scripts/reverse_order.py`) catches this ordering dependence. Clear any interfering cache in an
explicit fixture.
