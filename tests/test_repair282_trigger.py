import unittest
from unittest.mock import Mock

from quorune.delayed_triggers import collect_same_turn_entry_draws
from quorune.errors import GameRuleError
from quorune.trigger_processing import collect_trigger_items, validate_delayed_receipt


class TriggerTests(unittest.TestCase):
    def setUp(self):
        from tests.test_repair279_delayed import ReceiptTests
        self.f = ReceiptTests()
        self.f.setUp()
        self.f.host._dispatch_semantic_event = Mock()
        self.f.host._semantic_pause_annotation = lambda: None

    def collect(self):
        return collect_trigger_items(self.f.host, "step.begin", {"step": "end"})

    def test_repair282_trigger_TriggerTests_copy(self):
        f = self.f
        row = f.owner.schedule_delayed_trigger(controller="C", source_object_id="oid", **f.args)
        item, = self.collect()
        item.kind = "triggered_ability_copy"
        item.controller = "B"
        item.context.update(currently_resolving=True, copied_from_stack=item.ref)
        f.state.stack.append(item)
        f.state.cards.clear()
        with self.assertRaises(GameRuleError):
            f.apply()
        self.assertEqual([row], f.state.delayed_triggers)
        item.context["copied_from_stack"] = "departed"
        f.apply()
        child, = self.collect()
        validate_delayed_receipt(f.state, child)
        self.assertEqual(("B", "oid", "old"), (
            child.controller, child.source_object_id, child.context["source_logical_object_id"]))
        self.assertNotIn("copied_from_stack", child.context)
        self.assertEqual([], self.collect())

    def test_clock(self):
        f = self.f
        row = f.owner.schedule_delayed_trigger(controller="B", **f.args)
        pending = []
        for value in (True, 3, -1):
            row.created_turn_sequence = value
            with self.assertRaises(GameRuleError):
                collect_same_turn_entry_draws(f.host, {}, pending)
            with self.assertRaises(GameRuleError):
                self.collect()
            self.assertTrue(row.active)
        self.assertEqual([], pending)
        row.created_turn_sequence = 2
        collect_same_turn_entry_draws(f.host, {}, pending)
        self.assertEqual("B", self.collect()[0].controller)

    def test_retirement(self):
        f = self.f
        row = f.owner.schedule_delayed_trigger(controller="B", **f.args)
        f.host._next_ref.side_effect = [ValueError("binding failed"), "S1"]
        with self.assertRaises(ValueError):
            self.collect()
        self.assertTrue(row.active)
        self.assertEqual("S1", self.collect()[0].ref)
        self.assertFalse(row.active)
        self.assertEqual([], self.collect())
