import unittest
from types import SimpleNamespace

from quorune.cost_payments import GameRuleError, mana_payment_mode, pay_for_cost
from quorune.rules.activation.pricing import _ordinary_prices
from quorune.rules.casting.costs import _announcement_for_payment


class PriceTests(unittest.TestCase):
    def test_cast_binding(self):
        for hint in (False, True):
            for value in (0, 10**22):
                request = {"x": value}
                self.assertIs(_announcement_for_payment({}, request, hint=hint), request)
            for value in (-1, False, 0.0, "0"):
                self.assertIsNone(_announcement_for_payment({}, {"x": value}, hint=hint))
            fixed = {"x_value_policy": "zero"}
            self.assertIsNone(_announcement_for_payment(fixed, {"x": 4}, hint=hint))
            self.assertEqual(_announcement_for_payment(fixed, {"x": 0}, hint=hint), {"x": 0})
            self.assertIsNone(_announcement_for_payment({"x_value_policy": "unknown"}, {}, hint=hint))

    def test_preview_minimum(self):
        for value in (False, -1, 0.0):
            ability = SimpleNamespace(announced_x_minimum=value, chooses_activation_x=True)
            with self.assertRaisesRegex(ValueError, "Invalid activation X minimum"):
                _ordinary_prices(None, "A", None, ability, ())

    def test_zero_consent(self):
        for flag in (False, True):
            self.assertEqual(mana_payment_mode({"allow_conditional_mana": flag}), "auto")
        for flag in ("false", 1, None):
            with self.assertRaisesRegex(GameRuleError, "Conditional mana"):
                pay_for_cost(None, "A", {"GENERIC": 0}, {"allow_conditional_mana": flag})
