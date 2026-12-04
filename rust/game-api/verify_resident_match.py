"""Verify a PyO3 match keeps authority across commands and reloads."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from hashlib import sha256
from http.cookies import SimpleCookie
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier

GAME = "test-priority-1"


def stable(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def write(path, value):
    path.write_bytes(stable(value))


def load(path):
    spec = importlib.util.spec_from_file_location("_null_priority_resident", path)
    if spec is None or spec.loader is None:
        raise ImportError("Cannot load the resident-match extension")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def seed(directory, *, external_opportunities=False, legacy_opportunities=False, trace_level="debug", game_id=GAME):
    directory.mkdir()
    semantics = {"schema_version": 1, "runtime_handler_compatibility_enabled": False,
                 "programs": {}, "card_programs": {}}
    fingerprint = sha256(stable({"schema_version":1, "programs": {}})).hexdigest()
    decision = {"decision_id":"D1","kind":"priority","role":"pilot","actors":["A"],
                "allowed_actions":["pass"],"payload_by_actor":{"A":{"legal":{
                    "actions":[{"id":"pass","action":"pass","label":"Pass priority"}]}}},
                "created_revision":0,"simultaneous":False,"responses":{},"continuation":{}}
    state = {
        "game_id":game_id,"revision":0,"event_sequence":0,"opportunity_sequence":0,"turn_sequence":1,
        "turn_order":["A","B"],"active_player":"A","players":{seat:{"in_game":True,"stats":{}} for seat in ("A","B")},
        "phase":"precombat_main","step":"main","phase_index":3,"priority_epoch":1,"priority_player":"A",
        "priority_passes":[],"config":{"auto_pass_empty_priority":False,"trace_level":trace_level},
        "cards":{},"stack":[],"events":[],"capabilities":{},"game_over":False,"started":True,
        "ref_counters":{"decision":1},"combat":{},"pending_decision":decision,
    }
    checkpoint_format = {}
    if external_opportunities or legacy_opportunities:
        # A historical field sorted before the opportunity member participates in its prefix.
        state["_retained_compatibility"] = {"value": "é"}
        rows = [{"sequence": 1, "seat": "A", "kind": "historical"}] if legacy_opportunities else []
        state["opportunity_sequence"] = len(rows)
        state_hash = sha256(stable({**state, "action_opportunities": rows})).hexdigest()
        if legacy_opportunities:
            state["action_opportunities"] = rows
            (directory / "opportunities.jsonl").write_bytes(stable(rows[0]) + b"\n")
        else:
            checkpoint_format["opportunity_journal_rows"] = 0
    else:
        state_hash = sha256(stable(state)).hexdigest()
    write(directory / "semantics.json", semantics)
    write(directory / "manifest.json", {"game_id": game_id, "schema_version":3, "status":"created",
                                       "final_state_hash":state_hash, "semantics_fingerprint":fingerprint})
    write(directory / "checkpoint.json", {"schema_version":3,"kind":"authoritative-checkpoint",
                                          "state_hash":state_hash,"state":state, **checkpoint_format})


def response(result, expected_status=200):
    status, wire = result
    payload = json.loads(wire)
    if status != expected_status:
        raise ValueError(f"Unexpected resident response {status}: {payload.get('detail', 'no detail')}")
    return payload


def tokens(fixture):
    headers = fixture["passed"]
    cookies = SimpleCookie()
    cookies.load(dict(headers["legacy"])["Cookie"])
    guest = cookies[f"commander_guest_{fixture['namespace']}"].value
    linked = dict(headers["B"])["Authorization"].removeprefix("Bearer ")
    return {"A": guest, "B": linked}


def python_writer_probe(root, expected):
    code = """
import sys
from quorune.persistence import DirectoryGamePersistence, GameWriterBusy

try:
    with DirectoryGamePersistence(sys.argv[1]).acquire_writer(sys.argv[2]):
        print('acquired')
except GameWriterBusy:
    print('busy')
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", code, str(root), GAME],
        cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=40,
    )
    assert result.returncode == 0 and result.stdout.strip() == expected, (result.stdout, result.stderr)


