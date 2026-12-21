"""Integration level: real `pulumi up`, `preview` and `destroy` on a throwaway stack.

The program uses the random provider and a local file backend inside the
test's temp folder, so it runs without a cloud account. The guardrails are the
ones a cloud integration test needs:

* a private PULUMI_HOME, so the test never switches the user's current stack;
* a stack name that must match the allowlist, checked before any operation;
* `destroy` and stack removal in `finally`, even when the test fails.

Run: PULUMI_ITEST=1 pytest -m integration
"""

import os
import re
import uuid
from pathlib import Path

import pulumi
import pulumi_random as random
import pytest
from pulumi import automation as auto

STACK_ALLOWLIST = re.compile(r"itest-[0-9a-f]{8}")
PROJECT = "server-group-itest"


def stack_verdict(name):
    """None when the stack may be created and destroyed by a test, else the reason."""
    if not STACK_ALLOWLIST.fullmatch(name):
        return f"stack '{name}' is not a throwaway test stack ({STACK_ALLOWLIST.pattern})"
    return None


def program():
    pet = random.RandomPet("pet", length=2)
    pulumi.export("pet", pet.id)


@pytest.fixture
def test_stack(tmp_path):
    if os.environ.get("PULUMI_ITEST") != "1":
        pytest.skip("integration tests run only with PULUMI_ITEST=1")
    name = f"itest-{uuid.uuid4().hex[:8]}"
    reason = stack_verdict(name)
    if reason:
        pytest.fail(reason)

    pulumi_home = tmp_path / "pulumi-home"
    pulumi_home.mkdir()
    user_plugins = Path.home() / ".pulumi" / "plugins"
    if user_plugins.is_dir():
        # Reuse installed provider plugins instead of downloading them again.
        (pulumi_home / "plugins").symlink_to(user_plugins)
    backend = f"file://{tmp_path / 'state'}"
    (tmp_path / "state").mkdir()

    stack = auto.create_stack(
        name,
        project_name=PROJECT,
        program=program,
        opts=auto.LocalWorkspaceOptions(
            work_dir=str(tmp_path),
            pulumi_home=str(pulumi_home),
            project_settings=auto.ProjectSettings(
                name=PROJECT, runtime="python", backend=auto.ProjectBackend(url=backend)
            ),
            # The local backend encrypts secrets with a passphrase. This stack
            # lives only inside tmp_path, so a fixed test passphrase is enough.
            env_vars={"PULUMI_CONFIG_PASSPHRASE": "throwaway-test-stack"},
        ),
    )
    try:
        yield stack
    finally:
        stack.destroy()
        stack.workspace.remove_stack(name)


@pytest.mark.integration
def test_second_preview_after_up_is_empty(test_stack):
    """Whatever `up` created, a fresh preview must find nothing to change."""
    up = test_stack.up()
    assert up.summary.result == "succeeded"
    assert up.summary.resource_changes == {"create": 2}

    preview = test_stack.preview(expect_no_changes=True)
    assert preview.change_summary == {"same": 2}
