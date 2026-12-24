import unittest

import common  # Configure repository imports as in other engine tests.
from quorune import state_based_actions as sba


class NativeLethalTests(unittest.TestCase):
    def check_batch(self, rows, graveyard=(), destroy=()):
        self.assertIsNotNone(sba._quorune_rules_native)
        for order in (rows, rows[::-1]):
            batch = sba._native_state_based_batch(order, ())
            self.assertIsNotNone(batch)
            self.assertEqual(graveyard, batch.put_in_graveyard)
            self.assertEqual(destroy, batch.destroy)
            fallback = sba.evaluate_state_based_actions(permanents=iter(order), objects=())
            self.assertEqual(batch, fallback)

    def test_nonpositive_toughness(self):
        creature = frozenset({"Creature"})
        self.check_batch((
            sba.PermanentSnapshot("zero", creature, toughness=0, marked_damage=2),
            sba.PermanentSnapshot("negative", creature, toughness=-1),
            sba.PermanentSnapshot("positive", creature, toughness=1),
            sba.PermanentSnapshot("artifact", frozenset({"Artifact"}), toughness=0),
        ), graveyard=("negative", "zero"))

    def test_lethal_damage(self):
        creature = frozenset({"Creature"})
        self.check_batch((
            sba.PermanentSnapshot("exact", creature, toughness=2, marked_damage=2),
            sba.PermanentSnapshot("excess", creature, toughness=2, marked_damage=3),
            sba.PermanentSnapshot("short", creature, toughness=2, marked_damage=1),
            sba.PermanentSnapshot("phased", creature, toughness=2, marked_damage=2, phased_out=True),
        ), destroy=("exact", "excess"))

    def test_zero_loyalty(self):
        walker = frozenset({"Planeswalker"})
        self.check_batch((
            sba.PermanentSnapshot("empty", walker, loyalty=0, indestructible=True),
            sba.PermanentSnapshot("remaining", walker, loyalty=1),
            sba.PermanentSnapshot("artifact", frozenset({"Artifact"}), loyalty=0),
            sba.PermanentSnapshot("phased", walker, loyalty=0, phased_out=True),
        ), graveyard=("empty",))
