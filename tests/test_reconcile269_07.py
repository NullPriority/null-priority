import unittest

from quorune.kicker import (
    FixedManaKickerSpec,
    KickerError,
    compile_fixed_mana_kicker,
    compile_positive_generic_kicker,
)


class KickerIdentityTests(unittest.TestCase):
    def test_source_round_trip_preserves_price_and_line_for_both_schemas(self):
        for compile_cost, text, price in (
            (compile_fixed_mana_kicker, "Kicker {2}{g}.", "{2}{G}"),
            (compile_positive_generic_kicker, "Kicker {X}. X can't be 0.", "{X}"),
        ):
            line = text + " (Reminder text.)"
            spec = compile_cost(material_line=text, oracle_line=line, line_index=10)
            self.assertIsNotNone(spec)
            self.assertEqual((spec.ability_id, spec.cost_text), ("ab11", price))
            original = spec.to_dict()
            option = spec.cast_cost_option()
            for mutation in ({"cost_text": []}, {"ability_id": "ab10"}, {"line_index": True}):
                with self.subTest(price=price, mutation=mutation), self.assertRaises(KickerError):
                    FixedManaKickerSpec.from_dict({**original, **mutation})
            restored = FixedManaKickerSpec.from_dict(original)
            self.assertEqual(restored.oracle_line, line)
            self.assertEqual(restored.cast_cost_option(), option)

    def test_equal_mana_vectors_do_not_authorize_a_different_printed_price(self):
        with self.assertRaises(KickerError):
            compile_fixed_mana_kicker(
                material_line="Kicker {1}{1}{G}", oracle_line="Kicker {2}{G}", line_index=0,
            )
