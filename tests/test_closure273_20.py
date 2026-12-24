from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from quorune.rules.random_selection import RandomMethodAgreement, RollPlan, roll_fixed_die
from quorune.rules.die_roll_occurrence import plan_fixed_die_roll
from quorune.rules.stored_dice import StoredResult


class NumericalDice(TestCase):
    def test_single_face_replay_and_final_result(self):
        host = SimpleNamespace(state=SimpleNamespace(
            players=dict.fromkeys("ABC"), config=SimpleNamespace(seed=73)), _log=Mock())
        agreement = RandomMethodAgreement(("C", "B", "A"), (1,), (3,))
        plan = RollPlan(1, count=2, adjustment=-3)
        for ordinal in (1, 2):
            self.assertEqual(plan.publish(host, controller="B", stack_ref="S8", instruction_pointer=4,
                                          roll_ordinal=ordinal, agreement=agreement), (-2, -2))
        self.assertEqual(host._log.call_count, 4)
        for event in host._log.call_args_list:
            self.assertEqual(event.args[3], {"player": "B", "stack": "S8", "sides": 1, "result": -2})
        occurrence = plan_fixed_die_roll(1, seed=44, instruction_key="S8|4", seat="B", rolls=2)
        self.assertEqual(occurrence.samples, (1, 1))
        self.assertEqual(StoredResult(occurrence.sides, -2).value, -2)

    def test_reject_nonpositive_and_coerced_sizes(self):
        for invalid in (0, -1, True, 1.0, "1"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    RollPlan(invalid)
                with self.assertRaises(ValueError):
                    roll_fixed_die(invalid, seed=4, instruction_key="S1|0", seat="A")
                with self.assertRaises(ValueError):
                    StoredResult(invalid, 1)
