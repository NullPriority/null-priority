"""Resolve the announced optional graveyard target through the committed exile."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class OptionalCommittedGraveyardCopyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "optional-committed-graveyard-copy.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "optional-committed-graveyard-copy-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Optional graveyard copy", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_ardyn_can_decline_or_make_a_demon_copy_of_the_committed_exile(self):
        for accepts in (False, True):
            with self.subTest(accepts=accepts):
                game = self.session(60367730 + accepts)
                source = self.add(game.engine, "Ardyn, the Usurper")
                target = self.add(game.engine, "Ornithopter", zone="graveyard", seat="B")
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                self.target(game, "A", [target.ref] if accepts else [])
                self.assertEqual(1, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual("exile" if accepts else "graveyard", game.state.cards[target.object_id].zone)
                tokens = [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]
                self.assertEqual(int(accepts), len(tokens))
                if accepts:
                    token, = tokens
                    self.assertEqual("A", token.controller)
                    data = game.engine._effective_card_data(token)
                    self.assertEqual(({"artifact", "creature"}, {"demon"}), game.engine._type_parts(data["type_line"])[:2])
                    self.assertEqual(["B"], list(data["colors"]))
                    self.assertEqual((5, 5), tuple(
                        game.engine._numeric_stat(token.object_id, stat) for stat in ("power", "toughness")
                    ))
                    self.assertTrue({"flying", "haste", "lifelink", "menace"}.issubset(game.engine._combat_keywords(token)))
                self.replay(game, load=True)
