"""Resource graph of ServerGroup: exact provider inputs, options, names and invokes."""

from unittest.mock import patch

import pulumi
import pulumi_aws as aws
import pytest

from pulumi_test_mocks import DEFAULT_PROJECT, DEFAULT_STACK, InvokeRecord, when_created
from server_group import ServerGroup, ServerGroupConfig

COMPONENT = "example:compute:ServerGroup"
INSTANCE = "aws:ec2/instance:Instance"
GET_AMI = "aws:ec2/getAmi:getAmi"
UBUNTU_PATTERN = "ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"


def answer_ami(args):
    """getAmi answer that depends on the requested name pattern and owner."""
    (name_filter,) = args["filters"]
    return {"id": f"ami-for-{args['owners'][0]}-{name_filter['values'][0]}"}


@pytest.mark.mock
@pytest.mark.parametrize(
    ("image", "disk_gb", "owner", "pattern", "expected_disk_gb"),
    [
        pytest.param("ubuntu_default", 4, "099720109477", UBUNTU_PATTERN, 8, id="ubuntu-disk-raised-to-minimum"),
        pytest.param("debian_default", 40, "136693071363", "debian-12-amd64-*", 40, id="debian-disk-above-minimum"),
        pytest.param(
            "windows_default", 0, "801119661308", "Windows_Server-2022-English-Full-Base-*", 30, id="windows-disk-not-set",
        ),
    ],
)
@pulumi.runtime.test
def test_alias_group_uses_looked_up_ami_and_ignores_its_changes(
    pulumi_mocks, image, disk_gb, owner, pattern, expected_disk_gb,
):
    """Alias servers get the AMI from getAmi, at least the alias minimum disk and ami in ignore_changes."""
    pulumi_mocks.invoke_answers[GET_AMI] = answer_ami
    group = ServerGroup(ServerGroupConfig(
        name="web", image=image, count=2, instance_type="t3.small", disk_gb=disk_gb, subnet_id="subnet-web",
    ))

    def check(urns):
        assert pulumi_mocks.invokes == [
            InvokeRecord(GET_AMI, {
                "mostRecent": True,
                "owners": [owner],
                "filters": [{"name": "name", "values": [pattern]}],
            }),
        ]
        assert pulumi_mocks.inputs_by_name(INSTANCE) == {
            f"web-{index}": {
                "ami": f"ami-for-{owner}-{pattern}",
                "instanceType": "t3.small",
                "subnetId": "subnet-web",
                "rootBlockDevice": {"volumeSize": expected_disk_gb},
                "tags": {"Name": f"web-{index}", "Image": image},
            }
            for index in (1, 2)
        }
        assert pulumi_mocks.options_by_name(INSTANCE) == {
            "web-1": {"ignoreChanges": ["ami"]},
            "web-2": {"ignoreChanges": ["ami"]},
        }
        assert urns == [
            f"urn:pulumi:{DEFAULT_STACK}::{DEFAULT_PROJECT}::{COMPONENT}${INSTANCE}::web-{index}"
            for index in (1, 2)
        ]

    urns = pulumi.Output.all(*[instance.urn for instance in group.instances])
    return pulumi.Output.all(when_created(*group.instances), urns).apply(lambda args: check(args[1]))


@pytest.mark.mock
@pulumi.runtime.test
def test_plain_ami_group_makes_no_lookup_and_follows_ami_changes(pulumi_mocks):
    """A plain AMI ID goes to the provider as is; changing it later must update the servers."""
    with patch.object(ServerGroup, "register_outputs") as register_outputs:
        group = ServerGroup(ServerGroupConfig(
            name="db", image="ami-0123", count=2, instance_type="m5.large", disk_gb=50, subnet_id="subnet-7",
        ))
    register_outputs.assert_called_once()
    (outputs,) = register_outputs.call_args.args

    def check(resolved_outputs):
        assert resolved_outputs == {"instance_ids": ["db-1-id", "db-2-id"]}
        assert pulumi_mocks.invokes == []
        assert pulumi_mocks.inputs_by_name(INSTANCE) == {
            f"db-{index}": {
                "ami": "ami-0123",
                "instanceType": "m5.large",
                "subnetId": "subnet-7",
                "rootBlockDevice": {"volumeSize": 50},
                "tags": {"Name": f"db-{index}", "Image": "ami-0123"},
            }
            for index in (1, 2)
        }
        assert pulumi_mocks.options_by_name(INSTANCE) == {"db-1": {}, "db-2": {}}

    return when_created(*group.instances).apply(lambda _: pulumi.Output.from_input(outputs)).apply(check)


@pytest.mark.mock
@pulumi.runtime.test
def test_settings_left_out_do_not_reach_the_provider(pulumi_mocks):
    """Without a subnet and a disk size AWS chooses them; an empty string or 0 would be rejected."""
    group = ServerGroup(ServerGroupConfig(name="db", image="ami-0123"))

    def check(_):
        assert pulumi_mocks.inputs_by_name(INSTANCE) == {
            "db-1": {"ami": "ami-0123", "instanceType": "t3.micro", "tags": {"Name": "db-1", "Image": "ami-0123"}},
        }

    return when_created(*group.instances).apply(check)


@pytest.mark.mock
@pulumi.runtime.test
def test_group_provider_serves_both_the_lookup_and_the_servers(pulumi_mocks):
    """A group in another region looks up the image there: AMI IDs differ between regions."""
    pulumi_mocks.invoke_answers[GET_AMI] = answer_ami
    provider = aws.Provider("frankfurt", region="eu-central-1")
    group = ServerGroup(
        ServerGroupConfig(name="web", image="ubuntu_default"), pulumi.ResourceOptions(providers=[provider]),
    )

    def check(_):
        reference = f"urn:pulumi:{DEFAULT_STACK}::{DEFAULT_PROJECT}::pulumi:providers:aws::frankfurt::frankfurt-id"
        assert [invoke.provider for invoke in pulumi_mocks.invokes] == [reference]
        assert pulumi_mocks.options_by_name(INSTANCE) == {"web-1": {"ignoreChanges": ["ami"], "provider": reference}}

    return when_created(*group.instances).apply(check)
