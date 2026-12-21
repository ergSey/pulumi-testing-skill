"""pytest plugin: every test function carries exactly one level marker.

Levels: ``unit`` (plain Python, no Pulumi runtime), ``mock`` (uses the
``pulumi_mocks`` fixture), ``integration`` (real ``pulumi`` operations on a
dedicated stack, uses the ``test_stack`` fixture). The marker goes on the
function, topmost; a file-wide ``pytestmark`` is refused so that moving a test
between files cannot silently change its level.

Enable it with ``-p pytest_levels`` in ``addopts`` and register the three
markers in ``pytest.ini``. Run fast levels with ``pytest -m "not integration"``.
"""

import pytest

LEVELS = ("unit", "mock", "integration")
LEVEL_FIXTURES = {"integration": "test_stack", "mock": "pulumi_mocks"}


def expected_level(item):
    fixtures = set(getattr(item, "fixturenames", ()))
    for level, fixture in LEVEL_FIXTURES.items():
        if fixture in fixtures:
            return level
    return "unit"


def marks_of(owner):
    """Marks in ``pytestmark``, which may be a single mark or a list of them."""
    marks = getattr(owner, "pytestmark", [])
    marks = marks if isinstance(marks, (list, tuple)) else [marks]
    return [getattr(mark, "mark", mark).name for mark in marks]


def level_problem(item):
    """Why the item's level marking is wrong, or None."""
    own = [name for name in marks_of(item.function) if name in LEVELS]
    module_marks = [name for name in marks_of(item.module) if name in LEVELS]
    if module_marks:
        return "level marker set for the whole file with pytestmark"
    if len(own) != 1:
        return f"expected exactly one of {', '.join(LEVELS)}, found {own or 'none'}"
    expected = expected_level(item)
    if own[0] != expected:
        return f"marked {own[0]}, but its fixtures make it {expected}"
    return None


def pytest_collection_modifyitems(config, items):
    problems = [f"{item.nodeid}: {problem}" for item in items if (problem := level_problem(item))]
    if problems:
        raise pytest.UsageError("Test level markers are wrong:\n" + "\n".join(problems))
