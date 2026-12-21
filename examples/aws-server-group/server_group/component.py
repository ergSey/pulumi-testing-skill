"""ServerGroup: N identical EC2 instances named <group>-1 ... <group>-N."""

import pulumi
import pulumi_aws as aws

from server_group.images import find_alias, lookup_ami

COMPONENT_TYPE = "example:compute:ServerGroup"


class ServerGroup(pulumi.ComponentResource):
    def __init__(self, config, opts=None):
        super().__init__(COMPONENT_TYPE, config.name, None, opts)
        alias = find_alias(config.image)
        if alias:
            ami = lookup_ami(alias, pulumi.InvokeOutputOptions(parent=self))
            disk_gb = max(config.disk_gb, alias.min_disk_gb)
            # The alias will point to a newer AMI one day. Existing servers must
            # keep theirs: a new AMI replaces an EC2 instance.
            ignore_changes = ["ami"]
        else:
            ami = config.image
            disk_gb = config.disk_gb
            ignore_changes = []
        self.instances = [
            aws.ec2.Instance(
                f"{config.name}-{index}",
                ami=ami,
                instance_type=config.instance_type,
                subnet_id=config.subnet_id or None,
                root_block_device=aws.ec2.InstanceRootBlockDeviceArgs(volume_size=disk_gb) if disk_gb else None,
                tags={"Name": f"{config.name}-{index}", "Image": config.image},
                opts=pulumi.ResourceOptions(parent=self, ignore_changes=ignore_changes),
            )
            for index in range(1, config.count + 1)
        ]
        self.register_outputs({"instance_ids": [instance.id for instance in self.instances]})
