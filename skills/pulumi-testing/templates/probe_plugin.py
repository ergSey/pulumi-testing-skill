"""Temporary probe: which tests pass data that production would reject?

Tests that call an internal method directly can bypass public validation and
then test a configuration that can never happen. This plugin wraps that
method for the duration of each test and lists the tests whose arguments the
public path would have rejected.

Copy the file to a scratch folder, set TARGET and is_rejected_by_production,
and run it in a temporary worktree:

    PROBE_REPORT=<scratch>/probe.txt PYTHONPATH=<scratch> \
        python -m pytest tests -q -p probe_plugin

The run must stay exactly as green as without the probe. The probe never goes
into the repository. The plugin loads with -p before conftest.py, so the
target is imported lazily, inside the hook.
"""

import importlib
import inspect
import os
from unittest.mock import patch

import pytest

# Module, class and method: the internal method tests call around validation.
TARGET = ("my_component.component", "MyComponent", "_create_resources")
_hits = []


def is_rejected_by_production(arguments):
    """True if the public path would reject these arguments.

    ``arguments``: call arguments by parameter name, including ``self``.
    Example: a server count below 1, which config validation rejects:

        return arguments["config"].count < 1
    """
    raise NotImplementedError("define the probe predicate")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    """Wrap TARGET with the probe for the duration of one test.

    The wrapper is installed before fixtures: a fixture that patches the same
    method goes on top of it and is removed first.
    """
    module_name, class_name, method_name = TARGET
    owner = getattr(importlib.import_module(module_name), class_name)
    original = getattr(owner, method_name)
    signature = inspect.signature(original)

    def probe(*args, **kwargs):
        arguments = signature.bind(*args, **kwargs).arguments
        if is_rejected_by_production(arguments):
            _hits.append(item.nodeid)
        return original(*args, **kwargs)

    with patch.object(owner, method_name, probe):
        return (yield)


def pytest_sessionfinish(session):
    """Write node IDs of tests with rejected data to PROBE_REPORT."""
    unique = sorted(set(_hits))
    with open(os.environ.get("PROBE_REPORT", "probe.txt"), "w", encoding="utf-8") as report:
        report.write("".join(f"{node_id}\n" for node_id in unique))
    print(f"\nprobe: tests with data production would reject: {len(unique)}")
