import unittest
from tests.test_closure273_20_storage import stored_finish
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests import test_stored_dice as fixtures
from quorune.rules import retained_die_roll as retained, night_shift_dice as night
from quorune.rules.random_selection import CoinDecision, RandomMethodAgreement, bind_coin_receipt
from quorune.semantic_runtime.executor import prepare_stack_resolution_effect
from quorune.semantic_runtime.context import SemanticNodeError


class MixedTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.StoredDiceTests()
        self.f.setUp()
        self.f.command("S1")
        self.host = self.f.host
        self.host.state.turn_sequence = 2
        self.host._semantic_event_sources = Mock(return_value=())
        self.host._dispatch_semantic_event = Mock()
        self.host.pay_life_intent = Mock()
        self.store = dict(op="store_dice", ability_pair="private-pair", kinds=[6, 8])

    def resolve(self, effect):
        return prepare_stack_resolution_effect(self.host, self.host.state.stack[-1], effect,
                                               instruction_pointer=2)

    def test_repair285_dice_MixedTests_ties(self):
        with (patch.object(retained, "_active_dice_sources", return_value=(1, ())),
              patch.object(night, "_active_dice_sources", return_value=(1, ())),
              patch("quorune.rules.die_roll_occurrence.roll_fixed_die", return_value=3)):
            first, = self.resolve(self.store)["then_by_choice"]["die:2"]
            second, = self.resolve(first)["then_by_choice"]["die:1"]
            for stale in (first, dict(second, kinds=[6, 10])):
                with self.assertRaises(SemanticNodeError):
                    self.resolve(stale)
            self.assertFalse(self.f.events)
            self.assertFalse(self.f.read().slots)
            self.assertIsNone(self.resolve(second))
        self.assertEqual([(6, 3), (8, 3)], [(s.sides, s.value) for s in self.f.read().slots])
        self.host._dispatch_semantic_event.assert_called_once_with("random.dice.rolled", {"player": "B"})

    def test_repair285_dice_MixedTests_payment(self):
        self.resolve(dict(self.store, kinds=[6, 8, 6]))
        before = self.f.read()
        self.f.command("S2")
        item = self.host.state.stack[-1]
        effect = dict(op="reroll_stored_dice", ability_pair="private-pair")
        finish = stored_finish(self.host, item, effect, [1, 0])
        source = SimpleNamespace(ref="paid", logical_object_id="private", annotations={}, printed_name="Paid")
        with (patch.object(night, "_available_adjustments",
                           side_effect=lambda *_: () if source.annotations else (source,)),
              patch.object(night, "available_life_for_payment", return_value=2),
              patch("quorune.rules.die_roll_occurrence.roll_fixed_die", return_value=4)):
            offer = self.resolve(finish)
            answer = item.context["stored_dice_answer"]
            self.assertEqual([1, 0], answer["selected"])
            branch, = offer["then_by_choice"]["paid:die:1:+1"]
            answer["selected"] = [1, 2]
            with self.assertRaises(SemanticNodeError):
                self.resolve(branch)
            self.host.pay_life_intent.assert_not_called()
            self.assertEqual(before, self.f.read())
            answer["selected"] = [1, 0]
            self.assertIsNone(self.resolve(branch))
        self.assertEqual([5, 4], [s.value for s in self.f.read().slots[:2]])
        self.assertEqual(before.slots[2], self.f.read().slots[2])
        self.host.pay_life_intent.assert_called_once()
        self.assertEqual(2, self.host._dispatch_semantic_event.call_count)

    def test_repair285_dice_MixedTests_override(self):
        method = RandomMethodAgreement(tuple("ABCD"), ("heads", "tails"), (1, 1))
        decision = CoinDecision("S1", "B", None, None, method, forced_winner="C")
        item = self.host.state.stack[-1]
        sampler = Mock(return_value=False)

        def bind(first):
            return bind_coin_receipt(self.host, item, "flip", sampler=sampler, decision=decision,
                                     first_step=first, scored=False)

        self.assertEqual("C", bind(True).winner)
        with patch.dict(item.context["flip"], {"schema_version": 2.0}), self.assertRaises(ValueError):
            bind(False)
        sampler.assert_called_once()
        self.assertIsNone(bind(False).loser)
        self.assertEqual(1, len(self.f.events))
