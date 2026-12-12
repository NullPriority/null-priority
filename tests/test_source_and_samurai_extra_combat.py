"""The source's first declaration untaps the exact cohort and adds only combat."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class SourceAndSamuraiExtraCombatTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "source-and-samurai-extra-combat.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "source-and-samurai-extra-combat-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Source and Samurai", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_godo_untaps_only_source_and_controlled_samurai_then_inserts_one_combat(self):
        for leaves in (False, True):
            with self.subTest(leaves=leaves):
                game = self.session(60367790 + leaves)
                source = self.add(game.engine, "Godo, Bandit Warlord")
                samurai = self.add(game.engine, "Imperial Subduer", ref="other-owned-samurai")
                foreign = self.add(game.engine, "Imperial Subduer", seat="B", ref="foreign-samurai")
                bear = self.add(game.engine, "Grizzly Bears", ref="non-samurai")
                destroy = self.add(game.engine, "Murder", seat="B", zone="hand")
                source.acquired_control_turn_count = -1
                for card in (samurai, foreign, bear):
                    card.tapped = True
                self.assert_closed(game, source)
                self.prepare(game)
                for index in range(3):
                    self.add(game.engine, "Swamp", seat="B", ref=f"godo-murder-mana-{index}")
                self.checkpoint(game)
                self.attack(game, [(source, "D")])
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertEqual(1, self.trigger_count(game, source))
                first_combat = game.state.combat.damage_sequence_id
                original_turn = game.state.turn_sequence
                if leaves:
                    self.cast_for(game, "B", destroy, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(1, game.state.extra_combat_phases)
                self.assertFalse(game.state.cards[samurai.object_id].tapped)
                self.assertTrue(game.state.cards[bear.object_id].tapped)
                self.assertTrue(game.state.cards[foreign.object_id].tapped)
                if not leaves:
                    self.assertFalse(game.state.cards[source.object_id].tapped)
                self.until(game, lambda session: session.state.phase != "combat"
                           or session.state.combat.damage_sequence_id != first_combat)
                self.assertEqual(("combat", "beginning_combat", original_turn),
                                 (game.state.phase, game.state.step, game.state.turn_sequence))
                self.assertEqual(0, game.state.extra_combat_phases)
                if not leaves:
                    self.attack(game, [(game.state.cards[source.object_id], "D")])
                    self.assertEqual(0, self.trigger_count(game, source))
                self.replay(game, load=True)
