import unittest

import test_state_based_actions as actions
from common import change_permanent_counter
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash


class ParentBehaviorTests(unittest.TestCase):
    def test_directed_cast_with_no_priority(self):
        class LocalActions(actions.StateBasedActionEngineTests):
            pass

        LocalActions.setUpClass()
        self.addCleanup(LocalActions.tearDownClass)
        fixture = LocalActions()
        engine = fixture.make_engine(117101)
        siege = fixture.transforming_siege(engine)
        state = engine.state
        state.active_player = "B"
        state.phase, state.step = "combat", "combat_damage"
        change_permanent_counter(engine, siege, "defense", -1)
        self.assertFalse(engine._stabilize())
        engine._prepare_stack_resolution()
        decision = state.pending_decision
        self.assertEqual("battle.siege_defeated", decision.kind)
        self.assertEqual(["A"], decision.actors)
        self.assertEqual("exile", siege.zone)
        self.assertIsNone(state.priority_player)
        before = authoritative_state_hash(state)
        for seat in ("A", "B"):
            with self.assertRaisesRegex(GameRuleError, "does not have priority"):
                engine._pass_priority(seat)
            self.assertEqual(before, authoritative_state_hash(state))
        grant = next(value for value in state.capabilities.values()
                     if value.decision_id == decision.decision_id
                     and value.principal == "pilot:A" and not value.consumed)
        result = engine.try_submit(token=grant.token, principal="pilot:A",
                                   action="choose", payload={"choice": "cast"})
        self.assertTrue(result.ok, result.summary)
        spell, = [item for item in engine.state.stack if item.card_object_id == siege.object_id]
        self.assertEqual(("spell", "A", "without_mana_cost"),
                         (spell.kind, spell.controller, spell.context["cost_option"]))
        self.assertEqual("Consuming Sepulcher", engine.state.cards[siege.object_id].active_face)
