"""Image aliases: a short name that always means "the current image of this OS".

A server created from an alias keeps its image when the alias later moves to a
newer AMI: the component puts ``ami`` into ``ignore_changes`` for alias servers.
"""

from collections import namedtuple

import pulumi_aws as aws

ImageAlias = namedtuple("ImageAlias", "owner name_pattern min_disk_gb")

IMAGE_ALIASES = {
    "ubuntu_default": ImageAlias("099720109477", "ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*", 8),
    "debian_default": ImageAlias("136693071363", "debian-12-amd64-*", 8),
    "windows_default": ImageAlias("801119661308", "Windows_Server-2022-English-Full-Base-*", 30),
}


def find_alias(image):
    """The alias definition, or None when ``image`` is a plain AMI ID."""
    return IMAGE_ALIASES.get(image)


def lookup_ami(alias, opts=None):
    """Latest AMI that matches the alias, as an Output of its ID."""
    return aws.ec2.get_ami_output(
        most_recent=True,
        owners=[alias.owner],
        filters=[aws.ec2.GetAmiFilterArgs(name="name", values=[alias.name_pattern])],
        opts=opts,
    ).id
