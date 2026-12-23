"""Prevention mills twice the incoming damage, even when prevention fails."""
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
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
    setUpClass = native_fixture.native_database_setup(
        filename='prevention-mill.sqlite3',
        sources=(
            'bound-effect-program-cards.json',
            'static-incarnation-prevention-cards.json',
            'prevention-double-mill-cards.json',
        ),
        deck_name='Prevention',
        commander='Generic Bound Commander',
        land='Generic Bound Plains',
    )

    def test_controller_takes_only_unpreventable_damage_but_mills_for_both(self):
        game = self.session(708292)
        source = self.add(game.engine, "Angel of Suffering", seat="B")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        skullcrack = self.add(game.engine, "Skullcrack", zone="hand")
        for card in (source, bolt, skullcrack):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"R": 2, "C": 1})
        life = game.state.players["B"].life
        library = len(game.state.players["B"].zones["library"])
        for spell, damage, milled in ((bolt, 0, 6), (skullcrack, 3, 12)):
            self.cast_for(game, "A", spell, ["B"])
            self.assertIsNone(self.resolve(game))
            self.assertEqual(life - damage, game.state.players["B"].life)
            self.assertEqual(library - milled, len(game.state.players["B"].zones["library"]))
            self.assertEqual(milled, len(game.state.players["B"].zones["graveyard"]))
            game = self.replay(game, load=True)
