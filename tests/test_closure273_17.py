import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from quorune.delayed_triggers import materialize_delayed_trigger
from quorune.effect_runtime.delayed_trigger_results import _apply_delayed_trigger
from quorune.errors import GameRuleError
from quorune.model import StackItem


class CopyDelayTests(unittest.TestCase):
    def setUp(self):
        self.copy = SimpleNamespace(
            object_id="copy", ref="copy", logical_object_id="incarnation", controller="C",
            zone="stack", is_spell_copy=True,
        )
        item = StackItem(
            "stack-id", "S2", "spell_copy", "C", "Copy", card_object_id="copy",
            context={"currently_resolving": True},
        )
        self.host = Mock()
        self.host.state = SimpleNamespace(
            stack=[item], cards={"copy": self.copy}, delayed_triggers=[], turn_sequence=2,
        )
        self.host._next_ref.return_value = "DT1"
        self.host._stable_runtime_id.return_value = "delay"

    def schedule(self, **extra):
        return _apply_delayed_trigger(
            self.host, {"label": "Later", "event": "step.begin", **extra},
            actor="A", operation="delayed_trigger", reason="copy",
        )

    def test_copy_disappears_before_trigger(self):
        self.assertEqual("DT1", self.schedule())
        self.host.state.stack.clear()
        self.host.state.cards.clear()
        delay, = self.host.state.delayed_triggers
        item = materialize_delayed_trigger(delay, ref="S3", stack_id="new", visibility=["A", "B", "C"])
        self.assertEqual(("C", "copy", "incarnation"), (
            item.controller, item.source_object_id, item.context["source_logical_object_id"],
        ))

    def test_original_cannot_impersonate_copy(self):
        with self.assertRaises(GameRuleError):
            self.schedule(_runtime_source=dict(
                stack_ref="S2", object_id="original", logical_object_id="old", card_ref="C1",
            ))
        self.copy.is_spell_copy = False
        with self.assertRaises(GameRuleError):
            self.schedule()
        self.assertEqual([], self.host.state.delayed_triggers)
        self.host._next_ref.assert_not_called()
        self.host._log.assert_not_called()
