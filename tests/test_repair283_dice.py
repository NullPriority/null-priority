import unittest
from tests.test_closure273_20_storage import stored_finish
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests import test_stored_dice as fixtures
from quorune.rules import retained_die_roll as retained, night_shift_dice as night
from quorune.rules.random_selection import RandomMethodAgreement, RollPlan
from quorune.semantic_runtime.executor import prepare_stack_resolution_effect
from quorune.semantic_runtime.context import SemanticNodeError


class DiceTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.StoredDiceTests()
        self.f.setUp()
        self.f.command("S1")
        self.host = self.f.host
        self.host.state.turn_sequence = 2
        self.host._semantic_event_sources = Mock(return_value=())
        self.host._dispatch_semantic_event = Mock()
        self.host.pay_life_intent = Mock()

    def resolve(self, effect):
        return prepare_stack_resolution_effect(self.host, self.host.state.stack[-1], effect,
                                               instruction_pointer=2)

    def test_storage(self):
        effect = dict(op="store_dice", ability_pair="private-pair", kinds=[6, 6])
        with (patch.object(retained, "_active_dice_sources", return_value=(1, ())),
              patch("quorune.rules.die_roll_occurrence.roll_fixed_die", side_effect=[1, 6, 1] * 2)):
            offer = self.resolve(effect)
            self.assertEqual("B", offer["player"])
            self.assertFalse(self.f.events)
            self.assertFalse(self.f.read().slots)
            branch, = offer["then_by_choice"]["die:1"]
            self.assertIsNone(self.resolve(branch))
        self.assertEqual([(6, 6), (6, 1)], [(s.sides, s.value) for s in self.f.read().slots])
        self.assertFalse(self.f.read("other").slots)
        self.host._dispatch_semantic_event.assert_called_once_with("random.dice.rolled", {"player": "B"})
        self.assertEqual(len(self.f.events), 2)

    def test_repair283_dice_DiceTests_payment(self):
        self.resolve(dict(op="store_dice", ability_pair="private-pair", kinds=[6, 6, 6]))
        before = self.f.read()
        self.f.command("S2")
        item = self.host.state.stack[-1]
        effect = dict(op="reroll_stored_dice", ability_pair="private-pair")
        finish = stored_finish(self.host, item, effect, [1, 0])
        source = SimpleNamespace(ref="paid", logical_object_id="private", annotations={}, printed_name="Paid")
        with (patch.object(night, "_available_adjustments",
                           side_effect=lambda *_: () if source.annotations else (source,)),
              patch.object(night, "available_life_for_payment", return_value=2),
              patch("quorune.rules.die_roll_occurrence.roll_fixed_die", side_effect=[5, 6] * 2)):
            offer = self.resolve(finish)
            answer = item.context["stored_dice_answer"]
            self.assertEqual([1, 0], answer["selected"])
            branch, = offer["then_by_choice"]["paid:die:1:+1"]
            answer["selected"] = [1, 2]
            with self.assertRaises(SemanticNodeError):
                self.resolve(branch)
            self.host.pay_life_intent.assert_not_called()
            self.assertEqual(self.f.read(), before)
            answer["selected"] = [1, 0]
            self.assertIsNone(self.resolve(branch))
        self.assertEqual([s.value for s in self.f.read().slots[:2]], [6, 6])
        self.assertEqual(self.f.read().slots[2], before.slots[2])
        self.assertEqual(len(self.f.events), 5)
        self.host.pay_life_intent.assert_called_once()
        self.assertNotIn("stored_dice_answer", self.host.state.stack[-1].context)

    def test_specification(self):
        method = RandomMethodAgreement(tuple("ABCD"), tuple(range(1, 7)), (1,) * 6)
        args = dict(agreement=method, adjustment=2)

        @retained.with_retained_die_choice
        def resolve(host, item, effect, *, instruction_pointer):
            return RollPlan(6, 2, args["adjustment"]).resolve(
                host, item, instruction_pointer=instruction_pointer, ordinal=2, agreement=args["agreement"])

        item = self.host.state.stack[-1]
        with (patch.object(retained, "_active_dice_sources", return_value=(1, ())),
              patch("quorune.rules.die_roll_occurrence.roll_fixed_die", return_value=5) as sample):
            branch, = resolve(self.host, item, {})["then_by_choice"]["die:2"]
            for field, changed in (("agreement", None), ("adjustment", 3)):
                with patch.dict(args, {field: changed}), self.assertRaises(ValueError):
                    resolve(self.host, item, branch)
            self.assertEqual(sample.call_count, 3)
            self.assertFalse(self.f.events)
            result = resolve(self.host, item, branch)
            self.assertEqual(result.results, (7, 7))
            self.assertTrue(result.rolled_doubles)
            self.assertEqual(result.ignored_indices, (1,))

    def test_departed_roller(self):
        from quorune.rules.die_roll_occurrence import DieModifier, ModifierDecision, ModifierPlan

        item = self.host.state.stack[-1]
        roll = RollPlan(6).resolve(self.host, item, instruction_pointer=2)
        plan = ModifierPlan(roll, (DieModifier("again", 0, None, life=1),), 4611)
        pending = night.PendingModifiers(plan, 2)
        del self.host.state.players["B"]
        with patch.object(night, "available_life_for_payment", return_value=2), self.assertRaises(ValueError):
            pending.resume(self.host, item, 2, "B", ModifierDecision("again", True))
        self.host.pay_life_intent.assert_not_called()
