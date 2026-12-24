import json
import unittest
from types import SimpleNamespace as NS

from quorune.declared_cast_cost_model import DeclaredCastCostFacts, DeclaredCastCostKind
from quorune.entry_counter_model import DynamicEntryCounterAmountSpec, DynamicEntryCounterValueSource as Source
from quorune.entry_counters import dynamic_entry_counter_amount, EntryCounterError
from quorune.model import CardInstance
from quorune.spell_mana_counts import SpellManaSpentCounts
from quorune.zone_object_state import mark_resolving_cast_facts, reset_card_after_zone_change


class EntryTests(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance("o", "r", "oracle", "Example", "A", "A", "stack", zone_timestamp=1)
        self.item = NS(kind="spell", card_object_id="o", controller="A", x_value=3,
                       context={"cast_origin": "hand", "mana_spent_total": 4},
                       mana_spent_counts=SpellManaSpentCounts.from_payment(self.card, {"W": 2, "B": 1, "C": 1}))
        self.host = NS(state=NS(stack=[self.item]))

    def amount(self, source):
        return dynamic_entry_counter_amount(
            self.host, card=self.card, destination_controller="A",
            amount_spec=DynamicEntryCounterAmountSpec(source, "multiply"))

    def test_repair280_entry_EntryTests_payment(self):
        self.item.mana_spent_counts = SpellManaSpentCounts.from_dict(
            json.loads(json.dumps(self.item.mana_spent_counts.to_dict())))
        self.assertEqual(self.amount(Source.MANA_COLORS_SPENT), 2)
        self.assertEqual(self.amount(Source.MANA_WAS_SPENT), 1)
        self.item.context["mana_spent_total"] = 0
        with self.assertRaises(EntryCounterError):
            self.amount(Source.MANA_WAS_SPENT)
        with self.assertRaises(ValueError):
            mark_resolving_cast_facts(self.card, self.item)
        self.assertEqual(self.card.annotations, {})
        self.item.context["mana_spent_total"] = 4
        self.card.zone_change_counter += 1
        with self.assertRaises(EntryCounterError):
            self.amount(Source.MANA_COLORS_SPENT)

    def test_copy_and_return(self):
        self.assertEqual(self.amount(Source.CAST_X), 3)
        self.item.kind = "spell_copy"
        self.item.mana_spent_counts = None
        self.assertEqual(self.amount(Source.CAST_X), 3)
        self.assertEqual(self.amount(Source.MANA_WAS_SPENT), 0)
        self.item.kind = "spell"
        self.card.zone = "exile"
        for source in (Source.CAST_X, Source.CAST_FROM_HAND, Source.MANA_WAS_SPENT):
            self.assertEqual(self.amount(source), 0)

    def test_repair280_entry_EntryTests_slots(self):
        self.item.context["declared_cast_costs"] = {
            "schema_version": 1, "choices": [
                dict(kind="bargain", instance_id="A", chosen=False),
                dict(kind="bargain", instance_id="B", chosen=True)]}
        self.item.context["mana_spent_total"] = 0
        self.item.mana_spent_counts = SpellManaSpentCounts.from_payment(self.card, {})
        mark_resolving_cast_facts(self.card, self.item)
        reset_card_after_zone_change(self.card, destination="battlefield", stack_to_battlefield=True)
        self.card.zone = "battlefield"
        facts = DeclaredCastCostFacts.from_dict(json.loads(json.dumps(self.card.annotations["declared_cast_costs"])))
        self.assertFalse(facts.chosen(DeclaredCastCostKind.BARGAIN, "A"))
        self.assertTrue(facts.chosen(DeclaredCastCostKind.BARGAIN, "B"))
        reset_card_after_zone_change(self.card, destination="exile", stack_to_battlefield=False)
        self.assertNotIn("declared_cast_costs", self.card.annotations)
