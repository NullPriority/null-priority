import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class RousingTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "rousing.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "precons-finish-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Rousing", [DeckEntry(commander, 1, "commander"),
                                             DeckEntry("Generic Bound Plains", 30)], [commander])

    def test_rousing_withdrawal(self):
        self.assert_requires_capability("515c522f-51d5-4f6d-b9b1-ea3c7f6a378e",
                                        "mana.production.opponent_hand_self_suspend")

    def test_hand_mana_suspend_dependency_mapping(self):
        from quorune.rules.capabilities import capability_covered_mechanics
        from quorune.rules.cast_spell_suspend import (
            HAND_MANA_SUSPEND, cast_spell_suspend_node_capabilities, hand_mana_suspend_shape,
        )
        effects, schema, mechanics = hand_mana_suspend_shape()
        deps = cast_spell_suspend_node_capabilities(
            effects=effects, target_schema=schema, mechanics=mechanics)
        self.assertIn(HAND_MANA_SUSPEND, capability_covered_mechanics(deps))
        without = set(deps) - {"mana.production.opponent_hand_self_suspend"}
        self.assertNotIn(HAND_MANA_SUSPEND, capability_covered_mechanics(without))

    def test_rousing_mutation(self):
        from quorune.compiler.cast_spell_suspend_templates import draw_then_self_suspend_template
        from quorune.rules.cast_spell_suspend import cast_spell_suspend_node_capabilities
        text = self.db.by_oracle_id("515c522f-51d5-4f6d-b9b1-ea3c7f6a378e").oracle_text.splitlines()[0]
        _, effects, schema, mechanics = draw_then_self_suspend_template(text, source_name="Rousing Refrain")
        self.assertIsNone(draw_then_self_suspend_template(text.replace("three", "four"),
                                                         source_name="Rousing Refrain"))
        self.assertEqual((), cast_spell_suspend_node_capabilities(
            effects=effects, target_schema={**schema, "player_relation": "any"}, mechanics=mechanics))

    def test_hand_mana_suspend(self):
        game = self.session(92235694)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, "Rousing Refrain", zone="hand")
        self.add(game.engine, "Generic Bound Plains", seat="B", zone="hand", ref="extra-hand")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"R": 3, "C": 3})
        self.checkpoint(game)
        offered = self.action(game, "A", spell)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": offered["id"], "targets": ["A"],
                                              "pay": "auto", "reserve": {}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "A", spell, ["B"], reserve={"R": 1})
        count = len(game.state.players["B"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        live = game.state.cards[spell.object_id]
        self.assertEqual(("exile", 3), (live.zone, live.counters.get("time")))
        self.assertEqual(count + 1, game.state.players["A"].mana_pool.get("R"))
        game = self.replay(game, load=True)
        step = game.state.step
        self.until(game, lambda session: session.state.step != step)
        self.assertEqual(count, game.state.players["A"].mana_pool.get("R"))
        self.replay(game, load=True)
