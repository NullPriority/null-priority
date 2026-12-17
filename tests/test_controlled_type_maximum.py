import unittest
from dataclasses import replace

from quorune.native_rules import native
from quorune.query_effect_amount_model import (
    PublicQueryAmountError, PublicQueryAmountSpec, maximum_shared_type_amount_spec,
)


class ControlledTypeMaximumTests(unittest.TestCase):
    def test_maximum_preserves_nested_live_dependencies(self):
        from quorune.card_programs.descriptor_requirements import typed_result_amount_runtime_dependencies
        from quorune.compiler.declared_effect_amounts import declared_amount_dependencies
        from quorune.compiler.public_query_effect_amounts import PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC
        from quorune.query_effect_amount_model import MAX_SHARED_TYPE_AMOUNT_CAPABILITY, PUBLIC_QUERY_AMOUNT_CAPABILITY

        spec = maximum_shared_type_amount_spec()
        required = {MAX_SHARED_TYPE_AMOUNT_CAPABILITY, PUBLIC_QUERY_AMOUNT_CAPABILITY,
                    *spec.quantity.capability_dependencies}
        for effect in ({"op": "life", "player": "$controller", "delta": spec.to_dict()},
                       {"op": "lose_life_each_opponent", "amount": spec.to_dict()}):
            declared = declared_amount_dependencies({PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC}, effects=(effect,))
            self.assertTrue(required.issubset(declared))
            self.assertTrue(required.issubset(typed_result_amount_runtime_dependencies(spec.to_dict())))

    def test_maximum_not_union(self):
        rows = [["giant", "wizard"], ["giant", "warrior"], ["elf", "warrior"],
                ["kor", "warrior", "warrior"], ["elf", "cleric"]]
        self.assertEqual(native.native_shared_creature_maximum(rows), 3)
        self.assertEqual(native.native_shared_creature_maximum(rows[:2]), 2)
        self.assertEqual(native.native_shared_creature_maximum([[]]), 0)
        self.assertEqual(native.native_shared_creature_maximum([]), 0)

    def test_life_subjects_and_near_misses(self):
        suffix = " X life, where X is the greatest number of creatures you control that have a creature type in common."
        parse = native.native_shared_maximum_life_clause
        self.assertEqual(parse("Each opponent loses" + suffix), "Each opponent loses 2 life.")
        self.assertEqual(parse("You gain" + suffix), "You gain 2 life.")
        self.assertIsNone(parse("Target opponent loses" + suffix))
        self.assertIsNone(parse("You gain" + suffix.replace("you control", "an opponent controls")))

    def test_descriptor_requires_all_controlled_creatures(self):
        spec = maximum_shared_type_amount_spec()
        self.assertEqual(spec, PublicQueryAmountSpec.from_dict(spec.to_dict()))
        with self.assertRaises(PublicQueryAmountError):
            replace(spec, coefficient=-1)
        with self.assertRaises(PublicQueryAmountError):
            replace(spec, quantity=replace(spec.quantity, exclude_source=True))
