import unittest

from quorune.rules.influence import emperor_layout
from quorune.rules.variant_spec import Variant, VariantSpec
from tests.test_repair275_teams import prepare


class CircularSeats(unittest.TestCase):
    def check_draw(self, spec, expected):
        self.assertEqual(spec.starting_candidates, expected)
        self.assertEqual(prepare(spec), prepare(spec))
        starters = set()
        for seed in range(12):
            plan = prepare(spec, seed)
            starters.add(plan.first)
            index = spec.seats.index(plan.first)
            self.assertEqual(plan.turn_order, spec.seats[index:] + spec.seats[:index])
        self.assertEqual(starters, set(expected))

    def test_emperor(self):
        for order in ("cdefab", "cbafed"):
            seats = tuple(order)
            teams = tuple("A" if seat in "abc" else "B" for seat in seats)
            spec = VariantSpec.resolve(Variant.EMPEROR, seats, teams=teams)
            self.assertEqual(set(emperor_layout(seats, teams).emperors), {"b", "e"})
            self.check_draw(spec, ("b", "e"))
        with self.assertRaises(ValueError):
            VariantSpec.resolve(Variant.EMPEROR, tuple("abcdef"), teams=tuple("ABABBA"))

    def test_even(self):
        for order, expected in (("bcda", ("b", "d")), ("adcb", ("a", "c"))):
            spec = VariantSpec.resolve(Variant.TEAM_VS_TEAM, tuple(order), teams=tuple("XYYX"))
            self.assertEqual(spec.groups[0], (order[-1], order[0]))
            self.check_draw(spec, expected)
        with self.assertRaises(ValueError):
            VariantSpec.resolve(Variant.TEAM_VS_TEAM, tuple("abcdef"), teams=tuple("XYXYYX"))
