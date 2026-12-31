"""Private local release store. One immutable app per slot, at most three slots."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from typing import Iterator


class Refused(RuntimeError):
    """No safe transition is available."""


class Contended(Refused):
    """A cooperating operator owns this lock or paused administration."""


def require(condition, reason: str) -> None:
    if not condition:
        raise Refused(reason)


def direct(path: Path, *, directory: bool = False) -> Path:
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    require(path.is_absolute() and path.resolve(strict=True) == path and kind(info.st_mode)
            and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            and (directory or info.st_nlink == 1), f"Unsafe release path: {path.name}")
    return path


def simple(name: str) -> str:
    require(isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,119}", name)
            and not name.endswith(".") and not Path(name).is_reserved(), "Unsafe slot name")
    return name


def sha(path: Path) -> str:
    with direct(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def encode(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def key(value) -> str:
    return hashlib.sha256(encode(value)).hexdigest()


def read(path: Path):
    return json.loads(direct(path).read_bytes())


def atomic(path: Path, value) -> None:
    atomic_bytes(path, encode(value))


def atomic_bytes(path: Path, payload: bytes) -> None:
    """The temporary and destination files must be on the same local volume."""
    direct(path.parent, directory=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        out.write(payload)
        out.flush()
        os.fsync(out.fileno())
    try:
        os.replace(temp, path)
        if os.name != "nt":
            descriptor = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
    finally:
        temp.unlink(missing_ok=True)


class Lease:
    """Non-inheritable kernel lock, automatically released at process exit."""

    def __init__(self, path: Path):
        direct(path.parent, directory=True)
        if os.path.lexists(path):
            direct(path)
        self.file = path.open("a+b")
        try:
            direct(path)
            self.file.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            self.file.close()
            raise Contended(f"Busy: {path.name}") from error
        except BaseException:
            self.file.close()
            raise

    def close(self) -> None:
        self.file.close()

    def __enter__(self):
        return self

    def __exit__(self, *ignored):
        self.close()


def inventory(app: Path) -> dict[str, str]:
    """Never follow redirected entries, including junctions and hard links."""
    result = {}

    def visit(path: Path) -> None:
        for child in direct(path, directory=True).iterdir():
            if child.is_dir():
                visit(child)
                continue
            name = child.relative_to(app).as_posix()
            require(not child.name.lower().endswith((".sqlite", ".sqlite3", ".db", "-wal", "-shm",
                                                    "-journal", ".env", ".key", ".pfx"))
                    and not {"server-data", "probe-data", "games", ".rewinds", ".git"} &
                    {part.lower() for part in child.relative_to(app).parts}, "Mutable files found in app")
            result[name] = sha(child)

    visit(app)
    require(len(result) == len({name.casefold() for name in result}), "Ambiguous package paths")
    return result


def slots(root: Path) -> dict[str, Path]:
    direct(root, directory=True)
    releases = direct(root / "releases", directory=True)
    found = {simple(p.name): direct(p, directory=True) for p in releases.iterdir()}
    count = sum(not retired(root, name, path) for name, path in found.items())
    require(count <= 3, "More than three slots require supervised legacy migration")
    return found


def retired(root: Path, name: str, directory: Path) -> bool:
    marker = root / "control" / f"retired-{name}.json"
    return not os.path.lexists(directory / "app") and marker.is_file() and read(marker)["slot"] == name


@contextmanager
def administration(root: Path) -> Iterator[None]:
    direct(root, directory=True)
    with Lease(root / "control" / "change.lock"):
        if any(os.path.lexists(root / name) for name in
               ("maintenance.pause", "handoff-in-progress", "control/adopting.json")):
            raise Contended("Legacy maintenance is active")
        yield


def reserve(root: Path, build: str, suffix: str = "") -> Path:
    """Allocate BEFORE exporting or copying code. An interrupted export still occupies a slot."""
    require(re.fullmatch("[0-9a-f]{40}", build), "A full commit is required")
    with administration(root):
        require(not any((root / "control").glob("retire-*.json")), "Finish interrupted retirement first")
        count = sum(not retired(root, name, path) for name, path in slots(root).items())
        require(count < 3, "Three slots occupied. Retire one inactive app first")
        target = root / "releases" / simple(build + ("-" + simple(suffix) if suffix else ""))
        target.mkdir()
        return target


def legacy_store(root: Path, owner: str) -> Path:
    old = slots(root)[simple(owner)] / "server-data"
    return direct(old, directory=True)


def data_path(root: Path, state: dict) -> Path:
    """The retired directory remains the sole data anchor until an offline migration."""
    if state.get("anchor"):
        owner = simple(state["anchor"])
        directory = slots(root)[owner]
        require(retired(root, owner, directory) and not os.path.lexists(root / "server-data"),
                "Legacy data anchor is not retired or a second store exists")
        return direct(directory / "server-data", directory=True)
    return direct(root / "server-data", directory=True)


def move_store(root: Path, owner: str, *, undo: bool = False) -> None:
    """Offline, same-volume one-time adoption. Caller holds both writer leases."""
    source = slots(root)[simple(owner)] / "server-data"
    target = root / "server-data"
    pointer = read(root / "current.json")
    if pointer.get("format") == 2:
        require(undo and pointer.get("legacy_rollback") and not pointer.get("rollback"),
                "Offline legacy undo only applies before a compatible successor")
        pointer = read(root / "recovery/legacy-current.json")
    require(Path(pointer["durable_store"]) == source, "Selected owner differs from the approved data path")
    if undo:
        source, target = target, source
    direct(source, directory=True)
    require(not os.path.lexists(target) and source.stat().st_dev == target.parent.stat().st_dev,
            "A fresh destination on the same volume is required")
    for name in ("server", "deck-artwork", "coverage-requests", "game-performance"):
        path = direct(source / f"{name}.sqlite3")
        require(all(not os.path.lexists(Path(str(path) + suffix))
                    for suffix in ("-journal", "-wal", "-shm")), "Stop writers and check journals first")
    direct(source / "games", directory=True)
    identity = source.stat()
    os.rename(source, target)
    require(os.path.samestat(identity, target.stat()), "Store identity changed")


def protected(root: Path) -> set[str]:
    pointer = read(root / "current.json")
    if pointer.get("format") != 2:
        # Legacy previous_release and launcher_pid may be stale. Require explicit,
        # independently checked references for the actual listener and its fallback.
        proof = read(root / "control/legacy.json")
        require(proof["pointer"] == sha(root / "current.json") and proof["workers_checked"] is True
                and proof["rollback_tested"] is True, "Missing legacy identity review")
        found = slots(root)
        active, rollback = proof["active"], proof["rollback"]
        require(active["slot"] != rollback["slot"] and active["build"] == pointer["build"]
                and found[active["slot"]] == Path(pointer["release"]), "Unexpected legacy listener")
        for target in (active, rollback):
            package = found[target["slot"]]
            receipt = package / "verified-release-candidate.json"
            record = read(receipt)
            require(sha(receipt) == target["receipt"] and record["verified"] is True
                    and target["build"] == record["build"] == record["source_commit"]
                    and Path(record["durable_store"]) == Path(pointer["durable_store"]),
                    "Unverified legacy rollback chain")
        return {active["slot"], rollback["slot"]}
    protected_slots = {simple(pointer["active"]["slot"])}
    if pointer.get("anchor"):
        protected_slots.add(simple(pointer["anchor"]))
    if pointer.get("rollback"):
        protected_slots.add(simple(pointer["rollback"]["slot"]))
    elif pointer.get("legacy_rollback"):
        protected_slots.add(simple(pointer["legacy_rollback"]["slot"]))
    for marker in ("pending.json", "request.json"):
        path = root / "control" / marker
        if os.path.lexists(path):
            protected_slots.add(simple(read(path)["candidate"]["slot"]))
    require(protected_slots <= slots(root).keys(), "A protected slot is missing")
    return protected_slots


def _removable(root: Path, slot: str) -> Path:
    require(slot not in protected(root), "Current, rollback and requested builds are protected")
    directory = slots(root)[simple(slot)]
    pointer = read(root / "current.json")
    if pointer.get("format") == 2:
        data_path(root, pointer)
        require(not os.path.lexists(directory / "server-data"), "Legacy durable store has not been adopted")
    else:
        require(Path(pointer["durable_store"]) == legacy_store(root, slot), "Wrong legacy anchor")
    return directory


def retirement(root: Path, slot: str, receipt_sha256: str) -> dict:
    """Describe only sealed application files. Preserve everything else by directory rename."""
    directory = _removable(root, slot)
    proof = directory / "verified-release-candidate.json"
    require(sha(proof) == receipt_sha256, "Retirement receipt mismatch")
    record = read(proof)
    require(record["verified"] is True and record["source_commit"] == record["build"]
            and re.fullmatch("[0-9a-f]{40}", record["build"]), "Unverified retirement source")
    app = directory / "app"
    require(direct(app / ".quorune-build").read_text("ascii").strip() == record["build"],
            "Wrong retirement target")
    files = inventory(app)
    expected = {row["path"][4:]: row["sha256"] for row in record["file_checks"]
                if row["path"].startswith("app/")}
    require(files == expected, "Unsealed app files. Review and preserve them before retirement")
    return {"slot": slot, "build": record["build"], "receipt": receipt_sha256,
            "pointer": sha(root / "current.json"),
            "legacy": (sha(root / "control/legacy.json") if read(root / "current.json").get("format") != 2 else None),
            "files": files, "bytes": sum((app / k).stat().st_size for k in files)}


def prune(root: Path, slot: str, receipt_sha256: str, plan_sha256: str) -> None:
    """Resume a reviewed exact-file retirement. Never recursively delete a release tree."""
    slot = simple(slot)
    with (administration(root), Lease(root / "control" / f"use-{slot}.lock"),
          Lease(root / "control" / f"render-{slot}.lock")):
        journal = root / "control" / f"retire-{slot}.json"
        destination = root / "recovery" / slot
        direct(destination.parent, directory=True)
        if os.path.lexists(journal):
            plan = read(journal)
            require(key(plan) == plan_sha256 and plan["slot"] == slot and plan["receipt"] == receipt_sha256,
                    "Different retirement in progress")
            if slot not in slots(root) and destination.is_dir():
                require(sha(destination / "verified-release-candidate.json") == receipt_sha256
                        and not os.path.lexists(destination / "app"), "Retirement destination changed")
                journal.unlink()
                return
        else:
            plan = retirement(root, slot, receipt_sha256)
            require(key(plan) == plan_sha256, "Stale retirement authorization")
            atomic(journal, plan)
        require(sha(root / "current.json") == plan["pointer"]
                and (plan["legacy"] is None or sha(root / "control/legacy.json") == plan["legacy"]),
                "Retirement context changed")
        directory = _removable(root, slot)
        require(not os.path.lexists(destination) and sha(directory / "verified-release-candidate.json")
                == receipt_sha256, "Retirement destination occupied or receipt changed")
        app = directory / "app"
        if os.path.lexists(app):
            files = inventory(app)
            require(files.items() <= plan["files"].items(), "App changed during retirement")
            for name in sorted(files):
                direct(app / name).unlink()
            for base, _, _ in os.walk(app, topdown=False):
                direct(Path(base), directory=True).rmdir()
        # Probe data, metadata, catalogs and private settings are NOT disposable binaries.
        if plan["legacy"] is not None:
            # The live server still uses this path. Only the old app has retired.
            atomic(root / "control" / f"retired-{slot}.json", {"slot": slot, "plan": plan_sha256})
        else:
            os.rename(directory, destination)
        journal.unlink()
