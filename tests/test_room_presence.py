from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from quorune import DeckDefinition, deck_list_fingerprint
from server.profile_social import initialize_profile_social, register_profile_social_routes
from server.request_auth import COOKIE_NAME, CSRF_COOKIE_NAME, PrivateResponseHeaders
from server.room_presence import initialize_room_presence, register_room_presence_routes
from server.spectator_admission import initialize_spectator_admission
from server.spectator_admission_routes import register_spectator_admission_routes
from server.store import RoomJoinNeedsApproval, ServerStore, StoreConflict, StoreForbidden, StoreNotFound, token_hash


PUBLIC = "/api/v1/public/rooms"
PRESENCE = "/api/v1/me/presence"
INVITES = "/api/v1/me/invites"
PLAYGROUPS = "/api/v1/me/playgroups"
BROWSER = {"Origin": "http://testserver", "X-CSRF-Token": "fixture-csrf"}


class RoomPresenceTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = ServerStore(Path(temporary.name) / "presence.sqlite3")
        with self.store._connection(write=True) as connection:
            initialize_profile_social(connection)
            initialize_room_presence(connection)
            initialize_room_presence(connection)
            initialize_spectator_admission(connection)
        self.app = FastAPI()
        self.projection_wakes = []
        self.app.state.runtime = SimpleNamespace(store=self.store, hub=SimpleNamespace(notify=self.projection_wakes.append))
        self.app.add_middleware(PrivateResponseHeaders)
        register_room_presence_routes(self.app)
        register_profile_social_routes(self.app)
        register_spectator_admission_routes(self.app)

    def player(self, name):
        guest, token = self.store.create_guest(name)
        client = TestClient(self.app, cookies={COOKIE_NAME: token, CSRF_COOKIE_NAME: BROWSER["X-CSRF-Token"]})
        self.addCleanup(client.close)
        return guest["guest_id"], client

    def room(self, owner, *, public=False, seats=4):
        room, code = self.store.create_room(owner, seed=1, player_count=seats, visibility="public" if public else "invite")
        return room["room_id"], code

    def test_table_map_is_host_only_and_locked_after_lobby(self):
        owner, _ = self.player("Host")
        other, _ = self.player("Visitor")
        room_id, _ = self.room(owner)
        self.store.set_table_map(room_id, owner, "tide")
        with self.assertRaises(StoreForbidden):
            self.store.set_table_map(room_id, other, "forge")
        self.assertEqual(self.store.room(room_id, owner)["table_map"], "tide")
        self.store.set_table_map(room_id, owner, None)
        self.assertNotIn("table_map", self.store.room(room_id, owner))
        self.store.leave_room(room_id, owner)
        with self.assertRaises(StoreConflict):
            self.store.set_table_map(room_id, owner, "grove")

    def presence(self, client, available=True, *, allow_private_profile=False, **changes):
        response = client.post(PRESENCE, headers=BROWSER, json={
            "available": available, "allow_private_profile": allow_private_profile, **changes,
        })
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual("private, no-store", response.headers["Cache-Control"])
        return response.json()

    def heartbeat(self, client, available=True):
        return self.presence(client, available)["invites"]

    def available(self, client, room_id, *, kind=None):
        response = client.get(f"/api/v1/rooms/{room_id}/online-players", params={"kind": kind} if kind else {})
        self.assertEqual(200, response.status_code, response.text)
        return response.json()["players"]

    def invite(self, client, room_id, player_id, kind):
        return client.post(f"/api/v1/rooms/{room_id}/player-invites", headers=BROWSER,
                           json={"player_id": player_id, "kind": kind})

    def accept(self, client, invite_id):
        return client.post(f"{INVITES}/{invite_id}/accept", headers=BROWSER)

    def dismiss(self, client, invite_id):
        return client.delete(f"{INVITES}/{invite_id}", headers=BROWSER)

    def test_rule_zero_requires_host_origin_and_csrf_and_is_lobby_only(self):
        host_id, host = self.player("Checklist host")
        seat_id, player = self.player("Seated reader")
        spectator_id, spectator = self.player("Public spectator")
        _, outsider = self.player("Outside the lobby")
        room_id, code = self.room(host_id, public=True, seats=2)
        self.store.join_room(seat_id, invite_code=code, seat="B")
        self.store.join_spectator(spectator_id, invite_code=code)
        path = f"/api/v1/rooms/{room_id}/rule-zero"
        posted = {"bracket": 4, "proxy_policy": "ask_first",
                  "house_rules": "  Ask before using proxies.\nDiscuss budget.  ", "expected_minutes": 75}
        expected = {**posted, "house_rules": posted["house_rules"].strip()}
        self.assertNotIn("rule_zero", self.store.room(room_id, host_id))
        for headers in (
            {"X-CSRF-Token": BROWSER["X-CSRF-Token"]},
            {**BROWSER, "Origin": "http://other.testserver"},
            {"Origin": BROWSER["Origin"]},
            {**BROWSER, "X-CSRF-Token": "wrong"},
        ):
            with self.subTest(headers=headers):
                self.assertEqual(403, host.put(path, headers=headers, json=posted).status_code)
        with TestClient(self.app, cookies={CSRF_COOKIE_NAME: BROWSER["X-CSRF-Token"]}) as guestless:
            self.assertEqual(401, guestless.put(path, headers=BROWSER, json=posted).status_code)
        for unauthorized in (player, spectator, outsider):
            self.assertEqual(403, unauthorized.put(path, headers=BROWSER, json=posted).status_code)
        self.assertNotIn("rule_zero", self.store.room(room_id, host_id))

        stored = host.put(path, headers=BROWSER, json=posted)
        self.assertEqual(200, stored.status_code, stored.text)
        self.assertEqual("private, no-store", stored.headers["Cache-Control"])
        self.assertEqual(expected, stored.json()["room"]["rule_zero"])
        self.assertEqual(expected, self.store.room(room_id, seat_id)["rule_zero"])
        self.assertNotIn("rule_zero", self.store.room(room_id, spectator_id))
        self.assertNotIn("rule_zero", outsider.get(PUBLIC).text)
        self.assertNotIn("Discuss budget.", outsider.get(PUBLIC).text)
        for invalid in (
            {"bracket": 0}, {"bracket": 6}, {"bracket": True}, {"bracket": "4"}, {"expected_minutes": 721},
            {"expected_minutes": 1.5}, {"proxy_policy": "sometimes"}, {"house_rules": "x" * 501},
            {"starting_life": 12},
        ):
            with self.subTest(invalid=invalid):
                self.assertEqual(422, host.put(path, headers=BROWSER, json=invalid).status_code)
        self.assertEqual(expected, self.store.room(room_id, seat_id)["rule_zero"])

        cleared = host.put(path, headers=BROWSER, json={})
        self.assertEqual(200, cleared.status_code, cleared.text)
        self.assertNotIn("rule_zero", cleared.json()["room"])
        self.assertNotIn("rule_zero", self.store.room(room_id, seat_id))
        self.assertEqual(200, host.put(path, headers=BROWSER, json=posted).status_code)
        for participant in (host_id, seat_id):
            deck = DeckDefinition.from_dict({"name": "Fixture deck", "entries": [], "commanders": []})
            with patch("server.store.programs_ready", return_value=True):
                self.store.save_deck(participant, room_id, deck, fingerprint=deck_list_fingerprint(deck), preflight={})
        start = self.store.start_spec(room_id, host_id)
        self.assertEqual("commander_duel", start.profile)
        self.assertTrue(all(ready for _, _, _, ready in start.roster))
        game_id = "b" * 32
        self.store.commit_started_game(
            room_id, game_id, "checklist-fixture-record", 0, expected_roster=start.roster, save_record=lambda: None,
        )
        self.assertEqual(409, host.put(path, headers=BROWSER, json={}).status_code)
        for member in (host_id, seat_id, spectator_id):
            self.assertNotIn("rule_zero", self.store.room(room_id, member))

        expired_id, _ = self.room(host_id)
        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE room_lobby_leases SET expires_at = '2000' WHERE room_id = ?", (expired_id,))
        self.assertEqual(409, host.put(f"/api/v1/rooms/{expired_id}/rule-zero", headers=BROWSER, json=posted).status_code)

    def test_open_directory_redacts_invite_only_hosts_and_keeps_atomic_public_join(self):
        host_id, host = self.player("Public host")
        private_host, _ = self.player("Private host identity")
        _, viewer = self.player("Joining player")
        _, other = self.player("Other player")
        public, code = self.room(host_id, public=True, seats=2)
        hidden, private_code = self.room(private_host)
        running, _ = self.room(host_id, public=True)
        stale, _ = self.room(host_id)
        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE rooms SET status = 'active' WHERE room_id = ?", (running,))
            connection.execute("UPDATE room_lobby_leases SET expires_at = '2000' WHERE room_id = ?", (stale,))
        directory = viewer.get(PUBLIC)
        self.assertEqual(200, directory.status_code)
        self.assertEqual("private, no-store", directory.headers["Cache-Control"])
        rows = {row["room_id"]: row for row in directory.json()["rooms"]}
        self.assertEqual({public, hidden}, set(rows))
        self.assertEqual({"room_id", "host_name", "seat_count", "occupied", "status", "format_profile", "visibility"},
                         set(rows[public]))
        self.assertEqual(("Public host", 2, 1, "open", "public"), tuple(rows[public][key] for key in
                         ("host_name", "seat_count", "occupied", "status", "visibility")))
        self.assertEqual(("", "invite"), (rows[hidden]["host_name"], rows[hidden]["visibility"]))
        self.assertNotIn("Private host identity", directory.text)
        self.assertNotIn(private_code, directory.text)
        self.assertNotIn(code, directory.text)
        self.assertEqual(404, viewer.post(f"{PUBLIC}/{hidden}/join", headers=BROWSER).status_code)
        self.assertEqual(409, viewer.post(f"{PUBLIC}/{running}/join", headers=BROWSER).status_code)
        self.assertEqual(409, viewer.post(f"{PUBLIC}/{public}/join", headers=BROWSER, json={"seat": "A"}).status_code)
        self.assertEqual(404, viewer.post(f"{PUBLIC}/{public}/join", headers=BROWSER, json={"seat": "C"}).status_code)

        def join(client):
            return client.post(f"{PUBLIC}/{public}/join", headers=BROWSER, json={})

        with ThreadPoolExecutor(max_workers=2) as callers:
            one, two = callers.map(join, (viewer, other))
        self.assertEqual([200, 409], sorted((one.status_code, two.status_code)))
        winner = viewer if one.status_code == 200 else other
        joined = one if one.status_code == 200 else two
        self.assertEqual(["B"], [row["seat"] for row in joined.json()["room"]["seats"] if row["mine"]])
        self.assertFalse(joined.json()["room"]["spectator"])
        self.assertNotIn(code, joined.text)
        self.assertEqual(200, winner.post(f"{PUBLIC}/{public}/join", headers=BROWSER).status_code)
        after_join = {row["room_id"]: row for row in host.get(PUBLIC).json()["rooms"]}
        self.assertEqual({public, hidden}, set(after_join))
        self.assertEqual(2, after_join[public]["occupied"])
        self.assertEqual(404, host.post(f"{PUBLIC}/{hidden}/join", headers=BROWSER).status_code)

    def test_consecutive_removal_requests_one_admission_and_room_only_ban(self):
        host_id, host = self.player("Public host")
        target_id, target = self.player("Returning player")
        other_id, other = self.player("Other player")
        room, code = self.room(host_id, public=True, seats=2)
        join = f"{PUBLIC}/{room}/join"
        prior_token = None
        for _ in range(3):
            joined = target.post(join, headers=BROWSER)
            self.assertEqual(200, joined.status_code, joined.text)
            self.assertNotIn("join_requests", joined.json()["room"])
            self.assertNotIn("removal_token", joined.text)
            token = self.store.room(room, host_id)["seats"][1]["removal_token"]
            if prior_token:
                with self.assertRaisesRegex(StoreConflict, "seat has changed"):
                    self.store.remove_seat(room, host_id, "B", expected_token=prior_token)
            self.store.remove_seat(room, host_id, "B", expected_token=token)
            prior_token = token
        with self.assertRaises(RoomJoinNeedsApproval):
            self.store.join_room(target_id, invite_code=code, seat="B")
        for _ in range(2):
            denied = target.post(join, headers=BROWSER)
            self.assertEqual(409, denied.status_code)
            self.assertEqual("room_join_approval_requested", denied.json()["detail"]["code"])
        request, = self.store.room(room, host_id)["join_requests"]
        self.assertEqual("Returning player", request["display_name"])
        decision = f"/api/v1/rooms/{room}/join-requests/{request['id']}"
        self.assertEqual(404, other.put(decision, json={"decision": "permit_once"}, headers=BROWSER).status_code)
        self.assertEqual(403, host.put(decision, json={"decision": "permit_once"}).status_code)
        for _ in range(2):
            self.assertEqual(200, host.put(decision, json={"decision": "permit_once"}, headers=BROWSER).status_code)
        self.assertEqual(200, other.post(join, headers=BROWSER).status_code)
        self.assertEqual(409, target.post(join, headers=BROWSER).status_code)
        self.store.leave_room(room, other_id)
        self.assertEqual(200, target.post(join, headers=BROWSER).status_code)
        self.assertEqual(404, host.put(decision, json={"decision": "permit_once"}, headers=BROWSER).status_code)
        self.store.remove_seat(room, host_id, "B")
        self.assertEqual(409, target.post(join, headers=BROWSER).status_code)
        next_request, = self.store.room(room, host_id)["join_requests"]
        self.assertNotEqual(request["id"], next_request["id"])
        ban = f"/api/v1/rooms/{room}/join-requests/{next_request['id']}"
        self.heartbeat(target)
        listed_before_ban, = self.available(host, room)
        for _ in range(2):
            self.assertEqual(200, host.put(ban, json={"decision": "ban"}, headers=BROWSER).status_code)
        self.assertEqual([], self.available(host, room))
        self.assertEqual(404, self.invite(host, room, listed_before_ban["id"], "seat").status_code)
        self.assertEqual(403, target.post(join, headers=BROWSER).status_code)
        for access in (lambda: self.store.join_room(target_id, invite_code=code, seat="B"),
                       lambda: self.store.join_spectator(target_id, invite_code=code)):
            with self.assertRaisesRegex(StoreForbidden, "banned"):
                access()
        _, independent_code = self.room(host_id)
        self.assertEqual("B", next(row["seat"] for row in self.store.join_room(
            target_id, invite_code=independent_code, seat="B")["seats"] if row["mine"]))

    def test_release_handoff_reserves_room_and_blocks_starts_until_expiry(self):
        owner, _ = self.player("Host")
        room, _ = self.room(owner, seats=2)
        before = self.store.room(room, owner)
        self.assertNotIn("restarting", before)
        with self.store._connection(write=True) as db:
            db.execute("INSERT INTO release_handoff VALUES(1, unixepoch() + 60)")
        self.assertTrue(self.store.room(room, owner)["restarting"])
        with self.assertRaisesRegex(StoreConflict, "Server update"):
            self.store.start_spec(room, owner)
        with self.store._connection(write=True) as db:
            db.execute("UPDATE release_handoff SET expires_at = unixepoch() - 1")
        reopened = self.store.room(room, owner)
        self.assertNotIn("restarting", reopened)
        self.assertEqual(before["seats"], reopened["seats"])
        self.assertEqual("open", reopened["status"])

    def test_long_lobby_requests_keep_a_human_seat_live_only_until_the_request_ends(self):
        import asyncio
        from server.room_deck_routes import occupied_lobby_request
        from server.lobby_lifecycle import lobby_is_active

        owner, _ = self.player("Waiting on validation")
        room, _ = self.room(owner)
        now = datetime.now(timezone.utc)
        runtime = self.app.state.runtime
        refreshed = asyncio.Event()

        async def exercise():
            future = now + timedelta(seconds=90)
            calls = 0

            async def tick(seconds):
                nonlocal calls
                calls += 1
                if calls == 1:
                    return
                refreshed.set()
                await asyncio.Future()

            with patch("server.room_deck_routes.lobby_time", side_effect=[now, future]), patch("asyncio.sleep", tick):
                request = occupied_lobby_request(room, {"guest_id": owner}, runtime)
                await anext(request)
                await asyncio.wait_for(refreshed.wait(), timeout=5)
                await request.aclose()
            with self.store._connection() as db:
                self.assertTrue(lobby_is_active(db, room, now + timedelta(seconds=155)))
                self.assertFalse(lobby_is_active(db, room, now + timedelta(seconds=211)))

        asyncio.run(exercise())

    def test_lease_renews_for_seated_humans_and_closes_only_unstarted_rooms(self):
        host_id, host = self.player("Host")
        watcher_id, _ = self.player("Watcher")
        expired, expired_code = self.room(host_id, public=True)
        live, live_code = self.room(host_id, public=True)
        running, _ = self.room(host_id, public=True)
        self.store.join_spectator(watcher_id, invite_code=live_code)
        soon = (datetime.now(timezone.utc) + timedelta(seconds=20)).isoformat()
        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE room_lobby_leases SET expires_at = ? WHERE room_id IN (?, ?)", ("2000", expired, running))
            connection.execute("UPDATE room_lobby_leases SET expires_at = ? WHERE room_id = ?", (soon, live))
            connection.execute("UPDATE rooms SET status = 'active' WHERE room_id = ?", (running,))
        self.assertEqual("open", self.store.room(live, watcher_id)["status"])
        with self.store._connection() as connection:
            self.assertEqual(soon, connection.execute("SELECT expires_at FROM room_lobby_leases WHERE room_id = ?", (live,)).fetchone()[0])
        self.assertEqual("open", self.store.room(live, host_id)["status"])
        with self.store._connection() as connection:
            self.assertGreater(connection.execute("SELECT expires_at FROM room_lobby_leases WHERE room_id = ?", (live,)).fetchone()[0], soon)
        self.assertEqual([live], [row["room_id"] for row in host.get(PUBLIC).json()["rooms"]])
        with self.assertRaises(StoreConflict):
            self.store.join_room(watcher_id, invite_code=expired_code, seat="B")
        self.store.expire_lobbies()
        with self.store._connection() as connection:
            self.assertEqual("closed", connection.execute("SELECT status FROM rooms WHERE room_id = ?", (expired,)).fetchone()[0])
        self.assertEqual("active", self.store.room(running, host_id)["status"])
        with self.assertRaises(StoreForbidden):
            self.store.leave_room(running, host_id)
        self.store.leave_room(live, host_id)
        self.assertEqual("closed", self.store.room(live, watcher_id)["status"])

    def test_directed_invite_obeys_approval_and_voluntary_leave_resets_the_streak(self):
        host_id, host = self.player("Host")
        target_id, target = self.player("Guest")
        room, code = self.room(host_id, seats=2)
        for _ in range(2):
            self.store.join_room(target_id, invite_code=code, seat="B")
            self.store.remove_seat(room, host_id, "B")
        self.store.join_room(target_id, invite_code=code, seat="B")
        self.store.leave_room(room, target_id)
        for _ in range(3):
            # All three new removals require a real new seat admission.
            self.store.join_room(target_id, invite_code=code, seat="B")
            self.store.remove_seat(room, host_id, "B")
        self.heartbeat(target)
        online, = self.available(host, room)
        self.assertEqual(200, self.invite(host, room, online["id"], "seat").status_code)
        invitation, = self.heartbeat(target)
        blocked = self.accept(target, invitation["id"])
        self.assertEqual("room_join_approval_requested", blocked.json()["detail"]["code"])
        self.assertEqual(invitation["id"], self.heartbeat(target)[0]["id"])
        request, = self.store.room(room, host_id)["join_requests"]
        decision = f"/api/v1/rooms/{room}/join-requests/{request['id']}"
        self.assertEqual(200, host.put(decision, json={"decision": "permit_once"}, headers=BROWSER).status_code)
        self.assertEqual(200, self.accept(target, invitation["id"]).status_code)
        self.assertEqual(404, self.accept(target, invitation["id"]).status_code)

    def test_invite_is_target_only_short_lived_and_consumed_by_the_seat_grant(self):
        host_id, host = self.player("Private host")
        member_id, member = self.player("Seated member")
        target_id, target = self.player("Available invitee")
        _, outsider = self.player("Uninvited")
        room_id, private_code = self.room(host_id)
        self.store.join_room(member_id, invite_code=private_code, seat="B")
        self.assertEqual([], self.heartbeat(target))
        online = self.available(member, room_id)
        self.assertEqual(["Available invitee"], [row["display_name"] for row in online])
        self.assertEqual({"id", "display_name"}, set(online[0]))
        presence_id = online[0]["id"]
        self.assertNotEqual(target_id, presence_id)
        self.assertEqual(403, outsider.get(f"/api/v1/rooms/{room_id}/online-players").status_code)
        self.assertEqual(403, self.invite(outsider, room_id, presence_id, "seat").status_code)
        self.assertEqual(404, self.invite(member, room_id, target_id, "seat").status_code)
        self.assertEqual({"invited": True}, self.invite(member, room_id, presence_id, "seat").json())
        self.assertEqual({"invited": True}, self.invite(host, room_id, presence_id, "seat").json())
        self.assertEqual([], self.heartbeat(outsider))
        toast, = self.heartbeat(target)
        self.assertEqual({"id", "host_name", "format_profile", "kind", "expires_at"}, set(toast))
        self.assertEqual(("Private host", "seat"), (toast["host_name"], toast["kind"]))
        self.assertEqual(404, self.accept(outsider, toast["id"]).status_code)
        self.assertEqual(404, self.dismiss(outsider, toast["id"]).status_code)
        admitted = self.accept(target, toast["id"])
        self.assertEqual(200, admitted.status_code, admitted.text)
        self.assertEqual(room_id, admitted.json()["room"]["room_id"])
        self.assertEqual("C", self.store.guest_seat(room_id, target_id))
        self.assertEqual(404, self.accept(target, toast["id"]).status_code)
        self.assertEqual([], self.heartbeat(target))

    def test_running_public_room_requires_watch_and_never_grants_a_midgame_seat(self):
        host_id, host = self.player("Game host")
        watcher_id, watcher = self.player("Watcher")
        _, seat_target = self.player("Late seat")
        room_id, _ = self.room(host_id, public=True)
        self.heartbeat(watcher)
        self.heartbeat(seat_target)
        players = {row["display_name"]: row["id"] for row in self.available(host, room_id)}
        self.assertEqual(200, self.invite(host, room_id, players["Late seat"], "seat").status_code)
        prior, = self.heartbeat(seat_target)
        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE rooms SET status = 'active' WHERE room_id = ?", (room_id,))
        self.assertEqual([], self.heartbeat(seat_target))
        self.assertEqual(409, self.accept(seat_target, prior["id"]).status_code)
        self.assertEqual(409, self.invite(host, room_id, players["Watcher"], "seat").status_code)
        self.assertEqual(200, self.invite(host, room_id, players["Watcher"], "watch").status_code)
        watch, = self.heartbeat(watcher)
        self.assertEqual("watch", watch["kind"])
        accepted = self.accept(watcher, watch["id"])
        self.assertEqual(200, accepted.status_code, accepted.text)
        self.assertTrue(accepted.json()["room"]["spectator"])
        with self.assertRaises(StoreForbidden):
            self.store.guest_seat(room_id, watcher_id)
        self.assertEqual(403, watcher.get(f"/api/v1/rooms/{room_id}/online-players").status_code)
        self.assertEqual(409, watcher.post(f"{PUBLIC}/{room_id}/join", headers=BROWSER).status_code)

    def test_invite_only_room_rejects_watch_tokens_even_when_created_under_public_visibility(self):
        host_id, host = self.player("Host")
        target_id, target = self.player("Watch target")
        room_id, _ = self.room(host_id, public=True)
        self.heartbeat(target)
        player, = self.available(host, room_id)
        self.assertEqual(200, self.invite(host, room_id, player["id"], "watch").status_code)
        prior_watch, = self.heartbeat(target)
        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE rooms SET visibility = 'invite' WHERE room_id = ?", (room_id,))

        self.assertEqual([], self.heartbeat(target))
        self.assertEqual(403, self.accept(target, prior_watch["id"]).status_code)
        self.assertEqual(403, self.invite(host, room_id, player["id"], "watch").status_code)
        with self.assertRaises(StoreForbidden):
            self.store.room(room_id, target_id)
        self.assertEqual(200, self.invite(host, room_id, player["id"], "seat").status_code)
        seat, = self.heartbeat(target)
        self.assertEqual(200, self.accept(target, seat["id"]).status_code)

    def test_private_match_spectator_requires_current_host_review_and_never_gains_a_seat(self):
        host_id, host = self.player("Game host")
        player_id, player = self.player("Seated participant")
        approved_id, approved = self.player("Approved watcher")
        declined_id, declined = self.player("Declined watcher")
        banned_id, banned = self.player("Banned watcher")
        room_id, code = self.room(host_id, seats=2)
        self.store.join_room(player_id, invite_code=code, seat="B")
        for participant in (host_id, player_id):
            deck = DeckDefinition.from_dict({"name": "Private deck name", "entries": [], "commanders": []})
            with patch("server.store.programs_ready", return_value=True):
                self.store.save_deck(participant, room_id, deck, fingerprint=deck_list_fingerprint(deck), preflight={})

        game_id = "a" * 32
        self.store.commit_started_game(
            room_id, game_id, "private-fixture-path", 15,
            expected_roster=self.store.start_spec(room_id, host_id).roster, save_record=lambda: None,
        )
        game_before = self.store.game_row(game_id)
        with self.store._connection(write=True) as connection:
            connection.execute("""
                INSERT INTO room_members(room_id, guest_id, spectator, joined_at) VALUES (?, ?, 1, 'old-membership')
            """, (room_id, approved_id))
            connection.execute("""
                INSERT INTO room_guest_admission(room_id, guest_id, decision) VALUES (?, ?, 'ban')
            """, (room_id, banned_id))

        for getter, identity in ((self.store.room, room_id), (self.store.game_membership, game_id),
                                 (self.store.game_summary, game_id)):
            with self.assertRaises(StoreForbidden):
                getter(identity, approved_id)
        with self.assertRaises(StoreForbidden):
            self.store.join_spectator(approved_id, invite_code=code)
        with self.assertRaises(StoreNotFound):
            self.store.watch_public_game(game_id, approved_id)

        path = f"/api/v1/games/{game_id}/spectator-requests"
        my_requests = "/api/v1/me/spectator-requests"
        with TestClient(self.app) as guestless:
            self.assertEqual(401, guestless.get(path).status_code)
        self.assertEqual(403, approved.post(path).status_code)
        self.assertEqual(404, approved.post(f"/api/v1/games/{'b' * 32}/spectator-requests", headers=BROWSER).status_code)
        self.assertEqual(409, host.post(path, headers=BROWSER).status_code)
        self.assertEqual(409, player.post(path, headers=BROWSER).status_code)
        self.assertEqual(403, banned.post(path, headers=BROWSER).status_code)

        for client in (approved, approved, declined):
            pending = client.post(path, headers=BROWSER)
            self.assertEqual(200, pending.status_code, pending.text)
            self.assertEqual({"status": "pending"}, pending.json())
            self.assertEqual("private, no-store", pending.headers["Cache-Control"])
        self.assertEqual({"requests": [{"game_id": game_id, "status": "pending"}]}, declined.get(my_requests).json())
        self.assertEqual(403, player.get(path).status_code)
        self.assertEqual(403, approved.get(path).status_code)
        queue = host.get(path)
        self.assertEqual("private, no-store", queue.headers["Cache-Control"])
        first, second = queue.json()["requests"]
        self.assertEqual({"id", "display_name", "status"}, set(first))
        self.assertEqual(("Approved watcher", "Declined watcher"), (first["display_name"], second["display_name"]))
        approve_path = path + "/" + first["id"]
        decline_path = path + "/" + second["id"]
        self.assertEqual(403, player.put(approve_path, headers=BROWSER, json={"decision": "approve"}).status_code)
        self.assertEqual(422, host.put(approve_path, headers=BROWSER, json={"decision": "approve", "seat": "B"}).status_code)
        self.assertEqual(404, host.put(path + "/" + "c" * 32, headers=BROWSER, json={"decision": "approve"}).status_code)
        self.assertEqual({"status": "approved"}, host.put(approve_path, headers=BROWSER, json={"decision": "approve"}).json())
        self.assertEqual({"status": "declined"}, host.put(decline_path, headers=BROWSER, json={"decision": "decline"}).json())

        membership = self.store.game_membership(game_id, approved_id)
        self.assertEqual({"room_id": room_id, "seat": None, "spectator": True, "role": "spectator"}, membership)
        self.assertFalse(self.store.game_summary(game_id, approved_id)["owner"])
        watched = self.store.room(room_id, approved_id)
        self.assertEqual("", watched["owner_guest_id"])
        self.assertTrue(all(row["deck"] is None and row["guest_id"] is None for row in watched["seats"]))
        self.assertFalse(self.store.public_games(game_id, viewer_id=approved_id)[0]["can_rejoin"])
        with self.assertRaises(StoreForbidden):
            self.store.game_access(game_id, approved_id)
        with self.assertRaises(StoreForbidden):
            self.store.game_membership(game_id, declined_id)
        self.assertEqual({"requests": [{"game_id": game_id, "status": "declined"}]}, declined.get(my_requests).json())
        self.assertEqual({"status": "declined"}, declined.post(path, headers=BROWSER).json())

        self.assertEqual(403, approved.put(approve_path, headers=BROWSER, json={"decision": "revoke"}).status_code)
        for _ in range(2):
            self.assertEqual({"status": "revoked"}, host.put(approve_path, headers=BROWSER, json={"decision": "revoke"}).json())
        self.assertEqual([game_id], self.projection_wakes)
        self.assertEqual({"requests": [{"game_id": game_id, "status": "revoked"}]}, approved.get(my_requests).json())
        self.assertFalse(self.store.public_games(game_id, viewer_id=approved_id)[0]["can_rejoin"])
        with self.assertRaises(StoreForbidden):
            self.store.game_membership(game_id, approved_id)
        self.assertEqual({"requests": []}, host.get(path).json())
        self.assertEqual(game_before, self.store.game_row(game_id))
        self.assertEqual("B", self.store.game_access(game_id, player_id)[1])

    def test_opt_out_expiry_dismissal_and_removed_sender_invalidate_eligibility(self):
        host_id, host = self.player("Room host")
        member_id, member = self.player("Departing sender")
        target_id, target = self.player("Presence target")
        room_id, code = self.room(host_id, public=True)
        self.store.join_room(member_id, invite_code=code, seat="B")
        self.heartbeat(target)
        first, = self.available(host, room_id)
        self.heartbeat(target)
        self.assertEqual([first], self.available(host, room_id))
        self.heartbeat(target, False)
        self.assertEqual([], self.available(host, room_id))
        self.assertEqual(404, self.invite(host, room_id, first["id"], "watch").status_code)
        self.heartbeat(target)
        second, = self.available(host, room_id)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(200, self.invite(host, room_id, second["id"], "watch").status_code)
        first_invite, = self.heartbeat(target)
        self.assertEqual({"dismissed": True}, self.dismiss(target, first_invite["id"]).json())
        self.assertEqual(404, self.accept(target, first_invite["id"]).status_code)
        self.assertEqual(200, self.invite(member, room_id, second["id"], "seat").status_code)
        departed_invite, = self.heartbeat(target)
        self.store.remove_seat(room_id, host_id, "B")
        self.assertEqual([], self.heartbeat(target))
        self.assertEqual(404, self.accept(target, departed_invite["id"]).status_code)
        self.assertEqual(200, self.invite(host, room_id, second["id"], "seat").status_code)
        replacement, = self.heartbeat(target)
        self.assertNotEqual(departed_invite["id"], replacement["id"])
        self.assertEqual(200, self.dismiss(target, replacement["id"]).status_code)
        self.assertEqual(200, self.invite(host, room_id, second["id"], "watch").status_code)
        expires, = self.heartbeat(target)
        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE room_player_presence SET expires_at = ? WHERE guest_id = ?", ("2000", target_id))
            connection.execute("UPDATE room_player_invites SET expires_at = ? WHERE invite_id = ?", ("2000", expires["id"]))
        self.assertEqual([], self.available(host, room_id))
        self.assertEqual(404, self.accept(target, expires["id"]).status_code)
        self.assertEqual([], self.heartbeat(target))

    def test_presence_schema_upgrades_existing_leases_without_claiming_private_profile_consent(self):
        legacy = ServerStore(self.store.path.with_name("legacy.sqlite3"))
        guest, _ = legacy.create_guest("Existing player")
        guest_id = guest["guest_id"]
        with legacy._connection(write=True) as connection:
            connection.execute("""
                CREATE TABLE room_player_presence (
                    guest_id TEXT PRIMARY KEY NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
                    presence_id TEXT UNIQUE NOT NULL,
                    expires_at TEXT NOT NULL
                )
            """)
            connection.execute(
                "INSERT INTO room_player_presence (guest_id, presence_id, expires_at) VALUES (?, ?, ?)",
                (guest_id, "1" * 32, "2099-01-01"),
            )
            initialize_room_presence(connection)
            initialize_room_presence(connection)
            maintained = connection.execute(
                "SELECT presence_id, expires_at, allow_private_profile FROM room_player_presence WHERE guest_id = ?",
                (guest_id,),
            ).fetchone()
            self.assertEqual(0, connection.execute("SELECT count(*) FROM room_pod_readiness").fetchone()[0])
        self.assertEqual(("1" * 32, "2099-01-01", 0), tuple(maintained))

    def test_legacy_room_invites_gain_an_optional_seat_preference(self):
        legacy = ServerStore(self.store.path.with_name("invite-schema.sqlite3"))
        host, _ = legacy.create_guest("Host")
        recipient, _ = legacy.create_guest("Recipient")
        room, _ = legacy.create_room(host["guest_id"], seed=1, visibility="invite")
        with legacy._connection(write=True) as connection:
            connection.execute("""
                CREATE TABLE room_player_invites (
                    invite_id TEXT PRIMARY KEY NOT NULL,
                    room_id TEXT NOT NULL REFERENCES rooms(room_id) ON DELETE CASCADE,
                    inviter_guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
                    target_guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
                    kind TEXT NOT NULL CHECK (kind IN ('seat', 'watch')),
                    expires_at TEXT NOT NULL,
                    UNIQUE (room_id, target_guest_id, kind),
                    CHECK (inviter_guest_id != target_guest_id)
                )
            """)
            connection.execute(
                "INSERT INTO room_player_invites VALUES (?, ?, ?, ?, 'seat', ?)",
                ("1" * 32, room["room_id"], host["guest_id"], recipient["guest_id"], "2099-01-01"),
            )
            initialize_room_presence(connection)
            initialize_room_presence(connection)
            pending = connection.execute("SELECT invite_id, preferred_seat FROM room_player_invites").fetchone()
        self.assertEqual(("1" * 32, None), tuple(pending))

    def test_private_profile_uses_explicit_invite_opt_in(self):
        host_id, host = self.player("Room host")
        target_id, target = self.player("Private player")
        room_id, _ = self.room(host_id)
        self.assertEqual({"available": True, "invites": []}, self.presence(target))
        formerly_public, = self.available(host, room_id)
        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE profile_social SET is_public = 0 WHERE guest_id = ?", (target_id,))
        self.assertEqual([], self.available(host, room_id))
        self.assertEqual(404, self.invite(host, room_id, formerly_public["id"], "seat").status_code)
        self.assertEqual({"available": False, "invites": []}, self.presence(target))

        self.assertEqual({"available": True, "invites": []}, self.presence(target, allow_private_profile=True))
        explicit, = self.available(host, room_id)
        self.assertEqual("Private player", explicit["display_name"])
        self.assertNotEqual(formerly_public["id"], explicit["id"])
        self.assertEqual(200, self.invite(host, room_id, explicit["id"], "seat").status_code)

        off = self.presence(target, False)
        self.assertFalse(off["available"])
        pending, = off["invites"]
        self.assertEqual([], self.available(host, room_id))
        self.assertEqual(404, self.invite(host, room_id, explicit["id"], "seat").status_code)
        self.assertEqual(200, self.dismiss(target, pending["id"]).status_code)

    def test_mutual_friends_appear_first_without_bypassing_invite_eligibility(self):
        host_id, host = self.player("Host")
        _, friend = self.player("Zed")
        _, other = self.player("Ada")
        room_id, _ = self.room(host_id)
        community = "/api/v1/me/profile/community"
        public_id = friend.get(community).json()["profile"]["id"]
        request = f"/api/v1/profiles/{public_id}/friend"
        self.presence(friend)
        self.presence(other)

        self.assertEqual(403, host.put(request).status_code)
        outgoing = host.put(request, headers=BROWSER).json()["friendship"]
        self.assertEqual("sent", outgoing["status"])
        self.assertEqual(outgoing, host.put(request, headers=BROWSER).json()["friendship"])
        pending, = friend.get(community).json()["friends"]
        self.assertEqual("received", pending["status"])
        self.assertEqual("Host", pending["display_name"])
        self.assertEqual([], other.get(community).json()["friends"])
        self.assertFalse(any(row.get("friend") for row in self.available(host, room_id)))

        relation = f"/api/v1/me/profile/friends/{outgoing['id']}"
        self.assertEqual(403, host.put(relation + "/accept", headers=BROWSER).status_code)
        self.assertEqual(404, other.put(relation + "/accept", headers=BROWSER).status_code)
        self.assertEqual("accepted", friend.put(relation + "/accept", headers=BROWSER).json()["friendship"]["status"])
        available = self.available(host, room_id)
        self.assertEqual(["Zed", "Ada"], [row["display_name"] for row in available])
        self.assertTrue(available[0]["friend"])
        self.assertNotIn("friend", available[1])

        self.assertEqual(200, friend.patch("/api/v1/me/profile/visibility", headers=BROWSER, json={"public": False}).status_code)
        self.assertEqual(["Ada"], [row["display_name"] for row in self.available(host, room_id)])
        self.assertIsNone(host.get(community).json()["friends"][0]["profile_id"])
        self.presence(friend, allow_private_profile=True)
        self.assertTrue(self.available(host, room_id)[0]["friend"])
        self.assertEqual(200, host.delete(relation, headers=BROWSER).status_code)
        self.assertEqual([], friend.get(community).json()["friends"])
        self.assertFalse(any(row.get("friend") for row in self.available(host, room_id)))

    def test_pod_readiness_only_reaches_the_eligible_seat_picker_and_never_joins(self):
        host_id, host = self.player("Room host")
        target_id, target = self.player("Ready player")
        _, outsider = self.player("Other human")
        room_id, _ = self.room(host_id, public=True, seats=2)
        choice = {"format_profile": "commander_duel", "expected_minutes": 60}
        self.assertNotIn("pod_ready", self.presence(target))
        listed, = self.available(host, room_id, kind="seat")
        self.assertNotIn("pod_ready", listed)

        self.assertEqual(choice, self.presence(target, pod_ready=choice)["pod_ready"])
        self.assertEqual(choice, self.presence(target)["pod_ready"])
        marked, = self.available(host, room_id, kind="seat")
        self.assertEqual({**listed, "pod_ready": choice}, marked)
        self.assertEqual([listed], self.available(host, room_id, kind="watch"))
        self.assertEqual([listed], self.available(host, room_id))
        self.assertNotIn("pod_ready", host.get(PUBLIC).text)
        self.assertEqual(403, outsider.get(f"/api/v1/rooms/{room_id}/online-players?kind=seat").status_code)
        self.assertEqual([], self.heartbeat(target))
        self.assertNotIn(target_id, {row["guest_id"] for row in self.store.room(room_id, host_id)["seats"]})

        self.assertEqual(200, self.invite(host, room_id, marked["id"], "seat").status_code)
        invitation, = self.heartbeat(target)
        self.assertNotIn("pod_ready", invitation)
        self.assertEqual(404, self.accept(outsider, invitation["id"]).status_code)
        accepted = self.accept(target, invitation["id"])
        self.assertEqual(200, accepted.status_code, accepted.text)
        self.assertEqual("B", self.store.guest_seat(room_id, target_id))
        self.assertEqual([], self.heartbeat(target))

        self.presence(outsider, pod_ready=choice)
        full, = self.available(host, room_id, kind="seat")
        self.assertEqual("Other human", full["display_name"])
        self.assertNotIn("pod_ready", full)

    def test_pod_readiness_clears_with_opt_out_and_does_not_survive_an_expired_lease(self):
        host_id, host = self.player("Room host")
        target_id, target = self.player("Ready player")
        room_id, _ = self.room(host_id)
        choice = {"format_profile": "commander_multiplayer", "expected_minutes": 120}
        self.presence(target, pod_ready=choice)
        (marked,) = self.available(host, room_id, kind="seat")
        self.assertEqual(choice, marked["pod_ready"])
        cleared = self.presence(target, pod_ready=None)
        self.assertTrue(cleared["available"])
        self.assertNotIn("pod_ready", cleared)
        (still_available,) = self.available(host, room_id, kind="seat")
        self.assertEqual(marked["id"], still_available["id"])
        self.assertNotIn("pod_ready", still_available)

        self.presence(target, pod_ready=choice)
        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE room_player_presence SET expires_at = ? WHERE guest_id = ?", ("2000-01-01", target_id))
        self.assertEqual([], self.available(host, room_id, kind="seat"))
        self.assertNotIn("pod_ready", self.presence(target))
        (renewed,) = self.available(host, room_id, kind="seat")
        self.assertNotEqual(marked["id"], renewed["id"])
        self.assertNotIn("pod_ready", renewed)

        self.presence(target, pod_ready=choice)
        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE profile_social SET is_public = 0 WHERE guest_id = ?", (target_id,))
        self.assertEqual([], self.available(host, room_id, kind="seat"))
        self.assertFalse(self.presence(target, pod_ready=choice)["available"])
        self.assertNotIn("pod_ready", self.presence(target, allow_private_profile=True))
        self.assertEqual(choice, self.presence(target, allow_private_profile=True, pod_ready=choice)["pod_ready"])
        self.assertEqual(choice, self.available(host, room_id, kind="seat")[0]["pod_ready"])
        self.assertEqual({"available": False, "invites": []},
                         self.presence(target, False, allow_private_profile=True, pod_ready=choice))
        self.assertEqual([], self.available(host, room_id, kind="seat"))
        self.assertNotIn("pod_ready", self.presence(target, allow_private_profile=True))

    def test_pod_readiness_rejects_invalid_preferences_and_excludes_system_accounts(self):
        host_id, host = self.player("Room host")
        target_id, target = self.player("Ready player")
        room_id, _ = self.room(host_id)
        choice = {"format_profile": "commander_duel", "expected_minutes": 45}
        self.presence(target, pod_ready=choice)
        for patch in (
            {"format_profile": "traditional"}, {"expected_minutes": 0}, {"expected_minutes": 721},
            {"expected_minutes": True}, {"expected_minutes": "45"}, {"expected_minutes": 45.5},
        ):
            with self.subTest(patch=patch):
                invalid = target.post(PRESENCE, headers=BROWSER, json={
                    "available": True, "pod_ready": {**choice, **patch},
                })
                self.assertEqual(422, invalid.status_code, invalid.text)
                self.assertEqual(choice, self.presence(target)["pod_ready"])

        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE guest_sessions SET is_system_account = 1 WHERE guest_id = ?", (target_id,))
        self.assertEqual([], self.available(host, room_id, kind="seat"))
        self.assertEqual({"available": False, "invites": []}, self.presence(target, pod_ready=choice))

    def test_active_poll_reads_inbox_between_presence_renewals(self):
        host_id, host = self.player("Room host")
        _, target = self.player("Available player")
        room_id, _ = self.room(host_id)
        current = datetime.now(timezone.utc)
        with patch("server.room_presence._now", return_value=current):
            self.heartbeat(target)
            player, = self.available(host, room_id)
            self.assertEqual(200, self.invite(host, room_id, player["id"], "seat").status_code)
        with patch("server.room_presence._now", return_value=current + timedelta(seconds=5)):
            with patch.object(self.store, "_connection", wraps=self.store._connection) as connections:
                invitation, = self.heartbeat(target)
            self.assertEqual("seat", invitation["kind"])
            self.assertFalse(any(call.kwargs.get("write") for call in connections.call_args_list))
        with patch("server.room_presence._now", return_value=current + timedelta(seconds=31)):
            self.assertEqual([invitation], self.heartbeat(target))
        with patch("server.room_presence._now", return_value=current + timedelta(seconds=61)):
            self.assertEqual([player], self.available(host, room_id))
        with patch("server.room_presence._now", return_value=current + timedelta(seconds=92)):
            self.assertEqual([], self.available(host, room_id))

    def test_accepting_available_seat_preserves_an_existing_match_and_rechecks_capacity(self):
        target_id, target = self.player("Current player")
        opponent_id, _ = self.player("Current opponent")
        host_id, host = self.player("Next host")
        late_id, late = self.player("Another player")
        existing_room, existing_code = self.room(target_id, seats=2)
        self.store.join_room(opponent_id, invite_code=existing_code, seat="B")
        self.store.commit_started_game(
            existing_room, "active-match", "fixture", 0,
            expected_roster=(("A", target_id, None, 0), ("B", opponent_id, None, 0)),
            save_record=lambda: None,
        )
        next_room, _ = self.room(host_id, seats=2)
        self.heartbeat(target)
        self.heartbeat(late)
        online = {row["display_name"]: row["id"] for row in self.available(host, next_room)}
        self.assertEqual(200, self.invite(host, next_room, online["Current player"], "seat").status_code)
        self.assertEqual(200, self.invite(host, next_room, online["Another player"], "seat").status_code)
        invited, = self.heartbeat(target)
        stale, = self.heartbeat(late)

        self.assertEqual(200, self.accept(target, invited["id"]).status_code)
        self.assertEqual("B", self.store.guest_seat(next_room, target_id))
        self.assertEqual("A", self.store.game_membership("active-match", target_id)["seat"])
        self.assertEqual([], self.heartbeat(late))
        self.assertEqual(409, self.accept(late, stale["id"]).status_code)
        self.assertEqual(409, self.invite(host, next_room, online["Another player"], "seat").status_code)
        with self.assertRaises(StoreForbidden):
            self.store.guest_seat(next_room, late_id)

    def test_saved_playgroup_endpoints_are_retired(self):
        host_id, host = self.player("Host")
        room_id, _ = self.room(host_id, public=True)
        group_path = f"{PLAYGROUPS}/{'a' * 32}"
        for method, endpoint in (
            ("GET", PLAYGROUPS),
            ("POST", PLAYGROUPS),
            ("PATCH", group_path),
            ("DELETE", group_path),
            ("POST", f"/api/v1/rooms/{room_id}/playgroups/{'a' * 32}/invite"),
        ):
            with self.subTest(method=method, endpoint=endpoint):
                self.assertEqual(404, host.request(method, endpoint, headers=BROWSER).status_code)

    def test_auth_origin_csrf_and_strict_requests_for_mutations(self):
        host_id, host = self.player("Host")
        _, target = self.player("Target")
        room_id, _ = self.room(host_id, public=True)
        with TestClient(self.app, cookies={CSRF_COOKIE_NAME: BROWSER["X-CSRF-Token"]}) as anonymous:
            self.assertEqual(401, anonymous.get(PUBLIC).status_code)
            self.assertEqual(401, anonymous.post(PRESENCE, json={"available": True}, headers=BROWSER).status_code)
            self.assertEqual(401, anonymous.post(f"{PUBLIC}/{room_id}/join", headers=BROWSER).status_code)
        for headers in ({}, {"Origin": "http://testserver"}, {**BROWSER, "Origin": "https://foreign.invalid"},
                        {**BROWSER, "Origin": "http://testserver/resource"}):
            self.assertEqual(403, target.post(PRESENCE, headers=headers, json={"available": True}).status_code)
            self.assertEqual(403, target.post(f"{PUBLIC}/{room_id}/join", headers=headers).status_code)
        self.assertEqual(422, target.post(PRESENCE, headers=BROWSER, json={"available": 1}).status_code)
        self.assertEqual(422, target.post(
            PRESENCE, headers=BROWSER, json={"available": True, "allow_private_profile": "true"},
        ).status_code)
        self.assertEqual(422, target.post(PRESENCE, headers=BROWSER, json={"available": True, "guest_id": host_id}).status_code)
        self.assertEqual([], self.available(host, room_id))
        self.assertEqual(1, host.get(PUBLIC).json()["rooms"][0]["occupied"])
