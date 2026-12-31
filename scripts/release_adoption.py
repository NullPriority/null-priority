"""Guarded first transition from the Windows file-based supervisor.

The old operator owns drain and recovery. This entry point never signals,
kills or restarts an old process and never moves a live store or browser.
"""

from __future__ import annotations

from contextlib import closing, contextmanager
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import socket
import sqlite3
import time
from uuid import uuid4

from release_contract import check_store, identity, probe, verify
from release_slots import (
    Lease, atomic, atomic_bytes, data_path, direct, inventory, key, read, require, sha, simple, slots,
)


@contextmanager
def old_process(pid: int):
    """Hold the exact process object across the wait, independent of PID recycling."""
    require(os.name == "nt" and isinstance(pid, int) and 0 < pid < 2**32, "Windows worker required")
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    api.OpenProcess.restype = wintypes.HANDLE
    api.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    api.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    api.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    api.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = api.OpenProcess(0x100000 | 0x1000, False, pid)  # synchronize + query limited
    require(handle, "Cannot inspect the approved legacy worker")
    try:
        values = [wintypes.FILETIME() for _ in range(4)]
        require(api.GetProcessTimes(handle, *(ctypes.byref(v) for v in values)), "Worker identity unavailable")
        created = values[0].dwLowDateTime | (values[0].dwHighDateTime << 32)

        def exited():
            result = api.WaitForSingleObject(handle, 0)
            require(result in (0, 0x102), "Unknown worker status")
            if result:
                return False
            status = wintypes.DWORD()
            require(api.GetExitCodeProcess(handle, ctypes.byref(status)) and status.value == 0,
                    "Legacy worker failed to exit cleanly")
            return True

        yield created, exited
    finally:
        api.CloseHandle(handle)


def check_legacy_browser(root: Path, legacy: dict) -> dict:
    """Bind the reviewed hotfix separately from the originally packaged distribution."""
    app = slots(root)[simple(legacy["slot"])] / "app"
    files = inventory(app / "web/dist")
    require(key(files) == legacy["browser"], "Legacy browser differs from its reviewed hotfix")
    assets = {"/": files["index.html"]}
    for path in legacy["probes"]:
        require(re.fullmatch(r"/assets/[A-Za-z0-9_.-]+\.(js|css)", path), "Invalid legacy browser probe")
        assets[path] = files[path[1:]]
    require(any(p.endswith(".js") for p in assets), "Legacy browser probe missing")
    return assets


def old_package(root: Path, proof: dict, store: Path) -> dict:
    pointer = read(root / "current.json")
    old = proof["legacy"]
    package = slots(root)[simple(old["slot"])]
    seal = package / "verified-release-candidate.json"
    require(pointer.get("format") != 2 and pointer["build"] == old["build"]
            and Path(pointer["release"]) == package and Path(pointer["durable_store"]) == store
            and sha(seal) == old["receipt"], "Wrong legacy owner")
    record = read(seal)
    require(record["verified"] is True and record["source_commit"] == record["build"] == old["build"]
            and Path(record["durable_store"]) == store and record["catalog_sha256"] == proof["catalog"],
            "Incompatible legacy source or catalog")
    files = {row["path"]: row["sha256"] for row in record["file_checks"]}
    observed = inventory(package / "app")
    require(sha(package / "run-product-release.py") == files["run-product-release.py"]
            and {f"app/{k}": v for k, v in observed.items() if not k.startswith("web/dist/")}
            == {k: v for k, v in files.items() if k.startswith("app/") and not k.startswith("app/web/dist/")},
            "Unapproved legacy application change")
    return check_legacy_browser(root, old)


def quiescent(store: Path) -> None:
    """Match the old operator’s idle gates, including the pending status predicate."""
    def database(name):
        path = direct(store / (name + ".sqlite3"))
        return closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1))

    with database("server") as db:
        require(not db.execute("SELECT 1 FROM games WHERE status NOT IN ('paused','complete','aborted') "
                               "OR status IS NULL LIMIT 1").fetchone(), "Legacy matches require a safe boundary")
        require(not db.execute("SELECT 1 FROM rooms WHERE status='open' LIMIT 1").fetchone(),
                "Open legacy lobbies need a separately verified lease handoff")
    with database("deck-artwork") as db:
        active = db.execute("""
            SELECT EXISTS (SELECT 1 FROM art_deck_batches WHERE lease_until > ?1)
            OR EXISTS (SELECT 1 FROM art_recipe_runs WHERE lease_until > ?1)
            OR EXISTS (SELECT 1 FROM art_generation_progress AS p JOIN art_candidates AS c ON c.id=p.candidate
                        WHERE c.status='pending' AND p.expires_at > ?1 AND p.failure IS NULL)
        """, (time.time(),)).fetchone()[0]
        require(not active, "Wait for legacy artwork owners")


def gates(root: Path, proof: dict, digest: str) -> None:
    require(sha(root / "control/adoption.json") == digest
            and sha(root / "current.json") == sha(root / "recovery/legacy-current.json") == proof["pointer"],
            "Adoption or incumbent pointer changed")
    require(all(sha(root / name) == proof["lease_sha256"] and (root / name).stat().st_size > 0
                for name in ("maintenance.pause", "handoff-in-progress")), "Missing or foreign handoff lease")
    require(not any(os.path.lexists(root / "control" / name)
                    for name in ("pending.json", "request.json")), "Resolve earlier transition first")


