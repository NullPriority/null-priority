"""Spectral Deluge reads Islands and affected creature toughness at resolution."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.island_toughness_return import CAPABILITY, payload_dependencies
from scripts.build_test_database import build_fixture_database


CARD = "Spectral Deluge"
COMMANDER = "Generic Bound Commander"


class SpectralDelugeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "spectral-deluge.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "spectral-deluge-cards.json"], database,
        )
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Spectral Deluge",
            [DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [COMMANDER],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _cast_deluge(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, CARD, zone="hand", ref="deluge-spell")
        for index in range(2):
            self.add(game.engine, "Island", ref=f"deluge-island-a-{index}")
        self.add(game.engine, "Island", seat="B", ref="deluge-island-b")
        self.add(game.engine, "Generic Bound Plains", ref="deluge-plains")
        creatures = {
            seat: self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"deluge-bear-{seat}")
            for seat in "ABD"
        }
        tall = self.add(game.engine, "Serra Angel", seat="C", ref="deluge-large-c")
        changed = self.add(game.engine, "Grizzly Bears", seat="B", ref="deluge-late-toughness")
        growth = self.add(game.engine, "Generic Bound Growth", seat="B", zone="hand", ref="deluge-growth")
        for card in (spell, growth):
            self.assert_closed(game, card)
        self.prepare(game, mana={"U": 2, "C": 4})
        game.state.players["B"].mana_pool["G"] = 1
        self.checkpoint(game)
        self.cast(game, "A", spell)
        return game, spell, creatures, tall, changed, growth

    def test_ordinary_deluge_uses_current_islands_and_creature_toughness(self):
        game, _, creatures, tall, changed, growth = self._cast_deluge(92236931)
        self.cast_for(game, "B", growth, [changed.ref])
        self.resolve_top(game)
        self.assertEqual(4, game.engine._numeric_stat(changed.object_id, "toughness"))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(
            {"A": "battlefield", "B": "hand", "D": "hand"},
            {seat: game.state.cards[card.object_id].zone for seat, card in creatures.items()},
        )
        self.assertEqual("battlefield", game.state.cards[tall.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[changed.object_id].zone)
        self.replay(game, load=True)

    def test_exact_spell_requires_the_island_qualified_public_return(self):
        card = self.db.lookup(CARD, fuzzy=False)
        result = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", result.status, result.material_residuals)
        node, = [row for row in result.faces[0].nodes if row.event == "resolve"]
        self.assertIn(CAPABILITY, node.capability_dependencies)
        effect, = node.effects
        altered = {**effect, "set": {**effect["set"], "seat_relation": "any"}}
        with self.assertRaises(ValueError):
            payload_dependencies(altered)

    def test_live_island_count_mutation_changes_original_deluge_result(self):
        game, _, creatures, *_ = self._cast_deluge(92236932)
        with patch("quorune.rules.island_toughness_return.current_live_battlefield_count", return_value=1):
            self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[creatures["B"].object_id].zone)
        self.assertEqual("battlefield", game.state.cards[creatures["D"].object_id].zone)
