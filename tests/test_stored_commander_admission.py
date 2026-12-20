"""Authenticated room starts must validate the actual stored submission."""
import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from tests import test_server_app as rooms


class StoredCommanderAdmissionTests(unittest.TestCase):
    setUp = rooms.ServerApplicationTests.setUp
    tearDown = rooms.ServerApplicationTests.tearDown
    guest = rooms.ServerApplicationTests.guest
    auth = staticmethod(rooms.ServerApplicationTests.auth)
    _DECK_REVIEW_CACHE = rooms.ServerApplicationTests._DECK_REVIEW_CACHE
    _DECK_REVIEW_CACHE_LOCK = rooms.ServerApplicationTests._DECK_REVIEW_CACHE_LOCK
    _cached_deck_reviews = rooms.ServerApplicationTests._cached_deck_reviews
    create_ready_room = rooms.ServerApplicationTests.create_ready_room

    def test_paired_opponent_rechecked_privately_before_commit_and_retry(self):
        room, tokens = self.create_ready_room(2)
        path = f"/api/v1/rooms/{room}"
        runtime = self.client.app.state.runtime
        host = self.auth(tokens[0])
        owner = runtime.store.authenticate(tokens[0])["guest_id"]
        names = ["Elmar, Ulvenwald Informant", "Hargilde, Kindly Runechanter"]
        entries = [{"board": "commander", "name": name, "quantity": 1} for name in names]
        entries.extend({"board": "mainboard", "name": name, "quantity": 49}
                       for name in ("Forest", "Island"))
        body = {"name": "Private pair", "entries": entries}
        for invalid in ("both", ["partner", "partner—friends forever"]):
            refused = self.client.put(path + "/deck", headers=self.auth(tokens[1]),
                                      json={**body, "commander_pairing": invalid})
            self.assertEqual(422, refused.status_code)
        selected = "partner—friends forever"
        response = self.client.put(path + "/deck", headers=self.auth(tokens[1]),
                                   json={**body, "commander_pairing": selected})
        self.assertEqual(200, response.status_code, response.text)
        spec = runtime.store.start_spec(room, owner)
        deck_id = next(row[2] for row in spec.roster if row[0] == "B")
        valid = spec.decks["B"].to_dict()
        self.assertEqual(names, valid["commanders"])
        self.assertEqual(selected, valid["commander_pairing"])

        def store(definition):
            # Simulate an outdated stored list whose original ready flag survives.
            with runtime.store._connection() as connection:
                changed = connection.execute("UPDATE decks SET definition_json = ? WHERE deck_id = ?",
                                             (json.dumps(definition), deck_id))
                self.assertEqual(1, changed.rowcount)
                connection.commit()

        for count, land in ((48, "Forest"), (50, "Forest"), (49, "Swamp")):
            with self.subTest(count=count, land=land):
                invalid = deepcopy(valid)
                row = next(item for item in invalid["entries"] if item["name"] == "Forest")
                row.update(quantity=count, name=land)
                store(invalid)
                with patch.object(runtime, "_acquire_game_writer", wraps=runtime._acquire_game_writer) as lease:
                    rejected = self.client.post(path + "/start", headers=host, json={"first_player": "A"})
                    self.assertEqual(409, rejected.status_code, rejected.text)
                    self.assertEqual("A submitted deck needs a new format check before starting.",
                                     rejected.json()["detail"])
                    lease.assert_not_called()
                self.assertEqual(spec.roster, runtime.store.start_spec(room, owner).roster)
                self.assertEqual("open", self.client.get(path, headers=host).json()["room"]["status"])
                self.assertEqual([], list(self.settings.game_root.glob("*/manifest.json")))

        store({**valid, "commander_pairing": "partner"})
        refused = self.client.post(path + "/start", headers=host, json={"first_player": "B"})
        self.assertEqual(409, refused.status_code, refused.text)
        self.assertEqual("A submitted deck needs a commander pairing review.", refused.json()["detail"])
        self.assertEqual(spec.roster, runtime.store.start_spec(room, owner).roster)
        self.assertEqual([], list(self.settings.game_root.glob("*/manifest.json")))
        store(valid)
        started = self.client.post(path + "/start", headers=host, json={"first_player": "B"})
        self.assertEqual(200, started.status_code, started.text)
        game = runtime.manager.get(started.json()["game_id"]).service.session
        state = game.state
        zone = state.players["B"].zones["command"]
        self.assertCountEqual(names, [state.cards[oid].printed_name for oid in zone])
        self.assertEqual(2, len({state.cards[oid].commander_designation_id for oid in zone}))
        self.assertEqual(set("WURG"), game.engine._commander_identity("B"))
        self.assertEqual("trusted_only", state.config.semantic_policy)
        self.assertEqual(selected, state.players["B"].commander_pairing.value)
        self.assertNotIn("commander_pairing", state.players["A"].to_dict())
