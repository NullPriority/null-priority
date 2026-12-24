import unittest
from unittest.mock import patch

from quorune.model import StackItem
from quorune.trigger_processing import TriggerProcessingOwner, collect_trigger_items, place_trigger_items


class TriggerTests(unittest.TestCase):
    def setUp(self):
        from tests.test_repair279_delayed import ReceiptTests
        self.f = ReceiptTests()
        self.f.setUp()

    def test_repair287_trigger_TriggerTests_replay(self):
        f = self.f
        row = f.owner.schedule_delayed_trigger(controller="B", **f.args)
        window = f.owner.delayed_event_window()
        def allocate(prefix):
            counters = f.state.ref_counters
            counters[prefix] = counters.get(prefix, 0) + 1
            return prefix + str(counters[prefix])
        f.host._next_ref = allocate
        for initial in ({}, {"S": 4}):
            f.state.ref_counters = dict(initial)
            with patch.object(f.host, "_stable_runtime_id", side_effect=ValueError("failed binding")):
                with self.assertRaises(ValueError):
                    f.owner.bind_delayed_events("step.begin", [{}, {}], window=window,
                                                choices={row.ref: ("B", 1)})
            self.assertEqual(initial, f.state.ref_counters)
            self.assertTrue(row.active)
        item, = f.owner.bind_delayed_events("step.begin", [{}, {}], window=window,
                                            choices={row.ref: ("B", 1)})
        self.assertEqual("S5", item.ref)
        self.assertFalse(row.active)

    def test_repair287_trigger_TriggerTests_dispatch(self):
        f = self.f
        first = f.owner.schedule_delayed_trigger(controller="B", **f.args)
        f.host._next_ref.side_effect = ["DT2", "S1"]
        def dispatch(event, context, **kwargs):
            context["members"].append("late")
            f.owner.schedule_delayed_trigger(controller="B", **f.args)
        f.host._dispatch_semantic_event = dispatch
        f.host._semantic_pause_annotation = lambda: None
        with patch.object(TriggerProcessingOwner, "materialize_delayed_trigger") as bind:
            collect_trigger_items(f.host, "step.begin", {"members": ["early"]})
            bind.assert_called_once_with(first, event_context={"members": ["early"]})
        self.assertFalse(first.active)
        self.assertTrue(f.state.delayed_triggers[-1].active)

    def test_repair287_trigger_TriggerTests_placement(self):
        f = self.f
        for chosen in (False, True):
            item = StackItem("id", "S1", "triggered_ability", "B", "Ability", modes=["public"],
                             context={"target_schema_override": {"min_targets": 1},
                                      "targets_chosen_at_creation": chosen})
            place_trigger_items(f.host, [item.to_dict()])
            placed = f.state.stack.pop()
            self.assertEqual(not chosen, placed.context.get("trigger_target_selection_pending", False))
            placed.modes.clear()
            self.assertEqual(["public"], f.host._log.call_args.args[3]["modes"])
