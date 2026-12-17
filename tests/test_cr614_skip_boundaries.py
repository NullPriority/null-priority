"""An already begun step survives, and one finite effect buys exactly one skip."""

from dataclasses import replace
import unittest

import test_fixed_extra_turns as turns
from inherited_composition_fixture import InheritedNativeFixture
from quorune.record import authoritative_state_hash
from quorune.replacement.replay import ReplacementContinuation
from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec
from quorune.turn_skip_replacements import resume_turn_boundary_skip


class SkipBoundaryTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(turns.ScheduledTurnSkipRuntimeTests.setUpClass.__func__)
    until = turns.ScheduledTurnSkipRuntimeTests.until

    def test_two_grants_skip_two_draw_steps_in_either_order_then_expire(self):
        for index in (0, 1):
            with self.subTest(index=index):
                game = self.session(614_100_020 + index)
                self.prepare(game, mana={})
                owner = game.engine.turn_steps
                grants = [owner.schedule_skip("B", TurnSkipSpec(TurnBoundary.DRAW)) for _ in range(2)]
                ids = [grant.grant_id for grant in grants]
                self.assertNotEqual(ids[0], ids[1])
                self.checkpoint(game)
                start = game.state.event_sequence
                self.until(game, lambda g: g.state.pending_decision.kind == "replacement.order")
                self.assertEqual(["pilot:B"], game.pending_principals())
                for other in "ACD":
                    self.assertIsNone(game.packet("pilot:" + other, full=True)["decision"])
                options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
                self.assertCountEqual(ids, [row["id"] for row in options])
                command = {"action_id": "choose", "replacement": ids[index]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:C", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                result = game.act("pilot:B", command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual([grants[1 - index]], game.state.scheduled_turn_skips)
                self.until(game, lambda g: g.state.active_player == "B" and g.state.phase == "precombat_main")
                first = game.state.turn_sequence
                for occurrence in (2, 3):
                    self.until(game, lambda g: (
                        g.state.turn_sequence > first and g.state.active_player == "B"
                        and g.state.phase == "precombat_main"
                    ))
                    first = game.state.turn_sequence
                    self.assertFalse(game.state.scheduled_turn_skips)
                    begun = [e for e in game.state.events if e.event_id > start and e.active_player == "B"
                             and e.code == "step.begin" and e.step == "draw"]
                    self.assertEqual(occurrence - 2, len(begun))
                skips = [e.details["effect"] for e in game.state.events if e.event_id > start
                         and e.code == "turn.skip.applied" and e.active_player == "B"]
                self.assertEqual([ids[index], ids[1 - index]], skips)
                self.assertTrue(any(e.code == "step.begin" and e.step == "draw" and e.active_player == "C"
                                    and e.event_id > start for e in game.state.events))
                self.replay(game, load=True)

    def test_skip_created_during_draw_waits_and_stale_offer_cannot_spend_it(self):
        game = self.session(614_100_022)
        self.prepare(game, mana={})
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "draw")
        drawn = tuple(game.state.players["B"].draw_history)
        self.assertTrue(drawn)
        active_turn = game.state.turn_sequence
        grants = [game.engine.turn_steps.schedule_skip("B", TurnSkipSpec(TurnBoundary.DRAW))
                  for _ in range(2)]
        self.assertEqual("draw", game.state.step)
        self.assertEqual(drawn, tuple(game.state.players["B"].draw_history))
        self.until(game, lambda g: g.state.pending_decision.kind == "replacement.order")
        self.assertGreater(game.state.turn_sequence, active_turn)
        self.assertEqual(grants, game.state.scheduled_turn_skips)
        decision = game.state.pending_decision
        restored = ReplacementContinuation.from_dict(decision.continuation)
        other = replace(restored.effects[1], label="wrong current label")
        wrong = replace(restored, effects=(restored.effects[0], other))
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(ValueError, "no longer match"):
            resume_turn_boundary_skip(game.engine, wrong, grants[0].grant_id, error_type=ValueError)
        self.assertEqual(before, authoritative_state_hash(game.state))
        from quorune.replacement.immutable import FrozenMap

        stale_frame = FrozenMap({**restored.turn_action_frame, "turn_sequence": active_turn})
        with self.assertRaisesRegex(ValueError, "stale"):
            resume_turn_boundary_skip(
                game.engine, replace(restored, turn_action_frame=stale_frame), grants[0].grant_id,
                error_type=ValueError)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:B", {"action_id": "choose", "replacement": grants[0].grant_id})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(grants[1:], game.state.scheduled_turn_skips)
