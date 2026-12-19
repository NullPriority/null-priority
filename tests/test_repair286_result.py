import unittest
from dataclasses import replace
from unittest.mock import patch

import test_closure273_join_turns as fixtures
from quorune.rules.influence_snapshot import InfluenceSnapshot
from quorune.state_based_execution import (
    OutcomeRoster, StateBasedExecutionError, commit_effect_outcomes,
    prepare_state_based_pass, commit_principal_pass,
)


class JointResults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = fixtures.TurnConnections
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def test_joint_pass(self):
        engine = self.fixture().engine()
        seat = engine.active_seats[-1]
        engine.state.players[seat].life = 0
        before = engine.state.to_dict()
        with self.assertRaisesRegex(RuntimeError, "rollback"), engine.transaction():
            _, execution = prepare_state_based_pass(engine)
            self.assertEqual((seat,), execution.principal.candidates)
            self.assertIn(seat, engine.active_seats)
            self.assertTrue(commit_principal_pass(engine, execution.principal))
            self.assertNotIn(seat, engine.active_seats)
            with self.assertRaises(StateBasedExecutionError):
                commit_principal_pass(engine, execution.principal)
            raise RuntimeError("rollback")
        self.assertEqual(before, engine.state.to_dict())

    def test_turn_bound_draw(self):
        engine = self.fixture().engine()
        order = tuple(engine.state.turn_order)
        a, b, c, d = order
        ring = InfluenceSnapshot(order, (1, 0, 1, 0), turn_marker="old")
        with patch("quorune.rules.influence_snapshot.influence_snapshot", return_value=ring) as read:
            roster = OutcomeRoster.current(engine)
            self.assertEqual((a, b, d), roster.resolve(draw_controllers=(a,)).draws)
            for controllers in ((a, c), (c, a), (c, a, c)):
                self.assertEqual(order, roster.resolve(draw_controllers=controllers).draws)
            read.return_value = replace(ring, turn_marker="new")
            before = engine.state.to_dict()
            for controllers in ((a,), (c, a)):
                with self.assertRaisesRegex(StateBasedExecutionError, "Changed influence"):
                    commit_effect_outcomes(engine, roster, draw_controllers=controllers, reason="draw")
                self.assertEqual(before, engine.state.to_dict())

    def test_loss_precedence(self):
        engine = self.fixture().engine()
        roster = OutcomeRoster.current(engine)
        a, b, c, d = roster.seats
        for winners in ((a, b), (b, a)):
            batch = roster.resolve(wins=winners, losses=(a,), win_prohibited=(b,))
            self.assertEqual((a,), batch.losses)
            self.assertFalse(batch.winners)
        batch = commit_effect_outcomes(engine, roster, wins=(a, b), losses=(a,), reason="effect")
        self.assertEqual((b,), batch.winners)
        self.assertEqual(b, engine.state.winner)
        self.assertIsNone(engine.state.priority_player)
        with self.assertRaises(StateBasedExecutionError):
            commit_effect_outcomes(engine, roster, wins=(c,), reason="late")
