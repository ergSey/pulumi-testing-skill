#!/usr/bin/env python3
"""Show what a code change does to real stacks, without touching them.

Runs the project's ``__main__.py`` under the recording mocks once per stack
config file (``Pulumi.<stack>.yaml``), in two worktrees, and compares the
resource graphs: resources that disappeared or appeared (by URN), changed
inputs (marked ``[ignored]`` when ``ignoreChanges`` covers them) and changed
options (``references/item-checks.md``, "Rehearsal on real
configurations").

    python scripts/graph_rehearsal.py "$SCRATCH/wt-base" "$SCRATCH/wt-task" --project infra/app

``--stack`` (repeatable) limits the run to some stacks; ``--save DIR`` keeps
the graphs as JSON; ``--names N`` limits the printed lines per group.

Invokes need an answer. By default the script returns the arguments plus an ``id``
derived from the token, the arguments and the provider: a changed lookup shows up as a changed
input. When the code needs more, pass ``--answers answers.py``:

    ANSWERS = {"aws:ec2/getVpc:getVpc": lambda args: {"id": "vpc-1", "cidrBlock": "192.0.2.0/24"}}

Encrypted config values are replaced with "hidden". Network connections from
Python code are refused; anything else the program does outside Pulumi (files,
subprocesses) really happens, so read it first.

The output and the saved files contain names and addresses from your real
configs: keep them out of prompts, issues and public texts.

Exit code: 0 if the graphs are the same, 1 if they differ, 2 if a graph was not built.
"""

import argparse
import hashlib
import json
import os
import runpy
import socket
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
HIDDEN = "hidden"


def fail(message):
    print(f"graph_rehearsal: {message}", file=sys.stderr)
    sys.exit(2)


# --- Child process: build one graph ----------------------------------------


def without_secrets(value):
    if isinstance(value, dict):
        if set(value) == {"secure"}:
            return HIDDEN
        return {key: without_secrets(item) for key, item in value.items()}
    if isinstance(value, list):
        return [without_secrets(item) for item in value]
    return value


def as_config(values, project):
    """Config in the form of PULUMI_CONFIG: full keys, string values."""
    config = {}
    for key, value in values.items():
        value = without_secrets(value)
        text = value if isinstance(value, str) else json.dumps(value)
        config[key if ":" in key else f"{project}:{key}"] = text
    return config


def project_defaults(settings):
    """Values and defaults from the `config` section of Pulumi.yaml."""
    defaults = {}
    for key, value in (settings.get("config") or {}).items():
        if isinstance(value, dict):
            value = value.get("value", value.get("default"))
        if value is not None:
            defaults[key] = value
    return defaults


def refuse_network():
    connect = socket.socket.connect

    def guarded(self, address):
        if self.family == getattr(socket, "AF_UNIX", None):
            return connect(self, address)
        raise ConnectionRefusedError(f"graph_rehearsal: the program tried to connect to {address}")

    socket.socket.connect = guarded


def dump_graph(project_dir, stack, answers_file, out):
    import yaml

    settings = yaml.safe_load((project_dir / "Pulumi.yaml").read_text(encoding="utf-8"))
    stack_settings = yaml.safe_load((project_dir / f"Pulumi.{stack}.yaml").read_text(encoding="utf-8")) or {}
    project = settings["name"]
    config = as_config({**project_defaults(settings), **(stack_settings.get("config") or {})}, project)
    os.environ["PULUMI_CONFIG"] = json.dumps(config)
    os.chdir(project_dir)
    sys.path[:0] = [str(project_dir), str(TEMPLATES)]

    import pulumi
    import pulumi_test_mocks as helper

    answers = runpy.run_path(answers_file)["ANSWERS"] if answers_file else {}
    graph, duplicates = {}, []

    class RehearsalMocks(helper.RecordingMocks):
        def call(self, args):
            if args.token in answers:
                return answers[args.token](args.args)
            key = json.dumps([args.token, args.args, args.provider], sort_keys=True, default=str)
            return {**args.args, "id": f"lookup-{hashlib.sha256(key.encode()).hexdigest()[:12]}"}

    class RehearsalMonitor(helper.RecordingMonitor):
        def RegisterResource(self, request):
            response = super().RegisterResource(request)
            if request.type != helper.ROOT_STACK_TYPE:
                if response.urn in graph:
                    duplicates.append(response.urn)
                inputs = pulumi.runtime.rpc.deserialize_properties(request.object)
                options = self.mocks.options[request.type, request.name]
                graph[response.urn] = json.loads(json.dumps({"inputs": inputs, "options": options}, default=str))
            return response

    mocks = RehearsalMocks()
    monitor = RehearsalMonitor(mocks, project, stack)
    pulumi.runtime.set_mocks(mocks, project=project, stack=stack, preview=False, monitor=monitor)
    refuse_network()

    @pulumi.runtime.test
    def program():
        runpy.run_path(str(project_dir / "__main__.py"), run_name="__main__")

    program()
    if duplicates:
        fail(f"duplicate URN: {duplicates[0]}")
    Path(out).write_text(json.dumps(graph, indent=1, sort_keys=True), encoding="utf-8")


