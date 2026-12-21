#!/usr/bin/env python3
"""List test functions that changed between a git revision and the working tree.

    python scripts/changed_tests.py HEAD tests/test_server_group.py
    python scripts/corrupt_tests.py $(python scripts/changed_tests.py HEAD tests/test_server_group.py)

Run from the repository or worktree root. Prints ``file::function`` for every
module-level ``test_*`` function that is absent from the revision or whose text
(including decorators) differs. A file absent from the revision lists all of
its tests.

A change in a fixture or helper affects the tests that use it without showing
up here; in that case, run corruption checks on all tests in the file.
"""

import argparse
import ast
import subprocess
import sys


def test_sources(source):
    """Return ``{name: bytes including decorators}`` for module-level ``test_*`` functions."""
    lines = source.splitlines(keepends=True)
    result = {}
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            first = min([node.lineno] + [decorator.lineno for decorator in node.decorator_list])
            result[node.name] = b"".join(lines[first - 1:node.end_lineno])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("revision", help="git revision, for example HEAD")
    parser.add_argument("files", nargs="+", help="test files relative to the repository root")
    args = parser.parse_args()

    for path in args.files:
        try:
            with open(path, "rb") as file:
                current = test_sources(file.read())
        except FileNotFoundError:
            print(f"changed_tests: file not found: {path}", file=sys.stderr)
            sys.exit(2)
        previous_source = subprocess.run(
            ["git", "show", f"{args.revision}:{path}"], capture_output=True,
        )
        previous = test_sources(previous_source.stdout) if previous_source.returncode == 0 else {}
        for name, text in current.items():
            if previous.get(name) != text:
                print(f"{path}::{name}")


if __name__ == "__main__":
    main()
