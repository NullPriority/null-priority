import unittest
from unittest.mock import patch

import test_main_action_order as main
import test_repair274_teams as teams
from quorune.drawing import DrawError, QueuedDraw
from quorune.errors import GameRuleError
from quorune.trigger_processing import enqueue_trigger_batch
from quorune.turn_counter_coordination import complete_ordinary_priority_step_entry
from quorune.turn_skip_model import SkipThenLoseLifeSpec, TurnBoundary, TurnSkipSpec
from quorune.turn_skip_replacements import drain_skip_followups
from quorune.turn_step_owner import TURN_STEPS, TurnStepOwner


class Turn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        main.LoreBoundaryTests.setUpClass()
        cls.addClassCleanup(main.LoreBoundaryTests.doClassCleanups)

    def engine(self):
        return main.LoreBoundaryTests.fixture.session(283500, players=4).engine

    def shared(self):
        case = teams.SharedTurns()
        case.setUp()
        host = case.host
        host.turn_steps = case.owner
        host.state.annotations = []
        host.state.scheduled_turn_skips = []
        host._next_ref.side_effect = iter(("SK1", "SK2"))
        return host

    def test_rider(self):
        host = self.shared()
        spec = SkipThenLoseLifeSpec(TurnBoundary.TURN, amount=2)
        grant = host.turn_steps.schedule_skip("D", spec)
        self.assertEqual("A", grant.player)
        drain_skip_followups(host)
        self.assertEqual("D", host.state.annotations[0]["player"])
        with self.assertRaises(GameRuleError):
            host.turn_steps.schedule_skip("A", spec)
        self.assertEqual([grant], host.state.scheduled_turn_skips)
        host.state.annotations[0]["player"] = "C"
        with self.assertRaises(GameRuleError):
            drain_skip_followups(host)
        host.apply_life_change_intent.assert_not_called()

    def test_repair283_turn_Turn_order(self):
        host = self.shared()
        extra = tuple(QueuedDraw(p, 1, "emblem") for p in "BCD")
        with patch.object(TurnStepOwner, "_step_plan", return_value=None), patch(
            "quorune.semantic_runtime.command_step_emblems.command_draw_step_participants",
            return_value=extra,
        ), patch("quorune.drawing.begin_draw_batch") as batch:
            for invalid in ("DBAC", "DDCB", "DAC"):
                with self.assertRaises(DrawError):
                    host.turn_steps.enter_draw_step("A", draw_order=tuple(invalid))
            batch.assert_not_called()
            host.turn_steps.enter_draw_step("A", draw_order=tuple("DACB"))
            draws = batch.call_args.args[1]
            self.assertEqual(list("DDACB"), [draw.player for draw in draws])
            self.assertIs(extra[2], draws[1])

    def test_end(self):
        engine = self.engine()
        state = engine.state
        state.phase, state.step = "ending", "end_step"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        actor, other = engine.apnap_order()[:2]
        insert = engine.turn_steps.schedule_additional_end_step
        before = state.to_dict()
        insert(other, source_ref="S1", controller_only=True)
        with self.assertRaises(GameRuleError):
            insert(actor, source_ref="", controller_only=True)
        self.assertEqual(before, state.to_dict())
        insert(actor, source_ref="S1", controller_only=True)
        insert(other, source_ref="S2", controller_only=False)
        self.assertEqual(2, len(state.additional_end_steps.pending))
        engine._advance_step()
        self.assertEqual("end_step", state.step)
        self.assertEqual(1, len(state.additional_end_steps.pending))

    def test_inserted_skip(self):
        engine = self.engine()
        state = engine.state
        state.phase, state.step = "postcombat_main", "main"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        actor = state.active_player
        engine.turn_steps.schedule_beginning_step(actor, "draw", controller_only=True)
        grant = engine.turn_steps.schedule_skip(actor, TurnSkipSpec(TurnBoundary.DRAW))
        with self.assertRaisesRegex(GameRuleError, "duplicate scheduled skip"), engine.transaction():
            state.scheduled_turn_skips.append(grant)
            engine._advance_step()
        state = engine.state
        self.assertEqual("main", state.step)
        self.assertEqual([grant], state.scheduled_turn_skips)
        engine._advance_step()
        self.assertEqual("end_step", state.step)
        self.assertFalse(state.scheduled_turn_skips)

    def test_epoch(self):
        engine = self.engine()
        items = [engine._monarch_trigger(
            controller=seat, label="Draw", effects=({"op": "draw", "player": seat,
                                                      "count": 1, "private": True},),
            context={"event": "step.begin"},
        ) for seat in "ADAB"]
        enqueue_trigger_batch(engine, items[:2])
        self.assertTrue(complete_ordinary_priority_step_entry(engine, items[2:], grant_priority=False))
        batch, = engine.state.pending_trigger_batches
        self.assertCountEqual([(i.ref, i.controller) for i in items],
                              [(i.ref, i.controller) for i in batch.items if i.ref in {x.ref for x in items}])
