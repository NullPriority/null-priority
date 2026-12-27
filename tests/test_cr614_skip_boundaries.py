"""An already begun step survives, and one finite effect buys exactly one skip."""

from dataclasses import replace
import unittest

import test_fixed_extra_turns as turns
from inherited_composition_fixture import InheritedNativeFixture
from quorune.record import authoritative_state_hash
from quorune.replacement.replay import ReplacementContinuation
from quorune.rules.main_phase_combat_model import MainPhaseCombatInstruction
from quorune.turn_skip_model import TurnBoundary, TurnSkipScope, TurnSkipSpec, decode_turn_skip_instruction
from quorune.turn_skip_replacements import resume_turn_boundary_skip
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class SkipBoundaryTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(turns.ScheduledTurnSkipRuntimeTests.setUpClass.__func__)
    until = turns.ScheduledTurnSkipRuntimeTests.until

    def _during_upkeep(self, seed, boundary):
        game = self.session(seed)
        self.prepare(game, mana={})
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        owner = game.engine.turn_steps
        spec = TurnSkipSpec(boundary, TurnSkipScope.ALL_OF_THIS_TURN)
        self.assertIsNone(owner.schedule_skip("A", spec))
        grant = owner.schedule_skip("B", spec)
        self.assertEqual(game.state.turn_sequence, grant.turn_sequence)
        return game, grant

    def _turn_events(self, game, code):
        return [event for event in game.state.events
                if event.code == code and event.turn_sequence == game.state.turn_sequence]

    def test_fatespinner_both_mains_keep_combat(self):
        game, grant = self._during_upkeep(614_100_023, TurnBoundary.MAIN)
        self.checkpoint(game)
        self.until(game, lambda g: g.state.step == "beginning_combat")
        self.assertEqual("B", game.state.priority_player)
        self.until(game, lambda g: g.state.step == "end_step")
        steps = [event.step for event in self._turn_events(game, "step.begin")]
        self.assertIn("draw", steps)
        self.assertIn("end_combat", steps)
        self.assertNotIn("main", steps)
        self.assertEqual([grant.grant_id] * 2,
                         [e.details["effect"] for e in self._turn_events(game, "turn.skip.applied")])
        self.assertEqual([grant], game.state.scheduled_turn_skips)
        self.replay(game, load=True)

    def test_fatespinner_all_combat_boundaries(self):
        game, grant = self._during_upkeep(614_100_024, TurnBoundary.COMBAT)
        self.until(game, lambda g: g.state.phase == "precombat_main")
        self.assertTrue(game.engine.turn_steps.schedule_fixed_combats_after_main(
            "B", source="extra", instruction=MainPhaseCombatInstruction.TWO_COMBATS_DELAYED_UNTAP,
        ))
        self.checkpoint(game)
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertFalse(any(e.phase == "combat" for e in self._turn_events(game, "step.begin")))
        self.assertEqual([grant.grant_id] * 3,
                         [e.details["effect"] for e in self._turn_events(game, "turn.skip.applied")])
        self.assertIsNone(game.state.main_phase_combat_schedule)
        self.replay(game, load=True)

    def test_fatespinner_extra_combat_preserves_main(self):
        game, grant = self._during_upkeep(614_100_025, TurnBoundary.COMBAT)
        self.until(game, lambda g: g.state.phase == "precombat_main")
        self.assertTrue(game.engine.turn_steps.schedule_fixed_combats_after_main(
            "B", source="pair", instruction=MainPhaseCombatInstruction.COMBAT_THEN_MAIN_IMMEDIATE_UNTAP,
        ))
        self.checkpoint(game)
        self.until(game, lambda g: g.state.step == "end_step")
        self.assertEqual(["precombat_main", "postcombat_main", "postcombat_main"],
                         [e.phase for e in self._turn_events(game, "step.begin") if e.step == "main"])
        self.assertEqual(1, game.state.inserted_main_phase_count)
        self.assertEqual([grant.grant_id] * 2,
                         [e.details["effect"] for e in self._turn_events(game, "turn.skip.applied")])
        self.replay(game, load=True)

    def test_fatespinner_inserted_main_and_priority(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                game = self.session(614_100_026 + int(legacy))
                self.prepare(game, mana={})
                self.until(game, lambda g: g.state.active_player == "B" and g.state.phase == "precombat_main")
                owner = game.engine.turn_steps
                if legacy:
                    owner.schedule_main_phase_combat("B", source="pair", grant="extra", follow_with_main=True)
                else:
                    self.assertTrue(owner.schedule_fixed_combats_after_main(
                        "B", source="pair", instruction=MainPhaseCombatInstruction.COMBAT_THEN_MAIN_IMMEDIATE_UNTAP,
                    ))
                # An extra upkeep inserted after the first main can choose main
                # before either the inserted or the ordinary postcombat main.
                owner.schedule_beginning_step("B", "upkeep", controller_only=True)
                self.until(game, lambda g: g.state.step == "upkeep")
                owner.schedule_skip("B", TurnSkipSpec(TurnBoundary.MAIN, TurnSkipScope.ALL_OF_THIS_TURN))
                self.checkpoint(game)
                self.until(game, lambda g: g.state.step == "end_step")
                entries = self._turn_events(game, "step.begin")
                self.assertEqual(2, sum(e.step == "beginning_combat" for e in entries))
                self.assertFalse(any(e.phase == "postcombat_main" for e in entries))
                self.assertEqual(0, game.state.inserted_main_phase_count)
                self.assertEqual("B", game.state.priority_player)
                self.assertEqual(["main", "main"],
                                 [e.details["boundary"] for e in self._turn_events(game, "turn.skip.applied")])
                self.replay(game, load=True)

    def test_fatespinner_draw_step_not_effect_draw(self):
        game = self.session(614_100_028)
        meditate = self.add(game.engine, "Meditate", seat="B", zone="hand")
        self.assert_closed(game, meditate)
        for index in range(3):
            self.add(game.engine, "Island", seat="B", ref=f"blue-{index}")
        self.prepare(game, mana={})
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        game.engine.turn_steps.schedule_skip("B", TurnSkipSpec(TurnBoundary.DRAW, TurnSkipScope.ALL_OF_THIS_TURN))
        self.checkpoint(game)
        self.cast(game, "B", meditate)
        hand = len(game.state.players["B"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + 4, len(game.state.players["B"].zones["hand"]))
        self.until(game, lambda g: g.state.phase == "precombat_main")
        self.assertEqual(hand + 4, len(game.state.players["B"].zones["hand"]))
        self.assertNotIn("draw", [e.step for e in self._turn_events(game, "step.begin")])
        self.assertCountEqual([TurnBoundary.DRAW, TurnBoundary.TURN],
                              [g.spec.boundary for g in game.state.scheduled_turn_skips])
        self.replay(game, load=True)

    def test_fatespinner_inserted_draw_and_static_skip(self):
        game, grant = self._during_upkeep(614_100_029, TurnBoundary.DRAW)
        source = self.add(game.engine, "Infernal Sovereign", seat="B")
        self.assert_closed(game, source)
        game.engine.turn_steps.schedule_beginning_step("B", "draw", controller_only=True)
        self.checkpoint(game)
        self.until(game, lambda g: g.state.pending_decision.kind == "replacement.order")
        first = ReplacementContinuation.from_dict(game.state.pending_decision.continuation)
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        static, = [o["id"] for o in options if o["source"] == source.ref]
        response = game.act("pilot:B", {"action_id": "choose", "replacement": static})
        self.assertTrue(response.ok, response.summary)
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        second = ReplacementContinuation.from_dict(game.state.pending_decision.continuation)
        self.assertNotEqual(first.batch, second.batch)
        before = authoritative_state_hash(game.state)
        with self.assertRaises(ValueError):
            resume_turn_boundary_skip(game.engine, first, grant.grant_id, error_type=ValueError)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        response = game.act("pilot:B", {"action_id": "choose", "replacement": grant.grant_id})
        self.assertTrue(response.ok, response.summary)
        self.until(game, lambda g: g.state.phase == "precombat_main")
        self.assertEqual([static, grant.grant_id],
                         [e.details["effect"] for e in self._turn_events(game, "turn.skip.applied")])
        self.assertNotIn("draw", [e.step for e in self._turn_events(game, "step.begin")])
        self.assertEqual([grant], game.state.scheduled_turn_skips)
        self.replay(game, load=True)

    def test_fatespinner_turn_and_extra_turn_expiry(self):
        for extra in (False, True):
            with self.subTest(extra=extra):
                game, grant = self._during_upkeep(614_100_030 + int(extra), TurnBoundary.DRAW)
                if extra:
                    game.engine.turn_steps.schedule_extra_turn("B")
                self.checkpoint(game)
                self.until(game, lambda g: g.state.turn_sequence > grant.turn_sequence and g.state.step == "draw")
                self.assertEqual(grant.turn_sequence + 1, game.state.turn_sequence)
                self.assertEqual(extra, game.state.current_turn.extra)
                self.assertEqual("B" if extra else "C", game.state.active_player)
                self.assertFalse(game.state.scheduled_turn_skips)
                self.replay(game, load=True)

    def test_fatespinner_codec_and_stale_turn(self):
        from quorune.model import read_scheduled_turn_fields

        game, grant = self._during_upkeep(614_100_032, TurnBoundary.MAIN)
        data = game.state.to_dict()
        self.assertEqual([grant], read_scheduled_turn_fields(data)["scheduled_turn_skips"])
        raw = grant.to_dict()
        self.assertEqual({"boundary": "main", "scope": "all_of_this_turn", "count": 1}, raw["spec"])
        for changes in ({"turn_sequence": None}, {"turn_sequence": True},
                        {"turn_sequence": grant.turn_sequence + 1}, {"player": "A"}, {"player": "unknown"},
                        {"spec": {**raw["spec"], "count": True}}, {"spec": {**raw["spec"], "scope": "next"}},
                        {"spec": {**raw["spec"], "boundary": "upkeep"}}, {"until": "forever"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                read_scheduled_turn_fields({**data, "scheduled_turn_skips": [{**raw, **changes}]})
        with self.assertRaises(ValueError):
            read_scheduled_turn_fields({**data, "scheduled_turn_skips": [raw, raw]})
        with self.assertRaises(ValueError):
            decode_turn_skip_instruction({"op": "schedule_turn_skip", "player": "$controller", "spec": raw["spec"]})
        self.assertFalse(grant.applies("B", TurnBoundary.MAIN, grant.turn_sequence + 1))
        self.assertFalse(grant.applies("C", TurnBoundary.MAIN, grant.turn_sequence))
        self.assertFalse(grant.applies("B", TurnBoundary.COMBAT, grant.turn_sequence))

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
                assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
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
