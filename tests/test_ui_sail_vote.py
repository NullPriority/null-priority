"""First public ballot and continuation boundary for Sail into the West."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quorune import CommandEnvelope, GameService, PROTOCOL_VERSION
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.draw_library_plea_sail_runtime import (
    SAIL_INTO_THE_WEST_NAME, SAIL_INTO_THE_WEST_ORACLE_ID,
)
from scripts.build_test_database import build_fixture_database
from test_public_library_piles import FIXTURES, PublicLibraryPileFixture


class SailVoteTests(PublicLibraryPileFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Sail", [DeckEntry("Generic Bound Commander", 1, "commander"),
                     DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"],
        )
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        path = Path(temporary.name)
        card = {
            "name": SAIL_INTO_THE_WEST_NAME, "oracle_id": SAIL_INTO_THE_WEST_ORACLE_ID,
            "mana_cost": "{2}{G}{U}", "cmc": 4, "type_line": "Instant",
            "layout": "normal", "colors": ["G", "U"], "color_identity": ["G", "U"],
            "legalities": {"commander": "legal"},
            "oracle_text": "Will of the council \u2014 Starting with you, each player votes for return or embark. "
                           "If return gets more votes, each player returns up to two cards from their graveyard "
                           "to their hand, then you exile Sail into the West. If embark gets more votes or the "
                           "vote is tied, each player may discard their hand and draw seven cards.",
        }
        fixture = path / "sail.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [card]}))
        build_fixture_database([FIXTURES / "bound-effect-program-cards.json", fixture], path / "db")
        cls.db = CardDatabase(path / "db")

    def exercise(self, vote):
        game, spell, *_ = self.scene(53123, seats="AB", count=0, spell_name=SAIL_INTO_THE_WEST_NAME)
        game.state.config.semantic_policy = "arbitrate_or_pause"
        self.prepare(game, actor="A", active="A", mana={"C": 2, "G": 1, "U": 1})
        action = self.action(game, "A", spell)
        self.checkpoint(game)
        accepted = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(game)
        self.assertEqual("arbiter.resolve", game.state.pending_decision.kind)
        resolution = game.act("arbiter", {"action_id": "resolve", "effects": [
            {"op": "p2_b3_16_sail_into_the_west_vote", "p2_b3_16_version": 1, "controller": "$controller"},
        ]})
        self.assertTrue(resolution.ok, resolution.summary)
        service = GameService(game)
        self.answer(service, "A", vote=vote)
        # A fresh decision currently restarts voting before B gets a ballot.
        self.assertIsNone(service.observe("pilot:B", full=True)["decision"])
        repeated = service.observe("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual(("vote", "A", []), (repeated["stage"], repeated["voter"], repeated["ballots"]))
        events = service.event_page("spectator", limit=200)["events"]
        self.assertNotIn("sail_into_the_west.vote.resolved", [row["code"] for row in events])

    def answer(self, service, seat, **choices):
        principal = "pilot:" + seat
        packet = service.observe(principal, full=True)
        decision = packet["decision"]
        self.assertIsNotNone(decision)
        self.assertEqual(seat, decision["actor"])
        action, = [row for row in decision["legal_actions"] if row["action"] == "choose"]
        command = CommandEnvelope.from_mapping({
            "protocol_version": PROTOCOL_VERSION, "game_id": service.session.state.game_id,
            "command_id": "sail-" + decision["id"], "decision_id": decision["id"],
            "action_id": action["id"], "capability": decision["cap"],
            "expected_view_revision": packet["view_revision"], "choices": choices,
        })
        receipt = service.command(command, principal=principal)
        self.assertTrue(receipt.ok, receipt.summary)

    def test_return_first_ballot(self):
        self.exercise("return")

    def test_embark_first_ballot(self):
        self.exercise("embark")
