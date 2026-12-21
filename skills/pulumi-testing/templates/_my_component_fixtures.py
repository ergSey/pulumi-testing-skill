"""Test data and builders shared by several test files of MyComponent.

Helpers only build and extract data; assertions and expectations stay in the
tests. Create this file only when more than one test_*.py needs the data, and
give it a name that is unique across the tests folder.
"""

from copy import deepcopy

from my_component import parse_config

VALID_CONFIG = {
    "name": "unit-resource",
    "description": "unit resource",
    "size": 10,
}
ERROR_PREFIX = "my component"

_MISSING = object()


def make_config(**overrides):
    """A parsed config from a copy of VALID_CONFIG with fields replaced: differences are visible at the call."""
    raw = deepcopy(VALID_CONFIG)
    raw.update(deepcopy(overrides))
    return parse_config(raw)


def changed_inputs(first_run, second_run):
    """Constructor arguments, except opts, that differ or exist in only one of two runs."""
    return {
        key
        for key in first_run.keys() | second_run.keys()
        if key != "opts" and first_run.get(key, _MISSING) != second_run.get(key, _MISSING)
    }
