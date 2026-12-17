import unittest


class FixedSpellCostReductionRuntimeTests(unittest.TestCase):
    def test_party_full_requires_four_distinct_compatible_creatures(self):
        from itertools import permutations
        from quorune.self_cast_reductions import PartyRoles
        from quorune.rules.graveyard_unearth_grant import graveyard_unearth_recipient

        roles = ("cleric", "rogue", "warrior", "wizard")
        query = graveyard_unearth_recipient("creature", party=True)
        self.assertEqual(query.subtypes_any, roles)
        self.assertEqual(PartyRoles(()).size, 0)
        roster = {
            "a": frozenset(roles),
            "b": frozenset({"cleric"}),
            "c": frozenset({"warrior"}),
            "d": frozenset({"wizard"}),
        }
        for order in permutations(roster.items()):
            self.assertTrue(PartyRoles(order).full)
        roster["d"] = frozenset({"cleric"})
        self.assertEqual(PartyRoles(tuple(roster.items())).size, 3)
        self.assertFalse(PartyRoles(tuple(roster.items())).full)
