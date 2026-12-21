"""Resource graph of ServerGroup: exact provider inputs, options, names and invokes."""

import pulumi
import pytest

from pulumi_test_mocks import DEFAULT_PROJECT, DEFAULT_STACK, InvokeRecord, when_created
from server_group import ServerGroup, ServerGroupConfig
from server_group.component import COMPONENT_TYPE

INSTANCE = "aws:ec2/instance:Instance"
GET_AMI = "aws:ec2/getAmi:getAmi"
UBUNTU_PATTERN = "ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"


def answer_ami(args):
    """getAmi answer that depends on the requested name pattern and owner."""
    (name_filter,) = args["filters"]
    return {"id": f"ami-for-{args['owners'][0]}-{name_filter['values'][0]}"}


@pytest.mark.mock
@pulumi.runtime.test
def test_alias_group_uses_looked_up_ami_and_ignores_its_changes(pulumi_mocks):
    """Alias servers get the AMI from getAmi, the alias minimum disk and ami in ignore_changes."""
    pulumi_mocks.invoke_answers[GET_AMI] = answer_ami
    group = ServerGroup(ServerGroupConfig(
        name="web", image="ubuntu_default", count=2, instance_type="t3.small", disk_gb=4, subnet_id="subnet-web",
    ))
    ami = f"ami-for-099720109477-{UBUNTU_PATTERN}"

    def check(urns):
        assert pulumi_mocks.invokes == [
            InvokeRecord(GET_AMI, {
                "mostRecent": True,
                "owners": ["099720109477"],
                "filters": [{"name": "name", "values": [UBUNTU_PATTERN]}],
            }),
        ]
        assert pulumi_mocks.inputs_by_name(INSTANCE) == {
            f"web-{index}": {
                "ami": ami,
                "instanceType": "t3.small",
                "subnetId": "subnet-web",
                "rootBlockDevice": {"volumeSize": 8},
                "tags": {"Name": f"web-{index}", "Image": "ubuntu_default"},
            }
            for index in (1, 2)
        }
        assert pulumi_mocks.options_by_name(INSTANCE) == {
            "web-1": {"ignoreChanges": ["ami"]},
            "web-2": {"ignoreChanges": ["ami"]},
        }
        assert urns == [
            f"urn:pulumi:{DEFAULT_STACK}::{DEFAULT_PROJECT}::{COMPONENT_TYPE}${INSTANCE}::web-{index}"
            for index in (1, 2)
        ]

    urns = pulumi.Output.all(*[instance.urn for instance in group.instances])
    return pulumi.Output.all(when_created(*group.instances), urns).apply(lambda args: check(args[1]))


@pytest.mark.mock
@pulumi.runtime.test
def test_plain_ami_group_makes_no_lookup_and_follows_ami_changes(pulumi_mocks):
    """A plain AMI ID goes to the provider as is; changing it later must update the servers."""
    group = ServerGroup(ServerGroupConfig(
        name="db", image="ami-0123", count=2, instance_type="m5.large", disk_gb=50, subnet_id="subnet-7",
    ))

    def check(_):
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

    return when_created(*group.instances).apply(check)

