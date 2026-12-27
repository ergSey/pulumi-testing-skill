"""Strict recording mocks for Pulumi Python unit tests.

Copy this file next to your tests (for example ``tests/pulumi_test_mocks.py``).
It depends only on ``pulumi`` and ``pytest``.

What it gives you on top of ``pulumi.runtime.set_mocks``:

* every registered resource is recorded with its type, logical name and the
  exact inputs the provider would receive;
* resource options that the public mock API does not expose
  (``ignore_changes``, ``protect``, ``depends_on``, ``aliases``, ...) are
  recorded from the registration request;
* an invoke (data source / provider function) without a prepared answer fails
  the test with ``AssertionError: Unexpected Pulumi invoke ...`` instead of
  silently returning empty or echoed data;
* an invoke records its explicit provider, so a lookup sent to the default
  region or account is visible;
* URNs follow the engine rules: the stack and project passed to
  ``install_mocks`` and the full chain of parent types.

Resource options are read by subclassing ``MockMonitor``, which is not a
documented extension point. Pin the ``pulumi`` version in your test
requirements and re-run the helper's own example tests when you upgrade.
Checked with pulumi 3.271.0 on Python 3.10.
"""

import asyncio
from collections import namedtuple

import pulumi
import pytest
from pulumi.runtime.mocks import MockMonitor
from pulumi.runtime.proto import resource_pb2

ResourceRecord = namedtuple("ResourceRecord", "type name inputs")
InvokeRecord = namedtuple("InvokeRecord", "token args provider", defaults=("",))

UNEXPECTED_INVOKE = "Unexpected Pulumi invoke"
ROOT_STACK_TYPE = "pulumi:pulumi:Stack"
DEFAULT_PROJECT = "unit-project"
DEFAULT_STACK = "unit"


class RecordingMocks(pulumi.runtime.Mocks):
    """Records resources, options and invokes; fails on unexpected invokes.

    ``invoke_answers``: ``{token: function(args) -> dict}``. Build the answer
    from the arguments so that a wrong argument gives a wrong answer and the
    test notices it.

    ``computed_outputs``: ``{resource type: function(inputs) -> dict}`` for
    outputs that the provider computes (``arn``, ``private_ip``, ...). Without
    it a resource's state is its inputs, and computed outputs stay unknown.
    """

    def __init__(self):
        self.invoke_answers = {}
        self.computed_outputs = {}
        self.reset()

    def reset(self):
        """Forget everything recorded or prepared by the previous test."""
        self.resources = []
        self.invokes = []
        self.options = {}
        self.invoke_answers.clear()
        self.computed_outputs.clear()

    def new_resource(self, args):
        self.resources.append(ResourceRecord(args.typ, args.name, dict(args.inputs)))
        state = dict(args.inputs)
        compute = self.computed_outputs.get(args.typ)
        if compute is not None:
            state.update(compute(args.inputs))
        return f"{args.name}-id", state

    def call(self, args):
        self.invokes.append(InvokeRecord(args.token, dict(args.args), args.provider or ""))
        answer = self.invoke_answers.get(args.token)
        if answer is None:
            raise AssertionError(f"{UNEXPECTED_INVOKE} '{args.token}' with args {dict(args.args)!r}")
        return answer(args.args)

    def by_type(self, resource_type):
        """Records of one resource type in registration order."""
        return [record for record in self.resources if record.type == resource_type]

    def names(self, resource_type):
        """Sorted logical names of one resource type."""
        return sorted(record.name for record in self.by_type(resource_type))

    def inputs_by_name(self, resource_type):
        """``{logical name: provider inputs}`` for one resource type."""
        return {record.name: record.inputs for record in self.by_type(resource_type)}

    def options_by_name(self, resource_type):
        """``{logical name: options}`` for one resource type; unset options are left out."""
        return {name: options for (typ, name), options in self.options.items() if typ == resource_type}


