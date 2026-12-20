"""An ordinary room start is separate from strict format readiness."""
import unittest

from tests import test_server_app as rooms


class WorfRoomTests(unittest.TestCase):
    setUp = rooms.ServerApplicationTests.setUp
    tearDown = rooms.ServerApplicationTests.tearDown
    guest = rooms.ServerApplicationTests.guest
    auth = staticmethod(rooms.ServerApplicationTests.auth)
    _DECK_REVIEW_CACHE = rooms.ServerApplicationTests._DECK_REVIEW_CACHE
    _DECK_REVIEW_CACHE_LOCK = rooms.ServerApplicationTests._DECK_REVIEW_CACHE_LOCK
    _cached_deck_reviews = rooms.ServerApplicationTests._cached_deck_reviews
    create_ready_room = rooms.ServerApplicationTests.create_ready_room

    def test_worf_pending_format_and_ordinary_four_player_start(self):
        room, tokens = self.create_ready_room(4)
        path = f"/api/v1/rooms/{room}"
        host = self.auth(tokens[0])
        worf = "Worf, Son of Mogh"

        def submit(cards):
            return self.client.put(path + "/deck", headers=host, json={
                "name": "Private bridge list", "commander": worf, "decklist": cards,
            })

        uploaded = submit("50 Plains\n49 Mountain")
        self.assertEqual(200, uploaded.status_code, uploaded.text)
        deck = uploaded.json()
        self.assertEqual("legal", deck["format_legality"]["status"])
        rejected = submit("50 Plains\n48 Mountain\n1 Island")
        self.assertEqual(409, rejected.status_code, rejected.text)
        self.assertIn("Color identity warning: Island", rejected.text)
        saved = self.client.get(path + "/deck", headers=host)
        self.assertEqual(200, saved.status_code, saved.text)
        self.assertEqual(deck["deck"]["deck_id"], saved.json()["source_deck_id"])

        checks = deck["preflight"]
        self.assertEqual(100, checks["fully_playable_cards"])
        self.assertEqual(0, checks["partial_cards"])
        self.assertEqual(0, checks["unresolved_cards"])
        self.assertFalse(checks["data_integrity_issue"])
        self.assertIs(checks["card_rules_ready"], True)
        self.assertIs(checks["format_verification_pending"], True)
        self.assertIs(checks["trusted_only_ready"], False)

        started = self.client.post(path + "/start", headers=host, json={"first_player": "A"})
        self.assertEqual(200, started.status_code, started.text)
        game_id = started.json()["game_id"]
        state = self.client.app.state.runtime.manager.get(game_id).service.session.state
        self.assertEqual("trusted_only", state.config.semantic_policy)
        zone = state.players["A"].zones["command"]
        self.assertEqual([worf], [state.cards[oid].printed_name for oid in zone])
        for seat, token in zip("ABCD", tokens, strict=True):
            with self.subTest(seat=seat):
                view = self.client.get(f"/api/v1/games/{game_id}/state?full=true",
                                       headers=self.auth(token))
                self.assertEqual(200, view.status_code, view.text)
                packet = view.json()["packet"]
                self.assertEqual(f"pilot:{seat}", packet["principal"])
                players = packet["state"]["players"]
                self.assertEqual(set("ABCD"), set(players))
                self.assertEqual({seat}, {k for k, v in players.items() if "hand" in v})
