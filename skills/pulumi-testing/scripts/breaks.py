#!/usr/bin/env python3
"""Apply production breaks one at a time, run tests, and report what failed.

Used for manual mini-mutation and deletion checks (`references/item-checks.md`).
Arguments are a breaks file and the roots of temporary linked git worktrees
(the script refuses to run in the main working tree):

    python scripts/breaks.py "$NOTES/breaks.py" "$NOTES/wt-base" "$NOTES/wt-task"

The breaks file defines BREAKS as tuples of (id, file, old, new). The file path
is relative to the worktree root, and ``old`` must occur exactly once in it:

    BREAKS = [
        ("ignore-ami", "server_group/component.py",
         'ignore_changes=["ami"]',
         'ignore_changes=[]'),
    ]

For each break and each worktree, the script edits the file, runs pytest on
``--tests`` (default ``tests``) with ``-m "not integration"`` unless
``--marker`` says otherwise, and restores the file in ``finally`` with a
SHA-256 check. Results are read from JUnit XML rather than the last output
line. A launch error is neither "caught" nor "missed": a missing report, zero
tests, a collection error (the break broke an import), or a pytest exit code
other than 0 or 1 means the break must be rewritten. For each failing test the
first message line is printed: for graph tests ``--tb=line`` points into the
Pulumi SDK, while the message names the assertion inside ``apply``. Fixture
errors are prefixed with ``error:``.

Exit code: 0 if every break failed at least one test in every worktree; 1 if
some (break, worktree) pair had no failing tests; 2 on launch or breaks-file
errors.
"""

import argparse
import hashlib
import runpy
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ElementTree
from pathlib import Path

DEFAULT_PYTHON = sys.executable
MESSAGE_LIMIT = 140
SHOWN_TESTS = 3


def fail(message):
    print(f"breaks: {message}", file=sys.stderr)
    sys.exit(2)


def ensure_linked_worktree(repo):
    """Refuse to run in the main working tree: breaks belong in a linked worktree."""
    def git(*args):
        return subprocess.run(
            ["git", "-C", str(repo), "rev-parse", *args], capture_output=True, text=True, check=True,
        ).stdout.strip()

    try:
        git_dir = Path(repo, git("--git-dir")).resolve()
        common_dir = Path(repo, git("--git-common-dir")).resolve()
    except subprocess.CalledProcessError:
        fail(f"{repo} is not a git repository")
    if git_dir == common_dir:
        fail(
            f"{repo} is the main working tree. Create a temporary worktree: "
            "git worktree add --detach <dir-in-notes> HEAD and copy your changes there."
        )


def target_path(repo, relative_path):
    """Allow only a relative path inside the resolved worktree root (no symlink escapes)."""
    path = Path(relative_path)
    if path.is_absolute() or ".." in path.parts:
        fail(f"{relative_path}: expected a relative path without '..'")
    resolved = (repo / path).resolve()
    if not resolved.is_relative_to(repo):
        fail(f"{relative_path}: path is outside worktree {repo}")
    return resolved


def load_breaks(path):
    """Load BREAKS from a Python file: list of 4-string tuples with unique IDs."""
    try:
        breaks = runpy.run_path(str(path)).get("BREAKS")
    except Exception as error:
        fail(f"{path}: cannot load breaks file: {error}")
    if not isinstance(breaks, (list, tuple)) or not breaks:
        fail(f"{path}: expected a non-empty BREAKS list")
    seen = set()
    for item in breaks:
        if not (isinstance(item, tuple) and len(item) == 4 and all(isinstance(part, str) for part in item)):
            fail(f"{path}: each BREAKS item must be a 4-string tuple (id, file, old, new): {item!r}")
        break_id, _, old, new = item
        if break_id in seen:
            fail(f"{path}: duplicate id '{break_id}'")
        if old == new:
            fail(f"{break_id}: 'old' and 'new' are identical")
        seen.add(break_id)
    return breaks


