import unittest
from copy import deepcopy
from types import SimpleNamespace as NS

from common import ROOT  # noqa: F401
from quorune.activation_x import bind_activation_target_cardinality, chosen_activation_x
from quorune.entry_counters import DynamicEntryCounterAmountSpec, EntryCounterError, dynamic_entry_counter_amount
from quorune.model import StackItem
from quorune.rules.stack_controller_payment_cost import (
    MANA_PAYMENT_KEYS, TARGET_SPELL_TAX_MANA_VALUE, _ReferencedManaCost,
    bind_stack_controller_quantity_payment, referenced_cost_x,
)
from quorune.target_cardinality import AnnouncedTargetCardinality


class PaymentXTests(unittest.TestCase):
    def test_target_hint(self):
        ability = NS(chooses_activation_x=True, announced_x_minimum=0,
                     choices=(NS(count_parameter="x"),))
        schema = {"count_parameter": AnnouncedTargetCardinality().to_dict()}
        self.assertEqual({"count": 1}, bind_activation_target_cardinality(ability, schema, {}, hint=True))
        self.assertEqual(1, chosen_activation_x(ability, {"x": 1}))
        with self.assertRaises(ValueError):
            chosen_activation_x(ability, {"x": 0})
        ability.choices = ()
        self.assertEqual({"count": 0}, bind_activation_target_cardinality(ability, schema, {}, hint=True))
        ability.chooses_activation_x = False
        self.assertIsNone(chosen_activation_x(ability, {"x": 5}))

    def test_live_cost(self):
        card = NS(object_id="c", zone="stack")
        spell = StackItem("s", "R", "spell_copy", "B", "Copy", card_object_id="c", x_value=3)
        other = StackItem("a", "Q", "activated_ability", "C", "Other", source_object_id="c", x_value=4)
        state = NS(stack=[other, spell], cards={"c": card})
        face = {"mana_cost": "{X}{G}"}
        host = NS(state=state, _effective_card_data=lambda card: face)
        effect = dict(op="counter_unless_pay", schema_version=3, stack="$target.0",
                      player="$target.current_controller.0",
                      cost={**dict.fromkeys(MANA_PAYMENT_KEYS, 0), "GENERIC": TARGET_SPELL_TAX_MANA_VALUE})
        refs = {"$target.0": "R", "$target.current_controller.0": "B"}

        def tax():
            return bind_stack_controller_quantity_payment(host, effect, resolve=refs.__getitem__)

        def entry():
            return dynamic_entry_counter_amount(host, card=card, destination_controller="B",
                amount_spec=DynamicEntryCounterAmountSpec("cast_x", "multiply"))

        self.assertEqual(4, referenced_cost_x(host, ref="Q", stack_id="a"))
        self.assertEqual(3, entry())
        self.assertEqual(4, tax()["cost"]["GENERIC"])
        self.assertEqual(3, _ReferencedManaCost.read(host, card, spell=spell).ordinary_payment()["GENERIC"])
        for extra in (StackItem("z", "Z", "spell", "D", "Alias", card_object_id="c", x_value=1),
                      StackItem("s", "Z", "activated_ability", "D", "Alias", source_object_id="c")):
            state.stack.append(extra)
            before = deepcopy(state)
            with self.assertRaises(ValueError):
                tax()
            with self.assertRaises(EntryCounterError):
                entry()
            self.assertEqual(before, state)
            state.stack.pop()
        state.stack.reverse()
        self.assertEqual(4, tax()["cost"]["GENERIC"])
        card.zone = "hand"
        self.assertEqual(0, entry())
        self.assertEqual(0, _ReferencedManaCost.read(host, card).ordinary_payment()["GENERIC"])
        face["mana_cost"] = None
        with self.assertRaises(ValueError):
            _ReferencedManaCost.read(host, card).ordinary_payment()
        face["mana_cost"] = "{0}"
        self.assertEqual(0, sum(_ReferencedManaCost.read(host, card).ordinary_payment().values()))
