import json
import unittest

import test_main_action_order as main
import test_repair274_teams as teams
import test_closure273_join_turns as turns
from quorune.errors import StateInvariantError
from quorune.turn_counter_coordination import MainActionPlan
from quorune.turn_step_owner import TURN_STEPS
from quorune.turn_skip_model import TurnSkipSpec, TurnBoundary


class Repair(unittest.TestCase):
    def test_repair276_turns_Repair_group(self):
        case = teams.SharedTurns()
        case.setUp()
        owner = case.owner
        grants = owner.schedule_extra_turns(("B", "D"))
        self.assertEqual(["A", "B"], [g.player for g in grants])
        self.assertEqual(list(reversed(grants)), case.host.state.extra_turns)
        case.host.apnap_order.return_value = ["D", "D"]
        with self.assertRaises(StateInvariantError):
            owner.schedule_extra_turns(("B", "D"))
        self.assertEqual(list(reversed(grants)), case.host.state.extra_turns)

    def test_motion(self):
        host = main.SupplementTests().table()
        plan = MainActionPlan("A", 3, host.state.phase_index, host.main_action_setup)
        held = plan.begin(host, (), resume=False)
        marker = next(m for m in host.state.annotations if m.get("stage") == "lore")
        original = marker["scheme"]
        marker["scheme"] = "forged"
        with self.assertRaises(ValueError):
            plan.finish(host, held)
        self.assertEqual(["scheme.motion"], [row[1] for row in host.logs])
        marker["scheme"] = original
        plan.finish(host, held)
        self.assertEqual(["scheme.motion", "die.roll"], [row[1] for row in host.logs])


class Insertions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = turns.TurnConnections
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def test_main(self):
        for phase, following in (("precombat_main", "beginning_combat"), ("postcombat_main", "end_step")):
            for skip in (True, False):
                engine = self.fixture().engine()
                owner, state = engine.turn_steps, engine.state
                state.config.auto_draw = False
                state.phase, state.step = phase, "main"
                state.phase_index = TURN_STEPS.index((phase, "main"))
                actor, other = engine.apnap_order()[:2]
                owner.schedule_beginning_step(other, "draw", controller_only=True)
                self.assertIsNone(owner._step_plan())
                owner.schedule_beginning_step(other, "draw", controller_only=False)
                if skip:
                    owner.schedule_skip(actor, TurnSkipSpec(TurnBoundary.DRAW))
                state.annotations[:] = json.loads(json.dumps(state.annotations))
                before = state.event_sequence
                owner.advance_step()
                if not skip:
                    self.assertEqual("draw", state.step)
                    owner.advance_step()
                self.assertEqual(following, state.step)
                self.assertEqual(([following] if skip else ["draw", following]),
                                 [e.step for e in state.events if e.event_id > before and e.code == "step.begin"])
                self.assertIsNone(owner._step_plan())

    def test_repair276_turns_Insertions_stale(self):
        engine = self.fixture().engine()
        owner, state = engine.turn_steps, engine.state
        state.phase, state.step = "beginning", "upkeep"
        state.phase_index = TURN_STEPS.index(("beginning", "upkeep"))
        owner.schedule_beginning_step(state.active_player, "draw", controller_only=True)
        owner._step_plan()["anchor"] = "end_combat"
        before = state.to_dict()
        with self.assertRaises(StateInvariantError):
            owner.advance_step()
        self.assertEqual(before, state.to_dict())
