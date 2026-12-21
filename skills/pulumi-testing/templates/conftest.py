"""Test setup: Pulumi config and recording mocks, before any code under test is imported.

Template: copy to <tests folder>/conftest.py together with pulumi_test_mocks.py
and pytest_levels.py. Set PROJECT to the `name` in Pulumi.yaml and replace the
config keys with the ones your code reads.
"""

import json
import os

# pulumi.Config() without a name reads "<project>:<key>", and the project is
# the one passed to install_mocks(): keep both in step.
PROJECT = "my-project"

# Code under test often reads pulumi.Config() at import time, so config must be
# in place before the first import of it. Assign, do not setdefault: a value
# from the shell must not leak into the tests.
os.environ["PULUMI_CONFIG"] = json.dumps({
    f"{PROJECT}:environment": "unit",
})

from pulumi_test_mocks import install_mocks, pulumi_mocks  # noqa: E402,F401  (fixture)

install_mocks(project=PROJECT)
