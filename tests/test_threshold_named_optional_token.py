"""A nested named token stays in the original optional threshold result."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class ThresholdNamedOptionalTokenTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "threshold-named-optional-token.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "threshold-named-optional-token-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Named threshold token", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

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
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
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
