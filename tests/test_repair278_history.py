import unittest
from types import SimpleNamespace as Record
from unittest.mock import patch

from quorune import trigger_processing as processing
from quorune.errors import GameRuleError, StateInvariantError
from quorune.zone_trigger_processing import dispatch_committed_batch_zone_events


class History(unittest.TestCase):
    def setUp(self):
        self.delay = Record(trigger_id="id", ref="DT1", controller="A", active=False,
                            source_object_id="card", source_logical_object_id="old",
                            label="Clock", stack_template={"context": {"saved": [1]}},
                            event_kind="step.begin", condition={}, referred_object_ids=[])
        self.host = Record(_grant_priority=lambda player: None, state=Record(active_player="A", delayed_triggers=[self.delay],
                                       cards={"card": Record(controller="B", logical_object_id="new")}),
                           seats=["A", "B"], _next_ref=lambda _: "S1",
                           _stable_runtime_id=lambda *args: "stack1")

    def order(self, values, groups=None):
        processing.complete_trigger_order(
            self.host, controller="A", values=values,
            continuation={"after": "grant_priority", "trigger_ids": ["id"], "groups": groups or []},
        )

    def test_repair278_history_History_sealed(self):
        with patch.object(processing, "place_trigger_items") as place:
            self.order(["DT1"])
            item = place.call_args.args[1][0]
            self.delay.stack_template["context"]["saved"].clear()
            self.assertEqual(item.controller, "A")
            self.assertEqual(item.to_dict()["context"]["source_logical_object_id"], "old")
            self.assertEqual(item.to_dict()["context"]["saved"], [1])

    def test_ambiguous(self):
        with patch.object(processing, "place_trigger_items") as place:
            with self.assertRaises(GameRuleError):
                self.order("id")
            self.host.state.delayed_triggers.append(Record(trigger_id="other", ref="third", controller="B"))
            with self.assertRaises(GameRuleError):
                self.order(["id"], [{"controller": "A", "trigger_ids": ["other"]}])
            self.host.state.delayed_triggers.append(self.delay)
            with self.assertRaises(GameRuleError):
                self.order(["id"])
            place.assert_not_called()

    def test_control(self):
        card = Record(object_id="card", controller="B", owner="A", ref="C1", zone="hand",
                      logical_object_id="new", zone_change_counter=2)
        departure = Record(controller="A", origin="battlefield", logical_object_id="old")
        for before, after in (("B", "B"), ("A", "A")):
            occurrence = Record(object_id="card", previous_controller=before, current_controller=after,
                                owner="A", card_ref="C1", previous_logical_object_id="old",
                                current_logical_object_id="new", origin="battlefield", destination="hand",
                                zone_change_counter=2)
            pending = []
            with self.assertRaises(StateInvariantError):
                dispatch_committed_batch_zone_events(self.host, [(card, departure)], [occurrence],
                                                     trigger_batch=pending)
            self.assertEqual(pending, [])
