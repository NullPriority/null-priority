from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from quorune import zone_trigger_processing as zone
from quorune.errors import StateInvariantError
from quorune.model import CardInstance
from quorune.phasing_model import PHASING_TRIGGER_SOURCE_VISIBILITY_VERSION
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.zone_trigger_events import ZoneChangeOccurrence, normalized_zone_trigger_events


class Traces(TestCase):
    def setUp(self):
        self.card = CardInstance("c", "C1", "oracle", "Test", "A", "B", "battlefield")
        self.host = NS(state=NS(cards={"c": self.card}, players={}, continuous_effects=[],
                                phasing_lifecycle_version=PHASING_TRIGGER_SOURCE_VISIBILITY_VERSION,
                                permanent_entry_identity_version=None),
                       _remove_object_from_combat=Mock())

    def test_prior(self):
        card = self.card
        with patch.object(zone, "_damage_source_characteristics", return_value={"power": 2}):
            prior = zone.capture_zone_trigger_snapshot(self.host, [card, card])
        card.phased_out = True
        card.controller = "A"
        before, = prior.sources
        self.assertEqual((before.controller, before.phased_out), ("B", False))
        self.assertFalse(zone.capture_zone_trigger_snapshot(self.host, [card]).sources)
        for pair in ([card, before], [before, card]):
            with self.assertRaises(StateInvariantError):
                zone.capture_zone_trigger_snapshot(self.host, pair, capture_lki=False)

    def test_repair280_traces_Traces_departure(self):
        card = self.card
        card.zone = "hand"
        card.zone_change_counter = 1
        event = ZoneChangeOccurrence("c", "C1", "A", "graveyard", "hand", "A", "B",
                                     "c@0", "c@1", 1, False, True, {}, {})
        self.assertFalse(zone.batch_needs_departure_observer_facts(self.host, [("c", "library")]))
        card.zone = "graveyard"
        self.host.semantics = NS(programs_for_event=lambda kind: [object()] if kind == "card.leave_graveyard" else [])
        self.assertTrue(zone.batch_needs_departure_observer_facts(self.host, [("c", "hand")]))
        leave, = normalized_zone_trigger_events(event)
        self.assertEqual((leave.kind, leave.source_timing), ("card.leave_graveyard", "before"))
        card.zone = "hand"
        zone._validate_arrival(card, event)
        for stale in (True, 3):
            card.zone_change_counter = stale
            with self.assertRaises(StateInvariantError):
                zone._validate_arrival(card, event)

    def test_attachment(self):
        card = self.card
        card.zone = "graveyard"
        card.zone_change_counter = 1
        move = ZoneChangeOccurrence("c", "C1", "A", "battlefield", "graveyard", "B", "B",
                                    "c@0", "c@1", 1, False, True, {}, {},
                                    previous_attachments=("A1",), previous_attached_to="P1")
        departure = NS(origin="battlefield", controller="B", logical_object_id="c@0",
                       attachments=("A1",), attached_to="P1", cast_option=None)
        zone._validate_arrival(card, move)
        for key, stale in (("attachments", ("A2",)), ("attached_to", "P2")):
            with patch.object(departure, key, stale), self.assertRaises(StateInvariantError):
                zone.dispatch_committed_batch_zone_events(self.host, [(card, departure)], [move], trigger_batch=[])

    def test_reset(self):
        card = self.card
        card.zone = "stack"
        owner = ZoneTransitionOwner(self.host)
        original = card.logical_object_id
        owner.reset_zone_change(card, "battlefield", zone_timestamp=1)
        self.assertEqual((card.controller, card.logical_object_id), ("B", original))
        card.zone = "battlefield"
        owner.reset_zone_change(card, "hand", zone_timestamp=2)
        self.assertNotEqual(card.logical_object_id, original)
        self.assertEqual(card.controller, "A")
