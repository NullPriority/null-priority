"""CR 706.3 final-result dispatch through the registered attacking-copy handler."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from quorune.rules import targeted_attack_die_copy as attack
from quorune.rules.random_selection import DieRow, DieTable, RollPlan
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.targeted_attack_die_copy import TargetedAttackDieCopyHandler


class AttackChartTests(unittest.TestCase):
    def setUp(self):
        self.context = SimpleNamespace(actor="A", stack_ref="S7")
        self.effect = {
            "op": attack.ROLL_OPERATION, "player": "A", "stack_ref": "S7",
            "copy_of": "creature", "instruction_pointer": 0, "ordinal": 3,
            "copy_snapshot": {"oracle_id": "card", "printed_name": "Original",
                              "annotations": {}, "characteristics": {}},
        }

    def dispatch(self, face, **changes):
        result = TargetedAttackDieCopyHandler().prepare(
            dict(self.effect, face=face, **changes), self.context,
        )
        self.assertIsNone(result.request)
        return result.auto_continue.prepend_effects

    def test_printed_endpoints_and_unmatched_final_results(self):
        for result in (-1, 0, 21):
            self.assertEqual((), self.dispatch(result))
        for result in (1, 14):
            token, = self.dispatch(result)
            self.assertEqual(attack.ATTACKING_TOKEN_OPERATION, token["op"])
        for result in (15, 20):
            token, offer = self.dispatch(result)
            self.assertEqual(attack.ATTACKING_TOKEN_OPERATION, token["op"])
            self.assertTrue(attack.is_repeat_offer(offer))
            repeat, = offer["effects"]
            self.assertEqual(dict(self.effect, ordinal=4), dict(repeat))

    def test_singleton_range_and_open_tail_dispatch_once(self):
        chart = DieTable((DieRow(1, 1, "copy"), DieRow(2, 4, "repeat"), DieRow(5, None, "copy")))
        with patch.object(attack, "ATTACK_ROLL", RollPlan(6, table=chart)):
            for result, count in ((0, 0), (1, 1), (2, 2), (3, 2), (4, 2), (5, 1), (7, 1)):
                with self.subTest(result=result):
                    self.assertEqual(count, len(self.dispatch(result)))

    def test_no_match_still_checks_authority_and_rejects_detached_modifiers(self):
        for changes in ({"player": "B"}, {"stack_ref": "S8"}, {"ordinal": True},
                        {"instruction_pointer": -1}, {"adjustment": 1},
                        {"copy_snapshot": {}}, {"op": "other"}):
            with self.subTest(changes=changes), self.assertRaises(SemanticChoiceError):
                self.dispatch(0, **changes)
        for face in (None, True, "15", 15.0):
            with self.assertRaises(SemanticChoiceError):
                self.dispatch(face)
        unknown = DieTable((DieRow(1, None, "unregistered"),))
        with patch.object(attack, "ATTACK_ROLL", RollPlan(20, table=unknown)):
            with self.assertRaises(SemanticChoiceError):
                self.dispatch(15)
