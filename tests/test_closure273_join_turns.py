"""CR 500 and 703 boundary regressions using the existing engine fixtures."""
import json
import unittest

import test_main_action_order as main
import test_turn_structure_rules as turns
from quorune.engine import GameRuleError, TURN_STEPS
from quorune.model import GameState
from quorune.turn_counter_coordination import MainActionPlan
from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec
from native_database_fixture import native_database_teardown


class TurnConnections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = turns.load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def engine(self):
        return turns.TurnStructureRuleTests.make_session(self, 500273).engine

    def test_group(self):
        engine = self.engine()
        owner = engine.turn_steps
        order = engine.apnap_order()
        normal = owner.next_normal_player()
        before = engine.state.to_dict()
        with self.assertRaises(GameRuleError):
            owner.schedule_extra_turns((order[0], "missing"))
        self.assertEqual(before, engine.state.to_dict())
        grants = owner.schedule_extra_turns((*reversed(order), order[0]))
        self.assertEqual([order[0], *order], [g.player for g in grants])
        restored = GameState.from_dict(json.loads(json.dumps(engine.state.to_dict())))
        self.assertEqual(list(reversed(grants)), restored.extra_turns)
        self.assertEqual(list(reversed(grants)), [owner.select_next_turn() for _ in grants])
        self.assertEqual(normal, owner.select_next_turn().player)

    def test_steps(self):
        engine = self.engine()
        owner = engine.turn_steps
        state = engine.state
        state.config.auto_draw = False
        state.phase, state.step = "beginning", "upkeep"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        actor, other = engine.apnap_order()[:2]
        owner.schedule_beginning_step(other, "draw", controller_only=True)
        self.assertIsNone(owner._step_plan())
        owner.schedule_beginning_step(other, "upkeep", controller_only=False, before="draw")
        owner.schedule_beginning_step(actor, "draw", controller_only=True)
        owner.schedule_beginning_step(actor, "upkeep", controller_only=True)
        for expected in ("upkeep", "draw", "upkeep", "draw"):
            owner.advance_step()
            self.assertEqual(("beginning", expected), (state.phase, state.step))
        self.assertIsNone(owner._step_plan())

    def test_combat(self):
        for skip in (False, True):
            engine = self.engine()
            state = engine.state
            state.config.auto_draw = False
            state.phase, state.step = "combat", "end_combat"
            state.phase_index = TURN_STEPS.index((state.phase, state.step))
            owner = engine.turn_steps
            actor = state.active_player
            owner.schedule_beginning_step(actor, "draw", controller_only=True)
            if skip:
                owner.schedule_skip(actor, TurnSkipSpec(TurnBoundary.DRAW))
            before = state.event_sequence
            owner.advance_step()
            if not skip:
                self.assertEqual(("beginning", "draw"), (state.phase, state.step))
                owner.advance_step()
            self.assertEqual(("postcombat_main", "main"), (state.phase, state.step))
            starts = [event.step for event in state.events
                      if event.event_id > before and event.code == "step.begin"]
            self.assertEqual(["main"] if skip else ["draw", "main"], starts)
            self.assertFalse(state.scheduled_turn_skips)


class MainConnections(unittest.TestCase):
    def test_exhaustion(self):
        fixture = main.SupplementTests()
        host = fixture.table(count=0)
        for turn in range(3, 23):
            host.state.turn_sequence = turn
            fixture.enter(host)
        self.assertEqual(["scheme.motion"] * 20, [row[1] for row in host.logs])
        host.state.turn_sequence += 1
        plan = MainActionPlan("A", 23, host.state.phase_index, host.main_action_setup)
        held = plan.begin(host, (), resume=False)
        host.state = GameState.from_dict(json.loads(json.dumps(host.state.to_dict())))
        waiting = plan.begin(host, held, resume=True)
        plan.finish(host, waiting)
        self.assertFalse(waiting)
        self.assertEqual(20, len(host.logs))

    def test_closure273_join_turns_MainConnections_visit(self):
        host = main.SupplementTests().table()
        plan = MainActionPlan("A", 3, host.state.phase_index, host.main_action_setup)
        held = plan.begin(host, (), resume=False)
        card = host.state.cards["private-A-0"]
        card.controller = "B"
        with self.assertRaisesRegex(ValueError, "Stale precombat visit"):
            plan.finish(host, held)
        self.assertEqual(["scheme.motion"], [row[1] for row in host.logs])
        card.controller = "A"
        plan.finish(host, held)
        self.assertEqual(["scheme.motion", "die.roll"], [row[1] for row in host.logs])
