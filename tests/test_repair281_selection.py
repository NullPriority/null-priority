from types import SimpleNamespace
from unittest import TestCase

from quorune.errors import GameRuleError
from quorune.targets import TargetGroup, TargetPlan
from quorune.selection.copy_targets import _groups_for_plan
from quorune.selection.target_validation import CopyTargetValidation, validate_grouped_target_assignment
from quorune.selection.targeting import TargetSelectionOwnerMixin


class SelectionTests(TestCase):
    def test_retention_is_per_occurrence(self):
        plan = TargetPlan((TargetGroup(min_targets=2, max_targets=2, distinct=False, allow_reuse=True),))
        proof = CopyTargetValidation({"target": 2}, {"target": ["old"]}, {"old": {}})
        def choose(second):
            return validate_grouped_target_assignment(
                None, plan, {"target": ["old", second]}, {"target": ["fresh"]}, copy_targets=proof,
            )
        self.assertEqual(choose("fresh"), ["old", "fresh"])
        with self.assertRaises(GameRuleError):
            choose("old")

    def test_announcement_distinctness(self):
        groups = (TargetGroup(group_id="a"), TargetGroup(group_id="b"))
        saved = {"b": ["same"], "a": ["same"]}
        self.assertEqual(_groups_for_plan(None, TargetPlan(groups), ["same"] * 2, saved)[0], saved)
        with self.assertRaises(GameRuleError):
            _groups_for_plan(None, TargetPlan(groups, globally_distinct=True), ["same"] * 2, saved)
        with self.assertRaises(GameRuleError):
            _groups_for_plan(None, TargetPlan((TargetGroup(max_targets=2),)), ["same"] * 2,
                             {"target": ["same", "same"]})

    def test_orphan_current_groups(self):
        events = []
        host = SimpleNamespace(
            semantics={}, state=SimpleNamespace(active_player="p2"),
            _stack_target_schema=lambda *_: None,
            _counter_stack_item=lambda ref, **kw: events.append(ref),
            _grant_priority=events.append,
        )
        item = SimpleNamespace(ref="s", semantic_key=None, controller="p1", context={})
        resolve = TargetSelectionOwnerMixin._revalidate_resolution_targets
        self.assertTrue(resolve(host, item))
        item.context = {"target_groups_current": {"target": ["p3"]}}
        self.assertFalse(resolve(host, item))
        self.assertEqual(events, ["s", "p2"])
        self.assertNotIn("targets_revalidated", item.context)
