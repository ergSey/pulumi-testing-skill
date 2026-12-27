# MyComponent: test cases

Template: keep only what test names cannot say. A filled-in version is
`examples/aws-server-group/TEST_CASES.md`.

## Lifecycle scenarios

The spec for integration tests: what must happen to existing resources when
the config changes.

| ID | Before → after | Expected | Mock test | Proven in a real stack |
|---|---|---|---|---|
| TC-001 | `size` 10 → 20 on an existing resource | no change in the cloud: `size` is in `ignore_changes` | not implemented | no |

## Trust gaps

What mocks cannot prove, and how to check it.

| Gap | Why mocks cannot prove it | How to check |
|---|---|---|
| A changed field updates or replaces the resource | the provider schema decides | `scripts/ask_provider.py` of the skill: replace or not; an empty preview: `pulumi preview --diff` on a stack with existing resources |
| `ignore_changes` suppresses the diff | the engine applies it; mocks only record it | `up` → change → `preview` shows no change |
| IDs and names are valid for the provider | the test answers lookups itself | a real lookup or an integration test |
| Values the provider computes | mocks return inputs as state | `computed_outputs` in tests; real values only after `up` |

## Known defects

| ID | Defect | Strict xfail | Status |
|---|---|---|---|
| BUG-001 | | | open |