# --- Parent process: compare ------------------------------------------------


def build(worktree, side, stack, args, folder):
    out = folder / f"{side}-{stack}.json"
    command = [args.python, __file__, "--dump", str(worktree / args.project), stack, args.answers or "", str(out)]
    process = subprocess.run(command, capture_output=True, text=True)
    if process.returncode or not out.is_file():
        return None, (process.stderr or process.stdout).strip()[-2000:]
    return json.loads(out.read_text(encoding="utf-8")), None


def changed_keys(before, after):
    missing = object()
    return sorted(key for key in before.keys() | after.keys() if before.get(key, missing) != after.get(key, missing))


def differences(before, after):
    """Lines for resources that disappeared, appeared or changed, by group."""
    changed = []
    for urn in sorted(before.keys() & after.keys()):
        ignored = after[urn]["options"].get("ignoreChanges", [])
        parts = [
            f"{part}: {', '.join(f'{key} [ignored]' if part == 'inputs' and key in ignored else key for key in keys)}"
            for part in ("inputs", "options") if (keys := changed_keys(before[urn][part], after[urn][part]))
        ]
        if parts:
            changed.append(f"{urn} ({'; '.join(parts)})")
    return {
        "disappeared": sorted(before.keys() - after.keys()),
        "appeared": sorted(after.keys() - before.keys()),
        "changed": changed,
    }


def stack_names(project_dir):
    return sorted(path.name[len("Pulumi."):-len(".yaml")] for path in project_dir.glob("Pulumi.*.yaml"))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("before", type=Path, help="worktree with the code before the change")
    parser.add_argument("after", type=Path, help="worktree with the code after the change")
    parser.add_argument("--project", default=".", help="folder of Pulumi.yaml relative to the worktree root")
    parser.add_argument("--stack", action="append", help="stack name; default: every Pulumi.<stack>.yaml of `before`")
    parser.add_argument("--answers", type=lambda value: str(Path(value).resolve()), help="Python file defining ANSWERS")
    parser.add_argument("--save", type=Path, help="keep the graphs in this folder")
    parser.add_argument("--names", type=int, default=10, help="resources printed per group (default: 10)")
    parser.add_argument("--python", default=sys.executable, help="interpreter with the project's dependencies")
    args = parser.parse_args()
    sides = {"before": args.before.resolve(), "after": args.after.resolve()}
    stacks = args.stack or stack_names(sides["before"] / args.project)
    if not stacks:
        fail(f"no Pulumi.<stack>.yaml in {sides['before'] / args.project}")

    with tempfile.TemporaryDirectory() as temporary:
        folder = args.save.resolve() if args.save else Path(temporary)
        folder.mkdir(parents=True, exist_ok=True)
        jobs = [(side, stack) for stack in stacks for side in sides]
        with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
            results = dict(zip(jobs, pool.map(lambda job: build(sides[job[0]], job[0], job[1], args, folder), jobs)))

    different = False
    for stack in stacks:
        (before, error_before), (after, error_after) = results["before", stack], results["after", stack]
        if error_before or error_after:
            fail(f"{stack}: the graph was not built\n{error_before or error_after}")
        groups = differences(before, after)
        summary = ", ".join(f"{group} {len(lines)}" for group, lines in groups.items())
        print(f"{stack}: {len(before)} -> {len(after)} resources; {summary}")
        for group, lines in groups.items():
            different = different or bool(lines)
            for line in lines[:args.names]:
                print(f"  {group}: {line}")
            if len(lines) > args.names:
                print(f"  {group}: ... and {len(lines) - args.names} more")
    return 1 if different else 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--dump":
        _, _, project_dir_, stack_, answers_, out_ = sys.argv
        dump_graph(Path(project_dir_), stack_, answers_, out_)
    else:
        sys.exit(main())
