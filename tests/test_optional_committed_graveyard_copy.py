"""Resolve the announced optional graveyard target through the committed exile."""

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


class OptionalCommittedGraveyardCopyTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="optional-committed-graveyard-copy.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "optional-committed-graveyard-copy-cards.json",
        ),
        deck_name="Optional graveyard copy",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
    )

    def test_ardyn_can_decline_or_make_a_demon_copy_of_the_committed_exile(self):
        for accepts in (False, True):
            with self.subTest(accepts=accepts):
                game = self.session(60367730 + accepts)
                source = self.add(game.engine, "Ardyn, the Usurper")
                target = self.add(game.engine, "Ornithopter", zone="graveyard", seat="B")
                scenario.prepare_checkpoint(self, game, source)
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
