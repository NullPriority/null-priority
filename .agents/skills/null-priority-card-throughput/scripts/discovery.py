"""Opt-in capability evidence discovery for frozen checkouts. No execution credit."""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

ANALYZERS = ("scripts/update_capability_evidence.py", "quorune/rule_conformance.py")


class DiscoveryError(ValueError):
    """Untrusted input, stale checkout or conflicting discovery artifact."""


def _require(ok, message):
    if not ok:
        raise DiscoveryError(message)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _raw(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _regular(path):
    info = path.lstat()
    _require(stat.S_ISREG(info.st_mode) and not path.is_symlink()
             and path.resolve(strict=True) == path, f"Unsafe input {path}")
    return path


def _git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env["GIT_NO_LAZY_FETCH"] = "1"
    return subprocess.check_output(
        ["git", "--no-optional-locks", "--no-replace-objects", "-c", "core.fsmonitor=false", *args],
        cwd=root, env=env,
    )


def _fence(root, commit, tree):
    observed = _git(root, "rev-parse", "--show-toplevel", "HEAD", "HEAD^{tree}").decode().splitlines()
    _require(len(observed) == 3 and Path(observed[0]) == root and observed[1:] == [commit, tree],
             "Controller checkout, commit or tree changed")
    _require(not _git(root, "status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none"),
             "Discovery requires a clean checkout")


def _tracked(root, tree):
    names = {}
    for row in _git(root, "ls-tree", "--full-tree", "-r", "-z", tree, "--", "tests", *ANALYZERS).split(b"\0"):
        if not row:
            continue
        header, name = row.split(b"\t", 1)
        name = name.decode("utf-8")
        path = Path(name)
        if name not in ANALYZERS and not (path.parent == Path("tests") and path.match("test_*.py")):
            continue
        mode, kind, oid = header.decode("ascii").split()
        _require(mode in {"100644", "100755"} and kind == "blob" and path not in names,
                 f"Invalid or aliased tree entry {name}")
        names[path] = oid
    _require(len(names) > len(ANALYZERS) and all(Path(a) in names for a in ANALYZERS),
             "Incomplete source inventory")
    return names


def _runtime():
    _require(sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 12),
             "Discovery requires CPython 3.12")
    return {
        "python": sys.version, "platform": sys.platform, "cache_tag": sys.implementation.cache_tag,
        "magic": importlib.util.MAGIC_NUMBER.hex(), "optimize": sys.flags.optimize,
        "executable": _sha(Path(sys.executable).read_bytes()),
        "base_executable": _sha(Path(sys._base_executable).read_bytes()),
        "ast": _sha(Path(ast.__file__).read_bytes()), "utility": _sha(Path(__file__).read_bytes()),
    }


def _blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def _snapshot(root, commit, tree, *, capture=False):
    _require(root.is_absolute() and root.resolve(strict=True) == root, "Use an absolute checkout path")
    _require(all(re.fullmatch("[0-9a-f]{40}", s) for s in (commit, tree)), "Full revision IDs required")
    _fence(root, commit, tree)
    tracked = _tracked(root, tree)
    paths = [Path(a) for a in ANALYZERS]
    paths.extend(sorted(p.relative_to(root) for p in (root / "tests").glob("test_*.py")))
    _require(len(paths) == len(tracked) and set(paths) == set(tracked), "Changed test inventory")
    rows = []
    sources = {}
    for path in paths:
        data = _regular(root / path).read_bytes()
        oid = tracked[path]
        _require(_blob(data) == oid or _blob(data.replace(b"\r\n", b"\n")) == oid,
                 f"Bytes differ from the approved tree: {path}")
        rows.append([path.as_posix(), oid, _sha(data)])
        if capture and path.parent == Path("tests"):
            sources[path.name] = data
    return {"version": 1, "commit": commit, "tree": tree, "runtime": _runtime(), "sources": rows}, sources


def _artifact(root, path):
    path = Path(path)
    _require(path.is_absolute() and path.parent.resolve(strict=True) == path.parent
             and not path.is_relative_to(root) and path.parent.is_dir(),
             "Supply an absolute private artifact path outside the checkout")
    return path


