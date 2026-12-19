"""CR 613 event ordering, dependency boundaries and repeated evaluation."""
from common import ROOT
from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.continuous_effects import (
    CharacteristicState, ContinuousEffect, ContinuousOperation, Layer, evaluate_continuous_effects,
)
from quorune.continuous_type_dependencies import bind_type_applicability_dependencies
from quorune.errors import GameRuleError
from quorune.object_predicate import ObjectQuerySpec
from quorune.rules.batched_entry_choices import (
    BatchEntryChoiceRequired, entry_timestamp_order, read_entry_timestamp_version,
)
from quorune.zone_transitions import ZoneTransitionOwner


class EntryOrderTests(unittest.TestCase):
    def test_apnap_owner_fallback_and_invalid_resume(self):
        cards = {oid: SimpleNamespace(object_id=oid, ref="r"+oid, owner=oid[0], zone="graveyard",
                                      logical_object_id=oid+":1") for oid in ("A1", "B1", "A2", "B2")}
        host = SimpleNamespace(state=SimpleNamespace(cards=cards, entry_timestamp_version=1),
                               apnap_order=lambda: ("B", "C", "A"))
        changes = tuple((oid, "battlefield") for oid in cards)
        plans = {oid: SimpleNamespace(destination="battlefield", resolved_destination_controller=None)
                 for oid in cards}
        with self.assertRaises(BatchEntryChoiceRequired) as first:
            entry_timestamp_order(host, changes, plans, ())
        self.assertEqual("B", first.exception.choice.actor)
        b = ("B", ("rB2", "rB1"))
        a = ("A", ("rA1", "rA2"))
        with self.assertRaises(BatchEntryChoiceRequired) as second:
            entry_timestamp_order(host, changes, plans, (b,))
        self.assertEqual("A", second.exception.choice.actor)
        self.assertEqual(("B2", "B1", "A1", "A2"), entry_timestamp_order(host, changes, plans, (b, a)))
        for orders in ((a, b), (b, ("A", ("rA2", "rA2"))), (b, a, b)):
            with self.assertRaises(GameRuleError):
                entry_timestamp_order(host, changes, plans, orders)
        plans["B1"].resolved_destination_controller = "A"
        with self.assertRaises(GameRuleError):
            entry_timestamp_order(host, changes, plans, (b, a))

    def test_discrete_sticker_blocks_preserve_slots_and_relative_age(self):
        from quorune.rules.name_stickers import PLACEMENTS, placements
        from test_source_name_sticker import HOT_DOG_SLOT

        sheet = HOT_DOG_SLOT.split(":")[0]
        card = SimpleNamespace(zone="graveyard", object_id="first", annotations={PLACEMENTS: [
            {"sticker": HOT_DOG_SLOT, "position": 0, "timestamp": 4},
            {"sticker": sheet+":2", "position": 1, "timestamp": 2},
        ]})
        second = SimpleNamespace(zone="graveyard", object_id="second", annotations={})
        host = SimpleNamespace(state=SimpleNamespace(timestamp_sequence=5, cards={"first": card, "second": second}))
        owner = ZoneTransitionOwner(host)
        stamps = owner._reserve_entry_timestamps(("first", "second"))
        self.assertEqual({"first": 6, "second": 9}, stamps)
        card.zone_timestamp = stamps["first"]
        owner._renew_stickers(card)
        self.assertEqual([(0, 8), (1, 7)], [(row.position, row.timestamp) for row in sorted(placements(card), key=lambda r: r.position)])
        self.assertEqual(9, host.state.timestamp_sequence)

    def test_strict_version(self):
        self.assertIsNone(read_entry_timestamp_version({}))
        self.assertEqual(1, read_entry_timestamp_version({"entry_timestamp_version": 1}))
        for value in (None, 0, True, "1", 2):
            with self.assertRaises(ValueError):
                read_entry_timestamp_version({"entry_timestamp_version": value})

    def test_white_anthem_tracks_immediate_color_changes(self):
        anthem = ContinuousEffect("anthem", "source", Layer.POWER_TOUGHNESS, "7c", 1,
            (ContinuousOperation("modify_power_toughness", (1, 1)),),
            applies=ObjectQuerySpec(colors_all=("W",)))
        for color, expected in (("W", 3), ("R", 2), ("W", 3)):
            base = CharacteristicState("body", controller="A", card_types={"Creature"}, power=2, toughness=2)
            recolor = ContinuousEffect("color", "other", Layer.COLOR, "5", 2,
                (ContinuousOperation("set_colors", (color,)),))
            result = evaluate_continuous_effects(base, (anthem, recolor))
            self.assertEqual((expected, expected), (result.characteristics["power"], result.characteristics["toughness"]))

    def test_mixed_defining_effects_do_not_create_land_edges(self):
        base = CharacteristicState("land", controller="A", card_types={"Land"}, subtypes={"Forest"})
        grant = ContinuousEffect("grant", "source", Layer.TYPE, "4", 2,
            (ContinuousOperation("add_types", ("Island",), field="subtypes"),))
        later = ContinuousEffect("scope", "other", Layer.TYPE, "4", 1,
            (ContinuousOperation("add_types", ("Swamp",), field="subtypes"),),
            applies=ObjectQuerySpec(types_all=("land",), subtypes_any=("island",)))
        for defining, expected in ((False, ("grant",)), (True, ())):
            rows = bind_type_applicability_dependencies((later, replace(grant, characteristic_defining=defining)), base, {})
            self.assertEqual(expected, rows[0].depends_on)
