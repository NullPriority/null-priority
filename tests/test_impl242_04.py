import random
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quorune.rules.random_selection import (
    DieRow, DieTable, RandomMethodAgreement, RollPlan, resolve_coin,
)
from quorune.rules.targeted_attack_die_copy import ATTACK_ROLL


class RandomInstructionTests(unittest.TestCase):
    seats = ("A", "B", "C")

    def setUp(self):
        self.host = SimpleNamespace(
            state=SimpleNamespace(players=dict.fromkeys(self.seats), config=SimpleNamespace(seed=41)),
            _log=Mock(),
        )
        self.scope = dict(controller="A", stack_ref="S7", instruction_pointer=3)

    def test_closed_and_open_rows(self):
        chart = DieTable((DieRow(1, 1, "one"), DieRow(2, 4, "middle"), DieRow(5, None, "high")))
        self.assertEqual([None, "one", "middle", "middle", "high", "high"],
                         [chart.select(n) for n in (0, 1, 2, 4, 5, 500)])
        self.assertEqual([None, "copy", "copy", "repeat", "repeat", None],
                         [ATTACK_ROLL.table.select(n) for n in (0, 1, 14, 15, 20, 21)])
        with self.assertRaises(ValueError):
            DieTable((DieRow(1, 5, "first"), DieRow(5, None, "second")))
        with self.assertRaises(ValueError):
            chart.select(True)

    def test_repeat_pair_uses_original_modifier_and_keys(self):
        plan = RollPlan(6, 2, 1, DieTable((DieRow(7, None, "bonus"),)))
        agree = RandomMethodAgreement(self.seats, tuple(range(1, 7)), (1,) * 6)
        for ordinal, key in ((1, "S7|3"), (2, "S7|3|roll:2")):
            expected = tuple(random.Random(f"41|{k}|die-roll|A").randint(1, 6) + 1
                             for k in (key, key + "|die:2"))
            result = plan.publish(self.host, **self.scope, roll_ordinal=ordinal, agreement=agree)
            self.assertEqual(expected, result)
            self.assertEqual("bonus" if sum(expected) >= 7 else None, plan.table.select(sum(result)))
        self.assertEqual(4, self.host._log.call_count)
        for event in self.host._log.call_args_list:
            self.assertEqual({"player", "stack", "result", "sides"}, set(event.args[3]))
        with patch.object(DieTable, "select", side_effect=AssertionError):
            self.assertEqual(1, len(RollPlan(6).publish(self.host, **self.scope)))

    def test_substitution_rejected_before_sampling(self):
        with patch("quorune.rules.die_roll_occurrence.plan_fixed_die_roll") as sample:
            for seats, weights in ((("A", "C"), (1,) * 6), (self.seats, (1,) * 5 + (2,))):
                agreement = RandomMethodAgreement(seats, tuple(range(1, 7)), weights)
                with self.assertRaises(ValueError):
                    RollPlan(6).publish(self.host, **self.scope, agreement=agreement)
            sample.assert_not_called()
        self.host._log.assert_not_called()
        coin = Mock(return_value=True)
        for seats, weights in ((("A", "C"), (1, 1)), (self.seats, (2, 1))):
            with self.assertRaises(ValueError):
                self.flip(coin, agreement=RandomMethodAgreement(seats, ("tails", "heads"), weights))
        with self.assertRaises(ValueError):
            self.flip(coin, call="tails", caller="B")
        coin.assert_not_called()

    def flip(self, sampler, call=None, **kwargs):
        return resolve_coin(seed=41, instruction_key="S7|0", seat="A", participants=self.seats,
                            call=call, sampler=sampler, **kwargs)

    def test_calls_observation_and_forced_results(self):
        tails = Mock(return_value=False)
        agreed = RandomMethodAgreement(self.seats, ("tails", "heads"), (1, 1))
        hit = self.flip(tails, "tails", caller="A", agreement=agreed)
        self.assertEqual(("tails", "A", None), (hit.face, hit.winner, hit.loser))
        miss = self.flip(tails, "heads", caller="A")
        self.assertEqual((None, "A"), (miss.winner, miss.loser))
        observed = self.flip(tails)
        self.assertEqual(("tails", None, None), (observed.face, observed.winner, observed.loser))
        forced = self.flip(tails, forced_winner="C")
        self.assertEqual(("C", None), (forced.winner, forced.loser))
        changed = self.flip(tails, "heads", caller="A", forced_face="heads")
        self.assertEqual(("tails", "heads", "A"), (changed.natural, changed.face, changed.winner))