def _discover(root, frozen):
    """Call the canonical owner in a clean producer, never import a test module."""
    _require(sys.flags.isolated and sys.dont_write_bytecode and
             not any(k == "scripts" or k == "quorune" or k.startswith(("scripts.", "quorune."))
                     for k in sys.modules), "Use a fresh isolated discovery producer with -I -B")
    old = sys.path[:]
    prefix = sys.pycache_prefix
    try:
        sys.path.insert(0, str(root))
        # Ignore any existing checkout bytecode, even if its timestamp looks fresh.
        sys.pycache_prefix = str(frozen / "empty-pyc")
        from scripts import update_capability_evidence as owner
        from quorune import rule_conformance as parser
        _require(Path(owner.__file__).resolve() == root / ANALYZERS[0]
                 and Path(parser.__file__).resolve() == root / ANALYZERS[1]
                 and owner.static_test_identities is parser.static_test_identities,
                 "Foreign discovery owner")
        return owner.discover_tests(frozen)
    finally:
        sys.pycache_prefix = prefix
        sys.path[:] = old


def _rows(entries):
    result = {}
    _require(isinstance(entries, list) and entries, "Malformed or empty discovery result")
    for row in entries:
        _require(isinstance(row, list) and len(row) == 2, "Malformed discovery row")
        name, full = row
        _require(isinstance(name, str) and name.startswith("test_") and name.isidentifier()
                 and name not in result and isinstance(full, str) and full.startswith("tests.")
                 and full.endswith("." + name), "Invalid or duplicate test identity")
        result[name] = full
    return result


def _unchanged(root, commit, tree, key):
    after, _ = _snapshot(root, commit, tree)
    _require(key == after, "Source or analyzer changed during discovery")
    _fence(root, commit, tree)


def prepare(root, *, commit, tree, artifact):
    """Publish once to an unused path. The controller independently pins the result."""
    root = Path(root)
    dest = _artifact(root, artifact)
    _require(not os.path.lexists(dest), "Refusing to replace an existing artifact")
    key, sources = _snapshot(root, commit, tree, capture=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as scratch:
        frozen = Path(scratch)
        (frozen / "tests").mkdir()
        for name, body in sources.items():
            (frozen / "tests" / name).write_bytes(body)
        result = _discover(root, frozen)
        entries = [[k, v] for k, v in result.items()]
        _rows(entries)
        # The source material consumed by the owner must also remain identical.
        observed = sorted((frozen / "tests").glob("test_*.py"))
        _require([p.name for p in observed] == list(sources)
                 and all(_regular(p).read_bytes() == sources[p.name] for p in observed),
                 "Private snapshot changed")
        payload = _raw({"key": key, "entries": entries})
        temp = frozen / "output"
        with temp.open("xb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        _unchanged(root, commit, tree, key)
        # A same-filesystem hard link publishes the complete bytes without replacement.
        _require(_regular(temp).read_bytes() == payload, "Staged artifact changed")
        os.link(temp, dest)
    digest = _sha(payload)
    _require(_sha(_regular(dest).read_bytes()) == digest, "Published bytes changed")
    return {"path": str(dest), "sha256": digest, "key": _sha(_raw(key)),
            "count": len(entries), "ordered_sha256": _sha(_raw(entries))}


def verified_tests(root, *, commit, tree, artifact, sha256):
    """Return a new ordered map. Missing, corrupt or stale input always stops the reader."""
    root = Path(root)
    _require(isinstance(sha256, str) and re.fullmatch("[0-9a-f]{64}", sha256), "Missing controller digest")
    path = _regular(_artifact(root, artifact))
    _require(path.stat().st_nlink == 1, "Aliased artifact")
    data = path.read_bytes()
    _require(_sha(data) == sha256, "Artifact digest mismatch")
    payload = json.loads(data)
    _require(type(payload) is dict and set(payload) == {"key", "entries"}
             and _raw(payload) == data, "Malformed discovery artifact")
    key, _ = _snapshot(root, commit, tree)
    _require(_raw(payload["key"]) == _raw(key), "Stale discovery snapshot")
    result = _rows(payload["entries"])
    _unchanged(root, commit, tree, key)
    _require(_sha(_regular(path).read_bytes()) == sha256 and path.stat().st_nlink == 1,
             "Artifact changed during verification")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "check"))
    for name in ("root", "commit", "tree", "artifact"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--sha256")
    args = vars(parser.parse_args(argv))
    action = args.pop("action")
    if action == "prepare":
        if args.pop("sha256") is not None:
            parser.error("prepare requires a new destination")
        receipt = prepare(**args)
    else:
        if not args["sha256"]:
            parser.error("check requires the controller's --sha256")
        result = verified_tests(**args)
        receipt = {"count": len(result), "sha256": args["sha256"],
                   "ordered_sha256": _sha(_raw(list(result.items())))}
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
