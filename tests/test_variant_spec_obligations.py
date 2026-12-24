"""November 2026 CR 806.2, 807.1–2 and 811.1–3, private pregame scope."""
from dataclasses import FrozenInstanceError, replace
import unittest

from quorune.rules.variant_spec import Attack, Variant, VariantSpec


FFA = Variant.FREE_FOR_ALL
MELEE = Variant.GRAND_MELEE
TEAMS = Variant.ALTERNATING_TEAMS
RING = tuple("ABCDEF")


class VariantSpecTests(unittest.TestCase):
    def test_alternation_requires_equal_repeating_teams_across_wrap(self):
        for labels, groups in (
            ("XYXYXY", ("ACE", "BDF")),
            ("XYZXYZ", ("AD", "BE", "CF")),
            ("ZYXZYX", ("AD", "BE", "CF")),
        ):
            with self.subTest(labels=labels):
                spec = VariantSpec.resolve(TEAMS, RING, teams=tuple(labels))
                self.assertEqual(spec.groups, tuple(tuple(group) for group in groups))
                self.assertEqual(spec.radius, 2)
                self.assertFalse(spec.deploy)
                self.assertEqual(spec.attack, Attack.MULTIPLE)
        for labels in ("", "XXXXXX", "XYXYX", "XYXZYZ", "XXYYZZ", "XYZYZX", "XXYXYX"):
            with self.subTest(labels=labels), self.assertRaises(ValueError):
                VariantSpec.resolve(TEAMS, RING[:len(labels)] or RING, teams=tuple(labels))
        with self.assertRaises(ValueError):
            VariantSpec.resolve(TEAMS, RING, teams=tuple("XYXY"))

    def test_agreed_team_options_and_individual_restrictions(self):
        spec = VariantSpec.resolve(
            TEAMS, RING, teams=tuple("XYXYXY"), attack=Attack.RIGHT,
            radius=1, deploy=True,
        )
        self.assertEqual(spec.public_options(), {
            "variant": "alternating_teams", "attack": "right",
            "deploy": True, "range_of_influence": 1,
        })
        self.assertIsNone(VariantSpec.resolve(TEAMS, RING, teams=spec.teams, radius=None).radius)
        for variant in (FFA, MELEE):
            with self.subTest(variant=variant):
                self.assertFalse(VariantSpec.resolve(variant, RING).deploy)
                with self.assertRaises(ValueError):
                    VariantSpec.resolve(variant, RING, deploy=True)
                with self.assertRaises(ValueError):
                    VariantSpec.resolve(variant, RING, teams=spec.teams)

    def test_attack_choice_is_singular_and_closed(self):
        for variant, teams in ((FFA, ()), (TEAMS, tuple("XYXYXY"))):
            for attack in Attack:
                spec = VariantSpec.resolve(variant, RING, attack=attack, teams=teams)
                self.assertIs(spec.attack, attack)
            for invalid in (None, (), (Attack.RIGHT, Attack.LEFT), "left", False):
                with self.subTest(variant=variant, invalid=invalid), self.assertRaises(ValueError):
                    VariantSpec.resolve(variant, RING, teams=teams, attack=invalid)

    def test_ffa_uniform_range_and_atomic_invalid_inputs(self):
        base = VariantSpec.resolve(FFA, RING)
        self.assertIsNone(base.radius)
        self.assertIs(base.attack, Attack.MULTIPLE)
        self.assertEqual(VariantSpec.resolve(FFA, RING, radius=2).radius, 2)
        zero = VariantSpec.resolve(FFA, RING, radius=0)
        self.assertEqual(zero.turn_start(RING).attack_seats("A"), ())
        for invalid in ((1, 1, 2, 1, 1, 1), {"A": 1}, -1, True, 1.0):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                VariantSpec.resolve(FFA, RING, radius=invalid)
        for invalid in (list(RING), tuple("ABCDA"), ("A", "B", " C"), ("A", "B")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                VariantSpec.resolve(FFA, invalid)
        with self.assertRaises(ValueError):
            VariantSpec.resolve("unsupported", RING)
        with self.assertRaises(ValueError):
            VariantSpec.resolve(FFA, RING, deploy=0)
        self.assertEqual(base, VariantSpec.resolve(FFA, RING))

    def test_melee_inherits_individuals_and_locks_each_setting(self):
        for ring in (RING[:3], RING, tuple("ABCDEFGHIJ")):
            with self.subTest(ring=ring):
                spec = VariantSpec.resolve(MELEE, ring)
                self.assertEqual(spec.groups, ())
                self.assertIs(spec.attack, Attack.LEFT)
                self.assertEqual(spec.radius, 1)
                self.assertFalse(spec.deploy)
                roster = spec.turn_start(ring)
                for actor in ring:
                    self.assertEqual(roster.opponents(actor), tuple(s for s in ring if s != actor))
        for change in (
            {"attack": Attack.RIGHT}, {"attack": Attack.MULTIPLE},
            {"radius": 2}, {"radius": None}, {"deploy": True},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                VariantSpec.resolve(MELEE, RING, **change)

    def test_setup_cannot_mutate_after_turn_snapshot(self):
        for variant, teams in ((FFA, ()), (MELEE, ()), (TEAMS, tuple("XYXYXY"))):
            spec = VariantSpec.resolve(variant, RING, teams=teams)
            turn = spec.turn_start(RING)
            before = spec.public_options()
            with self.assertRaises(FrozenInstanceError):
                spec.radius = 4
            with self.assertRaises(FrozenInstanceError):
                turn.spec = VariantSpec.resolve(FFA, RING, attack=Attack.RIGHT)
            spec.public_options()["attack"] = "forged"
            self.assertEqual(turn.spec.public_options(), before)
            self.assertEqual(turn, VariantSpec.resolve(variant, RING, teams=teams).turn_start(RING))
            for members in ((), ("A", "A"), ("A", "Z"), ["A", "B"]):
                with self.assertRaises(ValueError):
                    spec.turn_start(members)
            self.assertEqual(turn.seats, RING)

    def test_melee_and_ffa_direction_range_and_departures(self):
        melee = VariantSpec.resolve(MELEE, RING)
        turn = melee.turn_start(RING[::-1])
        for index, actor in enumerate(RING):
            self.assertEqual(turn.attack_seats(actor), (RING[(index + 1) % len(RING)],))
        self.assertEqual(melee.turn_start(tuple("ACDEF")).attack_seats("A"), ("C",))
        self.assertEqual(turn.attack_seats("A"), ("B",))
        for attack, legal in (
            (Attack.MULTIPLE, tuple("BCEF")), (Attack.LEFT, ("B",)), (Attack.RIGHT, ("F",)),
        ):
            spec = VariantSpec.resolve(FFA, RING, attack=attack, radius=2)
            self.assertEqual(spec.turn_start(RING).attack_seats("A"), legal)
        roster = VariantSpec.resolve(FFA, RING).turn_start(tuple("ACDE"))
        self.assertEqual(roster.attack_seats("A"), tuple("CDE"))
        with self.assertRaises(ValueError):
            roster.attack_seats("B")

    def test_teammate_departure_never_skips_an_adjacent_ally(self):
        spec = VariantSpec.resolve(TEAMS, RING, teams=tuple("XYXYXY"))
        self.assertEqual(spec.turn_start(RING).attack_seats("A"), ("B", "F"))
        live = tuple("ACDEF")
        roster = spec.turn_start(live)
        self.assertEqual(roster.opponents("A"), ("D", "F"))
        self.assertEqual(roster.attack_seats("A"), ("F",))
        self.assertEqual(replace(spec, attack=Attack.LEFT).turn_start(live).attack_seats("A"), ())
        self.assertEqual(replace(spec, attack=Attack.RIGHT).turn_start(live).attack_seats("A"), ("F",))

    def test_live_ring_rotation_preserves_every_relative_attack_direction(self):
        # Independently enumerated for the leftward A-B-C-D ring.
        legal = {
            Attack.LEFT: ("B", "C", "D", "A"),
            Attack.RIGHT: ("D", "A", "B", "C"),
            Attack.MULTIPLE: ("BD", "AC", "BD", "AC"),
        }
        full = tuple("ABCD")
        for offset in range(len(full)):
            rotation = full[offset:] + full[:offset]
            for attack, expected in legal.items():
                agreed = VariantSpec.resolve(FFA, rotation, attack=attack, radius=1)
                current = agreed.turn_start(full)
                for actor, targets in zip(full, expected):
                    with self.subTest(rotation=rotation, actor=actor, attack=attack):
                        self.assertEqual(
                            current.attack_seats(actor),
                            tuple(seat for seat in rotation if seat in targets),
                        )
