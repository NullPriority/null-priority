"""Apply characteristics only to the original other creature that entered."""

import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class OtherControlledEntryPumpTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="other-controlled-entry-pump.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "other-controlled-entry-pump-cards.json",
        ),
        deck_name="Controlled entry",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
    )

    def test_battledriver_pumps_its_other_entrant_and_lets_it_attack_this_turn(self):
        game = self.session(60367710)
        source = self.add(game.engine, "Ogre Battledriver", zone="hand")
        earlier = self.add(game.engine, "Grizzly Bears", ref="earlier-bear")
        entrant = self.add(game.engine, "Grizzly Bears", zone="hand", ref="new-bear")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 3, "R": 2, "G": 1})
        self.cast_for(game, "A", source, reserve={"G": 1})
        self.resolve_top(game)
        self.assertEqual(0, self.trigger_count(game, source))
        self.cast(game, "A", entrant)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((4, 2), tuple(
            game.engine._numeric_stat(entrant.object_id, stat) for stat in ("power", "toughness")
        ))
        self.assertEqual(2, game.engine._numeric_stat(earlier.object_id, "power"))
        self.assertEqual(3, game.engine._numeric_stat(source.object_id, "power"))
        self.attack(game, [(game.state.cards[entrant.object_id], "B")])
        self.assertIn(entrant.object_id, game.state.combat.attackers)
        self.replay(game, load=True)
