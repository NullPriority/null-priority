"""Attack-trigger damage uses the declared creature's actual recipient."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class DeclaredAttackRecipientDamageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "declared-attack-recipient-damage.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "declared-attack-recipient-damage-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Declared attack recipient damage", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_raid_bombardment_keeps_departed_attacker_recipient_and_hits_the_original_walker(self):
        game = self.session(60367950)
        source = self.add(game.engine, "Raid Bombardment")
        departed = self.add(game.engine, "Grizzly Bears", ref="departing-attacker")
        remains = self.add(game.engine, "Grizzly Bears", ref="walker-attacker")
        large = self.add(game.engine, "Generic Bound Body", ref="large-attacker")
        walker = self.add(game.engine, "Jace Beleren", seat="C")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        walker.counters["loyalty"] = 3
        large.counters["+1/+1"] = 1
        for card in (departed, remains, large):
            card.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        life = {seat: game.state.players[seat].life for seat in "BCD"}
        self.attack(game, [(departed, "B"), (remains, walker.ref), (large, "D")])
        self.assertEqual(2, self.trigger_count(game, source))
        self.cast_for(game, "B", bounce, [departed.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[departed.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual(life["B"] - 1, game.state.players["B"].life)
        self.assertEqual(life["C"], game.state.players["C"].life)
        self.assertEqual(life["D"], game.state.players["D"].life)
        self.assertEqual(2, game.state.cards[walker.object_id].counters["loyalty"])
        self.replay(game, load=True)
