"""CR 107.3e/g/h. Object identity and zone precede cost interpretation."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from common import ROOT  # noqa: F401
from quorune.model import StackItem
from quorune.rules.stack_controller_payment_cost import (
    MANA_PAYMENT_KEYS, TARGET_SPELL_TAX_MANA_VALUE, _ReferencedManaCost,
    bind_stack_controller_quantity_payment, referenced_cost_x,
)


class ReferencedCostTests(unittest.TestCase):
    def setUp(self):
        self.card = SimpleNamespace(object_id="copy", zone="stack")
        self.spell = StackItem("s2", "R2", "spell_copy", "B", "Copy",
                               card_object_id="copy", x_value=2)
        self.other = StackItem("s1", "R1", "activated_ability", "D", "Other",
                               source_object_id="source", x_value=4)
        self.state = SimpleNamespace(stack=[self.other, self.spell], cards={"copy": self.card})
        self.data = {"mana_cost": "{X}{X}{R}", "oracle_text": "X is seven."}
        self.host = SimpleNamespace(state=self.state, _effective_card_data=lambda card: self.data)

    def bind(self):
        effect = dict(op="counter_unless_pay", schema_version=3, stack="$target.0",
                      player="$target.current_controller.0",
                      cost={**dict.fromkeys(MANA_PAYMENT_KEYS, 0), "GENERIC": TARGET_SPELL_TAX_MANA_VALUE})
        refs = {"$target.0": "R2", "$target.current_controller.0": "B"}
        return bind_stack_controller_quantity_payment(self.host, effect, resolve=refs.__getitem__)

    def test_copy_price_and_independent_activation(self):
        self.spell.context["x"] = 99
        before = deepcopy(self.state)
        result = self.bind()
        self.assertEqual(5, result["cost"]["GENERIC"])
        self.assertEqual(("R2", "B"), (result["stack"], result["player"]))
        self.assertEqual(4, referenced_cost_x(self.host, ref="R1", stack_id="s1"))
        self.assertEqual(result, self.bind())
        self.assertEqual(before, self.state)
        self.state.stack.reverse()
        self.assertEqual(result, self.bind())

    def test_zone_and_exact_payment(self):
        self.data["mana_cost"] = "{X}{G}"
        self.spell.x_value = 3
        expected = dict.fromkeys(MANA_PAYMENT_KEYS, 0)
        expected.update(G=1, GENERIC=3)
        for kind in ("spell", "spell_copy"):
            self.spell.kind = kind
            price = _ReferencedManaCost.read(self.host, self.card, spell=self.spell)
            self.assertEqual(expected, price.ordinary_payment())
        self.state.stack.pop()
        expected.update(GENERIC=0)
        for zone in ("hand", "exile", "graveyard", "battlefield", "library", "command"):
            self.card.zone = zone
            self.data["mana_cost"] = "{X}{G}"
            self.assertEqual(expected, _ReferencedManaCost.read(self.host, self.card).ordinary_payment())
            self.data["mana_cost"] = "{X}{X}{R}"
            self.assertEqual(1, _ReferencedManaCost.read(self.host, self.card).mana_value())
            with self.assertRaises(ValueError):
                _ReferencedManaCost.read(self.host, self.card, spell=self.spell)

    def test_stale_and_malformed_references_fail_atomically(self):
        for invalid in (None, False, True, -1, 2.5, "2"):
            self.spell.x_value = invalid
            before = deepcopy(self.state)
            with self.assertRaises(ValueError):
                self.bind()
            self.assertEqual(before, self.state)
        self.spell.x_value = 0
        self.assertEqual(1, self.bind()["cost"]["GENERIC"])
        with self.assertRaises(ValueError):
            referenced_cost_x(self.host, ref="R2", stack_id="s1")
        self.state.stack.append(deepcopy(self.spell))
        with self.assertRaises(ValueError):
            self.bind()

    def test_unpayable_is_distinct_from_zero(self):
        for cost in ("", "{X}discard", "{X}{G/U}", "{S}", "{X}{T}"):
            self.data["mana_cost"] = cost
            with self.assertRaises(ValueError):
                _ReferencedManaCost.read(self.host, self.card, spell=self.spell).ordinary_payment()
        self.data["mana_cost"] = "{0}"
        self.assertEqual(dict.fromkeys(MANA_PAYMENT_KEYS, 0),
                         _ReferencedManaCost.read(self.host, self.card, spell=self.spell).ordinary_payment())
