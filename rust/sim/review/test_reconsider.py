"""Reject missing probes, mismatched comparisons and impossible action links."""
import copy
import unittest
from types import SimpleNamespace

from reconsider import validate


class CheckReview(unittest.TestCase):
    def setUp(self):
        original = dict(index=0, actor=0, policy="p", offer_ids=[4, 7],
                        command=dict(pilot=0, offer_id=4, decision_id=7, expected_revision=8))
        self.trial = SimpleNamespace(header=dict(catalog="c"), rows=[original],
                                     result=dict(outcome={"winner": 2}))
        alternate = dict(original["command"], offer_id=7)
        self.output = dict(candidate="q", incumbent="p", catalog="c", original_outcome={"winner": 2},
                           original_decisions=1, probes=[dict(index=0, changed=True, command=alternate)],
                           ratings=[dict(index=0, incumbent_offer=0, candidate_offer=1, actor=0, changed=True)])

    def test_change_is_bound_to_the_same_offer_domain(self):
        self.assertEqual(list(validate(self.trial, self.output, "p", "q")), [0])
        for field in ("pilot", "offer_id", "decision_id", "expected_revision"):
            changed = copy.deepcopy(self.output)
            changed["probes"][0]["command"][field] += 1
            with self.assertRaises(ValueError):
                validate(self.trial, changed, "p", "q")

    def test_absent_or_unreported_changes_fail(self):
        for field in ("probes", "ratings"):
            with self.assertRaises(ValueError):
                validate(self.trial, dict(self.output, **{field: []}), "p", "q")
        self.output["ratings"][0]["changed"] = False
        with self.assertRaises(ValueError):
            validate(self.trial, self.output, "p", "q")