def run_pytest(python, repo, tests_dir, marker):
    """Return (total, failed, collection_errors), exit code, and output tail from JUnit XML."""
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp, "report.xml")
        result = subprocess.run(
            [python, "-m", "pytest", tests_dir, "-q", "-p", "no:cacheprovider", f"--junitxml={report}"]
            + (["-m", marker] if marker else []),
            cwd=repo, capture_output=True, text=True,
        )
        tail = "\n".join((result.stdout + result.stderr).strip().splitlines()[-15:])
        if not report.exists():
            return None, result.returncode, tail
        root = ElementTree.parse(report).getroot()

    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    total = sum(int(suite.get("tests", 0)) for suite in suites)
    failed, collection_errors = [], 0
    for case in root.iter("testcase"):
        problem = case.find("failure")
        if problem is None:
            problem = case.find("error")
        if problem is None:
            continue
        lines = (problem.get("message") or "").strip().splitlines()
        message = lines[0][:MESSAGE_LIMIT] if lines else ""
        if problem.tag == "error" and message == "collection failure":
            collection_errors += 1
            continue
        classname = case.get("classname") or ""
        node = f"{classname.replace('.', '/')}.py::{case.get('name')}" if classname else case.get("name", "")
        failed.append((node, f"error: {message}" if problem.tag == "error" else message))
    return (total, failed, collection_errors), result.returncode, tail


def apply_break(path, old, new):
    """Replace the single occurrence of ``old`` with ``new`` and return original bytes."""
    original = path.read_bytes()
    text = original.decode("utf-8")
    path.write_bytes(text.replace(old, new, 1).encode("utf-8"))
    return original


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("breaks", help="Python file defining BREAKS")
    parser.add_argument("worktrees", nargs="+", help="roots of temporary linked worktrees (for example, base and task)")
    parser.add_argument("--tests", default="tests", help="tests directory relative to the worktree root (default: tests)")
    parser.add_argument("--python", default=DEFAULT_PYTHON, help="Python interpreter to run pytest with")
    parser.add_argument(
        "--marker", default="not integration",
        help='pytest -m expression (default: "not integration": never touch real stacks; "" selects all)',
    )
    args = parser.parse_args()

    breaks = load_breaks(Path(args.breaks))
    worktrees = [Path(worktree).resolve() for worktree in args.worktrees]
    for worktree in worktrees:
        ensure_linked_worktree(worktree)
        for break_id, relative_file, old, _ in breaks:
            path = target_path(worktree, relative_file)
            if not path.is_file():
                fail(f"{break_id}: file not found: {path}")
            count = path.read_text(encoding="utf-8").count(old)
            if count != 1:
                fail(f"{break_id}: 'old' appears {count} times in {path}; expected exactly 1")

    rows, missed, launch_errors = [], 0, 0
    for break_id, relative_file, old, new in breaks:
        for worktree in worktrees:
            path = target_path(worktree, relative_file)
            original = apply_break(path, old, new)
            try:
                outcome, code, tail = run_pytest(args.python, worktree, args.tests, args.marker)
            finally:
                path.write_bytes(original)
                if hashlib.sha256(path.read_bytes()).digest() != hashlib.sha256(original).digest():
                    fail(f"{path}: file was not restored; check git diff")
            if outcome is None or outcome[0] == 0 or outcome[2] or code not in (0, 1):
                launch_errors += 1
                print(f"--- {break_id} / {worktree.name}: launch error, pytest exit {code}\n{tail}", file=sys.stderr)
                rows.append((break_id, worktree.name, "launch error", f"pytest exit {code}, see stderr"))
                continue
            total, failed, _ = outcome
            missed += not failed
            shown = [f"`{node.rsplit('/', 1)[-1]}` - {message}" for node, message in failed[:SHOWN_TESTS]]
            if len(failed) > SHOWN_TESTS:
                shown.append(f"{len(failed) - SHOWN_TESTS} more")
            rows.append((break_id, worktree.name, f"{len(failed)} of {total}", "; ".join(shown) or "-"))

    print("| Break | Worktree | Failed | Failing tests |")
    print("| --- | --- | --- | --- |")
    for row in rows:
        print("| " + " | ".join(cell.replace("|", "\\|") for cell in row) + " |")
    sys.exit(2 if launch_errors else 1 if missed else 0)


if __name__ == "__main__":
    main()
