# ServerGroup: test cases

What the tests promise, what they cannot prove, and the defects they found.
Simple input/output checks live in the tests themselves; this file keeps only
lifecycle scenarios, trust gaps and known defects.

## Lifecycle scenarios

| ID | Before → after | Expected | Mock test | Proven in a real stack |
|---|---|---|---|---|
| TC-001 | `ubuntu_default` moves to a newer AMI | existing servers keep their AMI: only `ami` changes and it is in `ignore_changes` | `test_lifecycle.py::test_alias_moving_to_new_ami_changes_only_ignored_input` | no; without `ignore_changes` the provider answers "replace" (pulumi-aws 7.58.0, `ask_provider.py`) |
| TC-002 | a plain AMI ID is changed on purpose | the change reaches the provider (not hidden by `ignore_changes`) | `test_lifecycle.py::test_new_plain_ami_reaches_the_provider` | no |
| TC-003 | `count` 3 → 2 | `db-3` is removed, `db-1` and `db-2` stay | `test_lifecycle.py::test_shrinking_group_removes_only_the_highest_number` | no |

## Trust gaps

What mocks cannot see, and how to check it:

| Gap | Why mocks cannot prove it | How to check |
|---|---|---|
| A new `ami` replaces an EC2 instance | the replace/update decision is made by the provider schema, not by the program | `ask_provider.py`, checked with pulumi-aws 7.58.0: `ami` and `subnetId` replace the server; `instanceType`, disk size and tags do not |
| `ignore_changes` really suppresses the diff | the engine applies it, mocks only record it | `up` → change the alias → `preview` shows no change for `ami` |
| The AMI filter matches a real image | `getAmi` is answered by the test | run `aws ec2 describe-images` with the same owner and pattern |

## Known defects

| ID | Defect | Strict xfail | Status |
|---|---|---|---|
| BUG-001 | An image that is neither a known alias nor an `ami-` ID (for example `UBUNTU_DEFAULT`) passes validation and fails only at deployment | `test_config.py::test_rejects_image_that_is_neither_alias_nor_ami_id` | open: the test turns red (XPASS) as soon as it is fixed |