class RecordingMonitor(MockMonitor):
    """MockMonitor that records resource options and builds engine-style URNs.

    Resource references are turned off, so a resource used as an input arrives
    as its ID, the way the provider receives it.
    """

    def __init__(self, mocks, project, stack):
        super().__init__(mocks)
        self.project = project
        self.stack = stack

    def SupportsFeature(self, request):
        has_support = request.id not in {"outputValues", "resourceReferences"}
        return type("SupportsFeatureResponse", (object,), {"hasSupport": has_support})

    def GetDeploymentInfo(self, request):
        response = super().GetDeploymentInfo(request)
        disabled = {
            resource_pb2.RESOURCE_MONITOR_FEATURE_OUTPUT_VALUES,
            resource_pb2.RESOURCE_MONITOR_FEATURE_RESOURCE_REFERENCES,
        }
        supported = [feature for feature in response.supportedFeatures if feature not in disabled]
        del response.supportedFeatures[:]
        response.supportedFeatures.extend(supported)
        return response

    def RegisterResource(self, request):
        response = super().RegisterResource(request)
        if request.type != ROOT_STACK_TYPE:
            self.mocks.options[request.type, request.name] = registered_options(request)
        return response

    def make_urn(self, parent, type_, name):
        # The SDK monitor keeps only the last parent type and reads stack and
        # project from a context that is empty on its worker thread.
        if parent:
            parent_type = parent.split("::")[2]
            if parent_type != ROOT_STACK_TYPE:
                type_ = f"{parent_type}${type_}"
        return f"urn:pulumi:{self.stack}::{self.project}::{type_}::{name}"


def registered_options(request):
    """Resource options from a registration request, with engine (camelCase) names.

    ``dependsOn`` holds logical names of explicit dependencies that are not
    already implied by inputs. ``parent`` is visible in the URN.
    ``aliases`` is the number of aliases. Options the provider SDK sets on its
    own (``additionalSecretOutputs``) are not recorded.
    """
    input_urns = {urn for dependency in request.propertyDependencies.values() for urn in dependency.urns}
    options = {
        "ignoreChanges": list(request.ignoreChanges),
        "replaceOnChanges": list(request.replaceOnChanges),
        "dependsOn": sorted(urn.rsplit("::", 1)[-1] for urn in set(request.dependencies) - input_urns),
        "protect": request.protect,
        "deleteBeforeReplace": request.deleteBeforeReplace,
        "retainOnDelete": request.retainOnDelete,
        "deletedWith": request.deletedWith,
        "provider": request.provider,
        "aliases": len(request.aliases) + len(request.aliasURNs),
    }
    return {name: value for name, value in options.items() if value}


MOCKS = RecordingMocks()


def install_mocks(project=DEFAULT_PROJECT, stack=DEFAULT_STACK, preview=False):
    """Install the recording mocks. Call it once, before importing the code under test.

    ``preview=False`` runs ``apply`` callbacks the way ``pulumi up`` does, so
    side effects inside ``apply`` really run: patch them in the test.
    Pulumi config comes from the ``PULUMI_CONFIG`` environment variable, a JSON
    object such as ``{"my-project:region": "eu-west-1"}``; set it before this call.
    """
    monitor = RecordingMonitor(MOCKS, project, stack)
    pulumi.runtime.set_mocks(MOCKS, project=project, stack=stack, preview=preview, monitor=monitor)
    return MOCKS


def finish_pending_tasks(timeout=10):
    """Finish registrations left over by imports or by a failed test."""
    loop = asyncio.get_event_loop()
    pending = [task for task in asyncio.all_tasks(loop) if not task.done()]
    if pending:
        loop.run_until_complete(asyncio.wait_for(asyncio.gather(*pending, return_exceptions=True), timeout))


def when_created(*resources):
    """Output that resolves once every resource has its ID: read records after it."""
    return pulumi.Output.all(*[resource.id for resource in resources])


@pytest.fixture
def pulumi_mocks():
    """The recording mocks, cleared of the previous test's records and answers."""
    finish_pending_tasks()
    MOCKS.reset()
    return MOCKS
