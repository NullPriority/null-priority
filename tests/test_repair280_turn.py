import unittest
from dataclasses import replace
from unittest.mock import patch

import test_main_action_order as main
import test_repair274_teams as teams
from quorune.drawing import QueuedDraw
from quorune.errors import GameRuleError
from quorune.model import TurnEntry
from quorune.saga_progression import (
    SagaProgressionError, capture_saga_lore_turn_action, commit_saga_lore_turn_action,
)
from quorune.turn_counter_coordination import MainActionPlan
from quorune.turn_step_owner import TurnStepOwner


class Repair(unittest.TestCase):
    def setUp(self):
        case = teams.SharedTurns()
        case.setUp()
        self.host, self.owner = case.host, case.owner
        self.host._next_ref.side_effect = iter(["X1", "X2", "X3", "X4"])

    def test_anchor(self):
        first = self.owner.schedule_extra_turn("D")
        second = self.owner.schedule_extra_turn("B")
        awards = self.owner.schedule_extra_turns(("C", "D", "A"), after_turn_id=first.turn_id)
        self.assertEqual(["A", "B"], [entry.player for entry in awards])
        queue = [second, first, *reversed(awards)]
        with self.assertRaises(GameRuleError):
            self.owner.schedule_extra_turns(("A",), after_turn_id="stale")
        self.host.state.extra_turns = [TurnEntry.from_dict(e.to_dict()) for e in self.host.state.extra_turns]
        self.assertEqual(queue, [self.owner.select_next_turn() for _ in queue])

    def test_insert(self):
        from quorune.turn_step_owner import TURN_STEPS
        state = self.host.state
        state.annotations = []
        state.phase, state.step = "precombat_main", "main"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        self.owner.schedule_beginning_step("B", "draw", controller_only=True)
        self.assertFalse(state.annotations)
        self.owner.schedule_beginning_step("D", "draw", controller_only=True)
        with self.assertRaises(GameRuleError):
            self.owner.schedule_beginning_step("A", "draw", controller_only=True, before="main")
        self.owner.schedule_beginning_step("D", "upkeep", controller_only=True, before="draw")
        for step in ("upkeep", "draw"):
            state.phase_index = self.owner._advance_insertions(state.phase, state.step)
            state.phase, state.step = TURN_STEPS[state.phase_index]
            self.assertEqual(step, state.step)

    def test_skip(self):
        entry = self.owner.schedule_extra_turn("D")
        entry.skip_steps.append("draw")
        with self.assertRaises(GameRuleError):
            self.owner.select_next_turn()
        self.assertEqual([entry], self.host.state.extra_turns)
        entry.skip_steps.clear()
        self.assertIs(entry, self.owner.select_next_turn())

    def test_repair280_turn_Repair_draw(self):
        with patch.object(TurnStepOwner, "_step_plan", return_value=None), patch(
            "quorune.semantic_runtime.command_step_emblems.command_draw_step_participants",
            return_value=(QueuedDraw("B", 1, "emblem"), QueuedDraw("D", 1, "emblem")),
        ), patch("quorune.drawing.begin_draw_batch") as batch:
            self.owner.enter_draw_step("A")
            self.assertEqual(["A", "D", "D", "B"], [d.player for d in batch.call_args.args[1]])

    def test_cursor(self):
        host = main.SupplementTests().table()
        plan = MainActionPlan("A", 3, host.state.phase_index, host.main_action_setup)
        top = host.main_action_setup.variant.command[0].deck[0].uid
        zone = host.state.players["B"].zones["command"]
        zone.append(top)
        with self.assertRaises(ValueError):
            plan.begin(host, (), resume=False)
        self.assertTrue(host.state.cards[top].face_down)
        zone.pop()
        with patch.object(host, "_log", wraps=host._log) as log:
            waiting = plan.begin(host, (), resume=False)
            self.assertIsNone(log.call_args.args[0])
        cursor = next(m for m in host.state.annotations if m.get("stage") == "lore")
        ride = cursor["rides"][0][1][0]
        old = ride[1]
        ride[1] = float(old)
        with self.assertRaises(ValueError):
            plan.begin(host, waiting, resume=True)
        with self.assertRaises(ValueError):
            plan.finish(host, waiting)
        ride[1] = old
        plan.finish(host, waiting)
        self.assertEqual(["scheme.motion", "die.roll"], [row[1] for row in host.logs])


class Lore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        main.LoreBoundaryTests.setUpClass()
        cls.addClassCleanup(main.LoreBoundaryTests.doClassCleanups)

    def test_plan(self):
        session, card = main.LoreBoundaryTests().session()
        engine = session.engine
        action = capture_saga_lore_turn_action(engine, "A")
        row, = action.counter_plan.rows
        forged = replace(action.counter_plan, rows=(replace(row, requested=True),))
        before = card.counters.get("lore", 0)
        with self.assertRaises(SagaProgressionError):
            commit_saga_lore_turn_action(engine, replace(action, counter_plan=forged))
        self.assertEqual(before, card.counters.get("lore", 0))
        commit_saga_lore_turn_action(engine, action, trigger_batch=[])
        self.assertEqual(before + 1, card.counters["lore"])
