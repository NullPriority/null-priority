import unittest
from dataclasses import replace

from quorune.conspiracies import ConspiracyPlacement
from quorune.rules.variant_spec import Attack, Variant, VariantSpec
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup


class OpeningOptions(unittest.TestCase):
    def test_commander_ring_and_duel(self):
        seats = tuple(Seat(s) for s in "ABCD")
        duel = VariantSetup.resolve(Profile.COMMANDER, seats[:2], 17)
        self.assertFalse(duel.view("A")["attack_multiple"])
        self.assertNotIn("variant", duel.view())
        with self.assertRaises(ValueError):
            VariantSetup.resolve(Profile.COMMANDER, seats[:1], 17)
        for seed in (17, 44):
            plan = VariantSetup.resolve(Profile.COMMANDER, seats, seed)
            view = plan.view("C")
            self.assertEqual(view, VariantSetup.resolve(Profile.COMMANDER, seats, seed).view("C"))
            self.assertEqual(view["variant"], "free_for_all")
            self.assertEqual(view["attack"], "multiple")
            self.assertTrue(view["attack_multiple"])
            self.assertFalse(view["deploy"])
            self.assertIsNone(view["range_of_influence"])
            self.assertEqual(view["opening_seating"]["attack_seats"], ("A", "B", "D"))
            self.assertNotIn("opening_seating", plan.view())
            with self.assertRaises(ValueError):
                plan.view("E")

    def test_draft_privacy(self):
        secret = Card("id", "Secret", Kind.CONSPIRACY, hidden_agenda=True)
        seats = (Seat("A", sideboard=(secret,), selected=("id",)), Seat("B"), Seat("C"))
        with self.assertRaises(ValueError):
            ConspiracyPlacement.place(seats[:2], 0)
        plan = ConspiracyPlacement.place(seats, 0).setup
        self.assertEqual(plan.view("B")["opening_seating"]["attack_seats"], ("A", "C"))
        self.assertNotIn("Secret", repr(plan.view("B")))
        self.assertIn("Secret", repr(plan.view("A")))
        self.assertEqual(plan.hand_sizes, (("A", 7), ("B", 7), ("C", 7)))

    def test_variant_boundaries(self):
        ring = tuple("ABCDEF")
        free = VariantSpec.resolve(Variant.FREE_FOR_ALL, ring)
        melee = VariantSpec.resolve(Variant.GRAND_MELEE, ring)
        teams = VariantSpec.resolve(Variant.ALTERNATING_TEAMS, ring, teams=tuple("xyxyxy"))
        self.assertEqual((teams.radius, teams.attack, teams.deploy), (2, Attack.MULTIPLE, False))
        self.assertEqual(teams.turn_start(ring).attack_seats("A"), ("B", "F"))
        self.assertEqual((melee.radius, melee.attack), (1, Attack.LEFT))
        self.assertEqual(melee.turn_start(ring[::2]).attack_seats("A"), ("C",))
        self.assertEqual(replace(free, radius=1).turn_start(ring).attack_seats("A"), ("B", "F"))
        for spec, changes in (
            (free, dict(deploy=True)), (free, dict(attack="left")),
            (melee, dict(radius=None)), (melee, dict(attack=Attack.MULTIPLE)),
            (teams, dict(teams=tuple("xxyxyy"))),
        ):
            with self.assertRaises(ValueError):
                replace(spec, **changes)
