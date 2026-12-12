"""A landmark threshold reads the source only after Scry and the counter placement."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class LandmarkCounterTransformTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "landmark-counter-transform.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "landmark-counter-transform-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Landmark transform", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_treasure_map_finishes_scry_then_uses_current_or_departed_landmark_count(self):
        for index, (initial, leaves, treasure_count) in enumerate(((2, False, 3), (3, True, 3), (2, True, 0))):
            with self.subTest(initial=initial, leaves=leaves):
                game = self.session(60363235 + index)
                source = self.add(game.engine, "Treasure Map // Treasure Cove")
                source.counters["landmark"] = initial
                destroy = self.add(game.engine, "Disenchant", seat="B", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 1})
                game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
                self.checkpoint(game)
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                activation, = (row for row in options if row["id"].startswith(f"activate:{source.ref}:"))
                result = game.act("pilot:A", {"action_id": activation["id"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                if leaves:
                    self.cast_for(game, "B", destroy, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)

                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                schema = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
                self.assertEqual("ordered_partition", schema["shape"])
                self.assertEqual(1, len(schema["legal_refs"]))
                self.assertFalse(any(card.is_token for card in game.state.cards.values()))
                if not leaves:
                    self.assertEqual(initial, game.state.cards[source.object_id].counters["landmark"])

                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose",
                                             "cards": {"top": schema["legal_refs"], "bottom": []}})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[source.object_id]
                self.assertFalse(current.counters)
                self.assertEqual("graveyard" if leaves else "battlefield", current.zone)
                if not leaves:
                    self.assertEqual("Treasure Cove", game.engine._effective_card_data(current)["name"])
                treasures = [card for card in game.state.cards.values() if card.is_token
                             and card.printed_name == "Treasure Token" and card.controller == "A"]
                self.assertEqual(treasure_count, len(treasures))
                self.replay(game, load=True)
