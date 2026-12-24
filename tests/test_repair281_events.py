import unittest

from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.trigger_processing import DelayedEventWindow, DelayedTriggerOrigin


class EventTests(unittest.TestCase):
    def setUp(self):
        from tests.test_repair279_delayed import ReceiptTests
        self.f = ReceiptTests()
        self.f.setUp()

    def test_repair281_events_EventTests_parent(self):
        f = self.f
        item = StackItem("one", "P", "spell_copy", "B", "Copy", card_object_id="oid",
                         context={"currently_resolving": True})
        f.state.stack.extend([StackItem("other", "P", "spell", "C", "Other"), item])
        def apply(ref):
            f.apply(_runtime_source=ResolutionEffectSource("P", "oid", "old", ref).to_dict())
        with self.assertRaises(GameRuleError):
            apply("C1")
        f.state.stack.pop(0)
        with self.assertRaises(GameRuleError):
            apply("C2")
        f.host._next_ref.assert_not_called()
        apply("C1")
        f.state.stack.clear()
        f.state.cards.clear()
        f.check_receipt()

    def test_repair281_events_EventTests_window(self):
        f = self.f
        row = f.owner.schedule_delayed_trigger(controller="B", **f.args)
        for window in (False, DelayedEventWindow(2, (row.trigger_id, "foreign"))):
            with self.assertRaises(GameRuleError):
                f.owner.matching_delayed_triggers("step.begin", {}, window=window)
            self.assertTrue(row.active)
        self.assertEqual([row], f.owner.matching_delayed_triggers("step.begin", {}))

    def test_repair281_events_EventTests_static(self):
        f = self.f
        for kind in ("permission", "replacement"):
            origin = DelayedTriggerOrigin.static(f.source, kind=kind, committed=True)
            row = f.owner.schedule_from_origin(origin, **f.args)
            for key in ("pending_resolution_ordinal", "currently_resolving", "copied_from_stack",
                        "targets_revalidated", "source_logical_object_id"):
                row.stack_template["context"] = {key: "other"}
                with self.assertRaises(GameRuleError):
                    f.owner.matching_delayed_triggers("step.begin", {})
                with self.assertRaises(GameRuleError):
                    f.owner.materialize_delayed_trigger(row)
                self.assertTrue(row.active)
            row.stack_template.clear()
            f.source.controller = "C"
            self.assertEqual([row], f.owner.matching_delayed_triggers("step.begin", {}))
            self.assertEqual("B", f.owner.materialize_delayed_trigger(row).controller)
            f.source.controller = "B"
