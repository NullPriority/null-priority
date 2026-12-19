import unittest
from types import SimpleNamespace

from common import ROOT
from quorune.errors import GameRuleError
from quorune.selection.copy_targets import (
    copy_target_public_schema, original_copy_groups, prepare_copy_targets,
)
from quorune.target_cardinality import AnnouncedTargetCardinality


class CopySlots(unittest.TestCase):
    def setUp(self):
        self.schema = {"zones": ["battlefield"], "types_any": ["creature"],
                       "count_parameter": AnnouncedTargetCardinality("up_to", "any_number", 2).to_dict()}
        self.groups = {"target_0": ["a", "b"]}
        self.host = SimpleNamespace(
            state=SimpleNamespace(players={}, cards={}),
            _target_candidate_map=lambda actor, plan, **options: {"target_0": ["c"]},
            _target_snapshot=lambda ref: {"object_id": ref},
            _validate_semantic_targets=self.validate,
        )

    def validate(self, actor, program, targets, **options):
        self.assertEqual(2, options["target_schema"]["up_to"])
        self.assertNotIn("count_parameter", options["target_schema"])
        self.assertEqual(("a",), tuple(options["copy_targets"].retained_groups["target_0"]))
        refs = [target["ref"] for target in targets]
        return refs, {"target_0": refs}

    def prepare(self, submitted):
        return prepare_copy_targets(
            self.host, actor="p", schema=self.schema, modes=(), source_ref=None,
            original_targets=["a", "b"], original_groups=self.groups,
            original_snapshots={"a": {"object_id": "old"}}, submitted=submitted,
        )

    def test_offer_and_commit_preserve_departed_slot(self):
        public = copy_target_public_schema(self.host, "p", self.schema, (), ["a", "b"], self.groups, None)
        group, = public["groups"]
        self.assertEqual((2, 2), (group["min"], group["max"]))
        result = self.prepare([{"retain": 0}, "c"])
        self.assertEqual(("a", "c"), result.targets)
        self.assertEqual("old", result.snapshots["a"]["object_id"])
        self.assertIn("count_parameter", self.schema)

    def test_reject_resizing_or_invalid_announcement(self):
        for refs in (["a"], ["a", "b", "c"]):
            with self.assertRaises(GameRuleError):
                self.prepare(refs)
        fixed = {"zones": ["battlefield"], "count": 1}
        with self.assertRaises(GameRuleError):
            original_copy_groups(self.host, fixed, (), ["a", "b"], self.groups)
