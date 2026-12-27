#!/usr/bin/env python3
"""Ask a provider plugin whether a changed input replaces the resource, without a cloud.

Starts the provider binary installed on this machine and calls ``Check`` and
``Diff`` over gRPC (``references/item-checks.md``, "Ask the provider"). No
stack, no state and no credentials are involved: the process gets an empty
environment and a proxy address where nobody listens.

    python scripts/ask_provider.py \\
        ~/.pulumi/plugins/resource-aws-v7.58.0/pulumi-resource-aws "$SCRATCH/question.json"

The question file; ``inputs`` are what the recording mocks show (camelCase, every
field of the resource):

    {"type": "aws:ec2/instance:Instance",
     "inputs": {"ami": "ami-0123456789abcdef0", "instanceType": "t3.small"},
     "ignoreChanges": ["ami"],
     "changes": {"new image": {"ami": "ami-0fedcba9876543210"},
                 "bigger server": {"instanceType": "m5.large"}},
     "providerConfig": {"region": "us-east-1", "accessKey": "test", "secretKey": "test",
                        "skipCredentialsValidation": true, "skipRequestingAccountId": true,
                        "skipMetadataApiCheck": true, "skipRegionValidation": true}}

``null`` in ``changes`` removes a field. Two keys are optional:

* ``providerConfig``: some providers cannot answer ``Diff`` unconfigured (AWS is
  one). Use made-up credentials only;
* ``state``: fields of the existing resource that the cloud fills in, when the
  control asks for them, for example ``{"securityGroups": []}``.

Every change is answered twice, without ``ignoreChanges`` and with it. The
first line is a control with no change at all: if the provider reports a
replacement there, the old state is incomplete and no answer can be trusted.

Limits: the old state is the inputs plus ``state``, not what the cloud really
stores. "no replace" does not promise an empty preview or that the cloud accepts
the change.

Exit code: 0 if the provider answered; 2 if the control failed, ``Check``
rejected the original inputs, or the provider did not answer.
"""

import argparse
import json
import selectors
import subprocess
import sys
import tempfile
from pathlib import Path

import grpc
from google.protobuf import json_format, struct_pb2
from pulumi.runtime.proto import provider_pb2, provider_pb2_grpc

START_TIMEOUT = 60
CALL_TIMEOUT = 60
NAME = "question"
NO_REPLACE = "no replace"
# Nothing listens on port 1: the engine address is required but not used, and
# the proxy turns an unexpected cloud call into an error.
NOWHERE = "127.0.0.1:1"


class ProviderError(Exception):
    pass


def to_struct(value):
    struct = struct_pb2.Struct()
    json_format.ParseDict(value, struct)
    return struct


def read_port(process):
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        if not selector.select(START_TIMEOUT):
            raise ProviderError(f"the provider did not print its port within {START_TIMEOUT} s")
    port = process.stdout.readline().strip()
    if not port.isdigit():
        raise ProviderError("the provider did not start; a sandbox may forbid it to open a localhost port")
    return port


class Provider:
    def __init__(self, stub, type_, cloud_state):
        self.stub = stub
        self.cloud_state = cloud_state
        self.type = type_
        self.urn = f"urn:pulumi:unit::question::{type_}::{NAME}"

    def configure(self, config):
        # Bridged providers take every config value as a string.
        values = {key: value if isinstance(value, str) else json.dumps(value) for key, value in config.items()}
        package = self.type.split(":")[0]
        self.stub.Configure(provider_pb2.ConfigureRequest(
            variables={f"{package}:config:{key}": value for key, value in values.items()},
            args=to_struct(values), acceptSecrets=True, acceptResources=True,
        ), timeout=CALL_TIMEOUT)

    def check(self, inputs):
        """Inputs completed with provider defaults, and the list of rejections."""
        try:
            response = self.stub.Check(provider_pb2.CheckRequest(
                urn=self.urn, type=self.type, name=NAME, olds=to_struct({}), news=to_struct(inputs),
            ), timeout=CALL_TIMEOUT)
        except grpc.RpcError as error:
            # A value of the wrong type comes back as a failed call, not in `failures`.
            if error.code() != grpc.StatusCode.UNKNOWN:
                raise
            return {}, [error.details()]
        failures = [f"{failure.property}: {failure.reason}".strip(": ") for failure in response.failures]
        return json_format.MessageToDict(response.inputs), failures

    def diff(self, old, new, ignore_changes):
        state = {name: value for name, value in {**old, **self.cloud_state}.items() if name != "__defaults"}
        response = self.stub.Diff(provider_pb2.DiffRequest(
            id="id", urn=self.urn, type=self.type, name=NAME, olds=to_struct({**state, "id": "id"}),
            old_inputs=to_struct(old), news=to_struct(new), ignoreChanges=ignore_changes,
        ), timeout=CALL_TIMEOUT)
        if response.replaces:
            return f"replace ({', '.join(sorted(set(response.replaces)))})"
        return NO_REPLACE


def ask(provider, question):
    inputs, ignore_changes = question["inputs"], question.get("ignoreChanges", [])
    if "providerConfig" in question:
        provider.configure(question["providerConfig"])
    old, failures = provider.check(inputs)
    if failures:
        raise ProviderError("Check rejected the original inputs:\n  " + "\n  ".join(failures))
    control = provider.diff(old, old, [])
    print(f"control, nothing changed: {control}")
    if control != NO_REPLACE:
        raise ProviderError("the control failed: add the fields it names to `state`, the answers cannot be trusted")

    print("change | without ignoreChanges | with ignoreChanges " + json.dumps(ignore_changes))
    for label, change in question["changes"].items():
        changed = {name: value for name, value in {**inputs, **change}.items() if value is not None}
        new, failures = provider.check(changed)
        if failures:
            print(f"{label} | rejected by Check: {'; '.join(failures)[:300]}")
            continue
        with_ignore = provider.diff(old, new, ignore_changes) if ignore_changes else "-"
        print(f"{label} | {provider.diff(old, new, [])} | {with_ignore}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("plugin", type=Path, help="provider binary: pulumi-resource-<name>")
    parser.add_argument("question", type=Path, help="JSON file with the question")
    args = parser.parse_args()
    question = json.loads(args.question.read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory() as home:
        environment = {"PATH": "/usr/bin:/bin", "HOME": home, "HTTP_PROXY": NOWHERE, "HTTPS_PROXY": NOWHERE}
        process = subprocess.Popen(
            [str(args.plugin.expanduser()), NOWHERE], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, env=environment,
        )
        try:
            channel = grpc.insecure_channel(
                f"127.0.0.1:{read_port(process)}", options=[("grpc.max_receive_message_length", -1)],
            )
            stub = provider_pb2_grpc.ResourceProviderStub(channel)
            ask(Provider(stub, question["type"], question.get("state", {})), question)
        except ProviderError as error:
            print(f"ask_provider: {error}", file=sys.stderr)
            return 2
        except grpc.RpcError as error:
            print(f"ask_provider: {error.code().name}: {error.details()}", file=sys.stderr)
            if "providerConfig" not in question:
                print("ask_provider: this provider may need providerConfig in the question", file=sys.stderr)
            return 2
        finally:
            process.terminate()
            process.wait(10)
    return 0


if __name__ == "__main__":
    sys.exit(main())
