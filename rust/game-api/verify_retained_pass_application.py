"""Compare the normal Rust command route with an exact retained nonempty pass."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from verify_resident_match import load, response, stable, tokens


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()]


def write_rows(path, values):
    path.write_bytes(b"".join(stable(row) + b"\n" for row in values))


def check_equal_members(actual, expected, ignored):
    differences = {key for key in actual.keys() | expected.keys()
                   if key not in ignored and actual.get(key) != expected.get(key)}
    assert not differences, f"Recorded fields differ: {sorted(differences)}"


def stage_prefix(record, source, witness):
    before, after = (witness["states"][name] for name in ("before", "after"))
    target = witness["command"]
    record.mkdir(parents=True)
    for name in ("semantics.json", "initial-checkpoint.json.gz"):
        shutil.copyfile(source / name, record / name)
    manifest = json.loads((source / "manifest.json").read_bytes())
    manifest.update(status="in_progress", final_state_hash=before["state_hash"])
    manifest.pop("pause_reason", None)
    manifest.pop("ended_at", None)
    (record / "manifest.json").write_bytes(stable(manifest))
    checkpoint = {"schema_version": 3, "kind": "authoritative-checkpoint",
                  "state_hash": before["state_hash"], "state": before["state"]}
    (record / "checkpoint.json").write_bytes(stable(checkpoint))
    expected_decisions = rows(source / "decisions.jsonl")
    decision_index = next(i for i, row in enumerate(expected_decisions)
                          if row.get("accepted") and row.get("decision_id") == target["decision_id"]
                          and row.get("after_state_hash") == after["state_hash"])
    write_rows(record / "decisions.jsonl", expected_decisions[:decision_index])
    write_rows(record / "commands.jsonl", [row for row in rows(source / "commands.jsonl")
                                           if row["sequence"] < target["sequence"]])
    boundary = before["state"]["event_sequence"]
    write_rows(record / "events.jsonl", [row for row in rows(source / "events.jsonl") if row["id"] <= boundary])
    write_rows(record / "opportunities.jsonl", before["state"].get("action_opportunities", []))
    return expected_decisions[decision_index]


def stage_control_plane(store, auth_path, auth, game, before, after):
    state = before["state"]
    credentials = tokens(auth)
    actor, next_seat = state["priority_player"], after["state"]["priority_player"]
    if {actor, next_seat} <= credentials.keys():
        shutil.copyfile(auth_path.parent / auth["database"], store)
        with closing(sqlite3.connect(store)) as connection, connection:
            connection.execute("UPDATE games SET game_id = ?, state_revision = ?", (game, before["revision"]))
        return credentials, {seat: dict(headers) for seat, headers in auth["passed"].items()}, dict(auth["rejected"][5][0])

    # Recreate authentication only. The underlying board, roles, and
    # journals come from the verified retained game.
    from server.store import ServerStore, utc_now

    control = ServerStore(store)
    guests, credentials = {}, {}
    for seat in state["turn_order"]:
        guest, credentials[seat] = control.create_guest(f"Retained pilot {seat}")
        guests[seat] = guest["guest_id"]
    room, invite = control.create_room(guests["A"], seed=19, player_count=len(guests))
    for seat, guest_id in guests.items():
        if seat != "A":
            control.join_room(guest_id, invite_code=invite, seat=seat)
    _, outsider = control.create_guest("Retained unseated observer")
    with control._connection(write=True) as connection:
        connection.execute(
            "INSERT INTO games(game_id, room_id, status, record_path, state_revision, created_at, updated_at)"
            " VALUES (?, ?, 'active', 'test-only', ?, ?, ?)",
            (game, room["room_id"], before["revision"], utc_now(), utc_now()),
        )
    headers = {seat: {"Authorization": f"Bearer {token}"} for seat, token in credentials.items()}
    return credentials, headers, {"Authorization": f"Bearer {outsider}"}


def run(args, output):
    auth = json.loads(args.auth.read_bytes())
    os.environ["MTG_COOKIE_NAMESPACE"] = str(auth["namespace"])
    sys.modules["_null_priority_resident"] = load(args.extension)

    from fastapi.testclient import TestClient
    from server import ServerSettings, create_app

    witness = json.loads(args.witness.read_bytes())
    game = witness["reference"]["game_id"]
    source = args.records / game
    target = witness["command"]
    before, after = (witness["states"][name] for name in ("before", "after"))
    role = target["actor"]
    prepare = args.preparation.read_bytes()

    with TemporaryDirectory(prefix="retained-native-pass-", dir=output) as folder:
        root = Path(folder)
        record = root / "games" / game
        expected_decision = stage_prefix(record, source, witness)
        store = root / "server.sqlite3"
        cards = root / "cards.sqlite3"
        shutil.copyfile(args.test_cards, cards)
        capabilities, headers_by_seat, outsider = stage_control_plane(store, args.auth, auth, game, before, after)
        headers = headers_by_seat[role]
        boundary = before["state"]["event_sequence"]
        settings = ServerSettings(card_db=cards, database=store, game_root=record.parent,
                                  card_snapshot_dir=root / "card-snapshots", static_dir=root / "not-built",
                                  resident_command_games=(game,), resident_priority_preparations={game: prepare})
        route = f"/api/v1/games/{game}/commands"
        with TestClient(create_app(settings)) as client:
            denied = client.post(route, headers=outsider, json={})
            assert denied.status_code == 403
            # The experimental owner has no nonempty browser projection yet.
            # Obtain the capability in-process, then submit through HTTP.
            observed = client.get(f"/api/v1/games/{game}/state", headers=headers)
            assert observed.status_code == 503 and "packet" not in observed.json()
            runtime = client.app.state.runtime
            assert runtime.manager.game_ids == ()
            handle = runtime.resident_commands._owners[game].match
            pending = response(handle.priority_view(capabilities[role]))["decision"]
            body = {
                "protocol_version": "3.0", "game_id": game, "command_id": target["client_command_id"],
                "expected_view_revision": before["revision"], "decision_id": pending["decision_id"],
                "capability": pending["capability"], "action_id": "pass",
                "choices": {key: value for key, value in target["normalized_payload"].items() if key != "label"},
            }
            started = perf_counter()
            accepted = client.post(route, headers=headers, json=body)
            command_ms = 1000 * (perf_counter() - started)
            assert accepted.status_code == 200, accepted.text
            receipt = accepted.json()["receipt"]
            assert receipt == target["client_receipt"]
            assert runtime.store.game_row(game)["state_revision"] == after["revision"]
            assert runtime.manager.game_ids == ()

        saved = json.loads((record / "checkpoint.json").read_bytes())
        if saved.get("opportunity_journal_rows") is not None:
            saved["state"]["action_opportunities"] = rows(record / "opportunities.jsonl")
        assert saved["state_hash"] == after["state_hash"]
        check_equal_members(saved["state"], after["state"], set())
        actual = rows(record / "commands.jsonl")
        check_equal_members(actual[-1], target, {"capability_id"})
        decisions = rows(record / "decisions.jsonl")
        check_equal_members(decisions[-1], expected_decision, {
            "capability_id", "projected_state_hash", "observation_revision", "observation_base_hash",
        })
        produced = [row for row in rows(record / "events.jsonl") if row["id"] > boundary]
        assert produced == witness["events"]

        with TestClient(create_app(settings)) as client:
            retried = client.post(route, headers=headers, json=body)
            assert retried.status_code == 200 and retried.json()["receipt"] == {**receipt, "replayed": True}
            assert len(rows(record / "commands.jsonl")) == len(actual)
            runtime = client.app.state.runtime
            assert runtime.manager.game_ids == ()
            handle = runtime.resident_commands._owners[game].match
            next_seat = after["state"]["priority_player"]
            next_grant = response(handle.priority_view(capabilities[next_seat]))["decision"]
            next_pass = {**body, "decision_id": next_grant["decision_id"], "capability": next_grant["capability"],
                         "expected_view_revision": after["revision"], "command_id": "retained-unprepared-followup", "choices": {}}
            files = {name: (record / name).read_bytes() for name in ("checkpoint.json", "commands.jsonl", "events.jsonl")}
            declined = client.post(route, headers=headers_by_seat[next_seat], json=next_pass)
            assert declined.status_code in {501, 503}
            assert all((record / name).read_bytes() == expected for name, expected in files.items())

        replay = subprocess.run(
            [sys.executable, "-B", str(args.replay_verifier), str(args.reader), str(args.pinned_cards), str(record)],
            capture_output=True, text=True, timeout=180,
        )
        assert replay.returncode == 0, replay.stdout + replay.stderr
        return {
            "revision_before": before["revision"], "revision_after": after["revision"],
            "objects": len(before["state"]["cards"]), "after_state_hash": after["state_hash"],
            "priority_handoff_http_ms_single_sample": command_ms,
            "matching_event_rows": len(produced), "matching_command_and_decision_rows": True,
            "idempotent_after_restart": True, "python_actors_for_match": 0,
            "unprepared_followup_rejected_before_mutation": True,
            "nonempty_browser_projection_guarded": True,
            "pinned_python_replay_verified": True,
            "preparation_sha256": sha256(prepare).hexdigest(),
            "extension_sha256": sha256(args.extension.read_bytes()).hexdigest(),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("extension", "auth", "records", "witness", "preparation", "test_cards",
                  "pinned_cards", "reader", "replay_verifier", "output"):
        parser.add_argument("--" + field.replace("_", "-"), type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    result = run(args, args.output)
    (args.output / "retained-pass-http-receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    print(json.dumps(result, indent=2))
