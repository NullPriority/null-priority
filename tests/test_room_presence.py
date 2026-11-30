from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.request_auth import COOKIE_NAME, CSRF_COOKIE_NAME, PrivateResponseHeaders
from server.room_presence import initialize_room_presence, register_room_presence_routes
from server.store import ServerStore, StoreForbidden


PUBLIC = "/api/v1/public/rooms"
PRESENCE = "/api/v1/me/presence"
INVITES = "/api/v1/me/invites"
BROWSER = {"Origin": "http://testserver", "X-CSRF-Token": "fixture-csrf"}


class RoomPresenceTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = ServerStore(Path(temporary.name) / "presence.sqlite3")
        with self.store._connection(write=True) as connection:
            initialize_room_presence(connection)
            initialize_room_presence(connection)
        self.app = FastAPI()
        self.app.state.runtime = SimpleNamespace(store=self.store)
        self.app.add_middleware(PrivateResponseHeaders)
        register_room_presence_routes(self.app)

    def player(self, name):
        guest, token = self.store.create_guest(name)
        client = TestClient(self.app, cookies={COOKIE_NAME: token, CSRF_COOKIE_NAME: BROWSER["X-CSRF-Token"]})
        self.addCleanup(client.close)
        return guest["guest_id"], client

    def room(self, owner, *, public=False, seats=4):
        room, code = self.store.create_room(owner, seed=1, player_count=seats, visibility="public" if public else "invite")
        return room["room_id"], code

    def heartbeat(self, client, available=True):
        response = client.post(PRESENCE, json={"available": available}, headers=BROWSER)
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual("private, no-store", response.headers["Cache-Control"])
        return response.json()["invites"]

    def available(self, client, room_id):
        response = client.get(f"/api/v1/rooms/{room_id}/online-players")
        self.assertEqual(200, response.status_code, response.text)
        return response.json()["players"]

    def invite(self, client, room_id, player_id, kind):
        return client.post(f"/api/v1/rooms/{room_id}/player-invites", headers=BROWSER,
                           json={"player_id": player_id, "kind": kind})

    def accept(self, client, invite_id):
        return client.post(f"{INVITES}/{invite_id}/accept", headers=BROWSER)

    def dismiss(self, client, invite_id):
        return client.delete(f"{INVITES}/{invite_id}", headers=BROWSER)

    def test_public_directory_and_atomic_join_reuse_ordinary_membership(self):
        host_id, host = self.player("Public host")
        _, viewer = self.player("Joining player")
        _, other = self.player("Other player")
        public, code = self.room(host_id, public=True, seats=2)
        hidden, _ = self.room(host_id)
        running, _ = self.room(host_id, public=True)
        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE rooms SET status = 'active' WHERE room_id = ?", (running,))
        directory = viewer.get(PUBLIC)
        self.assertEqual(200, directory.status_code)
        self.assertEqual("private, no-store", directory.headers["Cache-Control"])
        rows = directory.json()["rooms"]
        self.assertEqual([public], [row["room_id"] for row in rows])
        self.assertEqual({"room_id", "host_name", "seat_count", "occupied", "status", "format_profile"}, set(rows[0]))
        self.assertEqual(("Public host", 2, 1, "open"), tuple(rows[0][key] for key in
                         ("host_name", "seat_count", "occupied", "status")))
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
        self.assertEqual([], host.get(PUBLIC).json()["rooms"])

    def test_invite_is_target_only_short_lived_and_consumed_by_the_seat_grant(self):
        host_id, host = self.player("Private host")
        member_id, member = self.player("Seated member")
        target_id, target = self.player("Available invitee")
        outsider_id, outsider = self.player("Uninvited")
        room_id, private_code = self.room(host_id)
        self.store.join_room(member_id, invite_code=private_code, seat="B")
        self.store.join_spectator(outsider_id, invite_code=private_code)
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

    def test_running_private_room_requires_watch_and_never_grants_a_midgame_seat(self):
        host_id, host = self.player("Game host")
        watcher_id, watcher = self.player("Watcher")
        _, seat_target = self.player("Late seat")
        room_id, _ = self.room(host_id)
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
        self.assertEqual(404, watcher.post(f"{PUBLIC}/{room_id}/join", headers=BROWSER).status_code)

    def test_opt_out_expiry_dismissal_and_removed_sender_invalidate_eligibility(self):
        host_id, host = self.player("Room host")
        member_id, member = self.player("Departing sender")
        target_id, target = self.player("Presence target")
        room_id, code = self.room(host_id)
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
        self.assertEqual(200, self.invite(host, room_id, second["id"], "watch").status_code)
        expires, = self.heartbeat(target)
        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE room_player_presence SET expires_at = ? WHERE guest_id = ?", ("2000", target_id))
            connection.execute("UPDATE room_player_invites SET expires_at = ? WHERE invite_id = ?", ("2000", expires["id"]))
        self.assertEqual([], self.available(host, room_id))
        self.assertEqual(404, self.accept(target, expires["id"]).status_code)
        self.assertEqual([], self.heartbeat(target))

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
        self.assertEqual(422, target.post(PRESENCE, headers=BROWSER, json={"available": True, "guest_id": host_id}).status_code)
        self.assertEqual([], self.available(host, room_id))
        self.assertEqual(1, host.get(PUBLIC).json()["rooms"][0]["occupied"])
