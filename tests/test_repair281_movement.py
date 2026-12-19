from quorune.replacement.model import ReplaceableEvent
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.conditional_exile_model import ConditionalExileBinding
from quorune.conditional_exile_return import defer_conditional_cost_returns, return_from_departure_snapshots
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.rules.cast_grant_riders import CastGrantRiderBinding
from quorune.semantic_runtime.zone_replacement_model import PreparedZoneChange
from quorune.zone_object_state import ZoneObjectStateError, mark_cast_grant_rider
from quorune.zone_transitions import ZoneTransitionOwner


class MovementTests(unittest.TestCase):
    def test_committed_grant_is_idempotent_and_cannot_be_swapped(self):
        spell = NS(zone="stack", owner="A", controller="A", logical_object_id="s1",
                   is_card_object=True, annotations={})
        rider = CastGrantRiderBinding("tapped_entry", "s1", "A", "grant")
        mark_cast_grant_rider(spell, rider)
        saved = dict(spell.annotations)
        mark_cast_grant_rider(spell, rider)
        for other in (CastGrantRiderBinding("tapped_entry", "s1", "A", "other"),
                      CastGrantRiderBinding("graveyard_exile", "s1", "A", "grant"),
                      CastGrantRiderBinding("tapped_entry", "s2", "A", "grant")):
            with self.assertRaises(ZoneObjectStateError):
                mark_cast_grant_rider(spell, other)
            self.assertEqual(saved, spell.annotations)

    def test_crossed_sources_do_not_release_holds_or_queue_returns(self):
        host = NS(state=NS(cards={}))
        sources = tuple(ContinuousObjectIdentity(i, i+"1") for i in "ab")
        bindings = tuple(ConditionalExileBinding(s.object_id, s, (
            ExiledObjectIdentity("x"+s.object_id, "ref"+s.object_id, "ex"+s.object_id),
        )) for s in sources)

        def event(records):
            return tuple((NS(object_id=s.object_id), NS(origin="battlefield",
                logical_object_id=s.logical_object_id, conditional_returns=(b,)))
                for s, b in zip(sources, records))

        with defer_conditional_cost_returns() as waiting, patch(
            "quorune.phasing.return_held_phasing_after_departures"
        ) as release:
            with self.assertRaises(GameRuleError):
                return_from_departure_snapshots(host, event(bindings[::-1]))
            self.assertFalse(waiting)
            release.assert_not_called()
            return_from_departure_snapshots(host, event(bindings))
            release.assert_called_once_with(host, sources)
            self.assertEqual(waiting, [(bindings, sources)])

    def test_preflight_rejects_stale_or_repeated_members(self):
        card = NS(object_id="a", logical_object_id="a1", zone="battlefield", attachments=[], attached_to=None)
        host = NS(state=NS(cards={"a": card}, players={}))
        owner = ZoneTransitionOwner(host)
        plan = PreparedZoneChange("a", "a1", "battlefield", "graveyard", None, "front", 1, 1, "graveyard", event=ReplaceableEvent("a", "zone.change", "A", {"destination": "graveyard"}))
        moves = (("a", "graveyard"),)
        owner._validate_prepared_batch(moves, {"a": plan})
        with self.assertRaises(GameRuleError):
            owner._validate_prepared_batch(moves * 2, {"a": plan})
        card.logical_object_id = "a2"
        with self.assertRaises(GameRuleError):
            owner._validate_prepared_batch(moves, {"a": plan})

    def test_broken_last_attachment_fails_before_reveals(self):
        from quorune.attachments import AttachmentRelationError

        cards = {i: NS(object_id=i, logical_object_id=i+"1", zone="battlefield",
                       attachments=[], attached_to=None) for i in "abc"}
        cards["b"].attachments.append("c")
        cards["c"].attached_to = "b"
        owner = ZoneTransitionOwner(NS(state=NS(cards=cards, players={})))
        moves = tuple((i, "graveyard") for i in "ab")
        plans = {i: PreparedZoneChange(i, i+"1", "battlefield", "graveyard", None, "front", 1, 1,
                                      "graveyard", event=ReplaceableEvent(i, "zone.change", "A", {"destination": "graveyard"})) for i in "ab"}
        owner._validate_prepared_batch(moves, plans)
        cards["c"].attached_to = "a"
        with patch("quorune.zone_transitions.prepare_zone_side_effects") as reveal:
            with self.assertRaises(AttachmentRelationError):
                owner._commit_simultaneous_zone_batch(moves, plans, {}, {}, {}, {}, None, reason="move", log=True)
            reveal.assert_not_called()
        self.assertEqual(cards["b"].attachments, ["c"])
