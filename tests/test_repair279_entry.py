from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from quorune import zone_trigger_processing as zone
from quorune.errors import StateInvariantError
from quorune.rules.influence_snapshot import InfluenceSnapshot


class EntryDispatch(TestCase):
    def setUp(self):
        seats = tuple("abcd")
        self.sources = tuple(NS(controller=s, object_id=s) for s in seats)
        self.host = NS(active_seats=seats,
                       state=NS(cards={}, influence_snapshot=InfluenceSnapshot(seats, (1,) * 4)),
                       _semantic_event_sources=lambda: self.sources,
                       _dispatch_semantic_event=Mock())
        self.move = NS(origin="battlefield", destination="battlefield", object_id="entered", previous_characteristics={}, current_characteristics={}, previous_controller="a", current_controller="c")

    def test_entry_and_departure(self):
        pending = []
        before = zone.DepartureTriggerSnapshot(self.sources)
        zone._dispatch_before_move(self.host, before, "permanent.leave", {}, pending, occurrence=self.move)
        events = [NS(kind=name, context={}) for name in ("permanent.enter", "creature.enter")]
        with patch.object(zone, "_prepare_entry_notification", return_value={}):
            zone._dispatch_live_entry_notifications(self.host, events, object(), self.move, pending)
        calls = self.host._dispatch_semantic_event.call_args_list
        self.assertEqual([call.args[0] for call in calls],
                         ["permanent.leave", "permanent.enter", "creature.enter"])
        self.assertEqual(["".join(s.controller for s in call.kwargs["sources"]) for call in calls],
                         ["abd", "bcd", "bcd"])
        self.assertTrue(all(call.kwargs["trigger_batch"] is pending for call in calls))

    def test_graveyard_and_unlimited(self):
        emit = self.host._dispatch_semantic_event
        zone._dispatch_after_move(self.host, "card.leave_graveyard", {}, [], self.move)
        self.assertEqual(tuple(s.controller for s in emit.call_args.kwargs["sources"]), tuple("abd"))
        self.host.state.influence_snapshot = None
        zone._dispatch_after_move(self.host, "permanent.enter", {}, [], self.move)
        self.assertNotIn("sources", emit.call_args.kwargs)

    def test_stale_single_move(self):
        card = NS(object_id="id", controller="c", owner="a", ref="ref", zone="battlefield",
                  logical_object_id="new", zone_change_counter=2, is_token=False, is_card_object=True)
        move = NS(object_id="id", current_controller="c", owner="a", card_ref="ref",
                  destination="battlefield", current_logical_object_id="new",
                  zone_change_counter=2, composition=None, token=False, card_object=True, current_counters=None)
        zone._validate_arrival(card, move)
        for field, stale in (("current_logical_object_id", "old"), ("zone_change_counter", 1),
                             ("destination", "graveyard"), ("current_controller", "a")):
            with self.subTest(field=field), patch.object(move, field, stale):
                with self.assertRaises(StateInvariantError):
                    zone.dispatch_zone_change_occurrence(
                        self.host, move, card, departure_sources=(), departure_source_zones={},
                        departure_source_characteristics={})
        self.host._dispatch_semantic_event.assert_not_called()
