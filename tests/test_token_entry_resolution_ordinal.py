"""Normal token entries use their original triggered ability's resolution order."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class TokenEntryResolutionOrdinalTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "token-entry-resolution-ordinal.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "token-entry-resolution-ordinal-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Token entry ordinal", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_belladonna_counts_four_resolutions_and_only_the_first_three_apply_results(self):
        game = self.session(60363229)
        source = self.add(game.engine, "Belladonna Took")
        foreign = self.add(game.engine, "Generic Bound Body", seat="B")
        tokens = [self.add(game.engine, spell, zone="hand") for spell in ("Raise the Alarm", "Gather the Townsfolk")]
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 2, "W": 2})
        self.checkpoint(game)

        for index, spell in enumerate(tokens):
            self.cast_for(game, "A", spell, reserve={"W": 1} if index == 0 else None)
            hand = len(game.state.players["A"].zones["hand"])
            pending = self.resolve(game)
            self.assertEqual(("trigger.order", ["A"]), (pending.kind, pending.actors))
            row = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
            self.assertEqual(2, len(row))
            game = self.replay(game, load=True)
            result = game.act("pilot:A", {"action_id": "order", "triggers": [trigger["id"] for trigger in row]})
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(41, game.state.players["A"].life)
            self.assertEqual(hand + (1 if index == 0 else 0), len(game.state.players["A"].zones["hand"]))

        created = [card for card in game.state.cards.values() if card.is_token and card.controller == "A"
                   and card.zone == "battlefield"]
        self.assertEqual(4, len(created))
        self.assertEqual([1] * 4, [card.counters.get("+1/+1") for card in created])
        self.assertEqual({"+1/+1": 1}, game.state.cards[source.object_id].counters)
        self.assertEqual({}, game.state.cards[foreign.object_id].counters)
        self.replay(game, load=True)
