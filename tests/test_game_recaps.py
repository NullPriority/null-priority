from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from quorune.deck import DeckDefinition, DeckEntry
from quorune.profiles import deck_list_fingerprint
from server.game_recap_routes import register_game_recap_routes
from server.game_recaps import initialize_game_recaps
from server.store import ServerStore, utc_now


GAME = "a" * 32


class GameRecapTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = ServerStore(Path(temporary.name) / "server.sqlite3")
        self.host, host_token = self.store.create_guest("Host")
        self.pilot, pilot_token = self.store.create_guest("Pilot")
        _, outsider_token = self.store.create_guest("Host")
        self.host_request = self.bearer(host_token)
        self.pilot_request = self.bearer(pilot_token)
        self.outsider_request = self.bearer(outsider_token)
        room, invite = self.store.create_room(self.host["guest_id"], seed=4, player_count=2, visibility="public")
        self.room = room["room_id"]
        self.store.join_room(self.pilot["guest_id"], invite_code=invite, seat="B")
        self.host_deck = self.draft(self.host, "Host public deck", public=True)
        self.pilot_deck = self.draft(self.pilot, "Pilot public deck", public=True)
        self.private_deck = self.draft(self.pilot, "Pilot private deck", public=False)
        self.other_list = self.draft(self.pilot, "Different list", public=True, land="Forest")
        now = utc_now()
        with self.store._connection(write=True) as db:
            initialize_game_recaps(db)
            db.execute("INSERT INTO games VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (GAME, self.room, "complete", "unused", 42, now, now))
            for seat, deck in (("A", self.host_deck), ("B", self.pilot_deck)):
                db.execute("UPDATE room_seats SET deck_id=? WHERE room_id=? AND seat=?", (deck, self.room, seat))

        self.pages = []
        self.released = True
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=self.store, actor=self.actor, game_summary=self.game_summary)
        register_game_recap_routes(app, may_release_public_result=lambda _store, _game, _revision: self.released)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.path = f"/api/v1/games/{GAME}/recap"

    @staticmethod
    def bearer(token):
        return {"Authorization": "Bearer " + token}

    def draft(self, guest, name, *, public, land="Swamp"):
        deck = DeckDefinition(name, [DeckEntry(land, 99, "mainboard")], ["Yargle and Multani"])
        return self.store.save_library_deck(guest["guest_id"], deck, fingerprint=deck_list_fingerprint(deck),
                                            previous_id=None, public=public)["id"]

    async def actor(self, game):
        self.assertEqual(GAME, game)
        return self

    async def game_summary(self, game, guest):
        return {**self.store.game_summary(game, guest), "winner": "B", "draw": False, "turn_sequence": 7}

    async def public_events(self, *, before, newest, limit):
        self.assertTrue(newest)
        self.pages.append(before)
        if before is None:
            return {"has_more": True, "next_before": 30, "events": [
                {"id": 35, "code": "card.discard", "importance": 3, "summary": "Seat A discarded a Swamp."},
                {"id": 31, "code": "priority.pass", "importance": 3, "summary": "Routine pass"},
            ]}
        return {"has_more": False, "next_before": 20, "events": [
            {"id": 29, "code": "combat.damage", "importance": 3, "summary": "Yargle and Multani dealt 18 combat damage."},
            {"id": 20, "code": "hand.look", "importance": 3, "summary": "Hidden cards inside a private look"},
        ]}

    def publish(self, *, actor=None, published=True, revision=42):
        return self.client.put(self.path + "/publication", headers=actor or self.host_request,
                               json={"revision": revision, "published": published})

    def approve(self, deck_id, *, actor=None):
        return self.client.put(self.path + "/deck", headers=actor or self.pilot_request,
                               json={"revision": 42, "deck_id": deck_id})

    def read(self):
        return self.client.get(self.path, headers=self.outsider_request)

    def test_host_controls_publication_and_only_projected_highlights_are_saved(self):
        self.assertEqual(404, self.read().status_code)
        self.assertEqual(401, self.client.get(self.path).status_code)
        self.assertEqual(403, self.publish(actor=self.pilot_request).status_code)
        self.assertEqual(403, self.publish(actor=self.outsider_request).status_code)
        self.assertEqual(409, self.publish(revision=41).status_code)
        self.assertEqual([], self.pages)
        result = self.publish()
        self.assertEqual(200, result.status_code, result.text)
        self.assertEqual([None, 30], self.pages)
        public = self.read()
        self.assertEqual("no-store", public.headers["Cache-Control"])
        self.assertEqual([29, 35], [play["id"] for play in public.json()["highlights"]])
        self.assertEqual("B", public.json()["winner"])
        self.assertEqual([], public.json()["decks"])
        self.assertNotIn("Hidden cards", public.text)
        self.assertNotIn(self.room, public.text)
        self.assertEqual(200, self.publish(published=False).status_code)
        self.assertEqual(404, self.read().status_code)

    def test_seat_approval_cannot_link_another_player_or_private_or_different_decks(self):
        for deck_id in (self.host_deck, self.private_deck, self.other_list):
            self.assertEqual(403, self.approve(deck_id).status_code)
        self.assertEqual(403, self.approve(self.pilot_deck, actor=self.outsider_request).status_code)
        self.assertEqual(200, self.approve(self.pilot_deck).status_code)
        self.assertEqual(200, self.publish().status_code)
        self.assertEqual([{"seat": "B", "id": self.pilot_deck, "name": "Pilot public deck"}], self.read().json()["decks"])
        self.assertEqual(200, self.approve(None).status_code)
        self.assertEqual([], self.read().json()["decks"])
        self.assertEqual(200, self.approve(self.pilot_deck).status_code)
        with self.store._connection(write=True) as db:
            db.execute("UPDATE decks SET library_public=0 WHERE deck_id=?", (self.pilot_deck,))
        self.assertEqual([], self.read().json()["decks"])

    def test_delayed_public_result_uses_exact_release_guard_and_invite_room_stays_private(self):
        self.released = False
        self.assertEqual(409, self.publish().status_code)
        self.assertEqual([], self.pages)
        self.released = True
        self.assertEqual(200, self.publish().status_code)
        self.released = False
        self.assertEqual(404, self.read().status_code)
        self.released = True
        with self.store._connection(write=True) as db:
            db.execute("UPDATE rooms SET visibility='invite' WHERE room_id=?", (self.room,))
        self.assertEqual(404, self.read().status_code)
