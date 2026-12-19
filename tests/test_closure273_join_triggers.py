import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.trigger_processing import DelayedTriggerOrigin, TriggerProcessingOwner, place_trigger_items
from quorune.effect_runtime.delayed_trigger_results import _apply_delayed_trigger


class TriggerJoinTests(unittest.TestCase):
    def setUp(self):
        self.source = SimpleNamespace(object_id="recipient", logical_object_id="old", controller="B", ref="C1")
        self.state = SimpleNamespace(stack=[], cards={"recipient": self.source},
                                     delayed_triggers=[], turn_sequence=4)
        self.host = SimpleNamespace(state=self.state, seats=["A", "B", "C"], _log=Mock(),
                                    _next_ref=Mock(side_effect=["DT1", "DT2", "S1"]),
                                    _stable_runtime_id=lambda kind, ref: kind + ref)
        self.owner = TriggerProcessingOwner(self.host)

    def test_placement(self):
        item = StackItem("one", "S1", "triggered_ability", "B", "Granted",
                         source_object_id="recipient", context={"source_logical_object_id": "old"})
        payload = item.to_dict()
        for bad in (payload, dict(payload, ref="S2", kind="spell", card_object_id="recipient")):
            with self.assertRaises(GameRuleError):
                place_trigger_items(self.host, [payload, bad])
            self.assertEqual([], self.state.stack)
            self.host._log.assert_not_called()
        self.source.controller = "C"
        self.source.logical_object_id = "new"
        place_trigger_items(self.host, [payload])
        self.assertEqual(payload, self.state.stack[0].to_dict())
        self.assertIsNone(self.host._log.call_args.args[3]["source"])
        self.assertEqual([], self.host._log.call_args.kwargs["changed_objects"])

    def test_static_creation(self):
        window = self.owner.delayed_event_window()
        args = dict(label="Deferred", event_kind="step.begin", condition={}, stack_template={})
        for kind in ("replacement", "permission"):
            for committed in (False, True):
                origin = DelayedTriggerOrigin.static(self.source, kind=kind, committed=committed)
                result = self.owner.schedule_from_origin(origin, **args)
                self.assertEqual(committed, result is not None)
        self.source.controller = "A"
        self.source.logical_object_id = "new"
        self.assertEqual([], self.owner.matching_delayed_triggers("step.begin", {}, window=window))
        matches = self.owner.matching_delayed_triggers("step.begin", {})
        self.assertEqual([("B", "recipient", "old")] * 2,
                         [(m.controller, m.source_object_id, m.source_logical_object_id) for m in matches])

    def test_simultaneous(self):
        condition = {"step": ["upkeep"]}
        for once in (True, False):
            self.owner.schedule_delayed_trigger(controller="B", label="Delay", event_kind="step.begin",
                                                condition=condition, stack_template={}, once=once)
        condition["step"].clear()
        window = self.owner.delayed_event_window()
        events = [{"step": "upkeep"}, {"step": "upkeep"}]
        for choice in (("A", 0), ("B", True), ("B", 2)):
            with self.assertRaises(GameRuleError):
                self.owner.match_simultaneous_delays("step.begin", events, window=window, choices={"DT1": choice})
            self.assertTrue(all(t.active for t in self.state.delayed_triggers))
        matches = self.owner.match_simultaneous_delays("step.begin", events, window=window, choices={"DT1": ("B", 1)})
        self.assertEqual([("DT1", 1), ("DT2", 0), ("DT2", 1)], [(t.ref, i) for t, i in matches])
        self.assertEqual([False, True], [t.active for t in self.state.delayed_triggers])

    def test_reject_conflicting_origin(self):
        self.state.stack.append(StackItem("one", "S1", "activated_ability", "C", "Parent",
            source_object_id="recipient", context={"source_logical_object_id": "old", "currently_resolving": True}))
        for invalid in ({"once": "false"}, {"stack": {"context": {"source_logical_object_id": "new"}}}):
            with self.assertRaises(GameRuleError):
                _apply_delayed_trigger(self.host, {"label": "Delay", **invalid},
                                       actor="C", operation="delayed_trigger", reason="parent")
        self.host._next_ref.assert_not_called()
        self.assertEqual([], self.state.delayed_triggers)
