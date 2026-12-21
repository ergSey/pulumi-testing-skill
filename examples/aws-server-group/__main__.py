"""Stack entry point: one ServerGroup per item of the `serverGroups` config list."""

import pulumi

from server_group import ServerGroup, parse_config

configs = [parse_config(raw) for raw in pulumi.Config().require_object("serverGroups")]
groups = [ServerGroup(config) for config in configs]

pulumi.export(
    "instance_ids",
    {config.name: [instance.id for instance in group.instances] for config, group in zip(configs, groups)},
)
