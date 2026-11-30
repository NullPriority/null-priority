"""Club standings through the actual browser game and club request paths."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from fastapi.testclient import TestClient

from common import DB_PATH
from quorune import CardDatabase
from quorune.record import replay_record
from server import ServerSettings, create_app
from server import club_standings


class ClubStandingsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.games = self.root / "games"
        browser = self.root / "browser"
        browser.mkdir()
        (browser / "index.html").write_text("<title>Club standings test</title>", encoding="utf-8")
        self.client = self.enterContext(TestClient(create_app(ServerSettings(
            card_db=DB_PATH, database=self.root / "server.sqlite3", game_root=self.games,
            card_snapshot_dir=self.root / "catalog-snapshots", static_dir=browser,
        ))))
        self.store = self.client.app.state.runtime.store

    def request(self, method, path, *, player=None, body=None, expected=200, origin="http://testserver"):
        headers = {"Origin": origin}
        if player is not None:
            headers["Authorization"] = "Bearer " + player
        response = self.client.request(method, "/api/v1" + path, headers=headers, json=body)
        self.assertEqual(expected, response.status_code, response.text)
        if origin == "http://testserver":
            self.assertEqual("no-store", response.headers.get("Cache-Control"))
        return response.json()

    def guest(self, name):
        response = self.client.post("/api/v1/guests", json={"display_name": name})
        self.assertEqual(201, response.status_code, response.text)
        return response.json()["access_token"]

    def club(self, owner, *players):
        club_id = self.request("POST", "/clubs", player=owner, body={"name": "Results club"},
                               expected=201)["club_id"]
        path = "/clubs/" + club_id
        for player in players:
            invite = self.request("POST", path + "/invite", player=owner, expected=201)["code"]
            self.request("POST", "/club-invites/accept", player=player, body={"code": invite})
        return club_id, path

    def ready_duel(self, host, other):
        room = self.request("POST", "/rooms", player=host, expected=201, body={
            "visibility": "invite", "player_count": 2, "seed": 59381,
        })
        invite, room_id = room["invite_code"], room["room"]["room_id"]
        self.request("POST", "/rooms/join", player=other, body={"invite_code": invite, "seat": "B"})
        for token, seat in ((host, "A"), (other, "B")):
            self.request("PUT", "/rooms/" + room_id + "/deck", player=token, body={
                "name": "Private deck " + seat, "commander": "Yargle and Multani", "decklist": "99 Swamp",
            })
        game_id = self.request("POST", "/rooms/" + room_id + "/start", player=host,
                               body={"first_player": "A"})["game_id"]
        return game_id, room_id, invite

    def command(self, game_id, player, action, command_id, **choices):
        game = "/games/" + game_id
        packet = self.request("GET", game + "/state?full=true", player=player)["packet"]
        decision = packet["decision"]
        receipt = self.request("POST", game + "/commands", player=player, body={
            "protocol_version": "3.0", "game_id": game_id, "command_id": command_id,
            "decision_id": decision["id"], "action_id": action, "capability": decision["cap"],
            "expected_view_revision": packet["view_revision"], "choices": choices,
        })
        self.assertTrue(receipt["receipt"]["ok"], receipt)

    def finish(self, game_id, host, other):
        self.command(game_id, host, "keep", "club-keep-A")
        self.command(game_id, other, "keep", "club-keep-B")
        self.command(game_id, host, "concede", "club-concede-A", confirm_concede=True)

    def report(self, path, player, game_id, **options):
        return self.request("POST", path + "/matches", player=player, body={"game_id": game_id}, **options)

    def test_report_and_confirmation_publish_one_real_result_to_current_members(self):
        host = self.guest("Recorded host")
        other = self.guest("Recorded winner")
        spectator = self.guest("Club moderator")
        outsider = self.guest("Uninvited reader")
        club_id, path = self.club(host, other, spectator)
        detail = self.request("GET", path, player=host)["club"]
        moderator_id = next(member["id"] for member in detail["members"] if member["display_name"] == "Club moderator")
        self.request("PUT", path + "/members/" + moderator_id, player=host, body={"role": "moderator"})
        game_id, room_id, invite = self.ready_duel(host, other)
        self.report(path, host, game_id, expected=409)
        self.finish(game_id, host, other)

        # An actual observer's membership row confers no recorded seat.
        with self.store._connection(write=True) as connection:
            connection.execute("""
                INSERT INTO room_members(room_id, guest_id, spectator, joined_at)
                VALUES (?, ?, 1, '2026-11-01')
            """, (room_id, self.store.authenticate(spectator)["guest_id"]))
        self.request("GET", path + "/standings", player=outsider, expected=404)
        self.report(path, spectator, game_id, expected=404)
        self.report(path, host, game_id, expected=403, origin="https://elsewhere.invalid")
        history = self.request("GET", path + "/standings", player=host)
        self.assertEqual([game_id], [match["id"] for match in history["reportable"]])
        self.assertEqual([], self.request("GET", path + "/standings", player=spectator)["reportable"])

        directory = self.games / game_id
        tracked_records = [directory / name for name in ("manifest.json", "checkpoint.json", "commands.jsonl")]
        saved = [file.read_bytes() for file in tracked_records]
        # Two authorized writes racing on the same club and game produce one pending receipt.
        barrier = Barrier(2)
        def concurrent_report(token):
            principal = self.store.authenticate(token)["guest_id"]
            barrier.wait(timeout=5)
            return club_standings.report_match(self.store, self.games, club_id, principal, game_id)

        with ThreadPoolExecutor(max_workers=2) as pool:
            receipts = list(pool.map(concurrent_report, (host, other)))
        self.assertEqual(1, len(set(receipts)))
        report_id = receipts[0]
        pending_path = path + "/matches/" + report_id + "/confirm"
        hosts_view = self.request("GET", path + "/standings", player=host)
        self.assertEqual([], hosts_view["standings"])
        self.assertEqual([], hosts_view["results"])
        reporter, confirmer = (other, host) if hosts_view["pending"][0]["can_confirm"] else (host, other)
        self.assertEqual(report_id, self.report(path, reporter, game_id)["report_id"])
        self.assertEqual([], self.request("GET", path + "/standings", player=spectator)["pending"])
        self.request("POST", pending_path, player=reporter, expected=409)
        self.request("POST", pending_path, player=spectator, expected=404)
        self.request("POST", pending_path, player=outsider, expected=404)
        _, wrong_club = self.club(confirmer, reporter)
        self.request("POST", wrong_club + "/matches/" + report_id + "/confirm", player=confirmer, expected=404)

        # An inconsistent manifest with the same indexed revision cannot be confirmed.
        manifest = json.loads(saved[0])
        tracked_records[0].write_text(json.dumps({**manifest, "winner": "A"}), encoding="utf-8")
        self.request("POST", pending_path, player=confirmer, expected=409)
        tracked_records[0].write_text(json.dumps({**manifest, "ended_at": "2026-01-01T00:00:00Z"}), encoding="utf-8")
        conflict = self.request("POST", pending_path, player=confirmer, expected=409)
        self.assertEqual("The saved match no longer agrees with its club report.", conflict["detail"])
        tracked_records[0].write_bytes(saved[0])
        self.assertTrue(self.request("POST", pending_path, player=confirmer)["confirmed"])
        self.assertTrue(self.request("POST", pending_path, player=confirmer)["confirmed"])
        self.assertEqual(report_id, self.report(path, reporter, game_id)["report_id"])

        published = self.request("GET", path + "/standings", player=spectator)
        self.assertEqual([], published["pending"])
        self.assertEqual([], published["reportable"])
        self.assertEqual([("Recorded winner", 1, 0, 0), ("Recorded host", 0, 1, 0)], [
            (entry["display_name"], entry["wins"], entry["losses"], entry["draws"]) for entry in published["standings"]
        ])
        self.assertEqual([{
            "id": report_id, "ended_at": manifest["ended_at"], "winner_name": "Recorded winner", "draw": False,
            "players": ["Recorded host", "Recorded winner"],
        }], published["results"])
        response_text = json.dumps(published)
        for private in (game_id, room_id, invite, "Private deck", "Swamp", "record_path", "hand"):
            self.assertNotIn(private, response_text)
        self.assertEqual(saved, [file.read_bytes() for file in tracked_records])
        with CardDatabase(DB_PATH) as database:
            replay = replay_record(directory, database, semantics_path=directory / "semantics.json", verify=True)
        self.assertTrue(replay["ok"], replay)

        # Removing one player from the club ends their access even though their recorded seat survives.
        member_id = next(member["id"] for member in detail["members"] if member["display_name"] == "Recorded winner")
        self.request("DELETE", path + "/members/" + member_id, player=host)
        self.request("GET", path + "/standings", player=other, expected=404)
        self.request("POST", pending_path, player=other, expected=404)
        reduced = self.request("GET", path + "/standings", player=host)
        self.assertEqual(["Recorded host"], [entry["display_name"] for entry in reduced["standings"]])
        self.assertIsNone(reduced["results"][0]["winner_name"])
        self.assertNotIn("Recorded winner", json.dumps(reduced))
        self.store.revoke_session(spectator)
        self.request("GET", path + "/standings", player=spectator, expected=401)


if __name__ == "__main__":
    unittest.main()
