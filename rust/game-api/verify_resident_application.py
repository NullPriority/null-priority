"""Verify the opted-in resident owner through the standard application command route."""

import argparse
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from verify_resident_match import GAME, load, seed, stable, write


def verify(extension, auth_path, card_db, output, projection_witnesses):
    auth = json.loads(auth_path.read_bytes())
    os.environ["MTG_COOKIE_NAMESPACE"] = str(auth["namespace"])
    sys.modules["_null_priority_resident"] = load(extension)

    from fastapi.testclient import TestClient
    from quorune.protocol import apply_json_patch, view_hash
    from server import ServerSettings, create_app

    route = f"/api/v1/games/{GAME}/commands"
    state_route = f"/api/v1/games/{GAME}/state"
    spectator_headers = dict(auth["rejected"][5][0])
    with TemporaryDirectory(prefix="resident-app-", dir=output) as scratch:
        root = Path(scratch)
        store = root / "control.sqlite3"
        cards = root / "cards.sqlite3"
        shutil.copyfile(auth_path.parent / auth["database"], store)
        shutil.copyfile(card_db, cards)
        records = root / "games"
        records.mkdir()
        directory = records / GAME
        seed(directory, legacy_opportunities=True, trace_level="standard")
        settings = ServerSettings(
            card_db=cards,
            card_snapshot_dir=root / "card-snapshots",
            database=store,
            game_root=records,
            static_dir=root / "browser",
            resident_command_games=(GAME,),
        )

        def revision(database):
            with closing(sqlite3.connect(database)) as connection:
                return connection.execute("SELECT state_revision FROM games WHERE game_id = ?", (GAME,)).fetchone()[0]

        def observe(client, headers, *, full=False):
            result = client.get(state_route, params={"full": str(full).lower()}, headers=headers)
            assert result.status_code == 200, result.text
            packet = result.json()["packet"]
            assert result.json()["game"]["state_revision"] == packet["view_revision"]
            return packet

        def request(view, name):
            decision = view["decision"]
            assert [action["id"] for action in decision["legal_actions"]] == ["pass"]
            return stable({
                "protocol_version": "3.0", "game_id": GAME, "command_id": name,
                "decision_id": decision["id"], "expected_view_revision": view["view_revision"],
                "capability": decision["cap"], "action_id": "pass", "choices": {},
            })

        def send(client, seat, body):
            return client.post(route, headers={
                **dict(auth["passed"][seat]), "Content-Type": "application/json",
            }, content=body)

        with TestClient(create_app(settings)) as client:
            for headers, expected, _ in auth["rejected"]:
                assert client.post(route, headers=dict(headers), content=b"{}").status_code == expected
            assert send(client, "A", b"{}").status_code == 422
            runtime = client.app.state.runtime
            a_headers = dict(auth["passed"]["A"])
            b_headers = dict(auth["passed"]["B"])
            first_view = observe(client, a_headers, full=True)
            assert first_view["view"] == view_hash(first_view["state"])
            repeated = observe(client, a_headers)
            assert repeated["base"] == repeated["view"] == first_view["view"] and repeated["patch"] == []
            first = request(first_view, "http-resident-A01")
            assert observe(client, b_headers)["decision"] is None
            observer = observe(client, spectator_headers, full=True)
            assert observer["principal"] == "spectator" and observer["decision"] is None
            assert all("hand" not in player for player in observer["state"]["players"].values())
            summary = client.get(f"/api/v1/games/{GAME}", headers=a_headers)
            assert summary.status_code == 200 and summary.json()["game"]["state_revision"] == 0
            with patch.object(runtime.store, "game_access", return_value=("existing-room", "B")):
                assert send(client, "A", first).status_code == 403
            assert revision(store) == 0
            ws_headers = {"Cookie": dict(auth["passed"]["legacy"])["Cookie"]}
            with client.websocket_connect(f"/api/v1/games/{GAME}/stream", headers=ws_headers) as stream:
                connected = stream.receive_json()
                assert connected["type"] == "projection" and connected["packet"]["pkt"] == 1
                assert connected["packet"]["decision"]["cap"] == first_view["decision"]["cap"]
                accepted = send(client, "A", first)
                for _ in range(8):
                    pushed = stream.receive_json()
                    if pushed["type"] == "projection" and pushed["packet"]["view_revision"] == 1:
                        break
                else:
                    raise AssertionError("The resident command did not publish a WebSocket projection")
                update = pushed["packet"]
                assert update["mode"] == "delta" and update["decision"] is None
                expected = apply_json_patch(connected["packet"]["state"], update["patch"])
                assert view_hash(expected) == update["view"]
            assert accepted.status_code == 200, accepted.text
            assert accepted.json()["receipt"]["state_revision"] == 1 and revision(store) == 1
            assert runtime.manager.game_ids == ()
            a_after = observe(client, a_headers, full=True)
            assert a_after["state"] == expected and a_after["decision"] is None
            assert any(event["c"] == "decision.response" for event in a_after["events"])
            journal = directory / "events.jsonl"
            assert not journal.is_file() or b"decision.response" not in journal.read_bytes()
            b_after = observe(client, b_headers, full=True)
            spectator_after = observe(client, spectator_headers, full=True)
            assert all(event["c"] != "decision.response" for event in b_after.get("events", []))
            assert all(event["c"] != "decision.response" for event in spectator_after.get("events", []))

            with client.websocket_connect(f"/api/v1/games/{GAME}/stream", headers=ws_headers) as stream:
                reconnected = stream.receive_json()["packet"]
                assert (reconnected["mode"], reconnected["pkt"], reconnected["view_revision"]) == ("full", 1, 1)

            with runtime.store._connection(write=True) as connection:
                connection.execute("INSERT INTO room_spectator_delay SELECT room_id, 10 FROM games WHERE game_id = ?", (GAME,))
            delayed = client.get(state_route, headers=spectator_headers)
            assert delayed.status_code == 425 and delayed.json()["detail"]["code"] == "spectator_delay_waiting"

            second = request(b_after, "http-resident-B02")
            with closing(sqlite3.connect(store)) as connection:
                connection.execute("""
                    CREATE TRIGGER refuse_game_index BEFORE UPDATE ON games
                    BEGIN SELECT RAISE(ABORT, 'test interruption before index commit'); END
                """)
            unacknowledged = send(client, "B", second)
            assert unacknowledged.status_code == 503, unacknowledged.text
            checkpoint = json.loads((directory / "checkpoint.json").read_bytes())
            assert checkpoint["state"]["revision"] == 2 and revision(store) == 1
            with closing(sqlite3.connect(store)) as connection:
                connection.execute("DROP TRIGGER refuse_game_index")

        with TestClient(create_app(settings)) as client:
            retried = send(client, "B", second)
            assert retried.status_code == 200, retried.text
            receipt = retried.json()["receipt"]
            assert receipt["ok"] and receipt["replayed"] and receipt["state_revision"] == 2
            assert revision(store) == 2 and client.app.state.runtime.manager.game_ids == ()
        rows = [json.loads(line) for line in (directory / "commands.jsonl").read_bytes().splitlines()]
        assert len(rows) == 2
        assert {**rows[-1]["client_receipt"], "replayed": True} == receipt
        assert rows[-1]["after_state_hash"] == checkpoint["state_hash"]
        matched = verify_projection_witnesses(projection_witnesses, auth, settings, directory, store, observe, spectator_headers)
        return {
            "http_route": route,
            "committed_revisions": [1, 2],
            "negative_auth_checks": len(auth["rejected"]),
            "seat_rechecked_in_rust": True,
            "python_actors_for_match": 0,
            "python_reference_packets_matched": matched,
            "websocket_delta_and_reconnect_verified": True,
            "unchanged_view_delta_verified": True,
            "live_private_event_verified_at_standard_trace": True,
            "spectator_delay_failed_closed": True,
            "store_revision_repaired_after_restart": True,
            "durable_retry_duplicated_command": False,
            "checkpoint_state_hash": checkpoint["state_hash"],
            "extension_sha256": sha256(extension.read_bytes()).hexdigest(),
            "scope": "Opted-in experimental quiet match. Pass capability obtained from the normal HTTP state route.",
        }


