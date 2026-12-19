import unittest
from unittest.mock import patch

from quorune.errors import GameRuleError
from quorune.model import DelayedTrigger, StackItem
from quorune.trigger_processing import DelayedTriggerOrigin


class HistoryTests(unittest.TestCase):
    def setUp(self):
        from tests.test_repair279_delayed import ReceiptTests
        self.f = ReceiptTests()
        self.f.setUp()

    def test_clocks(self):
        f = self.f
        for expiry in (1, True, 2.0):
            with self.assertRaises(GameRuleError):
                f.apply(expires_turn_sequence=expiry)
        f.host._next_ref.assert_not_called()
        f.host._log.assert_not_called()
        f.apply(expires_turn_sequence=2)
        row = f.state.delayed_triggers[0]
        self.assertEqual([row], f.owner.matching_delayed_triggers("step.begin", {}))

    def test_spell(self):
        f = self.f
        f.source.is_spell_copy = False
        f.state.stack.append(StackItem("one", "P", "spell", "B", "Spell", card_object_id="oid",
                                       context={"currently_resolving": True}))
        f.apply()
        f.state.cards.clear()
        f.state.stack.clear()
        row = DelayedTrigger.from_dict(f.state.delayed_triggers[0].to_dict())
        item = f.owner.materialize_delayed_trigger(row)
        self.assertEqual(("B", "oid", "old"), (item.controller, item.source_object_id,
                                                item.context["source_logical_object_id"]))

    def test_repair283_history_HistoryTests_origins(self):
        f = self.f
        f.source.zone = "battlefield"
        before = f.owner.delayed_event_window()
        for kind in ("replacement", "permission"):
            origin = DelayedTriggerOrigin.static(f.source, kind=kind, committed=True)
            with self.assertRaises(GameRuleError):
                f.owner.schedule_from_origin(origin, expires_turn_sequence=1, **f.args)
            f.owner.schedule_from_origin(origin, **f.args)
        f.source.controller = "A"
        f.source.logical_object_id = "new"
        self.assertEqual([], f.owner.bind_delayed_events("step.begin", ({},), window=before))
        items = f.owner.bind_delayed_events("step.begin", ({},), window=f.owner.delayed_event_window())
        self.assertEqual([("B", "old")] * 2, [(x.controller, x.context["source_logical_object_id"])
                                               for x in items])

    def test_repair283_history_HistoryTests_selection(self):
        f = self.f
        f.apply()
        row = f.state.delayed_triggers[0]
        window = f.owner.delayed_event_window()
        events = ({"private": "first"}, {"private": "second"})
        def bind(actor):
            return f.owner.bind_delayed_events("step.begin", events, window=window,
                                               choices={row.ref: (actor, 1)})
        with self.assertRaises(GameRuleError):
            bind("A")
        with patch.object(f.owner, "materialize_delayed_trigger", side_effect=ValueError) as materialize:
            with self.assertRaises(ValueError):
                bind("B")
            materialize.assert_called_once_with(row, event_context=events[1])
        self.assertTrue(row.active)
        self.assertEqual(1, len(bind("B")))
        self.assertFalse(row.active)
        self.assertNotIn("second", repr(f.host._log.call_args_list))

    def test_inferred(self):
        f = self.f
        args = dict(f.args, source_object_id="oid", controller="B")
        args["stack_template"] = {"context": {"source_logical_object_id": "new"}}
        with self.assertRaises(GameRuleError):
            f.owner.schedule_delayed_trigger(**args)
        f.host._next_ref.assert_not_called()
        args["stack_template"] = {}
        self.assertEqual("old", f.owner.schedule_delayed_trigger(**args).source_logical_object_id)
