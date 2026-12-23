"""CR 118.5 and 118.5a at activation commit."""
import scenario_protocol_fixture as scenario
import unittest
from unittest.mock import patch

import test_payment_receipt_provenance as elections
from quorune.errors import GameRuleError
from quorune.rules.activation.commit import commit_activation


class ActivationModeTests(unittest.TestCase):
    fixture = elections.ElectionTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    session = fixture.session
    add = fixture.add
    ready = fixture.ready
    checkpoint = fixture.checkpoint
    replay = fixture.replay
    resolve = fixture.resolve
    reject = fixture.reject

    def test_invalid_mode_precedes_announcement_and_cost_mutations(self):
        # Test the commit boundary directly so session rollback cannot hide
        # an attempted tap, payment, or premature target announcement.
        with patch("quorune.rules.activation.commit._revalidate_activation") as revalidate:
            with self.assertRaisesRegex(GameRuleError, "automatic or manual"):
                commit_activation(object(), object(), {"pay": False})
            revalidate.assert_not_called()

    def test_zero_without_pool_field_rejects_then_retries_and_replays(self):
        game = self.session(2470301)
        card = self.add(game.engine, "Election Zero", zone="hand")
        action = self.ready(game, card, {})
        self.checkpoint(game)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        current = game.state.cards[card.object_id]
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = [r["id"] for r in rows if r["id"].startswith("activate:" + current.ref + ":")]
        before = len(game.state.players["A"].zones["hand"])
        for mode in (False, True, None, 0, "", "decline", "unknown", [], {}):
            with self.subTest(mode=mode):
                self.reject(game, "A", {"action_id": ability, "pay": mode})
        self.assertFalse(game.state.stack)
        self.assertEqual(before, len(game.state.players["A"].zones["hand"]))
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": ability})
        game = self.replay(game, load=True)
        self.assertEqual(["A"], [item.controller for item in game.state.stack])
        self.assertEqual(before, len(game.state.players["A"].zones["hand"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)