def verify_projection_witnesses(path, auth, settings, directory, store, observe, spectator_headers):
    from fastapi.testclient import TestClient
    from quorune.record_checkpoint import authoritative_state_hash
    from server import create_app

    manifest = json.loads((directory / "manifest.json").read_bytes())
    matched = 0
    for witness in json.loads(path.read_bytes()):
        state = deepcopy(witness["checkpoint_state"])
        state["config"]["trace_level"] = "debug"
        pending = state["pending_decision"]
        pending["allowed_actions"] = ["pass"]
        actor = pending["actors"][0]
        pending["payload_by_actor"] = {actor: {"legal": {"actions": [{"id": "pass", "action": "pass"}]}}}
        state_hash = authoritative_state_hash(state)
        write(directory / "manifest.json", {**manifest, "status": "created", "final_state_hash": state_hash})
        write(directory / "checkpoint.json", {"schema_version": 3, "kind": "authoritative-checkpoint",
              "state_hash": state_hash, "state": state})
        for name in ("commands", "decisions", "opportunities"):
            (directory / f"{name}.jsonl").unlink(missing_ok=True)
        events = deepcopy(witness["events"])
        for row in events:
            row["id"] = row.pop("event_id")
            row["turn"] = row.pop("turn_sequence")
        (directory / "events.jsonl").write_bytes(b"".join(stable(row) + b"\n" for row in events))
        with closing(sqlite3.connect(store)) as connection, connection:
            connection.execute("UPDATE games SET state_revision = ? WHERE game_id = ?", (state["revision"], GAME))
        with TestClient(create_app(settings)) as client:
            for principal, headers in (("pilot:A", dict(auth["passed"]["A"])),
                                       ("pilot:B", dict(auth["passed"]["B"])), ("spectator", spectator_headers)):
                expected = witness["packets"][principal]
                received = observe(client, headers, full=True)
                for field in ("mode", "view", "state", "principal", "events", "view_revision"):
                    assert received.get(field) == expected.get(field), (witness["phase"], principal, field)
                if expected["decision"] is None:
                    assert received["decision"] is None
                else:
                    for field in ("actor", "id", "kind"):
                        assert received["decision"][field] == expected["decision"][field]
                    assert [action["id"] for action in received["decision"]["legal_actions"]] == ["pass"]
                matched += 1
    return matched


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("extension", "auth", "card-db", "output", "projection-witnesses"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    result = verify(args.extension, args.auth, args.card_db, args.output, args.projection_witnesses)
    (args.output / "resident-application-receipt.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8",
    )
    print(json.dumps(result, indent=2))
