import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quorune.rules.random_selection import (
    CoinDecision, RandomMethodAgreement, RollPlan, bind_coin_receipt,
)


class CommittedRandomTests(unittest.TestCase):
    def setUp(self):
        seats = ("A", "B", "C")
        self.host = SimpleNamespace(state=SimpleNamespace(
            players=dict.fromkeys(seats), config=SimpleNamespace(seed=7)), _log=Mock())
        self.item = SimpleNamespace(controller="A", context={}, ref="S")
        self.choice = CoinDecision("S", "A", "A", "tails",
                                   RandomMethodAgreement(seats, ("heads", "tails"), (1, 1)))
        self.draw = Mock(return_value=True)

    def bind(self, choice, first=True):
        return bind_coin_receipt(self.host, self.item, "coin", decision=choice,
                                 sampler=self.draw, first_step=first, scored=choice.call is not None)

    def test_method_and_call(self):
        method = self.choice.agreement
        for invalid in (replace(method, approvals=("A", "B", "B")), replace(method, weights=(1, 2))):
            with self.assertRaises(ValueError):
                self.bind(replace(self.choice, agreement=invalid))
        self.draw.assert_not_called()
        self.assertIs(self.bind(self.choice).flipper_won, True)
        with self.assertRaises(ValueError):
            self.bind(replace(self.choice, call="heads"), False)
        self.draw.assert_called_once()
        self.assertIs(self.bind(self.choice, False).flipper_won, True)
        self.host._log.assert_called_once()

    def test_override_branches(self):
        observed = replace(self.choice, caller=None, call=None)
        self.assertIsNone(self.bind(observed).flipper_won)
        self.item.context.clear()
        self.assertIs(self.bind(replace(observed, forced_winner="A")).flipper_won, True)
        self.item.context.clear()
        self.assertIs(self.bind(replace(self.choice, forced_face="heads")).flipper_won, False)
        self.item.context.clear()
        other = self.bind(replace(self.choice, forced_face="heads", forced_winner="C"))
        self.assertEqual(("C", None, None), (other.winner, other.loser, other.flipper_won))
        self.assertNotIn("witness", self.host._log.call_args.args[3])

    def test_repeat_pair(self):
        plan = RollPlan(6, 2, adjustment=1)
        inputs = dict(controller="A", stack_ref="S", instruction_pointer=0, roll_ordinal=2)
        with patch("quorune.rules.die_roll_occurrence.roll_fixed_die", side_effect=(5, 5, 1, 2)) as draw:
            pair = plan.publish_occurrence(self.host, **inputs)
            self.assertEqual(["S|0|roll:2", "S|0|roll:2|die:2"],
                             [row.kwargs["instruction_key"] for row in draw.call_args_list])
            self.assertEqual(((5, 5), (6, 6)), (pair.samples, pair.results))
            self.assertTrue(pair.rolled_doubles)
            self.assertFalse(replace(pair, results=(6, 7)).rolled_doubles)
            self.assertEqual((2, 3), plan.publish(self.host, **inputs))
        with self.assertRaises(ValueError):
            plan.publish(self.host, **dict(inputs, roll_ordinal=False))
        self.assertEqual(4, self.host._log.call_count)
