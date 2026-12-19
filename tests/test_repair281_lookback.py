from dataclasses import replace
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from quorune import zone_trigger_processing as zone
from quorune.errors import StateInvariantError
from quorune.model import CardInstance
from quorune.zone_trigger_events import ZoneChangeOccurrence, ZoneTriggerEventError, normalized_zone_trigger_events


class Lookback(TestCase):
    def setUp(self):
        self.card = CardInstance("c", "C1", "oracle", "Test", "A", "A", "hand")
        self.card.zone_change_counter = 1
        self.move = ZoneChangeOccurrence("c", "C1", "A", "graveyard", "hand", "B", "A",
                                         "c@0", "c@1", 1, False, True, {}, {},
                                         schema_version=2, previous_counters={}, current_counters={})

    def test_repair281_lookback_Lookback_prior(self):
        event, = normalized_zone_trigger_events(self.move)
        self.assertEqual((event.source_timing, event.context["controller"]), ("before", "B"))
        host = NS(state=NS(), _dispatch_semantic_event=Mock())
        prior = NS(sources=("old",), source_zones={}, source_characteristics={})
        with (
            patch("quorune.rules.influence_snapshot.influence_snapshot", return_value=object()),
            patch("quorune.rules.influence.trigger_observers", return_value=()) as observers
        ):
            zone._dispatch_before_move(host, prior, event.kind, event.context, [], occurrence=self.move)
        observers.assert_called_once_with(host, prior.sources, "B", source_zones={})
        self.assertEqual(host._dispatch_semantic_event.call_args.kwargs["sources"], ())

    def test_hidden_collision(self):
        host = NS(state=NS(), semantics=NS(runtime_handler_compatibility_enabled=False,
                                             programs_for_oracle=lambda _: ()))
        other = CardInstance("c", "C1", "oracle", "Test", "A", "B", "battlefield")
        host._semantic_event_sources = lambda **kwargs: (self.card,)
        self.assertFalse(zone.capture_departure_trigger_sources(host, semantic_events=True,
                                                               origin="battlefield").sources)
        for pair in ((self.card, other), (other, self.card)):
            host._semantic_event_sources = lambda **kwargs: pair
            with self.assertRaises(StateInvariantError):
                zone.capture_departure_trigger_sources(host, semantic_events=True, origin="battlefield")

    def test_successor(self):
        zone._validate_arrival(self.card, self.move)
        for stale in (replace(self.move, token=True), replace(self.move, card_object=False),
                      replace(self.move, current_counters={"charge": 1})):
            with self.assertRaises(StateInvariantError):
                zone._validate_arrival(self.card, stale)

    def test_repair281_lookback_Lookback_attachment(self):
        move = replace(self.move, origin="battlefield", previous_attachments=("a",))
        for stale in (dict(previous_attached_to="c"), dict(previous_attachments=("c",))):
            with self.assertRaises(ZoneTriggerEventError):
                replace(move, **stale)
        departure = NS(origin="battlefield", controller="B", logical_object_id="c@0",
                       attachments=("a",), attached_to=None, cast_option=None, counters={},
                       characteristics={}, copy_snapshot=None)
        pending = []
        for stale in (replace(move, previous_counters={"charge": 1}),
                      replace(move, previous_characteristics={"types": ["Creature"]}),
                      replace(move, previous_copy_snapshot={"name": "Other"})):
            with self.assertRaises(StateInvariantError):
                zone.dispatch_committed_batch_zone_events(NS(), [(self.card, departure)], [stale],
                                                          trigger_batch=pending)
            self.assertEqual(pending, [])
