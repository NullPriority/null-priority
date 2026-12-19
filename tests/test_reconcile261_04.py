import unittest

from quorune.printed_mana_cost_model import (
    cast_snow_payment_kwargs,
    printed_phyrexian_life_payment,
)
from quorune.rules.casting.face_queries import printed_phyrexian_cast_options


class MixedCastPrices(unittest.TestCase):
    def test_repeated_snow_is_independent_of_x_tax_and_life(self):
        def prices():
            return printed_phyrexian_cast_options(
                "{X}{S}{G/P}{S}{X}", x_value=3, commander_tax=2,
            )

        options = prices()
        self.assertEqual(options, prices())
        self.assertEqual(len({o["id"] for o in options}), 2)
        self.assertCountEqual(
            [({k: v for k, v in o["requirements"].items() if v},
              printed_phyrexian_life_payment(o), cast_snow_payment_kwargs(o))
             for o in options],
            [({"GENERIC": 8}, 2, {"snow_required": 2}),
             ({"GENERIC": 8, "G": 1}, 0, {"snow_required": 2})],
        )
        for invalid in (True, 0, -1, "2"):
            with self.assertRaises(ValueError):
                cast_snow_payment_kwargs(dict(options[0], snow=invalid))
