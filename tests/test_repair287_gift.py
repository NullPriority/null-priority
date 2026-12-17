import unittest

from quorune.rules.casting.gift_card_costs import (
    expand_gift_card_costs, gift_card_context, validate_gift_commit,
)
from tests import test_impl247_22 as fixtures


class GiftSelectionTests(unittest.TestCase):
    setUp = fixtures.GiftSpellBoundaryTests.setUp

    def test_price_binding(self):
        declined, b, c = self.options
        for option in self.options:
            modified = dict(option, id=option["id"] + "+reverse-zone-costs")
            validate_gift_commit(self.host, "A", self.program, modified)
            self.assertEqual(gift_card_context(option), gift_card_context(modified))
        for option, price in ((b, c["id"]), (declined, b["id"]), (b, declined["id"]),
                              (c, b["id"] + "+gift:C"), (b, b["id"] + "+gift:B")):
            forged = dict(option, id=price)
            with self.subTest(price=price):
                with self.assertRaises(ValueError):
                    validate_gift_commit(self.host, "A", self.program, forged)
                with self.assertRaises(ValueError):
                    gift_card_context(forged)
        self.host._dispatch_semantic_event.assert_not_called()

    def test_repeated_expansion(self):
        for base in (self.options, [{"id": "normal+gift:B"}]):
            self.assertEqual([], expand_gift_card_costs(
                self.host, "A", self.program, base, suppress_source_costs=False,
            ))
        self.assertEqual(self.options, expand_gift_card_costs(
            self.host, "A", self.program, [{"id": "normal"}], suppress_source_costs=False,
        ))
