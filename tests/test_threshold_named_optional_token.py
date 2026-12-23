"""A nested named token stays in the original optional threshold result."""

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


class ThresholdNamedOptionalTokenTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="threshold-named-optional-token.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "threshold-named-optional-token-cards.json",
        ),
        deck_name="Named threshold token",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
    )

    def test_kiora_checks_threshold_twice_and_offers_its_exact_legendary_token(self):
        for index, (cards, remove, choice) in enumerate(((6, False, None), (7, True, None),
                                                        (7, False, "decline"), (7, False, "apply"))):
            with self.subTest(cards=cards, remove=remove, choice=choice):
                game = self.session(60367920 + index)
                source = self.add(game.engine, "Kiora, the Rising Tide")
                crypt = self.add(game.engine, "Tormod's Crypt", seat="B")
                for number in range(cards):
                    self.add(game.engine, "Grizzly Bears", zone="graveyard", ref=f"threshold-{number}")
                source.acquired_control_turn_count = -1
                scenario.prepare_checkpoint(self, game, source)
                self.attack(game, [(source, "C")])
                self.assertEqual(int(cards >= 7), self.trigger_count(game, source))
                if remove:
                    self.priority(game, "B")
                    actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    action, = (row for row in actions if row["id"].startswith(f"activate:{crypt.ref}:"))
                    result = game.act("pilot:B", {"action_id": action["id"], "targets": ["A"], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    self.resolve_top(game)
                    self.assertFalse(game.state.players["A"].zones["graveyard"])
                game = self.replay(game, load=True)
                pending = self.resolve(game)
                if choice is None:
                    self.assertIsNone(pending)
                else:
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    game = self.replay(game, load=True)
                    result = game.act("pilot:A", {"action_id": "choose", "choice": choice})
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(game))
                tokens = [card for card in game.state.cards.values() if card.is_token]
                self.assertEqual(int(choice == "apply"), len(tokens))
                if tokens:
                    token, = tokens
                    self.assertEqual(("Scion of the Deep", "A"), (token.printed_name, token.controller))
                    self.assertEqual(({"creature"}, {"octopus"}, {"legendary"}),
                                     game.engine._effective_type_parts(token))
                    self.assertEqual(["U"], list(game.engine._effective_card_data(token)["colors"]))
                    self.assertEqual((8, 8), tuple(
                        game.engine._numeric_stat(token.object_id, stat) for stat in ("power", "toughness")
                    ))
                self.replay(game, load=True)
