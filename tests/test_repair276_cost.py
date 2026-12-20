import unittest
from unittest.mock import Mock

from quorune.activation_x import exact_mana_only_x_activation_cost
from quorune.cost_payments import cost_is_affordable, pay_for_cost
from quorune.errors import GameRuleError
from quorune.mana import ManaPlanError, ProductionChoice, auto_plan_payment, parsed_cost
from quorune.rules.casting.costs import _printed_or_fixed_cast_base


class CostTests(unittest.TestCase):
    def test_repair276_cost_CostTests_prices(self):
        auto_plan_payment({"GENERIC": 0}, ())
        self.assertEqual(parsed_cost("{0}", 2)["GENERIC"], 2)
        for text, tax in (("", 2), ("{0}", True), ("{1}", -1), ("{G}junk", 0)):
            with self.assertRaises(ManaPlanError):
                parsed_cost(text, tax)
        for malformed in ({"Y": 1}, {"X": 0}, {"G": False}, {"R": -1}, {"GENERIC": .1}):
            with self.assertRaises(ManaPlanError):
                auto_plan_payment(malformed, ())
            self.assertFalse(cost_is_affordable(None, "A", malformed))
            with self.assertRaises(GameRuleError):
                pay_for_cost(None, "A", malformed, {})

    def test_output(self):
        choice = ProductionChoice.parse("{W/U}")
        self.assertEqual(choice.select({"w": 1}), choice.normalize({"W": 1}))
        for bad in ({"W": True}, {"W": 1, "w": 0}, {"W": 1, "U": 1}):
            with self.assertRaises(ValueError):
                choice.select(bad)

    def test_repair276_cost_CostTests_declaration(self):
        from quorune.printed_mana_cost_model import PRINTED_MANA_COST_VERSION_FIELD, STRICT_ANNOUNCED_CAST_X_VERSION
        host = Mock()
        setattr(host.state, PRINTED_MANA_COST_VERSION_FIELD, STRICT_ANNOUNCED_CAST_X_VERSION)
        def price(x, free=False):
            return _printed_or_fixed_cast_base(
                host, "A", None, None, x_value=x, hint=False, cast_without_mana=free,
                alternative_base=None, suppress_source_costs=False, resolving_paid_zone=None,
            )
        for bad in (False, True, 0.1, -1, "0"):
            for free in (False, True):
                self.assertIsNone(price(bad, free))
        self.assertEqual(host.mock_calls, [])
        for value in (0, 2**80):
            price(value)
            host._compiled_printed_cost_options.assert_called_with("A", None, x_value=value, hint=False)

    def test_activation_shape(self):
        price = dict(text="{X}", mana=dict.fromkeys(("GENERIC", *"WUBRGC"), 0),
                     complex_symbols=[], tap_source=False, untap_source=False,
                     discard_source=False, sacrifice_source=False, exile_source=False,
                     life_payment=0, energy_payment=0, loyalty_delta=None,
                     source_counter_removal_cost=None, choices=[], uncompiled_costs=[],
                     announced_x_symbols=1)
        self.assertTrue(exact_mana_only_x_activation_cost(price))
        for change in (dict(tap_source=0), dict(life_payment=False), dict(energy_payment=0.0)):
            self.assertFalse(exact_mana_only_x_activation_cost(price | change))
