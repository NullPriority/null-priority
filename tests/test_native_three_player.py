"""Ordinary native multiplayer admission with one empty physical seat."""

from time import monotonic, sleep
import unittest

from fastapi.testclient import TestClient

from server import create_app
from tests.test_native_game_app import NATIVE_APP_INPUTS, NativeApplicationFixture


@unittest.skipUnless(NATIVE_APP_INPUTS, "requires the packaged adapter and an approved review pack")
class NativeThreePlayerTests(NativeApplicationFixture, unittest.TestCase):
    def test_noncontiguous_native_room_keeps_first_draw_and_free_mulligan_after_reconnect(self):
        with TestClient(create_app(self.settings)) as client:
            host, chosen, observer = [self.guest(client, name) for name in ("Native host", "Seat C", "Observer")]
            created = client.post("/api/v1/rooms", headers=host, json={"seed": 84, "player_count": 4, "visibility": "public"})
            self.assertEqual(201, created.status_code, created.text)
            room, invite = created.json()["room"]["room_id"], created.json()["invite_code"]
            joined = client.post("/api/v1/rooms/join", headers=chosen, json={"invite_code": invite, "seat": "C"})
            self.assertEqual(200, joined.status_code, joined.text)
            self.register_deck(client, room, host, 0)
            self.register_deck(client, room, chosen, 1)
            start = f"/api/v1/rooms/{room}/start"
            options = {"backend": "native", "first_player": "C", "starting_life": 27}
            short = client.post(start, headers=host, json=options)
            self.assertEqual(409, short.status_code, short.text)
            assigned = client.put(f"/api/v1/rooms/{room}/local-ai-seats/D", headers=host, json=self.deck(0))
            self.assertEqual(200, assigned.status_code, assigned.text)
            invalid = client.post(start, headers=host, json={**options, "first_player": "B"})
            self.assertEqual(422, invalid.status_code, invalid.text)
            started = client.post(start, headers=host, json=options)
            self.assertEqual(200, started.status_code, started.text)
            game = started.json()["game_id"]
            self.assertTrue(game.startswith("native_"))
            watched = client.post("/api/v1/rooms/watch", headers=observer, json={"invite_code": invite})
            self.assertEqual(200, watched.status_code, watched.text)

            opening = self.observe(client, game, chosen)
            self.assertEqual("pilot:C", opening["principal"])
            self.assertEqual("C", opening["state"]["turn"]["active"])
            self.assertEqual({"A", "C", "D"}, set(opening["state"]["players"]))
            self.assertEqual([27, 27, 27], [row["life"] for row in opening["state"]["players"].values()])
            mulligan = self.action(opening, game, "mulligan", "multiplayer-free-mulligan")
            self.assertEqual("unauthorized_capability", self.submit(client, game, host, mulligan)["code"])
            self.assertTrue(self.submit(client, game, chosen, mulligan)["ok"])

            until = monotonic() + 18
            step = 0
            while True:
                current = self.observe(client, game, chosen)
                turn = current["state"]["turn"]
                if turn["phase"] == "precombat_main" and current["decision"]:
                    break
                if monotonic() >= until:
                    self.fail("The three-seat game did not reach the chosen player's first main phase")
                for auth in (chosen, host):
                    pending = self.observe(client, game, auth)
                    decision = pending["decision"]
                    if decision and pending["state"]["turn"]["phase"] != "precombat_main":
                        issued = {offer["action"] for offer in decision["legal_actions"]}
                        kind = next((action for action in ("keep", "pass") if action in issued), None)
                        self.assertIsNotNone(kind, decision)
                        receipt = self.submit(client, game, auth, self.action(pending, game, kind, f"three-seat-{step}"))
                        self.assertTrue(receipt["ok"], receipt)
                        step += 1
                        break
                else:
                    sleep(0.05)

            self.assertEqual(("C", 1), (turn["active"], turn["number"]))
            self.assertEqual(8, len(current["state"]["players"]["C"]["hand"]))
            self.assertEqual(91, current["state"]["players"]["C"]["lib_n"])
            self.assertIsNone(self.observe(client, game, observer)["decision"])
            self.assertTrue(all("hand" not in row for row in self.observe(client, game, observer)["state"]["players"].values()))
            previous_pass = self.action(current, game, "pass", "three-seat-old-grant")

        with TestClient(create_app(self.settings)) as client:
            reopened = self.observe(client, game, chosen)
            self.assertEqual(current["decision"]["id"], reopened["decision"]["id"])
            self.assertEqual(current["state"], reopened["state"])
            self.assertEqual("unauthorized_capability", self.submit(client, game, chosen, previous_pass)["code"])
            self.assertTrue(self.submit(client, game, chosen,
                            self.action(reopened, game, "pass", "three-seat-current-grant"))["ok"])
            public = self.observe(client, game, observer)
            self.assertEqual("spectator", public["principal"])
            self.assertEqual({"A", "C", "D"}, set(public["state"]["players"]))
