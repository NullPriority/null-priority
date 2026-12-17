import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from common import ROOT  # noqa: F401
from quorune.entry_counters import (
    DynamicEntryCounterAmountSpec, EntryCounterError, dynamic_entry_counter_amount,
)
from quorune.entry_x_amount_model import (
    EntryXAmountSpec, PublicQueryAmountError, resolve_entry_x_for_occurrence,
)
from quorune.ravenous_model import ENTRY_X_FIELD
from quorune.rules.ravenous import ravenous_entry_information, resolving_ravenous_entry
from quorune.rules.stack_controller_payment_cost import (
    _ReferencedManaCost, referenced_cost_x, stack_mana_value,
)


class AmountTests(unittest.TestCase):
    def setUp(self):
        self.card = NS(object_id="a", logical_object_id="a@1", zone="stack")
        self.spell = NS(kind="spell", card_object_id="a", x_value=3, ref="R", stack_id="s")
        self.host = NS(state=NS(stack=[self.spell], cards={"a": self.card}),
                       _effective_card_data=lambda card: {"mana_cost": "{X}{G}"})

    def counters(self):
        return dynamic_entry_counter_amount(
            self.host, card=self.card, destination_controller="D",
            amount_spec=DynamicEntryCounterAmountSpec("cast_x", "multiply"))

    def test_entry_replacement_and_committed_trigger(self):
        self.assertEqual(self.counters(), 3)
        with patch("quorune.rules.ravenous.ravenous_reader_present", return_value=True):
            with resolving_ravenous_entry(self.host, self.spell):
                self.card.zone = "battlefield"
                self.card.logical_object_id = "a@2"
                info = ravenous_entry_information(self.host, self.card, NS(origin="stack"))
            self.assertEqual(0, ravenous_entry_information(self.host, self.card, NS(origin="stack"))["amount"])
        context = {ENTRY_X_FIELD: info, "event": "permanent.enter",
                   "source_logical_object_id": "a@2", "card_object_identity": "a@2"}
        spec = EntryXAmountSpec().to_dict()
        self.assertEqual(3, resolve_entry_x_for_occurrence(spec, source_object_id="a", context=context))
        self.assertEqual(0, self.counters())
        self.assertEqual(1, _ReferencedManaCost.read(self.host, self.card).mana_value())
        context["card_object_identity"] = "a@3"
        with self.assertRaises(PublicQueryAmountError):
            resolve_entry_x_for_occurrence(spec, source_object_id="a", context=context)

    def test_copy_and_rejected_coercions(self):
        self.spell.kind = "spell_copy"
        self.assertEqual(3, self.counters())
        for bad in (True, False, "2", 2.0, -1):
            self.spell.x_value = bad
            with self.assertRaises(EntryCounterError):
                self.counters()
            with self.assertRaises(ValueError):
                stack_mana_value("{X}{X}{R}", bad)
        self.assertEqual(5, stack_mana_value("{X}{X}{R}", 2))
        self.assertEqual(1, stack_mana_value("{R}", None))
        with self.assertRaises(ValueError):
            stack_mana_value("{X}", None)

    def test_activation_identity_and_colored_spell_price(self):
        activation = NS(kind="activated_ability", x_value=4, stack_id="q", ref="Q")
        self.host.state.stack.append(activation)
        self.assertEqual(4, referenced_cost_x(self.host, ref="Q", stack_id="q"))
        price = _ReferencedManaCost.read(self.host, self.card, spell=self.spell).ordinary_payment()
        self.assertEqual((3, 1), (price["GENERIC"], price["G"]))
        activation.ref = "R"
        with self.assertRaises(ValueError):
            _ReferencedManaCost.read(self.host, self.card, spell=self.spell)
