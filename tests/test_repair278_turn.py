import unittest
from dataclasses import replace

import test_main_action_order as main
import test_saga_counter_progression as sagas
from quorune.errors import GameRuleError
from quorune.turn_counter_coordination import MainActionPlan
from quorune.turn_step_owner import TURN_STEPS


class TeamTurn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = sagas.SagaCounterProgressionTests
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def test_lore(self):
        case = self.fixture()
        engine = case.session(7143032, players=4).engine
        state = engine.state
        state.active_player = "A"
        state.config.format_name = "two_headed_giant"
        state.config.giant_teams = dict(zip("ABCD", "xyyx"))
        record = case.register_ordinary_saga_chapters(engine)
        cards = {seat: case.add_saga(engine, seat=seat, ref=f"chapter-{seat}",
                                     zone="battlefield", oracle_id=record.oracle_id)
                 for seat in "ABD"}
        action = sagas.capture_saga_lore_turn_action(engine, "A")
        self.assertEqual({"A", "D"}, {s.controller for s in action.subjects})
        state.config.giant_teams = dict(zip("ABCD", "xxyy"))
        with self.assertRaises(sagas.SagaProgressionError):
            sagas.commit_saga_lore_turn_action(engine, action)
        self.assertFalse(any(card.counters for card in cards.values()))
        state.config.giant_teams = dict(zip("ABCD", "xyyx"))
        pending = main.sagas_batch(engine, "A", *main.MAIN, ())
        self.assertEqual({"A", "D"}, {item.controller for item in pending})
        self.assertEqual([1, 0, 1], [card.counters.get("lore", 0) for card in cards.values()])

    def test_repair278_turn_TeamTurn_nested(self):
        engine = self.fixture().session(7143032, players=4).engine
        state, owner = engine.state, engine.turn_steps
        state.config.auto_draw = False
        state.phase, state.step = "postcombat_main", "main"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        actor, other = engine.apnap_order()[:2]
        for step in ("draw", "upkeep"):
            owner.schedule_beginning_step(actor, step, controller_only=True)
        owner.advance_step()
        self.assertEqual("upkeep", state.step)
        before = state.to_dict()
        owner.schedule_beginning_step(other, "draw", controller_only=True)
        with self.assertRaises(GameRuleError):
            owner.schedule_beginning_step(actor, "draw", controller_only=True, before="upkeep")
        self.assertEqual(before, state.to_dict())
        owner.schedule_beginning_step(actor, "upkeep", controller_only=True, before="draw")
        for step in ("upkeep", "draw", "end_step"):
            owner.advance_step()
            self.assertEqual(step, state.step)

    def test_visits(self):
        fixture = main.SupplementTests()
        host = fixture.table(actor="D")
        config = host.state.config
        config.format_name = "two_headed_giant"
        config.archenemy_seat = None
        config.giant_teams = dict(zip("ABCD", "xyyx"))
        host.main_action_setup = replace(host.main_action_setup, variant=None)
        plan = MainActionPlan("D", 3, host.state.phase_index, host.main_action_setup)
        held = plan.begin(host, (), resume=False)
        config.giant_teams = dict(zip("ABCD", "xxyy"))
        with self.assertRaisesRegex(ValueError, "Stale precombat"):
            plan.finish(host, held)
        self.assertFalse(host.logs)
        config.giant_teams = dict(zip("ABCD", "xyyx"))
        plan.finish(host, held)
        self.assertEqual(["die.roll"], [row[1] for row in host.logs])

    def test_repair278_turn_TeamTurn_private(self):
        fixture = main.SupplementTests()
        host = fixture.table()
        top, second = host.main_action_setup.variant.command[0].deck[:2]
        host.state.cards[second.uid].revealed_to = ["B"]
        with self.assertRaises(ValueError):
            fixture.enter(host)
        self.assertTrue(host.state.cards[top.uid].face_down)
        self.assertFalse(host.logs)
