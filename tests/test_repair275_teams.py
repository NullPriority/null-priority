import unittest
from dataclasses import FrozenInstanceError

from quorune.rules.variant_spec import Attack, Variant, VariantSpec, resolve_setup
from quorune.variant_setup import Card, FirstChoice, Kind, Profile, Seat, VariantSetup


def prepare(spec, seed=4, decision=None):
    seats = tuple(Seat(name, tuple(
        Card(f"{name}-{i}", f"Secret {i}", Kind.PLANE, True) for i in range(10)
    )) for name in spec.seats)
    return resolve_setup(Profile.PLANECHASE, seats, seed, multiplayer=spec, decision=decision,
                         die=("chaos", "planeswalker") + ("blank",) * 4)


class Teams(unittest.TestCase):
    def test_repair275_teams_Teams_sides(self):
        resolve = VariantSpec.resolve
        team = Variant.TEAM_VS_TEAM
        spec = resolve(team, tuple("ACBD"), teams=tuple("XYYY"))
        self.assertEqual(spec.groups, (("A",), tuple("CBD")))
        self.assertEqual(spec.starting_candidates, ("A", "B"))
        self.assertEqual(resolve(team, ("A", "B"), teams=("X", "Y")).groups, (("A",), ("B",)))
        for invalid in ("XXXX", "XYXY", "XYY"):
            with self.assertRaises(ValueError):
                resolve(team, spec.seats, teams=tuple(invalid))
        with self.assertRaises(ValueError):
            VariantSpec.randomized(team, spec.seats, starter="A", seed=3, teams=spec.teams)

    def test_defaults(self):
        spec = VariantSpec.resolve(Variant.TEAM_VS_TEAM, tuple("ABCD"), teams=tuple("XXYY"))
        self.assertFalse(spec.deploy)
        self.assertIsNone(spec.radius)
        self.assertIs(spec.attack, Attack.MULTIPLE)
        with self.assertRaises(FrozenInstanceError):
            spec.deploy = True
        override = VariantSpec.resolve(spec.variant, spec.seats, teams=spec.teams, radius=1, deploy=True)
        self.assertTrue(override.deploy)
        self.assertEqual(override.turn_start(spec.seats).attack_seats("A"), ("D",))

    def test_repair275_teams_Teams_draw(self):
        spec = VariantSpec.resolve(Variant.TEAM_VS_TEAM, tuple("ABCDEFG"), teams=tuple("XXXYYYY"))
        self.assertEqual({prepare(spec, seed).first for seed in range(20)}, {"B", "F"})
        plan = prepare(spec)
        self.assertEqual(plan, prepare(spec))
        self.assertFalse(plan.shared_turns)
        self.assertEqual(plan.turn_order[1], {"B": "C", "F": "G"}[plan.first])
        with self.assertRaises(ValueError):
            prepare(spec, decision=FirstChoice("A", "A"))

    def test_inspection(self):
        seats = tuple("ABCD")
        spec = VariantSpec.resolve(Variant.TEAM_VS_TEAM, seats, teams=tuple("XXXY"))
        plan = prepare(spec)
        self.assertNotIn("team_access", plan.view())
        self.assertEqual(plan.view("A")["team_access"]["inspect_hands"], ("B", "C"))
        self.assertEqual(tuple(group for group, _ in plan.life_pools), tuple((s,) for s in seats))
        alt = VariantSpec.resolve(Variant.ALTERNATING_TEAMS, seats, teams=tuple("XYXY"))
        self.assertEqual(prepare(alt).view("A")["team_access"],
                         {"discussion": ("C",), "inspect_hands": ()})
        self.assertEqual(alt.turn_start(tuple("ACD")).team_access("A")["inspect_hands"], ("C",))

    def test_choice_groups(self):
        deck = tuple(Card(str(i), str(i), Kind.SCHEME, True) for i in range(20))
        plan = VariantSetup.resolve(Profile.ARCHENEMY, (Seat("A"), Seat("B", deck), Seat("C")),
                                    1, archenemy="B")
        self.assertEqual(plan.view()["primary_players"], ("B", "C"))
        orders = (("B",), ("A", "C"))
        self.assertEqual(plan.choice_groups(orders), orders)
        for bad in ((("B",), ("C", "C")), (("A", "C"), ("B",)), (("B",),)):
            with self.assertRaises(ValueError):
                plan.choice_groups(bad)
