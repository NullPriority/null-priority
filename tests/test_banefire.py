import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.announced_x_damage_protection import CAPABILITY
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class BanefireTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="banefire.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "banefire-cards.json",
        ),
        deck_name="Banefire",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
    )

    def test_banefire_announced_x_protects_the_spell_and_its_damage(self):
        for x, counter in ((4, True), (4, False), (5, True)):
            with self.subTest(x=x, counter=counter):
                game = self.session(61512680 + x)
                spell = self.add(game.engine, "Banefire", zone="hand")
                ward = self.add(game.engine, "Mending Hands", seat="B", zone="hand")
                self.add(game.engine, "Generic Bound Plains", seat="B", ref="banefire-ward-mana")
                if counter:
                    counterspell = self.add(game.engine, "Counterspell", seat="B", zone="hand")
                    for i in range(2):
                        self.add(game.engine, "Island", seat="B", ref=f"banefire-counter-mana-{i}")
                scenario.prepare_checkpoint(self, game, spell, mana={"C": x, "R": 1})
                self.priority(game, "A")
                result = game.act("pilot:A", {"action_id": "cast:" + spell.ref, "x": x, "targets": ["B"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                original, = game.state.stack
                if counter:
                    self.cast_for(game, "B", counterspell, [original.ref])
                    self.resolve_top(game)
                    surviving = any(item.ref == original.ref for item in game.state.stack)
                    self.assertEqual(x >= 5, surviving)
                    if not surviving:
                        self.assertEqual(40, game.state.players["B"].life)
                        self.replay(game, load=True)
                        continue
                self.cast_for(game, "B", ward, ["B"])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(40 if x < 5 else 35, game.state.players["B"].life)
                self.replay(game, load=True)

    def test_banefire_requires_the_exact_announced_x_protection_capability(self):
        self.assert_requires_capability("5eff8a06-e0d6-435a-a7c0-db9f9d98636a", CAPABILITY)

    def test_banefire_ignoring_high_x_is_detected(self):
        test = type(self)("test_banefire_announced_x_protects_the_spell_and_its_damage")
        with patch("_quorune_rules_native.native_protected_announced_x_is_high", return_value=False):
            self.assert_mutation_detected(test)
