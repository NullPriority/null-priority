import unittest
from dataclasses import replace

from quorune.characteristic_evaluation import type_parts
from quorune.model import CardInstance
from quorune.object_query import exact_numeric_characteristic, object_query_result


class NumericCounterTests(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance(
            object_id="o1", ref="C1", oracle_id="fixture", printed_name="Example",
            owner="B", controller="B", zone="graveyard", counters={"+2/+0": 2},
        )
        self.data = {"type_line": "Creature", "power": "3", "toughness": "5"}

    def query(self, card):
        return object_query_result(
            card, self.data, type_parts=type_parts(self.data["type_line"]),
            known_to_actor=True, attached_to_ref=None,
        )

    def test_graveyard_power_only_and_unrelated_counters(self):
        before = self.query(self.card)
        self.assertEqual("graveyard", before.zone)
        self.assertEqual((7, 5), (before.effective_power, before.effective_toughness))
        self.card.counters.clear()
        self.card.counters["charge"] = 12
        after = self.query(self.card)
        self.assertEqual((3, 5), (after.effective_power, after.effective_toughness))
        self.assertEqual({"+2/+0": 2}, dict(before.counters))
        self.assertEqual({"charge": 12}, dict(after.counters))

    def test_composition_is_order_independent_and_does_not_mutate_source(self):
        counts = {"+2/+0": 2, "-0/-2": 3, "charge": 7, "-1/-1": 1}
        for zone in ("graveyard", "exile", "battlefield"):
            with self.subTest(zone=zone):
                card = replace(self.card, zone=zone, counters=counts.copy())
                first = self.query(card)
                self.assertEqual((6, -2), (first.effective_power, first.effective_toughness))
                reordered = replace(card, counters=dict(reversed(list(counts.items()))))
                self.assertEqual(first, self.query(reordered))
                self.assertEqual(counts, card.counters)
                self.assertEqual({}, card.annotations)

    def test_invalid_numeric_inventory_never_returns_partial_totals(self):
        for bad in ({"+2/+0": True}, {"-1/-1": -1}, {None: 1}):
            with self.subTest(bad=bad):
                self.card.counters = {"+1/+1": 1, **bad}
                for axis in ("power", "toughness"):
                    self.assertIsNone(exact_numeric_characteristic(self.card, self.data, axis))
