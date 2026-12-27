"""Private Windows release controller. Never builds code or migrates a live database."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from release_contract import browser_only, check_store, identity, probe, storage_contract, verify
from release_slots import (
    Contended, Lease, Refused, administration, data_path, atomic, direct, key, move_store, prune, read, require,
    reserve, retirement, sha, simple, slots,
)


def load(root: Path) -> dict:
    state = read(root / "current.json")
    require(state["format"] == 2 and 1 <= state["port"] <= 65535, "Wrong pointer format")
    require(state["active"]["slot"] in slots(root), "Missing active package")
    return state


def replace(root: Path, expected: dict, candidate: dict) -> dict:
    require(load(root) == expected, "Stale active pointer")
    state = {**expected, "active": candidate, "rollback": expected["active"], "generation": uuid4().hex}
    state.pop("legacy_assets", None)
    atomic(root / "current.json", state)
    return state


class Worker:
    def __init__(self, root: Path, state: dict, candidate: dict, assets: dict):
        self.root, self.state, self.candidate, self.assets = root, state, candidate, assets
        self.run = root / "control" / uuid4().hex
        self.run.mkdir()
        prior = (state.get("rollback") or state.get("legacy_assets")) if candidate == state["active"] else state["active"]
        if prior:
            atomic(self.run / "browser.json", {"id": uuid4().hex, "slots": [candidate["slot"], prior["slot"]]})
        atomic(self.run / "worker.json", {
            "candidate": candidate, "anchor": state.get("anchor"), **{k: state[k] for k in ("storage", "settings", "catalog", "precons", "port")},
        })
        app = root / "releases" / simple(candidate["slot"]) / "app"
        command = [
            str(app / ".venv/Scripts/python.exe"), "-I", "-B", "-X", f"pycache_prefix={self.run / 'cache'}",
            str(HERE / "release_worker.py"), str(root), self.run.name,
        ]
        self.child = subprocess.Popen(command, cwd=app, stdin=subprocess.PIPE)

    def wait(self, name: str, timeout: float) -> None:
        deadline = monotonic() + timeout
        while True:
            if (self.run / name).is_file():
                return
            require(self.child.poll() is None, "Worker exited before " + name)
            require(monotonic() < deadline, "Timed out awaiting " + name)
            sleep(.05)

    def ready(self):
        self.wait("ready", 120)

    def check_ready(self):
        require(self.child.poll() is None and (self.run / "ready").is_file(), "Lost prewarmed worker")

    def probe(self):
        require(self.child.poll() is None, "Exited worker")
        probe(self.state["port"], self.candidate["build"], self.assets)
        require(self.child.poll() is None, "Worker exited during probe")

    def refresh(self, candidate, assets, prior):
        identifier = uuid4().hex
        atomic(self.run / "browser.json", {"id": identifier, "slots": [candidate["slot"], prior["slot"]]})
        self.wait("browser-" + identifier, 5)
        probe(self.state["port"], candidate["build"], assets)
        self.candidate, self.assets = candidate, assets

    def drain(self):
        (self.run / "busy").unlink(missing_ok=True)
        atomic(self.run / "drain", True)
        deadline = monotonic() + 90
        while not (self.run / "drained").is_file():
            if (self.run / "busy").is_file():
                return False
            require(self.child.poll() is None and monotonic() < deadline, "Unconfirmed gameplay shutdown")
            sleep(.05)
        return True

    def activate(self):
        require(self.child.poll() is None, "Lost standby")
        atomic(self.run / "activate", True)
        self.wait("listening", 30)
        self.probe()
        require(identity(self.root, self.state) == self.state["identity"], "Data identity changed")
        check_store(data_path(self.root, self.state), self.state["storage"])

    def commit(self):
        atomic(self.run / "commit", True)
        self.wait("serving", 5)

    def abort(self):
        atomic(self.run / "abort", True)
        self.child.stdin.close()
        if not (self.run / "activate").exists():
            self.child.wait(timeout=15)
        elif not (self.run / "drained").exists():
            deadline = monotonic() + 90
            while self.child.poll() is None and not (self.run / "drained").exists():
                require(monotonic() < deadline, "Unable to confirm candidate exit")
                sleep(.05)


def boot(root: Path) -> Worker:
    """On supervisor loss the last atomic pointer wins, before or after a commit."""
    state = load(root)
    pending = root / "control/pending.json"
    if pending.exists():
        saved = read(pending)
        require(saved["previous"] == key(state) or (
            saved["candidate"] == state["active"] and saved["old"] == state["rollback"]
        ), "Ambiguous interrupted transition")
    assets = verify(root, state["active"], state)
    if state.get("rollback"):
        verify(root, state["rollback"], state)
    elif state.get("legacy_assets"):
        from release_adoption import check_legacy_browser
        check_legacy_browser(root, state["legacy_assets"])
    with Lease(root / "control/writer.lock"):
        pass
    worker = Worker(root, state, state["active"], assets)
    try:
        worker.ready()
        worker.activate()
        worker.commit()
    except BaseException:
        worker.abort()
        raise
    if pending.exists():
        atomic(root / "control/recovery.json", {"active": state["active"], "interrupted": read(pending)})
        pending.unlink()
        (root / "control/request.json").unlink(missing_ok=True)
    return worker


def transition(root: Path, incumbent: Worker, request: dict) -> tuple[Worker, str]:
    """Prepare while the old app serves. Swap the pointer once, after the new listener proves itself."""
    state = load(root)
    target = request["candidate"]
    require(key(state) == request["previous"] and state["active"] == incumbent.candidate,
            "Unexpected predecessor")
    if target == state["active"]:
        incumbent.probe()
        return incumbent, "unchanged"
    require(target["slot"] != state["active"]["slot"], "A slot is immutable")
    assets = verify(root, target, state)
    old_assets = verify(root, state["active"], state)
    record = read(root / "releases" / target["slot"] / "verified-release-candidate.json")
    require(target == state.get("rollback") or record["previous_live"] == state["active"]["build"],
            "Approval names a different predecessor")
    pending = root / "control/pending.json"
    require(not pending.exists(), "Recover pending transition first")
    if browser_only(root, state["active"], target):
        incumbent.probe()
        atomic(pending, {**request, "old": state["active"]})
        try:
            incumbent.refresh(target, assets, state["active"])
            replace(root, state, target)
        except Exception:
            require(load(root) == state, "Inspect interrupted browser pointer")
            incumbent.refresh(state["active"], old_assets, state["active"])
            pending.unlink()
            return incumbent, "rolled-back"
        pending.unlink()
        return incumbent, "browser-refreshed"
    standby = Worker(root, state, target, assets)
    fallback = None
    try:
        # Rerun pilot checks and imports in both fresh interpreters while gameplay continues.
        fallback = Worker(root, state, state["active"], old_assets)
        standby.ready()
        fallback.ready()
        incumbent.probe()
        standby.check_ready()
        fallback.check_ready()
        require(load(root) == state, "Pointer changed during preparation")
        check_store(data_path(root, state), state["storage"])
        atomic(pending, {**request, "old": state["active"]})
        if not incumbent.drain():
            pending.unlink()
            return incumbent, "busy"
        committed = None
        try:
            standby.activate()
            committed = replace(root, state, target)
            standby.commit()
        except Exception:
            standby.abort()
            standby = None
            if committed is not None:
                require(load(root) == committed, "Pointer changed during failed admission")
                atomic(root / "current.json", state)
            # A failed fsync after replace must not accidentally launch the previous build.
            require(load(root) == state, "Inspect committed pointer before recovery")
            with Lease(root / "control/writer.lock"):
                pass
            fallback.activate()
            fallback.commit()
            running, fallback = fallback, None
            pending.unlink()
            return running, "rolled-back"
        running, standby = standby, None
        pending.unlink()
        return running, "promoted"
    finally:
        if standby is not None:
            standby.abort()
        if fallback is not None:
            fallback.abort()


def supervise(root: Path) -> None:
    control = root / "control"
    with Lease(root / "supervisor.lock"), Lease(control / "supervisor.lock"):
        with administration(root):
            active = boot(root)
        monitor(root, active)


def monitor(root: Path, active: Worker) -> None:
    control = root / "control"
    try:
        while active.child.poll() is None:
            request = control / "request.json"
            if not request.exists():
                sleep(.2)
                continue
            with ExitStack() as guard:
                try:
                    guard.enter_context(administration(root))
                except Contended:
                    # Another operator or a maintenance pause never stops the listener.
                    sleep(.2)
                    continue
                started = monotonic()
                try:
                    active, result = transition(root, active, read(request))
                except Exception as error:
                    if (control / "pending.json").exists():
                        raise  # Ambiguous ownership. Let the recovery path inspect the journal.
                    active.probe()
                    result = "refused-" + type(error).__name__
                atomic(control / "result.json", {"status": result, "request": key(read(request)),
                                                 "active": active.candidate, "seconds": monotonic() - started})
                request.unlink()
        raise Refused("Worker exited. Verify the retained pointer and restart the supervisor")
    finally:
        active.child.stdin.close()


def submit(root: Path, candidate: dict | None, previous: str) -> str:
    with administration(root):
        state = load(root)
        require(state["active"]["build"] == previous, "Wrong predecessor")
        if candidate is None:
            candidate = state.get("rollback")
        require(candidate and simple(candidate["slot"]) in slots(root), "Missing candidate or rollback")
        control = root / "control"
        request = {"candidate": candidate, "previous": key(state), "id": uuid4().hex}
        require(not any(control.glob("retire-*.json")), "Finish interrupted retirement first")
        require(not any((control / p).exists() for p in ("request.json", "pending.json")),
                "Unfinished transition")
        atomic(control / "request.json", request)
        return key(request)


def activate_initial(root: Path, approval: dict) -> None:
    """Convert the pointer once under the offline adoption locks."""
    old = read(root / "current.json")
    prior = read(root / "control/legacy.json")["active"]
    candidate = approval["candidate"]
    require(old.get("format") != 2 and prior["build"] == old["build"]
            and Path(old["release"]) == slots(root)[prior["slot"]]
            and sha(slots(root)[prior["slot"]] / "verified-release-candidate.json") == prior["receipt"],
            "Wrong migration predecessor")
    state = {
        "format": 2, "port": approval["port"], "generation": uuid4().hex,
        "active": candidate, "rollback": None, "legacy_rollback": prior,
        "identity": identity(root),
        **{field: approval[field] for field in ("settings", "storage", "catalog", "precons", "compatibility")},
    }
    verify(root, candidate, state)
    record = read(root / "releases" / candidate["slot"] / "verified-release-candidate.json")
    require(record["previous_live"] == old["build"], "Wrong initial approval")
    require(sha(root / "recovery/legacy-current.json") == approval["pointer"],
            "Keep a byte-exact copy of the previous pointer")
    atomic(root / "current.json", state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("adopt-in-place").add_argument("approval")
    draft = commands.add_parser("adoption-plan")
    draft.add_argument("slot")
    draft.add_argument("receipt")
    draft.add_argument("pid", type=int)
    draft.add_argument("port", type=int)
    draft.add_argument("legacy_asset")
    commands.add_parser("legacy-contract").add_argument("anchor")
    for command in ("serve", "status", "contract"):
        commands.add_parser(command)
    allocation = commands.add_parser("reserve")
    allocation.add_argument("build")
    allocation.add_argument("--suffix", default="")
    for command in ("retirement", "prune", "promote", "rollback"):
        sub = commands.add_parser(command)
        if command != "rollback":
            sub.add_argument("slot")
            sub.add_argument("receipt")
        if command == "prune":
            sub.add_argument("plan")
        if command == "promote":
            sub.add_argument("build")
        if command in ("promote", "rollback"):
            sub.add_argument("previous")
    for command in ("adopt-store", "undo-adoption", "select-initial"):
        sub = commands.add_parser(command)
        sub.add_argument("owner")
        sub.add_argument("offline_approval_sha256")
    args = parser.parse_args()
    root = direct(args.root, directory=True)
    command = args.command
    if command == "serve":
        supervise(root)
    elif command == "adoption-plan":
        from release_adoption import adoption_draft
        print(json.dumps(adoption_draft(root, args.slot, args.receipt, args.pid, args.port, args.legacy_asset)))
    elif command == "adopt-in-place":
        from release_adoption import adopt
        adopt(root, args.approval, Worker, monitor)
    elif command == "legacy-contract":
        state = {"anchor": simple(args.anchor)}
        print(json.dumps({"storage": storage_contract(data_path(root, state)), "identity": identity(root, state)}))
    elif command == "status":
        print(json.dumps({"slots": list(slots(root)), "pointer": read(root / "current.json")}))
    elif command == "contract":
        state = read(root / "current.json")
        print(json.dumps({"storage": storage_contract(data_path(root, state)), "identity": identity(root, state)}))
    elif command == "reserve":
        print(reserve(root, args.build, args.suffix))
    elif command == "retirement":
        plan = retirement(root, args.slot, args.receipt)
        print(json.dumps({**plan, "files": len(plan["files"]), "plan": key(plan)}))
    elif command == "prune":
        prune(root, args.slot, args.receipt, args.plan)
    elif command in ("promote", "rollback"):
        target = ({"slot": args.slot, "receipt": args.receipt, "build": args.build}
                  if command == "promote" else None)
        print(submit(root, target, args.previous))
    else:
        # One-time migration, only after a separate operator has disabled the old supervisor.
        with ExitStack() as stack:
            for path in (root / "supervisor.lock", root / "control/supervisor.lock", root / "control/change.lock",
                         root / "control/writer.lock", root / "control/artwork.lock"):
                stack.enter_context(Lease(path))
            approval = root / "control/maintenance.json"
            require(sha(approval) == args.offline_approval_sha256 and (root / "maintenance.pause").is_file()
                    and not (root / "handoff-in-progress").exists(), "Missing offline authorization")
            proof = read(approval)
            require(proof["action"] == command and proof["owner"] == args.owner
                    and proof["pointer"] == sha(root / "current.json")
                    and proof["workers_stopped"] is True and proof["restore_tested"] is True,
                    "Unverified maintenance window")
            if command == "select-initial":
                activate_initial(root, proof)
            else:
                move_store(root, args.owner, undo=command == "undo-adoption")


if __name__ == "__main__":
    main()
