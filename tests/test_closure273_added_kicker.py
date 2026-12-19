from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.compiled_kicker import KickerSource, validate_kicker_commit
from quorune.kicker import compile_fixed_mana_kicker
from quorune.paired_kicker import (
    PAID_PAIRED_KICKER_LINKS, PAID_PAIRED_KICKER_PRICES, PairedManaKickerSpec, paired_kicker_spec,
)


class PrintedKickerTests(unittest.TestCase):
    def setUp(self):
        self.card = SimpleNamespace(object_id="c", logical_object_id="c@3", oracle_id="o", annotations={})
        self.record = SimpleNamespace(layout="normal", faces=(), oracle_id="o", keywords=("Kicker",),
                                      oracle_text="Kicker {G}")
        self.host = SimpleNamespace(card_record=lambda card: self.record,
                                    state=SimpleNamespace(cards={"c": self.card}))
        self.fixed = compile_fixed_mana_kicker(
            material_line="Kicker {G}", oracle_line="Kicker {G}", line_index=0,
        )

    def commit(self, spec, option):
        with patch("quorune.compiled_kicker.printed_kicker_spec", return_value=spec):
            return validate_kicker_commit(self.host, self.card, option)

    def test_printed_line(self):
        option = self.fixed.cast_cost_option()
        self.assertEqual("ab1", self.commit(self.fixed, option).ability_id)
        self.record.oracle_text = "Flying\nKicker {G}"
        with self.assertRaises(ValueError):
            self.commit(self.fixed, option)
        context = dict(event="spell.cast", object_id="c", logical_object_id="c@3",
                       stack="s", controller="P", kicked=True)
        for field in (PAID_PAIRED_KICKER_LINKS, PAID_PAIRED_KICKER_PRICES):
            with self.assertRaises(ValueError):
                KickerSource.from_cast(self.host, self.record, {**context, field: []},
                                       controller="P", source_object_id="c")

    def test_order_and_mask(self):
        self.record.oracle_text = "Kicker {G} and/or {R}"
        pair = paired_kicker_spec(self.record.oracle_text)
        second = pair.cast_cost_options()[1]
        self.assertEqual((2,), self.commit(pair, second).ordinals)
        self.record.oracle_text = "Kicker {R} and/or {G}"
        with self.assertRaises(ValueError):
            self.commit(pair, second)
        equal = PairedManaKickerSpec(("{G}", "{G}"), 2)
        first, second, _ = equal.cast_cost_options()
        with patch("quorune.compiled_kicker.compiled_kicker_spec", return_value=equal):
            receipt = validate_kicker_commit(self.host, self.card, second)
            self.assertEqual((2,), receipt.ordinals)
            with self.assertRaises(ValueError):
                validate_kicker_commit(self.host, self.card, {**first, PAID_PAIRED_KICKER_LINKS:
                                       [equal.fingerprint + ":2"]})

    def test_sticker_cannot_use_ordinary_payment(self):
        option = self.fixed.cast_cost_option()
        self.assertEqual(1, self.commit(self.fixed, option).count)
        self.record.oracle_text = "Kicker {G}\nSticker kicker {R}"
        with self.assertRaises(ValueError):
            self.commit(self.fixed, option)
        self.assertIsNone(self.commit(self.fixed, {"kind": "normal"}))
        self.assertEqual({}, self.card.annotations)
