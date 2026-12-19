import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from quorune.errors import GameRuleError
from quorune.selection.targeting import TargetSelectionOwnerMixin as Owner
from quorune.targets import target_plan


class SelectionTests(unittest.TestCase):
    def test_slot_identity(self):
        plan = target_plan({"id": "seat", "zones": ["player"], "categories": ["player"]}, [])
        for data in (["B"], [{"group_id": "seat", "target": "B"}],
                     Owner._normalize_target_submission({"seat": ["B"]})):
            self.assertEqual(Owner._group_target_submission(plan, data), {"seat": ["B"]})
        for data in ([True], [{"group": "seat", "ref": "B", "target": "C"}],
                     [{"group": "seat", "ref": "B", "group_id": "other"}],
                     ["B", {"group": "seat", "ref": "C"}]):
            with self.assertRaises(GameRuleError):
                Owner._group_target_submission(plan, data)
        for data in ({1: ["B"]}, {"seat": [True]}, {"seat": [""]}):
            with self.assertRaises(GameRuleError):
                Owner._normalize_target_submission(data)

    def test_orphan_history(self):
        host = Mock()
        host.semantics = {}
        host._stack_target_schema.return_value = None
        item = SimpleNamespace(controller="A", ref="s", semantic_key=None, targets=[], context={})
        self.assertTrue(Owner._revalidate_resolution_targets(host, item))
        host._resolution_target_candidates.assert_not_called()
        for field in ("target_groups", "target_snapshots"):
            item.context = {field: {"seat": ["A"]}, "targets_revalidated": "false"}
            self.assertFalse(Owner._revalidate_resolution_targets(host, item))
            self.assertEqual(item.context["targets_revalidated"], "false")
        self.assertEqual(host._counter_stack_item.call_count, 2)
