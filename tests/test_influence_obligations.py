"""Independent five-seat examples for CR 801.2, .4, .5 and .6."""

from dataclasses import replace
from unittest import TestCase

from quorune.object_query import ObjectQueryResult
from quorune.rules.influence import (
    ChoiceKind, InfluenceChoice, eligible_choosers, influence_at_turn_start, opponents_for,
)
from quorune.rules.influence_snapshot import InfluenceError, InfluenceSnapshot


SEATS = ("A", "B", "C", "D", "E")
RING = influence_at_turn_start(SEATS, 1)
DISTANT = ObjectQueryResult("oid", "obj", "Test", "A", "C", "battlefield")


class InfluenceObligations(TestCase):
    def test_delegated_target_needs_both_ranges(self):
        # A reaches E/A/B, C reaches B/C/D. B is their only common seat.
        target = InfluenceChoice("A", "C", ChoiceKind.TARGET_PLAYER)
        self.assertEqual(["B"], [s for s in SEATS if target.authorize(RING, s)])
        self.assertFalse(target.authorize(RING, "E"))
        self.assertFalse(target.authorize(RING, "D"))
        direct = replace(target, kind=ChoiceKind.PLAYER)
        self.assertTrue(direct.authorize(RING, "D"))
        self.assertFalse(direct.authorize(RING, "A"))

    def test_mode_and_unlimited_domain(self):
        choice = InfluenceChoice("A", "C", ChoiceKind.OPTION)
        self.assertTrue(choice.authorize(RING, "double A's life total"))
        direct = replace(choice, kind=ChoiceKind.PLAYER)
        self.assertFalse(direct.authorize(RING, "A"))
        unlimited = influence_at_turn_start(SEATS, None)
        self.assertTrue(direct.authorize(unlimited, "A"))
        self.assertEqual(("D", "B", "C"), eligible_choosers(unlimited, "A", ("D", "B", "C")))

    def test_current_control_and_battle_protection(self):
        direct = InfluenceChoice("A", "A", ChoiceKind.OBJECT)
        self.assertFalse(direct.authorize(RING, DISTANT))
        moved = replace(DISTANT, controller="B")
        self.assertTrue(direct.authorize(RING, moved))
        battle = replace(DISTANT, types=("battle",), battle_protector="E")
        delegated = InfluenceChoice("A", "C", ChoiceKind.TARGET_OBJECT)
        self.assertTrue(delegated.authorize(RING, battle))
        self.assertTrue(delegated.authorize(RING, moved))
        self.assertFalse(delegated.authorize(RING, DISTANT))

    def test_activation_uses_source_controller(self):
        activation = InfluenceChoice("A", "A", ChoiceKind.ACTIVATION)
        self.assertFalse(activation.authorize(RING, DISTANT))
        self.assertTrue(activation.authorize(RING, replace(DISTANT, controller="E")))
        self.assertFalse(DISTANT.tapped)
        with self.assertRaises(InfluenceError):
            replace(activation, chooser="B").authorize(RING, DISTANT)

    def test_local_chooser_or_leftward_fallback(self):
        for start in range(len(SEATS)):
            ring = influence_at_turn_start(SEATS[start:] + SEATS[:start], 1)
            self.assertEqual(("E", "B"), eligible_choosers(ring, "A", ("D", "E", "B")))
            self.assertEqual(("C",), eligible_choosers(ring, "A", ("D", "C")))
            self.assertEqual(("A",), eligible_choosers(ring, "D", ("B", "A")))
            self.assertEqual((), eligible_choosers(ring, "A", ()))

    def test_departure_does_not_shrink_frozen_distance(self):
        ring = InfluenceSnapshot(SEATS, (1, 1, 2, 1, 1))
        self.assertTrue(ring.reaches("C", "A"))
        self.assertFalse(ring.reaches("A", "C"))
        after = influence_at_turn_start(("A", "C", "D", "E"), 1)
        self.assertEqual(("E",), eligible_choosers(ring, "A", ("C", "E")))
        self.assertEqual(("C", "E"), eligible_choosers(after, "A", ("C", "E")))

    def test_missing_facts_never_select_a_fallback(self):
        for candidates in (("B", "X"), ("B", "B")):
            with self.assertRaises(InfluenceError):
                eligible_choosers(RING, "A", candidates)
        with self.assertRaises(InfluenceError):
            influence_at_turn_start(SEATS, True)
        with self.assertRaises(InfluenceError):
            InfluenceChoice("A", "C", "mode").authorize(RING, "A")

    def test_asymmetric_mode_example(self):
        ring = InfluenceSnapshot(SEATS, (2, 1, 1, 1, 1))
        self.assertEqual(("C",), eligible_choosers(ring, "A", ("C",)))
        chooser = InfluenceChoice("A", "C", ChoiceKind.OPTION)
        self.assertTrue(chooser.authorize(ring, "A draws two cards"))
        self.assertFalse(replace(chooser, kind=ChoiceKind.PLAYER).authorize(ring, "A"))
        self.assertFalse(replace(chooser, kind=ChoiceKind.OBJECT).authorize(
            ring, replace(DISTANT, controller="A"),
        ))

    def test_adjacent_delegated_targets(self):
        chooser = InfluenceChoice("A", "B", ChoiceKind.TARGET_PLAYER)
        self.assertEqual(("A", "B"), tuple(s for s in SEATS if chooser.authorize(RING, s)))
        target = replace(chooser, kind=ChoiceKind.TARGET_OBJECT)
        for seat in SEATS:
            self.assertEqual(
                seat in ("A", "B"), target.authorize(RING, replace(DISTANT, controller=seat)),
            )
        with self.assertRaises(InfluenceError):
            target.authorize(RING, "unresolved reference")
        with self.assertRaises(InfluenceError):
            chooser.authorize(RING, DISTANT)

    def test_live_opponents_use_original_groups(self):
        groups = (("A", "C"), ("B", "D"))
        self.assertEqual(("D",), opponents_for(("A", "D", "C"), "A", groups))
        self.assertEqual(("D", "C"), opponents_for(("A", "D", "C"), "A", ()))
        with self.assertRaises(InfluenceError):
            opponents_for(("A", "D", "C"), "B", groups)
        with self.assertRaises(InfluenceError):
            opponents_for(("A", "D", "C"), "A", groups + (("C",),))
