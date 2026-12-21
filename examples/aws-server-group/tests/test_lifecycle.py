"""Before -> after: run the program twice and compare what the provider would receive.

Mocks cannot tell whether AWS updates or replaces a server when an input
changes. These tests prove only which inputs change and whether
ignore_changes covers them; replacement itself is checked with
`pulumi preview --diff` (TEST_CASES.md, "Trust gaps").
"""

from unittest.mock import patch

import pulumi
import pytest

from pulumi_test_mocks import when_created
from server_group import ServerGroup, ServerGroupConfig
from server_group.images import IMAGE_ALIASES, ImageAlias

INSTANCE = "aws:ec2/instance:Instance"
GET_AMI = "aws:ec2/getAmi:getAmi"


def answer_ami(args):
    return {"id": f"ami-{args['filters'][0]['values'][0]}"}


_MISSING = object()


def changed_inputs(before, after):
    """Input names whose values differ, or exist in only one of two runs of the same server."""
    return {key for key in before.keys() | after.keys() if before.get(key, _MISSING) != after.get(key, _MISSING)}


def run_twice(pulumi_mocks, before_config, after_config, after_aliases=None):
    """Output of ``{name: (inputs before, inputs after)}`` for every server of either run.

    A server that exists in only one run has ``None`` on the other side.

    The second run starts only after the first one has registered all its
    servers. Started together, the two runs interleave their registrations
    (both wait for invokes), and records of different servers get paired.
    """
    first = ServerGroup(before_config)

    def second_run(_):
        before = pulumi_mocks.inputs_by_name(INSTANCE)
        pulumi_mocks.resources.clear()
        pulumi_mocks.options.clear()
        pulumi_mocks.invokes.clear()
        with patch.dict(IMAGE_ALIASES, after_aliases or {}):
            second = ServerGroup(after_config)
        return when_created(*second.instances).apply(
            lambda _: {
                name: (before.get(name), after.get(name))
                for after in [pulumi_mocks.inputs_by_name(INSTANCE)]
                for name in before.keys() | after.keys()
            }
        )

    return when_created(*first.instances).apply(second_run)


@pytest.mark.mock
@pulumi.runtime.test
def test_alias_moving_to_new_ami_changes_only_ignored_input(pulumi_mocks):
    """TC-001: the alias points to a newer image; existing servers must not be touched."""
    pulumi_mocks.invoke_answers[GET_AMI] = answer_ami
    config = ServerGroupConfig(name="web", image="ubuntu_default", count=2)
    newer = {"ubuntu_default": ImageAlias("099720109477", "ubuntu-26.04-*", 8)}

    def check(runs):
        assert sorted(runs) == ["web-1", "web-2"]
        for old, new in runs.values():
            assert changed_inputs(old, new) == {"ami"}
        assert pulumi_mocks.options_by_name(INSTANCE) == {
            "web-1": {"ignoreChanges": ["ami"]},
            "web-2": {"ignoreChanges": ["ami"]},
        }

    return run_twice(pulumi_mocks, config, config, newer).apply(check)


@pytest.mark.mock
@pulumi.runtime.test
def test_new_plain_ami_reaches_the_provider(pulumi_mocks):
    """TC-002: a plain AMI ID changed on purpose is not hidden by ignore_changes."""
    before = ServerGroupConfig(name="db", image="ami-0123")
    after = ServerGroupConfig(name="db", image="ami-0456")

    def check(runs):
        ((old, new),) = runs.values()
        assert changed_inputs(old, new) == {"ami", "tags"}
        assert pulumi_mocks.options_by_name(INSTANCE) == {"db-1": {}}

    return run_twice(pulumi_mocks, before, after).apply(check)


@pytest.mark.mock
@pulumi.runtime.test
def test_shrinking_group_removes_only_the_highest_number(pulumi_mocks):
    """TC-003: count 3 -> 2 removes db-3; db-1 and db-2 keep their inputs."""
    before = ServerGroupConfig(name="db", image="ami-0123", count=3)
    after = ServerGroupConfig(name="db", image="ami-0123", count=2)

    def check(runs):
        assert sorted(runs) == ["db-1", "db-2", "db-3"]
        assert runs["db-3"][1] is None
        assert runs["db-1"][0] == runs["db-1"][1]
        assert runs["db-2"][0] == runs["db-2"][1]

    return run_twice(pulumi_mocks, before, after).apply(check)