def no_listener(port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as check:
        check.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        check.bind(("127.0.0.1", port))


def adoption_draft(root: Path, candidate: str, receipt: str, pid: int, port: int, asset: str) -> dict:
    """Produce a deliberately unapproved record from immutable and observed references."""
    pointer = read(root / "current.json")
    require(pointer.get("format") != 2 and 1 <= port <= 65535, "Expected a legacy listener")
    found = slots(root)
    prior = Path(pointer["release"])
    require(prior == found[simple(prior.name)], "Unknown legacy slot")
    anchor = Path(pointer["durable_store"]).parent.name
    store = data_path(root, {"anchor": anchor})
    require(store == Path(pointer["durable_store"]), "Unexpected data anchor")
    legacy = {
        "slot": prior.name, "build": pointer["build"],
        "receipt": sha(prior / "verified-release-candidate.json"),
        "browser": key(inventory(prior / "app/web/dist")), "probes": [asset],
    }
    seal = found[simple(candidate)] / "verified-release-candidate.json"
    require(sha(seal) == receipt, "Candidate receipt changed")
    record = read(seal)
    with old_process(pid) as (created, exited):
        require(not exited(), "The selected legacy worker already exited")
    draft = {
        "action": "adopt-in-place", "operator": "", "reviewer": "", "lease_sha256": "",
        "legacy_owner_verified": False, "legacy_supervisor_disabled": False,
        "pilot_verified": False, "rollback_rehearsed": False, "restore_tested": False,
        "public_host_reviewed": False, "operator_authorized": False,
        "candidate": {"slot": candidate, "build": record["build"], "receipt": receipt},
        "legacy": legacy, "pointer": sha(root / "current.json"), "pid": pid, "created": created,
        "anchor": anchor, "port": port, "settings": sha(root / "private/settings.py"),
        "identity": identity(root, {"anchor": anchor}), "storage": record["storage"],
        "catalog": record["catalog_sha256"], "precons": record["precons_sha256"],
        "compatibility": record["compatibility"],
    }
    old_package(root, draft, store)
    verify(root, draft["candidate"], draft)
    return draft


def adopt(root: Path, digest: str, worker_factory, monitor):
    control = direct(root / "control", directory=True)
    approval = control / "adoption.json"
    require(sha(approval) == digest, "Unknown adoption approval")
    proof = read(approval)
    require(proof["action"] == "adopt-in-place" and 1 <= proof["port"] <= 65535
            and proof["operator"] and proof["reviewer"] and proof["operator"] != proof["reviewer"]
            and all(proof[name] is True for name in (
                "operator_authorized", "legacy_owner_verified", "legacy_supervisor_disabled",
                "pilot_verified", "rollback_rehearsed", "restore_tested", "public_host_reviewed",
            )), "Incomplete first-transition approval")
    prior = proof["legacy"]
    candidate = proof["candidate"]
    generation = uuid4().hex
    state = {
        "format": 2, "generation": generation, "active": candidate, "rollback": None,
        "legacy_rollback": prior, "legacy_assets": prior,
        **{k: proof[k] for k in ("port", "anchor", "settings", "identity", "storage", "catalog",
                                 "precons", "compatibility")},
    }
    pid = proof["pid"]
    with Lease(control / "supervisor.lock"), Lease(root / "supervisor.lock"):
        with Lease(control / "change.lock"), old_process(pid) as (created, exited):
            gates(root, proof, digest)
            require(created == proof["created"] and not exited(), "Stale listener identity")
            package = slots(root)[simple(prior["slot"])]
            drained = package / f"drained-{pid}"
            require(not any(os.path.lexists(p) for p in
                            (drained, package / f"drain-{pid}", control / "adopting.json")),
                    "Resolve earlier legacy handoff first")
            store = data_path(root, state)
            old_assets = old_package(root, proof, store)
            probe(state["port"], prior["build"], old_assets)
            quiescent(store)
            require(prior["slot"] != candidate["slot"], "A new, separate slot is required")
            assets = verify(root, candidate, state)
            seal = slots(root)[candidate["slot"]] / "verified-release-candidate.json"
            require(read(seal)["previous_live"] == prior["build"], "Adoption predecessor changed")
            worker = worker_factory(root, state, candidate, assets)
            journal = control / "adopting.json"
            committed = False
            try:
                worker.ready()
                gates(root, proof, digest)
                probe(state["port"], prior["build"], old_assets)
                quiescent(store)
                require(not exited(), "Legacy worker disappeared before readiness")
                worker.check_ready()
                # Only the independent legacy operator can request a drain.
                atomic(journal, {"generation": generation, "approval": digest, "pid": pid,
                                 "candidate": candidate, "pointer": proof["pointer"]})
                deadline = time.monotonic() + 300
                while not exited():
                    require(time.monotonic() < deadline, "Legacy drain was not observed")
                    worker.check_ready()
                    time.sleep(.05)
                require(direct(drained).stat().st_size == 0, "No legacy drain acknowledgement")
                gates(root, proof, digest)
                no_listener(state["port"])
                with Lease(control / "writer.lock"), Lease(control / "artwork.lock"):
                    require(identity(root, state) == state["identity"] and sha(seal) == candidate["receipt"],
                            "Storage or candidate changed during standby")
                    check_store(store, state["storage"])
                    quiescent(store)
                worker.activate()
                gates(root, proof, digest)
                atomic(root / "current.json", state)
                committed = True
                worker.commit()
                atomic(control / "adopted.json", {"generation": generation, "approval": digest,
                                                   "candidate": candidate, "pointer": sha(root / "current.json")})
                journal.unlink()
            except BaseException:
                worker.abort()
                if committed:
                    require(read(root / "current.json") == state, "Pointer changed during failed adoption")
                    require(sha(root / "recovery/legacy-current.json") == proof["pointer"], "Recovery pointer drift")
                    atomic_bytes(root / "current.json", direct(root / "recovery/legacy-current.json").read_bytes())
                # Never launch the old binary from the candidate environment.
                # Retain maintenance and the journal for the trusted legacy owner.
                raise
        monitor(root, worker)
