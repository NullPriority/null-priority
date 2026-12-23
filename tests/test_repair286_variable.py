"""Check target and payment agreement through the public activation and cast paths."""
import scenario_protocol_fixture as scenario
import unittest

import test_technomancer as artifacts
from test_impl247_13 import _ProposalFixture
from quorune.rules.casting.model import CastProposalRequest
from quorune.rules.action_proposals import thaw_json


class VariableTests(_ProposalFixture, unittest.TestCase):
    fixtures = ("announced-x-activation-cards.json", "announced-x-additional-cost-cards.json")

    def test_only_expensive_target(self):
        class Board(artifacts.TechnomancerTests):
            pass

        Board.setUpClass()
        self.addCleanup(Board.temporary.cleanup)
        self.addCleanup(Board.db.close)
        board = Board()
        game = board.session(28601)
        source = board.add(game.engine, "Ruthless Technomancer", ref="SOURCE")
        refs = [board.add(game.engine, "Memnite", ref=ref).ref for ref in ("ONE", "TWO")]
        target = board.add(game.engine, "Giant Spider", zone="graveyard", ref="TWO-POWER")
        board.prepare(game, mana={"B": 3})
        board.checkpoint(game)
        action = board._action(game, "A", source, "activate")
        choices = action["choice_schema"]
        for field in ("x", "cost_cards"):
            self.assertEqual((2, 2), (choices[field]["minimum"], choices[field]["maximum"]))
        command = {"action_id": action["id"], "targets": [target.ref], "pay": "auto"}
        board._reject(game, "A", dict(command, x=1, cost_cards=refs[:1]))
        result = game.act("pilot:A", dict(command, x=2, cost_cards=refs))
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, game.state.stack[-1].x_value)

    def test_stack_cost(self):
        for x in (0, 3):
            session = self.session(28602 + x)
            engine = session.engine
            card = self.add(engine, "Hatred", zone="hand")
            target = self.add(engine, "Generic Bound Body")
            private = self.add(engine, "Generic Bound Growth", seat="C", zone="hand")
            scenario.prepare_checkpoint(self, session, mana={"B": 2, "C": 3})
            data = {"targets": [target.ref], "pay": "auto", "x": x}
            proposal = self.inspect_cast(engine, CastProposalRequest.from_submission("A", dict(data, card=card.ref)))
            self.assertEqual(x, thaw_json(proposal.details)["selected_cost_option"]["announced_additional_x"])
            result = session.act("pilot:A", dict(data, action_id="cast:" + card.ref))
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(x, session.state.stack[-1].x_value)
            self.assertEqual(40 - x, session.state.players["A"].life)
            self.private_replay(session, private)
