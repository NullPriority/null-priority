"""Prevention mills twice the incoming damage, even when prevention fails."""
import tempfile
from pathlib import Path
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class PreventionDoubleMillTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "prevention-mill.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "static-incarnation-prevention-cards.json",
            "prevention-double-mill-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Prevention", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_controller_takes_only_unpreventable_damage_but_mills_for_both(self):
        game = self.session(708292)
        source = self.add(game.engine, "Angel of Suffering", seat="B")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        skullcrack = self.add(game.engine, "Skullcrack", zone="hand")
        for card in (source, bolt, skullcrack):
            self.assert_closed(game, card)
        self.prepare(game, mana={"R": 2, "C": 1})
        self.checkpoint(game)
        life = game.state.players["B"].life
        library = len(game.state.players["B"].zones["library"])
        for spell, damage, milled in ((bolt, 0, 6), (skullcrack, 3, 12)):
            self.cast_for(game, "A", spell, ["B"])
            self.assertIsNone(self.resolve(game))
            self.assertEqual(life - damage, game.state.players["B"].life)
            self.assertEqual(library - milled, len(game.state.players["B"].zones["library"]))
            self.assertEqual(milled, len(game.state.players["B"].zones["graveyard"]))
            game = self.replay(game, load=True)
