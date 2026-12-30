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

    def _concede_command(self, packet, game, name):
        offer = next(row for row in packet["decision"]["legal_actions"] if row["action"] == "concede")
        field = next(f for f in offer["form"]["fields"] if f["name"] == "concede")
        return self.action(packet, game, "concede", name, choices={"concede": [field["options"][0]["value"]]})

    def _assert_private_hand_isolation(self, client, game, seats_by_auth, observer):
        for seat, auth in seats_by_auth:
            packet = self.observe(client, game, auth)
            self.assertEqual(f"pilot:{seat}", packet["principal"])
            players = packet["state"]["players"]
            if players[seat].get("in", 1) == 1:
                self.assertIn("hand", players[seat])
            else:
                self.assertNotIn("hand", players[seat])
            for other, row in players.items():
                if other != seat:
                    self.assertNotIn("hand", row)
            if packet["decision"] is not None:
                self.assertEqual(seat, packet["decision"]["actor"])
        public = self.observe(client, game, observer)
        self.assertEqual("spectator", public["principal"])
        self.assertIsNone(public["decision"])
        self.assertTrue(all("hand" not in row for row in public["state"]["players"].values()))

    def _advance_human_seats(self, client, game, seats_by_auth, stop, *, prefix="multi-step"):
        until = monotonic() + 20
        step = 0
        while True:
            for seat, auth in seats_by_auth:
                packet = self.observe(client, game, auth)
                if stop(packet, seat):
                    return packet, seat
            if monotonic() >= until:
                self.fail(f"Multiplayer native game did not reach expected state after {step} steps")
            for seat, auth in seats_by_auth:
                packet = self.observe(client, game, auth)
                decision = packet["decision"]
                if decision is None:
                    continue
                issued = {offer["action"] for offer in decision["legal_actions"]}
                kind = next((action for action in ("keep", "pass") if action in issued), None)
                if kind is not None:
                    cmd = self.action(packet, game, kind, f"{prefix}-{step}")
                elif "choose" in issued:
                    cmd = self._pass_or_discard(packet, game, f"{prefix}-{step}")
                else:
                    continue
                receipt = self.submit(client, game, auth, cmd)
                self.assertTrue(receipt["ok"], receipt)
                step += 1
                break
            else:
                sleep(0.05)

    def test_four_player_private_visibility_and_seat_isolation(self):
        with TestClient(create_app(self.settings)) as client:
            a, b, c, observer = [self.guest(client, name) for name in ("Seat A", "Seat B", "Seat C", "Observer")]
            room = self.room(client, [a, b, c], 6174001, player_count=4)
            assigned = client.put(f"/api/v1/rooms/{room}/local-ai-seats/D", headers=a, json=self.deck(0))
            self.assertEqual(200, assigned.status_code, assigned.text)
            watched = client.post("/api/v1/rooms/watch", headers=observer, json={"invite_code": self.invite})
            self.assertEqual(200, watched.status_code, watched.text)
            game = self.start(client, room, a)

            seats = (("A", a), ("B", b), ("C", c))
            opening = self.observe(client, game, a)
            self.assertEqual({"A", "B", "C", "D"}, set(opening["state"]["players"]))
            self.assertEqual([1, 1, 1, 1], [row["in"] for row in opening["state"]["players"].values()])
            self._assert_private_hand_isolation(client, game, seats, observer)

            stolen = self.action(opening, game, "keep", "four-player-stolen-cap")
            # Seated foreign pilots are rejected with unauthorized_capability inside the game boundary;
            # spectators are rejected at the HTTP access boundary with 403 (matching server/game_routes.py).
            for intruder in (b, c):
                self.assertEqual("unauthorized_capability", self.submit(client, game, intruder, stolen)["code"])
            resp = client.post(f"/api/v1/games/{game}/commands", headers=observer, json=stolen)
            self.assertEqual(403, resp.status_code, resp.text)

            main, active_seat = self._advance_human_seats(
                client, game, seats,
                lambda pkt, _seat: (
                    pkt["state"]["turn"]["phase"] == "precombat_main"
                    and pkt["decision"] is not None
                ),
                prefix="four-player-main",
            )
            self.assertEqual(active_seat, main["state"]["turn"]["active"])
            self._assert_private_hand_isolation(client, game, seats, observer)

    def test_three_player_concede_eliminates_seat_and_continues_turn_order(self):
        with TestClient(create_app(self.settings)) as client:
            a, b, c, observer = [self.guest(client, name) for name in ("Seat A", "Seat B", "Seat C", "Observer")]
            room = self.room(client, [a, b, c], 6174002, player_count=3)
            watched = client.post("/api/v1/rooms/watch", headers=observer, json={"invite_code": self.invite})
            self.assertEqual(200, watched.status_code, watched.text)
            game = self.start(client, room, a)

            seats = (("A", a), ("B", b), ("C", c))
            at_a_main, _ = self._advance_human_seats(
                client, game, seats,
                lambda pkt, seat: (
                    seat == "A"
                    and pkt["state"]["turn"]["active"] == "A"
                    and pkt["state"]["turn"]["phase"] == "precombat_main"
                    and pkt["decision"] is not None
                ),
                prefix="three-elim-open",
            )
            stale_cap = self.action(at_a_main, game, "pass", "stale-after-concede")
            concede_receipt = self.submit(client, game, a, self._concede_command(at_a_main, game, "seat-a-concede"))
            self.assertTrue(concede_receipt["ok"], concede_receipt)

            for viewer in (a, b, c, observer):
                observed = self.observe(client, game, viewer)
                players = observed["state"]["players"]
                self.assertEqual(0, players["A"]["in"])
                self.assertEqual(1, players["B"]["in"])
                self.assertEqual(1, players["C"]["in"])
                self.assertFalse(observed["state"]["game"]["over"])
                self.assertNotIn("hand", players["A"])

            self.assertIsNone(self.observe(client, game, a)["decision"])
            # Pre-concede command fails cleanly on revision or capability check (native_game.py checks revision first).
            self.assertIn(self.submit(client, game, a, stale_cap)["code"], ("unauthorized_capability", "stale_view"))

            survivors = (("B", b), ("C", c))
            next_turn, _ = self._advance_human_seats(
                client, game, survivors,
                lambda pkt, seat: (
                    seat == "B"
                    and pkt["state"]["turn"]["active"] == "B"
                    and pkt["state"]["turn"]["number"] >= 2
                    and pkt["state"]["turn"]["phase"] == "precombat_main"
                ),
                prefix="three-elim-to-b",
            )
            self.assertEqual("B", next_turn["state"]["turn"]["active"])
            third_turn, _ = self._advance_human_seats(
                client, game, survivors,
                lambda pkt, seat: (
                    seat == "C"
                    and pkt["state"]["turn"]["active"] == "C"
                    and pkt["state"]["turn"]["number"] >= next_turn["state"]["turn"]["number"] + 1
                    and pkt["state"]["turn"]["phase"] == "precombat_main"
                ),
                prefix="three-elim-to-c",
            )
            self.assertEqual("C", third_turn["state"]["turn"]["active"])
            fourth_turn, _ = self._advance_human_seats(
                client, game, survivors,
                lambda pkt, seat: (
                    seat == "B"
                    and pkt["state"]["turn"]["active"] == "B"
                    and pkt["state"]["turn"]["number"] >= third_turn["state"]["turn"]["number"] + 1
                    and pkt["state"]["turn"]["phase"] == "precombat_main"
                ),
                prefix="three-elim-wrap-b",
            )
            self.assertEqual("B", fourth_turn["state"]["turn"]["active"])
            self.assertEqual(0, fourth_turn["state"]["players"]["A"]["in"])

    def test_departed_spectator_loses_access_while_seated_departure_downgrades_on_elimination(self):
        with TestClient(create_app(self.settings)) as client:
            a, b, c, observer = [self.guest(client, name) for name in ("Seat A", "Seat B", "Seat C", "Observer")]
            room = self.room(client, [a, b, c], 6174003, player_count=3)
            watched = client.post("/api/v1/rooms/watch", headers=observer, json={"invite_code": self.invite})
            self.assertEqual(200, watched.status_code, watched.text)
            game = self.start(client, room, a)

            obs_leave = client.delete(f"/api/v1/games/{game}/room-membership", headers=observer)
            self.assertEqual(200, obs_leave.status_code, obs_leave.text)
            self.assertEqual({"left": True}, obs_leave.json())
            denied = client.get(f"/api/v1/games/{game}/state?full=true", headers=observer)
            self.assertEqual(403, denied.status_code, denied.text)

            seat_b_leave = client.delete(f"/api/v1/games/{game}/room-membership", headers=b)
            self.assertEqual(200, seat_b_leave.status_code, seat_b_leave.text)
            self.assertEqual({"left": True}, seat_b_leave.json())

            still_b = self.observe(client, game, b)
            self.assertEqual("pilot:B", still_b["principal"])
            self.assertNotIn("hand", still_b["state"]["players"]["A"])
            self.assertNotIn("hand", still_b["state"]["players"]["C"])

            seats = (("A", a), ("B", b), ("C", c))
            at_b_decision, _ = self._advance_human_seats(
                client, game, seats,
                lambda pkt, seat: (
                    seat == "B"
                    and pkt["decision"] is not None
                    and any(offer["action"] == "concede" for offer in pkt["decision"]["legal_actions"])
                ),
                prefix="departed-b-turn",
            )
            concede_b = self.submit(client, game, b, self._concede_command(at_b_decision, game, "departed-b-concede"))
            self.assertTrue(concede_b["ok"], concede_b)

            after_b = self.observe(client, game, b)
            self.assertEqual(0, after_b["state"]["players"]["B"]["in"])
            self.assertIsNone(after_b["decision"])
            self.assertTrue(all("hand" not in row for row in after_b["state"]["players"].values()))
            self.assertFalse(after_b["state"]["game"]["over"])
            for survivor_auth in (a, c):
                view = self.observe(client, game, survivor_auth)
                self.assertEqual(0, view["state"]["players"]["B"]["in"])
                self.assertNotIn("hand", view["state"]["players"]["B"])
