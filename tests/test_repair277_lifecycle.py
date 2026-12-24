import unittest
from itertools import permutations

import test_closure273_join_turns as fixtures
from quorune.permissions import PermissionDenied
from quorune.state_based_execution import (
    OutcomeRoster, StateBasedExecutionError, commit_effect_outcomes,
)


class Lifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = fixtures.TurnConnections
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def test_repair277_lifecycle_Lifecycle_collision(self):
        seats = tuple("ABCD")
        roster = OutcomeRoster(seats, seats)
        for order in permutations(("C", "B")):
            result = roster.resolve(wins=iter(order), losses=("B",))
            self.assertEqual(("C",), result.winners)
            self.assertEqual(("B",), result.losses)
        for key in ("wins", "losses", "protected", "draw_controllers"):
            with self.assertRaises(StateBasedExecutionError):
                roster.resolve(**{key: "AB"})

    def test_scoped(self):
        engine = self.fixture().engine()
        order = tuple(engine.state.turn_order)
        a, b, c, d = order
        ranges = ((a, {b}), (b, {a, c}), (c, {b}), (d, set()))
        roster = OutcomeRoster(order, tuple(engine.active_seats), ranges=ranges)
        for controllers in ((a, c), (c, a)):
            self.assertEqual(order[:3], roster.resolve(draw_controllers=controllers).draws)
        before = engine.state.to_dict()
        with self.assertRaises(StateBasedExecutionError):
            commit_effect_outcomes(engine, roster, wins=a + b, reason="invalid")
        self.assertEqual(before, engine.state.to_dict())
        batch = commit_effect_outcomes(engine, roster, draw_controllers=(a,), reason="draw")
        self.assertEqual((a, b), batch.draws)
        self.assertFalse(batch.losses)
        self.assertEqual({c, d}, set(engine.active_seats))
        self.assertFalse(engine.state.game_over)
        with self.assertRaises(StateBasedExecutionError):
            commit_effect_outcomes(engine, roster, draw_controllers=(c,), reason="stale")

    def test_repair277_lifecycle_Lifecycle_terminal(self):
        engine = self.fixture().engine()
        roster = OutcomeRoster.current(engine)
        commit_effect_outcomes(engine, roster, draw_controllers=roster.active[:1], reason="draw")
        self.assertTrue(engine.state.draw)
        self.assertFalse(engine.active_seats)
        before = engine.state.to_dict()
        with self.assertRaisesRegex(PermissionDenied, "Game has ended"):
            engine.submit(token="expired", principal="pilot:A", action="pass")
        self.assertEqual(before, engine.state.to_dict())

    def test_repair277_lifecycle_Lifecycle_group(self):
        engine = self.fixture().engine()
        order = engine.apnap_order()
        grants = engine.schedule_extra_turns(tuple(reversed(order)), source="group")
        self.assertEqual(list(order), [entry.player for entry in grants])
        self.assertEqual(list(reversed(grants)), engine.state.extra_turns)

    def test_insertions(self):
        from quorune.turn_step_owner import TURN_STEPS
        from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec

        for skip in (True, False):
            engine = self.fixture().engine()
            owner, state = engine.turn_steps, engine.state
            state.config.auto_draw = False
            state.phase, state.step = "combat", "end_combat"
            state.phase_index = TURN_STEPS.index((state.phase, state.step))
            actor, other = engine.apnap_order()[:2]
            owner.schedule_beginning_step(other, "upkeep", controller_only=True)
            self.assertIsNone(owner._step_plan())
            owner.schedule_beginning_step(actor, "upkeep", controller_only=True)
            owner.schedule_beginning_step(actor, "draw", controller_only=True)
            if skip:
                owner.schedule_skip(actor, TurnSkipSpec(TurnBoundary.DRAW))
            before = state.event_sequence
            if not skip:
                owner.advance_step()
                self.assertEqual(("beginning", "draw"), (state.phase, state.step))
            owner.advance_step()
            self.assertEqual(("beginning", "upkeep"), (state.phase, state.step))
            owner.advance_step()
            self.assertEqual(("postcombat_main", "main"), (state.phase, state.step))
            self.assertEqual(([] if skip else ["draw"]) + ["upkeep", "main"],
                             [e.step for e in state.events if e.event_id > before and e.code == "step.begin"])
