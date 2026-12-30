"""Review a linear, fully pinned contribution without reading working files.

Run from the coordinator's checkout. The two revisions, change inventory and
test routing come from Git objects. Optional exports contain the exact blobs
even if checkout filters or archive attributes would rewrite a file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys

from git_facts import GitFacts, _git, _oid


def linear_history(base, head, log):
    """Reject an empty range, a missing edge, a merge or an unexpected tip."""
    parent = _oid(base)
    commits = []
    for line in log.decode("ascii").splitlines():
        oid, tree, *parents = line.split()
        if parents != [parent]:
            raise ValueError(f"expected {parent} as the only parent of {oid}")
        commits.append({"commit": _oid(oid), "tree": _oid(tree), "parent": parent})
        parent = oid
    if not commits or parent != _oid(head):
        raise ValueError("the commit sequence must end at the requested head")
    return commits


def test_routes(changes, manifest):
    routes = {}
    for shard, names in manifest["primary_shards"].items():
        for name in names:
            routes.setdefault(name, []).append(shard)
    tests = {}
    errors = []
    for row in changes:
        file = PurePosixPath(row["path"])
        if file.parent != PurePosixPath("tests") or not file.match("test_*.py"):
            continue
        assigned = routes.get(file.stem, [])
        tests[file.stem] = assigned
        expected = 0 if row["status"] == "D" else 1
        if len(assigned) != expected:
            errors.append(file.stem)
    return {"changed": tests, "routing_errors": sorted(errors)}


def inventory(repo, base, head):
    base, head = _oid(base), _oid(head)
    facts = GitFacts(repo, base, head, [], [])
    if not facts.ancestor(base, head):
        raise ValueError("requested base is not an ancestor of head")
    span = f"{base}..{head}"
    commits = linear_history(base, head, _git(repo, "log", "--reverse", "--format=%H %T %P", span, "--"))
    data = _git(repo, "diff", "--name-status", "--no-renames", "-z", span, "--")
    tokens = data.decode("utf-8").split("\0")
    if tokens.pop() or len(tokens) % 2:
        raise ValueError("invalid Git path inventory")
    changes = [{"path": path, "status": status} for status, path in zip(tokens[::2], tokens[1::2], strict=True)]
    manifest = json.loads(_git(repo, "show", f"{head}:platform/test-shards.json"))
    return {
        "base": base,
        "head": head,
        "tree": commits[-1]["tree"],
        "commits": commits,
        "changes": changes,
        "tests": test_routes(changes, manifest),
    }


def export_path(directory, name):
    components = name.split("/")
    if (
        "\\" in name or ":" in name
        or any(part in {"", ".", ".."} or part.casefold() == ".git" for part in components)
    ):
        raise ValueError(f"invalid tree path {name!r}")
    target = directory.joinpath(*components)
    if not target.resolve().is_relative_to(directory):
        raise ValueError(f"tree path escapes export directory: {name!r}")
    return target


def _tree_files(repo, head):
    entries = {}
    for record in _git(repo, "ls-tree", "-r", "-z", _oid(head)).split(b"\0"):
        if not record:
            continue
        header, file = record.decode("utf-8").split("\t", 1)
        mode, kind, oid = header.split()
        if kind != "blob" or mode not in {"100644", "100755"}:
            raise ValueError(f"cannot export a link or nested repository: {file!r}")
        entries[file] = (_oid(oid), mode)
    return entries


def _blob_id(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def write_export(repo, directory, entries):
    """Export to a fresh directory. No checkout, index or reference is created."""
    directory = directory.resolve()
    top = Path(os.fsdecode(_git(repo, "rev-parse", "--show-toplevel").rstrip(b"\n"))).resolve()
    if directory.is_relative_to(top):
        raise ValueError("choose an export directory outside the source checkout")
    directory.mkdir(parents=True, exist_ok=False)
    command = ["git", "--no-optional-locks", "--no-replace-objects", "cat-file", "--batch"]
    with subprocess.Popen(
        command, cwd=repo, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
    ) as batch:
        for name, (oid, mode) in entries.items():
            path = export_path(directory, name)
            batch.stdin.write((oid + "\n").encode("ascii"))
            batch.stdin.flush()
            header = batch.stdout.readline().decode("ascii").split()
            if len(header) != 3 or header[:2] != [oid, "blob"]:
                raise ValueError(f"missing object for {name!r}")
            data = batch.stdout.read(int(header[2]))
            if batch.stdout.read(1) != b"\n" or _blob_id(data) != oid:
                raise ValueError(f"corrupt object for {name!r}")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as target:
                target.write(data)
            if mode == "100755":
                path.chmod(0o755)
        batch.stdin.close()
        if batch.wait() != 0:
            raise ValueError("Git did not finish the export")


def verify_export(directory, entries):
    directory = directory.resolve(strict=True)
    observed = set()
    for path in directory.rglob("*"):
        if path.is_symlink() or path.is_junction():
            raise ValueError(f"unexpected link in export: {path}")
        if path.is_dir():
            continue
        name = path.relative_to(directory).as_posix()
        if name not in entries or not path.is_file() or _blob_id(path.read_bytes()) != entries[name][0]:
            raise ValueError(f"extra or changed file in export: {name!r}")
        observed.add(name)
    missing = entries.keys() - observed
    if missing:
        raise ValueError(f"missing export file: {min(missing)!r}")
    return len(observed)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--base", required=True, help="full excluded commit ID")
    parser.add_argument("--head", required=True, help="full included commit ID")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--export", type=Path, help="new directory outside the source checkout")
    output.add_argument("--verify-export", type=Path, help="compare an existing clean export to head")
    args = parser.parse_args(argv)
    try:
        repo = args.repo.resolve(strict=True)
        report = inventory(repo, args.base, args.head)
        directory = args.export or args.verify_export
        if directory:
            entries = _tree_files(repo, args.head)
            if args.export:
                write_export(repo, directory, entries)
            report["verified_export_files"] = verify_export(directory, entries)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 1 if report["tests"]["routing_errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
