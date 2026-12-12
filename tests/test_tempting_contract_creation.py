"""Sequential choices settle as two distinct simultaneous Treasure events."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class TemptingContractCreationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "tempting-contract-creation.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "tempting-contract-creation-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Tempting Contract", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_opponents_choose_in_apnap_and_controller_gets_one_per_creator_in_one_batch(self):
        game = self.session(60367770)
        source = self.add(game.engine, "Tempting Contract")
        doubler = self.add(game.engine, "Parallel Lives", seat="B")
        for card in (source, doubler):
            self.assert_closed(game, card)
        self.prepare(game)
        for player in game.state.players.values():
            filler = player.zones["hand"][0]
            game.engine.move_card(filler, "library", log=False)
        self.checkpoint(game)
        for seat in ("B", "C", "D"):
            self.until(game, lambda session: (session.state.active_player, session.state.step) == (seat, "upkeep"))
            self.assertEqual(0, self.trigger_count(game, source))
        self.until(game, lambda session: (session.state.active_player, session.state.step) == ("A", "upkeep")
                   and self.trigger_count(session, source) == 1)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        previous = []
        for seat, answer in (("B", "accept"), ("C", "decline"), ("D", "accept")):
            self.assertFalse(any(card.is_token for card in game.state.cards.values()))
            self.assertEqual(["pilot:" + seat], game.pending_principals())
            decision = game.packet("pilot:" + seat, full=True)["decision"]
            self.assertEqual(previous, decision["ctx"]["previous_choices"])
            game = self.replay(game, load=True)
            result = game.act("pilot:" + seat, {"action_id": "choose", "choice": answer})
            self.assertTrue(result.ok, result.summary)
            previous.append({"player": seat, "choice": answer})
        self.assertIsNone(self.resolve(game))
        by_seat = {seat: [card for card in game.state.cards.values()
                          if card.is_token and card.printed_name == "Treasure Token" and card.controller == seat]
                   for seat in "ABCD"}
        self.assertEqual({"A": 2, "B": 2, "C": 0, "D": 1}, {seat: len(rows) for seat, rows in by_seat.items()})
        opponents = {card.zone_timestamp for seat in "BD" for card in by_seat[seat]}
        controller = {card.zone_timestamp for card in by_seat["A"]}
        opponent_timestamp, = opponents
        controller_timestamp, = controller
        self.assertLess(opponent_timestamp, controller_timestamp)
        self.replay(game, load=True)
