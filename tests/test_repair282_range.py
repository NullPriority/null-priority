import unittest
from types import SimpleNamespace as N
from unittest.mock import Mock, patch

from quorune import zone_trigger_processing as zone
from quorune.discard_effect_origin import DiscardEffectOrigin
from quorune.rules.influence import InfluenceChoice, ChoiceKind
from quorune.rules.influence_snapshot import InfluenceSnapshot, EffectOrigin


class RangeTests(unittest.TestCase):
    def setUp(self):
        self.ring = InfluenceSnapshot(tuple("ABCD"), (1,) * 4)
        self.sources = tuple(N(controller=c, object_id=c, zone="battlefield") for c in "CABD")
        self.host = N(state=N(influence_snapshot=self.ring, players=tuple("ABCD"), cards={}),
                      active_seats=tuple("ABCD"), _semantic_event_sources=lambda: self.sources,
                      _dispatch_semantic_event=Mock())

    def test_repair282_range_RangeTests_groups(self):
        move = N(transition_kind=zone.ZoneTransitionKind.DISCARD, owner="A",
                 origin="hand", destination="graveyard", previous_characteristics={})
        with patch.object(
            zone, "event_has_capability_subscriber",
            side_effect=lambda host, event, capability: capability == zone.DISCARD_BATCH_CAPABILITY,
        ):
            zone.dispatch_committed_discard_groups(self.host, [move, move], trigger_batch=[])
        call = self.host._dispatch_semantic_event.call_args
        self.assertEqual(call.args[1], {"previous_controller": "A", "discard_count": 2})
        self.assertEqual(call.kwargs["sources"], self.sources[1:])

    def test_effect(self):
        card = N(controller="A", zone="graveyard", face_down=False, logical_object_id="new")
        move = N(owner="A", destination="graveyard", current_logical_object_id="new")
        for seat in "CB":
            move.discard_effect_origin = DiscardEffectOrigin("spell1", seat, "spell")
            zone._dispatch_opponent_source_discard(self.host, card, move, {}, [])
        self.host._dispatch_semantic_event.assert_called_once()
        self.assertEqual(self.host._dispatch_semantic_event.call_args.args[1]["causing_player"], "B")

    def test_frames(self):
        move = N(object_id="x", previous_controller="A", current_controller="C", origin="battlefield",
                 destination="battlefield", previous_characteristics={}, current_characteristics={})
        zone._dispatch_before_move(self.host, zone.DepartureTriggerSnapshot(self.sources),
                                   "permanent.leave", {}, [], occurrence=move)
        zone._dispatch_after_move(self.host, "permanent.enter", {}, [], move)
        before, after = self.host._dispatch_semantic_event.call_args_list
        self.assertEqual(before.kwargs["sources"], self.sources[1:])
        self.assertEqual(after.kwargs["sources"], self.sources[:1] + self.sources[2:])

    def test_repair282_range_RangeTests_plane(self):
        plane = self.sources[0]
        plane.zone, plane.face_down, plane.object_kind = "command", False, "card"
        self.host.card_record = lambda card: N(type_line="Plane")
        self.host._type_parts = lambda line: ((line,), (), ())
        for melee in (False, True):
            self.host.state.influence_snapshot = InfluenceSnapshot(tuple("ABCD"), (1,) * 4, True, melee)
            zone._dispatch_after_move(self.host, "permanent.enter", {}, [],
                                      N(object_id="x", current_controller="A", destination="battlefield",
                                        current_characteristics={}))
            call = self.host._dispatch_semantic_event.call_args
            self.assertEqual(plane in call.kwargs["sources"], not melee)

    def test_repair282_range_RangeTests_restart(self):
        active = tuple("CDA")
        self.assertEqual(self.ring.participants("A", active, EffectOrigin.RESTART), active)
        self.assertEqual(self.ring.participants("A", active), tuple("DA"))

    def test_protector(self):
        choice = InfluenceChoice("B", "A", ChoiceKind.OBJECT)
        card = N(controller="C", battle_protector="D", zone="battlefield")
        self.assertTrue(choice.authorize(self.ring, card))
        card.zone = "exile"
        self.assertFalse(choice.authorize(self.ring, card))
