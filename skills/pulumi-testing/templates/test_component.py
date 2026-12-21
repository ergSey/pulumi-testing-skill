"""Tests of MyComponent: one test per level as a starting point.

Template: replace my_component, MyComponent, the resource types and the data.
A full working version of every pattern here is in examples/aws-server-group/tests.
"""

import re
from unittest.mock import patch

import pulumi
import pytest

from _my_component_fixtures import ERROR_PREFIX, VALID_CONFIG, changed_inputs, make_config
from my_component import COMPONENT_TYPE, MyComponent, parse_config
from pulumi_test_mocks import when_created

RESOURCE = "provider:module/resource:Resource"


@pytest.fixture
def resource_spy():
    """The resource constructor returns its kwargs; ResourceOptions are in kwargs["opts"]."""
    with patch(
        "my_component.component.Resource",
        side_effect=lambda resource_name, **kwargs: {"resource_name": resource_name, **kwargs},
    ) as spy:
        yield spy


@pytest.mark.unit
@pytest.mark.parametrize(
    ("field_name", "value", "message"),
    [
        pytest.param("size", 0, "size must be an integer >= 1, got 0", id="zero-size"),
        pytest.param("description", "", "required fields are empty: description", id="empty-description"),
    ],
)
def test_rejects_invalid_fields(field_name, value, message):
    """An invalid value is rejected with an error that names the object and the field."""
    raw = {**VALID_CONFIG, field_name: value}

    with pytest.raises(ValueError, match=f"^{re.escape(ERROR_PREFIX)} '{re.escape(raw['name'])}': {re.escape(message)}$"):
        parse_config(raw)


@pytest.mark.mock
@pulumi.runtime.test
def test_creates_resources_with_exact_inputs(pulumi_mocks):
    """Exact provider inputs, options, logical names and URNs of the component's children."""
    component = MyComponent(make_config(name="unit-first", size=20))

    def check(args):
        _, urn = args
        assert urn == f"urn:pulumi:{pulumi.get_stack()}::{pulumi.get_project()}::{COMPONENT_TYPE}${RESOURCE}::unit-first"
        assert pulumi_mocks.inputs_by_name(RESOURCE) == {
            "unit-first": {"name": "unit-first", "size": 20},
        }
        assert pulumi_mocks.options_by_name(RESOURCE) == {
            "unit-first": {"ignoreChanges": ["size"]},
        }

    return pulumi.Output.all(when_created(component.resource), component.resource.urn).apply(check)


@pytest.mark.unit
def test_size_change_is_covered_by_ignore_changes(resource_spy):
    """Changing the size of an existing resource is the only change, and it is ignored."""
    MyComponent(make_config(size=10))
    MyComponent(make_config(size=20))

    first_run, second_run = (call.kwargs for call in resource_spy.call_args_list)
    assert changed_inputs(first_run, second_run) == {"size"}
    assert second_run["opts"].ignore_changes == ["size"]
