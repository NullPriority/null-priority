"""The source power change follows actual damage to the entry recipient."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class EntryDinosaurDamageResultTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "entry-dinosaur-damage-result.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "entry-dinosaur-damage-result-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Actual Dinosaur damage", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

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
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 4, "G": 2})
                self.checkpoint(game)
                self.cast_for(game, "A", dinosaur)
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertEqual(2, game.engine._numeric_stat(source.object_id, "power"))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2 if prevented else 4, game.engine._numeric_stat(source.object_id, "power"))
                self.assertEqual(0 if prevented else 2, game.state.cards[dinosaur.object_id].marked_damage)
                self.replay(game, load=True)
