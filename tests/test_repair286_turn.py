import unittest

import test_main_action_order as main
from quorune.errors import GameRuleError
from quorune.turn_step_owner import TURN_STEPS


class Turn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        main.LoreBoundaryTests.setUpClass()
        cls.addClassCleanup(main.LoreBoundaryTests.doClassCleanups)

    def engine(self):
        return main.LoreBoundaryTests.fixture.session(286500, players=4).engine

    def test_repair286_turn_Turn_order(self):
        e = self.engine()
        s = e.state
        s.phase, s.step = "combat", "end_combat"
        s.phase_index = TURN_STEPS.index((s.phase, s.step))
        s.config.auto_draw = False
        actor, other = e.apnap_order()[:2]
        add = e.turn_steps.schedule_beginning_step
        add(other, "draw", controller_only=True)
        add(actor, "draw", controller_only=True)
        add(actor, "upkeep", controller_only=True)
        add(other, "draw", controller_only=False, before="draw")
        ids = []
        for step in ("upkeep", "draw", "draw"):
            e._advance_step()
            self.assertEqual(("beginning", step), (s.phase, s.step))
            event = next(ev for ev in reversed(list(s.events)) if ev.code == "step.begin")
            self.assertEqual("end_combat", event.details["after"])
            ids.append(event.details["inserted_beginning"])
        self.assertEqual(3, len(set(ids)))
        e._advance_step()
        self.assertEqual(("postcombat_main", "main"), (s.phase, s.step))

    def test_repair286_turn_Turn_anchor(self):
        e = self.engine()
        first = e.schedule_extra_turn("B")
        first.skip_steps.append("draw")
        before = e.state.to_dict()
        with self.assertRaises(GameRuleError):
            e.schedule_extra_turns(("C", "D"), after_turn_id=first.turn_id)
        self.assertEqual(before, e.state.to_dict())

    def test_repair286_turn_Turn_motion(self):
        host = main.SupplementTests().table()
        s = host.state
        for source in host.main_action_setup.variant.command[0].deck[:-1]:
            card = s.cards[source.uid]
            card.face_down = False
            card.known_to = list(s.players)
            card.revealed_to = list(s.players)
        plan = main.MainActionPlan("A", s.turn_sequence, s.phase_index, host.main_action_setup)
        waiting = plan.begin(host, (), resume=False)
        cursor = next(m for m in s.annotations if m.get("stage") == "lore")
        ref = cursor["scheme"]
        cursor["scheme"] = None
        with self.assertRaises(ValueError):
            plan.finish(host, waiting)
        self.assertEqual(["scheme.motion"], [row[1] for row in host.logs])
        cursor["scheme"] = ref
        plan.finish(host, waiting)
        self.assertEqual(["scheme.motion", "die.roll"], [row[1] for row in host.logs])
