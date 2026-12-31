"""Read pinned Git facts for one hub pass. No branch, worktree, or acceptance state."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


def _oid(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{40}", value):
        raise ValueError(f"expected a full commit ID, got {value!r}")
    return value


def _git(root, *args, data=b"", ancestry=False):
    process = subprocess.run(
        ["git", "--no-optional-locks", "--no-replace-objects", "-c", "core.commitGraph=false", *args],
        cwd=root, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
    )
    if ancestry and process.returncode in (0, 1):
        return process.returncode == 0
    process.check_returncode()
    return process.stdout


def _lines(ids):
    return "".join(oid + "\n" for oid in ids).encode("ascii")


class _History:
    """Use commit edges only. Resolve incomplete walks against Git itself."""

    def __init__(self, root, target, ids):
        self.root = root
        shallow, grafts = _git(root, "rev-parse", "--is-shallow-repository", "--git-path",
                               "info/grafts").rstrip(b"\n").split(b"\n", 1)
        if shallow != b"false" or os.environ.get("GIT_GRAFT_FILE") or (root / os.fsdecode(grafts)).exists():
            raise ValueError("a complete, ungrafted Git history is required")
        # Reject missing objects and tags even for candidates outside the chosen ancestry.
        checked = _git(root, "cat-file", "--batch-check=%(objectname) %(objecttype)", data=_lines(ids))
        if checked != _lines([f"{oid} commit" for oid in ids]):
            raise ValueError("a pinned object is absent or not a commit")
        lines = _git(root, "rev-list", "--parents", "--max-count=8192", target, "--")
        self.parents = {}
        for row in lines.decode("ascii").splitlines():
            oid, *parents = map(_oid, row.split())
            self.parents[oid] = parents
        if target not in self.parents:
            raise ValueError("missing target in history")
        self.complete = all(p in self.parents for value in self.parents.values() for p in value)
        self.target = target

    def ancestor(self, first, last):
        if last == self.target and self.complete:
            return first in self.parents
        pending, visited = [last], set()
        boundary = False
        while pending:
            node = pending.pop()
            if node == first:
                return True
            if node not in visited:
                visited.add(node)
                boundary |= node not in self.parents
                pending.extend(self.parents.get(node, ()))
        return boundary and _git(self.root, "merge-base", "--is-ancestor", first, last, ancestry=True)


@dataclass(frozen=True)
class Commit:
    oid: str
    parent: str
    tree: str
    paths: tuple[str, ...]
    patch_sha256: str

    def verify(self, *, parent, tree, paths, patch_sha256):
        if (self.parent, self.tree, self.patch_sha256) != (parent, tree, patch_sha256):
            raise ValueError(f"wrong parent, tree or binary delta for {self.oid}")
        if not isinstance(paths, (list, tuple)) or sorted(paths) != sorted(self.paths):
            raise ValueError(f"wrong changed paths for {self.oid}")
        return self


def _changes(root, ids):
    """Keep path encoding independent from patch bytes. Reject lost or ambiguous records."""
    cmd = ("diff-tree", "--stdin", "-r", "--always", "--no-renames", "--no-color")
    data = _lines(ids)
    names = _git(root, *cmd, "--name-only", "-z", "--format=tformat:%x00%H %T %P", data=data)
    raw = _git(root, *cmd, "-p", "--binary", "--no-ext-diff", "--no-textconv",
               "--format=tformat:%x00%H%x00", data=data)
    # A path cannot contain NUL. A forced-text diff could contain a marker. Check
    # both the record count and every ID before accepting any of the streamed data.
    parts = re.split(rb"\x00([0-9a-f]{40})\x00\n", raw)
    if not names.startswith(b"\0") or not names.endswith(b"\0") or parts[0]:
        raise ValueError("malformed Git output")
    records = names[1:-1].split(b"\0\0")
    if len(parts) != 2 * len(ids) + 1 or len(records) != len(ids):
        raise ValueError("incomplete or ambiguous Git output")
    for n, (expected, record) in enumerate(zip(ids, records)):
        header, sep, path_bytes = record.partition(b"\0\n")
        fields = header.decode("ascii").split()
        if len(fields) != 3:
            raise ValueError(f"expected one parent for {expected}")
        oid, tree, parent = map(_oid, fields)
        tag, delta = parts[2 * n + 1:2 * n + 3]
        if oid != expected or tag != oid.encode("ascii"):
            raise ValueError("Git commit sequence mismatch")
        if bool(sep) != bool(delta) or (delta and not delta.startswith(b"\ndiff --git ")):
            raise ValueError(f"inconsistent path and patch streams for {oid}")
        paths = tuple(path_bytes.decode().split("\0")) if sep else ()
        yield Commit(oid, parent, tree, paths, hashlib.sha256(delta[1:]).hexdigest())


class GitFacts:
    """Pinned facts only. Leave link uniqueness, composition and write policy to the hub."""

    def __init__(self, root, base, target, originals, integrations):
        self.target = _oid(target)
        originals = {_oid(oid) for oid in originals}
        linked = {_oid(row["commit"]) for row in integrations if row["pinned_input"] in originals}
        self.ids = frozenset(originals | linked | {_oid(base), self.target})
        self._history = _History(Path(root), self.target, sorted(self.ids))
        if not self.ancestor(base, self.target):
            raise ValueError("base is not an ancestor of target")
        selected = sorted(originals | {oid for oid in linked if self.ancestor(oid, self.target)})
        self._facts = {}
        for i in range(0, len(selected), 128):
            for row in _changes(self._history.root, selected[i:i + 128]):
                self._facts[row.oid] = row

    def ancestor(self, first, last):
        if first not in self.ids or last not in self.ids:
            raise ValueError("ancestry query outside the pinned set")
        return self._history.ancestor(first, last)

    def submission(self, row):
        return self._facts[row["commit"]].verify(
            parent=row["base"], tree=row["tree"], paths=row["files"], patch_sha256=row["patch_sha256"],
        )

    def integration(self, row):
        if not self.ancestor(row["commit"], self.target):
            raise ValueError("integration is not an ancestor of target")
        return self._facts[row["commit"]].verify(
            parent=row["base"], tree=row["tree"], paths=row["paths"], patch_sha256=row["diff_sha256"],
        )
