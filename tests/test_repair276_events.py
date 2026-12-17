import unittest
from copy import copy
from types import SimpleNamespace as NS
from unittest.mock import Mock

from quorune.errors import GameRuleError, StateInvariantError
from quorune.phasing_model import PHASING_TRIGGER_SOURCE_VISIBILITY_VERSION
from quorune.trigger_processing import collect_trigger_items
from quorune.zone_trigger_processing import (
    capture_zone_trigger_snapshot, dispatch_committed_batch_zone_events,
    order_observing_trigger_sources,
)


class EventTests(unittest.TestCase):
    def test_repair276_events_EventTests_roster(self):
        host = NS(state=NS(phasing_lifecycle_version=PHASING_TRIGGER_SOURCE_VISIBILITY_VERSION))
        card = NS(object_id="a", logical_object_id="old", zone="battlefield",
                  zone_timestamp=1, phased_out=False, controller="A")
        before = capture_zone_trigger_snapshot(host, [card, card], capture_lki=False)
        ordered = order_observing_trigger_sources
        self.assertEqual([card], ordered(host, [card, card], None))
        with self.assertRaises(StateInvariantError):
            ordered(host, [card, copy(card)], None)
        card.phased_out, card.controller = True, "B"
        self.assertFalse(ordered(host, [card], None))
        self.assertFalse(capture_zone_trigger_snapshot(host, [card], capture_lki=False).sources)
        observer, = ordered(host, before.sources, before.source_zones)
        self.assertEqual(("A", False), (observer.controller, observer.phased_out))

    def test_registration(self):
        row = NS(trigger_id="one", ref="DT1", active=True, event_kind="step.begin")
        other = NS(trigger_id="two", ref="DT1", active=True, event_kind="life.gained")
        emit = Mock()
        host = NS(state=NS(delayed_triggers=[row, other], turn_sequence=1),
                  _dispatch_semantic_event=emit, _semantic_pause_annotation=lambda: "paused")
        with self.assertRaises(GameRuleError):
            collect_trigger_items(host, "step.begin", {})
        emit.assert_not_called()
        self.assertTrue(row.active and other.active)
        other.active = False
        self.assertFalse(collect_trigger_items(host, "step.begin", {}))
        emit.assert_called_once()

    def test_committed_group(self):
        card = NS(object_id="a", logical_object_id="new", zone="hand", zone_change_counter=2)
        departure = NS(origin="graveyard", logical_object_id="old")
        event = NS(object_id="a", previous_logical_object_id="old", origin="graveyard",
                   current_logical_object_id="new", destination="hand", zone_change_counter=2)
        pending = []
        for group in ([], [event, event], [event, NS(object_id="x")]):
            with self.assertRaises(StateInvariantError):
                dispatch_committed_batch_zone_events(NS(), [(card, departure)] * 2, group,
                                                     trigger_batch=pending)
        event.destination = "library"
        with self.assertRaises(StateInvariantError):
            dispatch_committed_batch_zone_events(NS(), [(card, departure)], [event],
                                                 trigger_batch=pending)
        self.assertFalse(pending)
