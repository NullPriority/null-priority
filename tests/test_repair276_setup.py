import json
import unittest

from quorune.model import GameConfig
from quorune.rules.variant_spec import Attack, Variant, VariantSpec
from quorune.team import TeamLedger
from tests.test_repair275_teams import prepare


class Seating(unittest.TestCase):
    def restore(self, spec):
        raw = json.loads(json.dumps(GameConfig(multiplayer=spec, seed=9).to_dict()))
        restored = GameConfig.from_dict(raw)
        self.assertEqual(restored.multiplayer, spec)
        self.assertEqual(restored.seed, 9)
        return restored.multiplayer

    def test_repair276_setup_Seating_emperor(self):
        spec = self.restore(VariantSpec.resolve(
            Variant.EMPEROR, tuple("ABCDEF"), teams=tuple("XYYYXX")))
        self.assertEqual(spec.groups, (tuple("EFA"), tuple("BCD")))
        self.assertEqual(spec.starting_candidates, ("F", "C"))
        self.assertEqual({spec.first_by_lot(i) for i in range(32)}, {"F", "C"})
        for bad in (None, True, "1"):
            with self.assertRaises(ValueError):
                spec.first_by_lot(bad)
        plan = prepare(spec, 9)
        self.assertEqual(plan.first, spec.first_by_lot(9))
        self.assertNotIn("team_access", plan.view())
        self.assertEqual(plan.view("A")["team_access"],
                         {"discussion": ("E", "F"), "inspect_hands": ("E", "F")})
        self.assertEqual(plan.view("A")["opening_seating"]["attack_seats"], ("B",))
        self.assertTrue(plan.view()["deploy"])
        raw = GameConfig(multiplayer=spec).to_dict()
        raw["multiplayer"]["deploy"] = False
        with self.assertRaises(ValueError):
            GameConfig.from_dict(raw)

    def test_repair276_setup_Seating_extension(self):
        spec = self.restore(VariantSpec.resolve(
            Variant.EMPEROR, tuple("ABCDEFGHIJ"), teams=tuple("XXXXXYYYYY")))
        self.assertEqual(spec.starting_candidates, ("C", "H"))
        self.assertEqual(spec.radii, (1, 2, 3, 2, 1) * 2)
        self.assertEqual(spec.turn_start(tuple("ABDEFGHIJ")).team_access("A")["inspect_hands"],
                         tuple("BDE"))
        with self.assertRaises(ValueError):
            VariantSpec.resolve(Variant.EMPEROR, spec.seats, teams=tuple("XXXYYYYYYY"))

    def test_agreement(self):
        seats = tuple("DBAC")
        spec = self.restore(VariantSpec.resolve(Variant.TEAM_VS_TEAM, seats, teams=tuple("XXYY")))
        self.assertEqual(spec.groups, (("D", "B"), ("A", "C")))
        self.assertIs(spec.attack, Attack.MULTIPLE)
        self.assertEqual(spec.turn_start(seats).attack_seats("D"), ("A", "C"))
        self.assertEqual(spec.turn_start(seats).team_access("D")["inspect_hands"], ("B",))
        alt = self.restore(VariantSpec.resolve(Variant.ALTERNATING_TEAMS, seats,
                                              teams=tuple("XYXY"), attack=Attack.RIGHT))
        self.assertIsNone(alt.first_by_lot(None))
        self.assertEqual(alt.radius, 2)
        self.assertEqual(alt.turn_start(seats).attack_seats("D"), ("C",))
        self.assertTrue(GameConfig(multiplayer=alt).effective_first_player_draws(4))
        for teams in ("XXYY", "XXXY", "XXXX"):
            with self.assertRaises(ValueError):
                VariantSpec.resolve(Variant.ALTERNATING_TEAMS, seats, teams=tuple(teams))

    def test_pair_order(self):
        args = dict(format_name="two_headed_giant", giant_teams=dict(zip("ABCD", "XXYY")))
        order = (("B", "A"), ("D", "C"))
        config = GameConfig(**args, giant_order=order)
        restored = GameConfig.from_dict(json.loads(json.dumps(config.to_dict())))
        self.assertEqual(TeamLedger.from_config(restored, restored.giant_teams).pairs, order)
        self.assertFalse(restored.effective_first_player_draws(4))
        self.assertNotIn("giant_order", GameConfig().to_dict())
        with self.assertRaises(ValueError):
            GameConfig(**args, giant_order=(("A", "C"), ("B", "D")))
        with self.assertRaises(ValueError):
            TeamLedger.from_config(GameConfig(format_name="two_headed_giant",
                                              giant_teams=dict(zip("ABCDEF", "XXXYYY"))),
                                   dict.fromkeys("ABCDEF"))
