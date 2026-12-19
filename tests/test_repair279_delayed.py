import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from quorune.effect_runtime.delayed_trigger_results import _apply_delayed_trigger
from quorune.errors import GameRuleError
from quorune.model import StackItem, DelayedTrigger
from quorune.trigger_processing import (
    DelayedTriggerOrigin, TriggerProcessingOwner, place_trigger_items, validate_delayed_receipt,
)


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.source = SimpleNamespace(object_id="oid", logical_object_id="old", controller="B",
                                      zone="stack", is_spell_copy=True, ref="C1")
        self.state = SimpleNamespace(cards={"oid": self.source}, stack=[], delayed_triggers=[], turn_sequence=2)
        self.host = SimpleNamespace(state=self.state, seats=["A", "B", "C"], _log=Mock(),
                                    _next_ref=Mock(side_effect=["DT1", "S1", "DT2", "S2"]),
                                    _stable_runtime_id=lambda kind, ref: kind + ref)
        self.owner = TriggerProcessingOwner(self.host)
        self.args = dict(label="Later", event_kind="step.begin", condition={}, stack_template={})

    def apply(self, **values):
        return _apply_delayed_trigger(self.host, dict(label="Later", **values),
                                      actor="B", operation="delayed_trigger", reason="test")

    def test_repair279_delayed_ReceiptTests_cost(self):
        parent = StackItem("one", "P", "activated_ability", "B", "Parent", source_object_id="oid",
                           context={"currently_resolving": True, "source_logical_object_id": "old"})
        self.state.stack.append(parent)
        template = {"context": {"dynamic_effects": [{"op": "draw", "count": "$x"}]}}
        for invalid in (None, True, -1):
            parent.x_value = invalid
            with self.assertRaises(GameRuleError):
                self.apply(stack=template)
        self.host._next_ref.assert_not_called()
        for value in (4, 0):
            parent.x_value = value
            self.apply(stack=template)
            parent.x_value = 9
            self.state.cards.clear()
            row = DelayedTrigger.from_dict(self.state.delayed_triggers[-1].to_dict())
            item = self.owner.materialize_delayed_trigger(row)
            self.assertEqual(value, item.context["dynamic_effects"][0]["count"])
        self.assertEqual("$x", template["context"]["dynamic_effects"][0]["count"])

    def test_repair279_delayed_ReceiptTests_copy(self):
        self.state.stack.append(StackItem("one", "P", "spell_copy", "B", "Copy", card_object_id="oid",
                                          context={"currently_resolving": True}))
        self.source.controller = "C"
        with self.assertRaises(GameRuleError):
            self.apply()
        self.source.controller = "B"
        self.apply()
        self.state.stack.clear()
        self.state.cards.clear()
        self.check_receipt()

    def check_receipt(self):
        row, = self.owner.matching_delayed_triggers("step.begin", {})
        item = self.owner.materialize_delayed_trigger(row)
        self.assertFalse(row.active)
        self.assertEqual(("B", "old"), (item.controller, item.context["source_logical_object_id"]))
        payload = item.to_dict()
        with self.assertRaises(GameRuleError):
            place_trigger_items(self.host, [payload, dict(payload, ref="S9", controller="C")])
        self.assertEqual([], self.state.stack)
        place_trigger_items(self.host, [payload])
        item.context["source_logical_object_id"] = "new"
        with self.assertRaises(GameRuleError):
            validate_delayed_receipt(self.state, item)
        self.state.delayed_triggers.append(row)
        with self.assertRaises(GameRuleError):
            validate_delayed_receipt(self.state, self.state.stack[0])

    def static_commit(self, kind):
        window = self.owner.delayed_event_window()
        for committed in (False, True):
            origin = DelayedTriggerOrigin.static(self.source, kind=kind, committed=committed)
            self.assertEqual(committed, self.owner.schedule_from_origin(origin, **self.args) is not None)
        self.source.controller = "A"
        self.source.logical_object_id = "new"
        self.assertEqual([], self.owner.matching_delayed_triggers("step.begin", {}, window=window))
        self.check_receipt()

    def test_permission(self):
        self.static_commit("permission")

    def test_repair279_delayed_ReceiptTests_replacement(self):
        self.static_commit("replacement")

    def test_repair279_delayed_ReceiptTests_group(self):
        row = self.owner.schedule_delayed_trigger(controller="B", **self.args)
        window = self.owner.delayed_event_window()
        for events, choices in (([{}, None], None), ([{}, {}], [("DT1", ("B", 1))]),
                                ([{}, {}], {"DT1": ("A", 1)})):
            with self.assertRaises(GameRuleError):
                self.owner.match_simultaneous_delays("step.begin", events, window=window, choices=choices)
            self.assertTrue(row.active)
        self.assertEqual([(row, 1)], self.owner.match_simultaneous_delays(
            "step.begin", [{}, {}], window=window, choices={"DT1": ("B", 1)}))
        self.assertFalse(row.active)

    def test_specialized(self):
        from quorune.continuous_effect_state import ResolutionEffectSource
        from quorune.rules.next_creature_cast_entry import FIELD

        parent = StackItem("one", "P", "spell_copy", "B", "Copy", card_object_id="oid",
                           context={"currently_resolving": True})
        self.state.stack.append(parent)
        for logical in ("new", "old"):
            source = ResolutionEffectSource("P", "oid", logical, "C1")
            effect = {"op": "delayed_trigger", "controller": "B", FIELD: 1,
                      "_runtime_source": source.to_dict()}
            if logical == "new":
                with self.assertRaises(GameRuleError):
                    _apply_delayed_trigger(self.host, effect, actor="B", operation="delayed_trigger", reason="copy")
                self.host._next_ref.assert_not_called()
            else:
                _apply_delayed_trigger(self.host, effect, actor="B", operation="delayed_trigger", reason="copy")
        row, = self.state.delayed_triggers
        self.assertEqual(("old", "B"), (row.source_logical_object_id, row.controller))
