"""The source power change follows actual damage to the entry recipient."""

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


class EntryDinosaurDamageResultTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="entry-dinosaur-damage-result.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "entry-dinosaur-damage-result-cards.json",
        ),
        deck_name="Actual Dinosaur damage",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
    )

    def test_marauding_raptor_pumps_only_after_actual_damage_to_the_entering_dinosaur(self):
        for prevented in (False, True):
            with self.subTest(prevented=prevented):
                game = self.session(60363232 + prevented)
                source = self.add(game.engine, "Marauding Raptor")
                dinosaur = self.add(game.engine, "Colossal Dreadmaw", zone="hand")
                if prevented:
                    wanderer = self.add(game.engine, "The Wanderer")
                    wanderer.counters["loyalty"] = 5
                    self.assert_closed(game, wanderer)
                scenario.prepare_checkpoint(self, game, source, mana={"C": 4, "G": 2})
                self.cast_for(game, "A", dinosaur)
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertEqual(2, game.engine._numeric_stat(source.object_id, "power"))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2 if prevented else 4, game.engine._numeric_stat(source.object_id, "power"))
                self.assertEqual(0 if prevented else 2, game.state.cards[dinosaur.object_id].marked_damage)
                self.replay(game, load=True)
