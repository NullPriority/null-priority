"""Knollspine Dragon reads actual turn damage to its announced opponent for one optional redraw."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Knollspine Dragon"
COMMANDER = "Generic Bound Commander"


class KnollspineDragonTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "knollspine.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "knollspine-dragon-cards.json"], database,
        )
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Knollspine Dragon",
            [DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [COMMANDER],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _enter_dragon(self, seed, *, target):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD, zone="hand", ref="knollspine-dragon")
        bolt = self.add(game.engine, "Lightning Bolt", seat="C", zone="hand", ref="knollspine-bolt")
        for index in range(2):
            self.add(game.engine, "Generic Bound Body", zone="hand", ref=f"knollspine-hand-{index}")
        for card in (source, bolt):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 5, "R": 2})
        game.state.players["C"].mana_pool["R"] = 1
        self.checkpoint(game)
        self.cast_for(game, "C", bolt, ["B"])
        self.resolve_top(game)
        self.assertEqual([40, 37, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.target(game, "A", [target])
        return game

    def _choose(self, game, choice):
        result = game.act("pilot:A", {"action_id": "choose", "choice": choice})
        self.assertTrue(result.ok, result.summary)

    def _order_discard(self, game, original):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        legal = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        self.assertEqual("bottom_to_top", legal["order"])
        self.assertEqual(set(original), set(legal["legal_refs"]))
        result = game.act("pilot:A", {"action_id": "choose", "cards": original})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))

    @staticmethod
    def _hand_refs(game):
        return [game.state.cards[object_id].ref for object_id in game.state.players["A"].zones["hand"]]

    def test_enters_targets_opponent_and_only_controller_can_discard_for_actual_damage(self):
        game = self._enter_dragon(92238261, target="B")
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        original = self._hand_refs(game)
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "choice": "discard_and_draw"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertNotIn("knollspine-hand-0", json.dumps(game.packet("pilot:B", full=True)))
        self._choose(game, "discard_and_draw")
        self._order_discard(game, original)
        self.assertEqual(3, len(self._hand_refs(game)))
        self.assertTrue(set(original).isdisjoint(self._hand_refs(game)))
        self.replay(game, load=True)

    def test_declining_or_choosing_an_undamaged_opponent_has_exact_results(self):
        for accept in (False, True):
            with self.subTest(accept=accept):
                game = self._enter_dragon(92238262 + int(accept), target="D")
                original = self._hand_refs(game)
                self.assertEqual(["A"], self.resolve(game).actors)
                if accept:
                    self._choose(game, "discard_and_draw")
                    self._order_discard(game, original)
                    self.assertEqual([], self._hand_refs(game))
                else:
                    self._choose(game, "decline")
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(original, self._hand_refs(game))
                self.replay(game, load=True)

    def test_native_damage_sum_mutation_changes_ordinary_redraw(self):
        game = self._enter_dragon(92238264, target="B")
        original = self._hand_refs(game)
        with patch("_quorune_rules_native.native_committed_player_damage_total", return_value=0):
            self.assertEqual(["A"], self.resolve(game).actors)
        self._choose(game, "discard_and_draw")
        self._order_discard(game, original)
        self.assertEqual([], self._hand_refs(game))
