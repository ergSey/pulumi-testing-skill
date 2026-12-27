"""Config validation: a bad config stops the program before any resource is registered."""

import re

import pytest

from server_group import ServerGroupConfig, parse_config
from server_group.config import ERROR_PREFIX


@pytest.mark.unit
def test_parses_full_config_without_defaults():
    """Every field is taken from the config, none falls back to its default."""
    raw = {"name": "web", "image": "ami-0abc", "count": 3, "instance_type": "m7g.large", "disk_gb": 40, "subnet_id": "subnet-1"}

    assert parse_config(raw) == ServerGroupConfig(**raw)


@pytest.mark.unit
def test_optional_fields_have_documented_defaults():
    """One small server on the default subnet, with the disk size of its image."""
    expected = ServerGroupConfig(name="web", image="ami-0abc", count=1, instance_type="t3.micro", disk_gb=0, subnet_id="")

    assert parse_config({"name": "web", "image": "ami-0abc"}) == expected


@pytest.mark.unit
@pytest.mark.parametrize(
    ("change", "message"),
    [
        pytest.param({"name": ""}, "required fields are empty: name", id="empty-name"),
        pytest.param({"image": ""}, "required fields are empty: image", id="empty-image"),
        pytest.param({"name": "", "image": ""}, "required fields are empty: name, image", id="empty-name-and-image"),
        pytest.param({"count": 0}, "count must be an integer >= 1, got 0", id="zero-count"),
        pytest.param({"count": True}, "count must be an integer >= 1, got True", id="bool-count"),
        pytest.param({"count": "2"}, "count must be an integer >= 1, got '2'", id="string-count"),
        pytest.param({"disk_gb": -1}, "disk_gb must be an integer >= 0, got -1", id="negative-disk"),
        pytest.param({"disks": 2, "ami": "x"}, "unknown fields: ami, disks", id="unknown-fields"),
    ],
)
def test_rejects_invalid_config(change, message):
    """The error names the group and the broken field."""
    raw = {"name": "web", "image": "ubuntu_default", "count": 2, **change}

    with pytest.raises(ValueError, match=f"^{re.escape(ERROR_PREFIX)} '{re.escape(raw['name'])}': {re.escape(message)}$"):
        parse_config(raw)


@pytest.mark.unit
@pytest.mark.xfail(
    strict=True,
    raises=pytest.fail.Exception,
    reason="BUG-001: an unknown image name is passed to AWS as an AMI ID (see TEST_CASES.md)",
)
def test_rejects_image_that_is_neither_alias_nor_ami_id():
    """A misspelled alias must fail validation, not the deployment."""
    with pytest.raises(ValueError, match="image"):
        parse_config({"name": "web", "image": "UBUNTU_DEFAULT"})
