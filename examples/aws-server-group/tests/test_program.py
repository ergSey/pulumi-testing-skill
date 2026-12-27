"""The stack program itself: every configured group is created and exported."""

import json
import runpy
from pathlib import Path
from unittest.mock import patch

import pulumi
import pytest

from pulumi_test_mocks import DEFAULT_PROJECT

INSTANCE = "aws:ec2/instance:Instance"
PROGRAM = Path(__file__).resolve().parents[1] / "__main__.py"
GROUPS = [
    {"name": "web", "image": "ami-0abc", "count": 2},
    {"name": "db", "image": "ami-0def"},
]


@pytest.mark.mock
@pulumi.runtime.test
def test_program_creates_and_exports_every_configured_group(pulumi_mocks):
    """Two groups in the stack config give the servers and the exported IDs of both."""
    pulumi.runtime.set_all_config({f"{DEFAULT_PROJECT}:serverGroups": json.dumps(GROUPS)})
    with patch("pulumi.export") as export:
        runpy.run_path(str(PROGRAM))
    export.assert_called_once()
    name, value = export.call_args.args

    def check(ids):
        assert name == "instance_ids"
        assert ids == {"web": ["web-1-id", "web-2-id"], "db": ["db-1-id"]}
        assert pulumi_mocks.names(INSTANCE) == ["db-1", "web-1", "web-2"]

    return pulumi.Output.from_input(value).apply(check)


@pytest.mark.mock
def test_program_stops_when_the_groups_are_missing(pulumi_mocks):
    """A lost or misspelled config key must stop the program: an empty list would delete every server."""
    pulumi.runtime.set_all_config({})

    with pytest.raises(pulumi.ConfigMissingError, match="serverGroups"):
        runpy.run_path(str(PROGRAM))

    assert pulumi_mocks.resources == []
