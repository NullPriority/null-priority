import unittest
from types import SimpleNamespace

from quorune.activation_usage import ActivationLimit, begin_activation_usage, exhaust_begun_this_turn
from quorune.declared_cast_cost_model import DeclaredCastCostKind
from quorune.declared_cost_conditions import DeclaredCastCostCondition
from quorune.model import CardInstance, Event, EventJournal, StackItem
from quorune.rules.general_actions import committed_trigger_modes, dilemmas_this_turn
from quorune.zone_object_state import mark_resolving_cast_facts, stack_entry_cast_facts


class ModeHistoryTests(unittest.TestCase):
    def test_repair287_modes_ModeHistoryTests_choices(self):
        state = SimpleNamespace(events=EventJournal(), turn_sequence=3, players=dict.fromkeys("ABC"))
        item = StackItem("1", "S1", "triggered_ability", "A", "choice", modes=["x", "y"])
        def record(code, ref, modes, seat="A"):
            state.events.append(Event(len(state.events)+1, 1, 3, "B", "main", "main",
                                      seat, code, "", {"stack": ref, **modes}))

        receipt = committed_trigger_modes(item)
        item.modes.clear()
        self.assertEqual(receipt, {"modes": ["x", "y"]})
        record("stack.trigger", item.ref, receipt)
        record("stack.copy", "S2", receipt)
        record("stack.trigger", "S3", committed_trigger_modes(item))
        record("stack.cast", "S4", receipt, "B")
        self.assertEqual(dilemmas_this_turn(state, "A"), 1)
        self.assertEqual(dilemmas_this_turn(state, "C"), 0)
        before = state.events.snapshot()
        record("stack.activate", "S5", receipt)
        self.assertEqual(dilemmas_this_turn(state, "A"), 2)
        state.events = before
        self.assertEqual(dilemmas_this_turn(state, "A"), 1)
        state.turn_sequence += 1
        self.assertEqual(dilemmas_this_turn(state, "A"), 0)

    def test_live_activation(self):
        from tests.test_interactions_v070 import InteractionKernelTests as Fixture
        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        engine = Fixture().make_session(720).engine
        card = Fixture.card(engine, "Cankerbloom", "A")
        engine.move_card(card.object_id, "battlefield", controller="A")
        engine.state.players["A"].mana_pool["C"] = 1
        Fixture.set_window(engine, "A")
        engine._priority_action_hints("A")
        self.assertEqual(dilemmas_this_turn(engine.state, "A"), 0)
        engine._activate("A", {"source": card.ref, "ability": "ab1", "modes": ["mode_3"], "targets": []})
        self.assertEqual(dilemmas_this_turn(engine.state, "A"), 1)
        self.assertEqual(dilemmas_this_turn(engine.state, "B"), 0)

    def test_declaration_slots(self):
        card = CardInstance("1", "C1", "oracle", "spell", "A", "A", "stack")
        item = StackItem("1", "S1", "spell", "A", "spell", card_object_id="1")
        item.context["declared_cast_costs"] = {"schema_version": 1, "choices": [
            {"kind": "bargain", "instance_id": slot, "chosen": slot == "B"} for slot in "AB"
        ]}
        mark_resolving_cast_facts(card, item)
        facts = stack_entry_cast_facts(card)["declared_cast_costs"]
        def linked(slot):
            return DeclaredCastCostCondition(DeclaredCastCostKind.BARGAIN, slot).matches(facts)
        self.assertFalse(linked("A"))
        self.assertTrue(linked("B"))
        with self.assertRaises(ValueError):
            linked("C")
        card.zone = "battlefield"
        self.assertNotIn("declared_cast_costs", stack_entry_cast_facts(card))

    def test_exhaust_start(self):
        first, second = SimpleNamespace(stats={}), SimpleNamespace(stats={})
        begin_activation_usage(first, ActivationLimit.POWER_UP_ONCE, 4)
        self.assertFalse(exhaust_begun_this_turn(first, 4))
        begin_activation_usage(first, ActivationLimit.EXHAUST_ONCE, 4)
        self.assertTrue(exhaust_begun_this_turn(first, 4))
        self.assertFalse(exhaust_begun_this_turn(second, 4))
        self.assertFalse(exhaust_begun_this_turn(first, 5))

    def test_round_answer(self):
        from quorune.semantic_choices.context import round_answer
        from quorune.semantic_choices.model import SemanticChoiceError
        choice = SimpleNamespace(field_name="vote", choice_schema=lambda: {"options": ["A", "B"]})
        valid = {"id": "choose", "vote": "B", "choice_schema": choice.choice_schema()}
        self.assertEqual(round_answer(valid, choice), "B")
        for change in ({"action_id": "pass"}, {"seat": "C"}, {"choice_schema": {}}):
            with self.assertRaises(SemanticChoiceError):
                round_answer({**valid, **change}, choice)