def verify(extension, auth_path, output, external_opportunities=False, legacy_opportunities=False):
    module = load(extension)
    auth = json.loads(auth_path.read_bytes())
    credentials = tokens(auth)
    with TemporaryDirectory(prefix="resident-", dir=output) as scratch, ExitStack() as opened:
        root = Path(scratch)
        control = root / "control.sqlite3"
        shutil.copyfile(auth_path.parent / auth["database"], control)
        directory = root / GAME
        seed(directory, external_opportunities=external_opportunities,
             legacy_opportunities=legacy_opportunities)
        uses_external_history = external_opportunities or legacy_opportunities
        owner = module.ResidentMatch(root, GAME, control)
        opened.callback(owner.close)
        python_writer_probe(root, "busy")
        try:
            module.ResidentMatch(root, GAME, control)
            raise AssertionError("A competing native writer opened the same match")
        except RuntimeError:
            pass
        requests = []
        receipts = []
        input_bytes = output_bytes = 0
        for revision, actor in enumerate(("A", "B", "A")):
            token = credentials[actor]
            other = credentials["B" if actor == "A" else "A"]
            task = response(owner.priority_view(token))
            assert response(owner.priority_view(other))["decision"] is None
            assert task["state_revision"] == revision
            decision = task["decision"]
            wire = stable({"protocol_version":"3.0","game_id":GAME,"command_id":f"resident-pass-{revision}",
                "decision_id":decision["decision_id"],"expected_view_revision":revision,"capability":decision["capability"],
                "action_id":"pass","choices":{}})
            if revision == 0:
                unauthorized = response(owner.command(other, wire))["receipt"]
                assert unauthorized["code"] == "unauthorized_capability"
                assert response(owner.priority_view(token)) == task
            if revision == 1:
                if uses_external_history:
                    paths = [directory / name for name in (
                        "checkpoint.json", "manifest.json", "commands.jsonl", "decisions.jsonl",
                        "events.jsonl", "opportunities.jsonl",
                    )]
                    history = paths[-1]
                    original = history.read_bytes()
                    altered = original.replace(b'"seat":"B"', b'"seat":"A"', 1)
                    assert altered != original and len(altered) == len(original)
                    history.write_bytes(altered)
                    try:
                        before = [path.read_bytes() for path in paths]
                        response(owner.command(token, wire), 503)
                        assert before == [path.read_bytes() for path in paths]
                        assert response(owner.priority_view(token)) == task
                    finally:
                        history.write_bytes(original)
                start = Barrier(4, timeout=10)

                def retry(_):
                    start.wait()
                    return owner.command(token, wire)

                with ThreadPoolExecutor(max_workers=4) as pool:
                    results = list(pool.map(retry, range(4)))
                accepted = [(result, response(result)["receipt"]) for result in results]
                commits = [(result, item) for result, item in accepted if not item["replayed"]]
                assert len(commits) == 1
                result, receipt = commits[0]
                assert all(item == {**receipt, "replayed": item["replayed"]} for _, item in accepted)
            else:
                result = owner.command(token, wire)
                receipt = response(result)["receipt"]
            input_bytes += len(wire)
            output_bytes += len(result[1])
            assert receipt["ok"] and receipt["state_revision"] == revision + 1 and not receipt["replayed"]
            requests.append((token, wire))
            receipts.append(receipt)
        assert [row["event_ids"] for row in receipts] == [[1,2],[3,4,5],[6,7]]
        checkpoint = json.loads((directory / "checkpoint.json").read_bytes())
        assert checkpoint["state"]["step"] == "beginning_combat"
        assert checkpoint["state"]["combat"]["damage_sequence_id"] == "CD1"
        assert checkpoint["state"]["capabilities"] == {}
        assert checkpoint["state"]["revision"] == 3
        if uses_external_history:
            from quorune.record_checkpoint import authoritative_state_hash

            opportunities = [json.loads(line) for line in (directory / "opportunities.jsonl").read_bytes().splitlines()]
            assert len(opportunities) == checkpoint["opportunity_journal_rows"]
            assert "action_opportunities" not in checkpoint["state"]
            state = {**checkpoint["state"], "action_opportunities": opportunities}
            assert authoritative_state_hash(state) == checkpoint["state_hash"]
        rows = [json.loads(line) for line in (directory / "commands.jsonl").read_bytes().splitlines()]
        assert [row["client_receipt"] for row in rows] == receipts
        assert rows[-1]["after_state_hash"] == checkpoint["state_hash"]
        replay = response(owner.command(*requests[1]))["receipt"]
        assert replay == {**receipts[1], "replayed": True}
        owner.close()
        response(owner.priority_view(credentials["A"]), 503)
        python_writer_probe(root, "acquired")

        # The child holds the normal Python server lease and invokes the
        # extension in the same process. Both ownership directions must agree.
        child = """
import runpy
import sys
from pathlib import Path
from quorune.persistence import DirectoryGamePersistence

fixture = runpy.run_path(sys.argv[1])
root, extension, control = map(Path, sys.argv[2:])
game = fixture['GAME']
with DirectoryGamePersistence(root).acquire_writer(game):
    try:
        fixture['load'](extension).ResidentMatch(root, game, control)
    except RuntimeError:
        pass
    else:
        raise AssertionError('The Rust writer opened a Python-owned game')
"""
        subprocess.run(
            [sys.executable, "-B", "-c", child, str(Path(__file__).resolve()),
             str(root), str(extension.resolve()), str(control)],
            cwd=Path(__file__).resolve().parents[2], check=True, timeout=40,
        )
        owner = module.ResidentMatch(root, GAME, control)
        opened.callback(owner.close)
        assert response(owner.command(*requests[0]))["receipt"] == {**receipts[0], "replayed": True}
        assert response(owner.priority_view(credentials["B"]))["state_revision"] == 3
        owner.close()
        assert (root / ".writer-locks" / f"{GAME}.lock").is_file()
        return {"committed_revisions": [1,2,3], "checkpoint_sha256": sha256((directory/"checkpoint.json").read_bytes()).hexdigest(),
                "native_owner_exclusive": True, "cross_seat_capability_denied": True, "reopen_receipt_verified": True,
                "python_rust_writer_exclusion": True, "python_writer_separate_process": True,
                "external_opportunities": uses_external_history,
                "legacy_inline_checkpoint_promoted": legacy_opportunities,
                "same_length_history_corruption_rolled_back": uses_external_history,
                "python_canonical_state_hash_verified": uses_external_history,
                "combat_entry_verified": True, "state_snapshots_passed_from_python":0,
                "simultaneous_duplicate_requests": 4, "commits_for_duplicate_requests": 1,
                "committed_request_bytes": input_bytes, "committed_response_bytes": output_bytes,
                "final_checkpoint_bytes": (directory / "checkpoint.json").stat().st_size}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extension", type=Path, required=True)
    parser.add_argument("--auth", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    layout = parser.add_mutually_exclusive_group()
    layout.add_argument("--external-opportunities", action="store_true")
    layout.add_argument("--legacy-opportunities", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    result = verify(args.extension, args.auth, args.output, args.external_opportunities,
                    args.legacy_opportunities)
    result.update(extension_sha256=sha256(args.extension.read_bytes()).hexdigest(),
                  scope="Experimental empty-table manual priority and entry into combat")
    receipt = args.output / "resident-match-receipt.json"
    receipt.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
