"""Exercise real card support separately from deck legality and snapshot drift."""
import unittest

from tests import test_server_app as rooms


class UnsupportedRoomTests(unittest.TestCase):
    setUp = rooms.ServerApplicationTests.setUp
    tearDown = rooms.ServerApplicationTests.tearDown
    guest = rooms.ServerApplicationTests.guest
    auth = staticmethod(rooms.ServerApplicationTests.auth)
    _DECK_REVIEW_CACHE = rooms.ServerApplicationTests._DECK_REVIEW_CACHE
    _DECK_REVIEW_CACHE_LOCK = rooms.ServerApplicationTests._DECK_REVIEW_CACHE_LOCK
    _cached_deck_reviews = rooms.ServerApplicationTests._cached_deck_reviews
    create_ready_room = rooms.ServerApplicationTests.create_ready_room

    def test_private_unsupported_card_refuses_start_then_basic_land_retry(self):
        room, tokens = self.create_ready_room(2)
        path = f"/api/v1/rooms/{room}"
        host, owner = map(self.auth, tokens)
        runtime = self.client.app.state.runtime
        card = "Panglacial Wurm"

        def submit(headers, decklist):
            response = self.client.put(path + "/deck", headers=headers, json={
                "name": "Forest", "commander": "Yargle and Multani", "decklist": decklist,
            })
            self.assertEqual(200, response.status_code, response.text)
            receipt = response.json()
            self.assertEqual("legal", receipt["format_legality"]["status"])
            checks = receipt["preflight"]
            self.assertFalse(checks["data_integrity_issue"])
            self.assertEqual(100, sum(checks[key] for key in (
                "fully_playable_cards", "partial_cards", "unresolved_cards",
            )))
            return checks

        def game_ids():
            with runtime.store._connection() as connection:
                return [row[0] for row in connection.execute(
                    "SELECT game_id FROM games WHERE room_id = ?", (room,),
                )]

        self.assertTrue(submit(host, "99 Forest")["card_behavior_ready"])
        checks = submit(owner, f"1 {card}\n98 Forest")
        self.assertFalse(checks["trusted_only_ready"])
        self.assertFalse(checks["card_behavior_ready"])
        self.assertEqual(1, checks["partial_cards"] + checks["unresolved_cards"])
        affected, = checks["affected_cards"]
        self.assertEqual(card, affected["name"])
        self.assertTrue(affected["reasons"])
        options = {"first_player": "A"}
        refused = self.client.post(path + "/start", headers=host, json=options)
        self.assertEqual(409, refused.status_code, refused.text)
        self.assertEqual([], game_ids())
        self.assertEqual([], list(self.settings.game_root.glob("*/manifest.json")))
        private = self.client.get(path, headers=owner)
        self.assertEqual(200, private.status_code, private.text)
        seat = private.json()["room"]["seats"][1]
        self.assertEqual("B", seat["seat"])
        self.assertEqual(checks, seat["deck"]["preflight"])
        public = self.client.get(path, headers=host)
        self.assertEqual(200, public.status_code, public.text)
        lobby = public.json()["room"]
        self.assertEqual("open", lobby["status"])
        self.assertIsNone(lobby["game_id"])
        self.assertNotIn("preflight", lobby["seats"][1]["deck"])
        for response in (public, refused):
            for secret in (card, *affected["reasons"]):
                self.assertNotIn(secret, str(response.json()))

        self.assertTrue(submit(owner, "99 Forest")["card_behavior_ready"])
        started = self.client.post(path + "/start", headers=host, json=options)
        self.assertEqual(200, started.status_code, started.text)
        game_id = started.json()["game_id"]
        self.assertEqual([game_id], game_ids())
        self.assertEqual(1, len(list(self.settings.game_root.glob("*/manifest.json"))))
        state = runtime.manager.get(game_id).service.session.state
        self.assertEqual("trusted_only", state.config.semantic_policy)
        self.assertNotIn(card, {item.printed_name for item in state.cards.values()})
