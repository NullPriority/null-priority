import unittest
from dataclasses import replace

import test_main_action_order as main
from quorune.errors import GameRuleError, StateInvariantError
from quorune.model import StackItem
from quorune.turn_step_owner import TURN_STEPS
from quorune.variant_setup import Profile, Seat, VariantSetup


class Phase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        main.LoreBoundaryTests.setUpClass()
        cls.addClassCleanup(main.LoreBoundaryTests.doClassCleanups)

    def engine(self):
        return main.LoreBoundaryTests.fixture.session(282500, players=4).engine

    def test_repair282_phase_Phase_anchor(self):
        e = self.engine()
        first = e.schedule_extra_turn("B")
        other = e.schedule_extra_turn("A")
        award = e.apply_effect({"op": "extra_turn", "player": "C",
                                "after_turn_id": first.turn_id}, actor="A")
        self.assertEqual([other.turn_id, first.turn_id, award],
                         [entry.turn_id for entry in e.state.extra_turns])
        before = e.state.to_dict()
        with self.assertRaises(GameRuleError):
            e.schedule_extra_turns(("A", "C"), after_turn_id="missing")
        self.assertEqual(before, e.state.to_dict())
        other.skip_steps.append("draw")
        with self.assertRaises(GameRuleError):
            e._select_next_turn()
        self.assertIs(other, e.state.extra_turns[0])

    def test_repair282_phase_Phase_insertions(self):
        e = self.engine()
        s = e.state
        s.phase, s.step = "postcombat_main", "main"
        s.phase_index = TURN_STEPS.index((s.phase, s.step))
        s.config.auto_draw = False
        actor, other = e.apnap_order()[:2]
        schedule = e.turn_steps.schedule_beginning_step
        before = s.to_dict()
        schedule(other, "draw", controller_only=True)
        self.assertEqual(before, s.to_dict())
        schedule(actor, "draw", controller_only=True)
        schedule(actor, "upkeep", controller_only=True, before="draw")
        for expected in (("beginning", "upkeep"), ("beginning", "draw"), ("ending", "end_step")):
            e._advance_step()
            self.assertEqual(expected, (s.phase, s.step))

    def test_repair282_phase_Phase_main(self):
        session, saga = main.LoreBoundaryTests().session()
        e = session.engine
        original = e.main_action_setup
        variant = VariantSetup.resolve(Profile.COMMANDER, tuple(Seat(x) for x in e.state.players), 282)
        e.state.config.format_name = "commander"
        with self.assertRaisesRegex(ValueError, "Unexpected scheme"), e.transaction():
            e.main_action_setup = replace(original, variant=replace(variant, villains=("A",)))
            e._enter_step()
        self.assertIs(original, e.main_action_setup)
        self.assertEqual(1, e.state.cards[saga.object_id].counters["lore"])
        e.main_action_setup = replace(original, variant=variant)
        e._enter_step()
        self.assertEqual(2, e.state.cards[saga.object_id].counters["lore"])
        self.assertFalse(any(ev.code in {"scheme.motion", "die.roll"} for ev in e.state.events))

    def test_stale_ending(self):
        e = self.engine()
        s = e.state
        s.priority_player = None
        s.annotations.append({"kind": "end_turn_cleanup_pending", "schema_version": 1,
                              "turn_sequence": s.turn_sequence + 1})
        before = s.to_dict()
        with self.assertRaises(StateInvariantError):
            e._stabilize()
        self.assertEqual(before, s.to_dict())

    def test_end_combat(self):
        e = self.engine()
        s = e.state
        e.apply_effect({"op": "end_combat"}, actor="A")
        s.phase_index = TURN_STEPS.index(("combat", "beginning_combat"))
        e._enter_step()
        self.assertEqual("beginning_combat", s.step)
        item = StackItem("end", "end", "ability", "A", "End combat")
        s.stack.append(item)
        frame = e._semantic_frame(item, instruction_pointer=0)
        with self.assertRaises(GameRuleError):
            e._validate_semantic_frame(dict(frame, controller="B"), item)
        e._continue_resolution(stack_ref=item.ref, effects=[{"op": "end_combat"}],
                               destination=None, note="")
        self.assertEqual(("postcombat_main", "main"), (s.phase, s.step))
        self.assertFalse(s.stack)
        self.assertIsNone(e.turn_steps.pending_ending())
        self.assertEqual(s.active_player, s.priority_player)
