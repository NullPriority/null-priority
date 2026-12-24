import unittest
from dataclasses import replace
from hashlib import sha256
from random import Random

from quorune.carddb import PrintingReference
from quorune.rules.attractions import (
    AttractionDeckSpec, AttractionPrinting, partition_attractions, prepare_attractions,
)
from test_attraction_decks import printing
from test_qualified_zone_event_queries import query_record


def catalog(name="Ride 0", **raw):
    record = replace(query_record(""), name=name, oracle_id="oracle-0",
                     type_line="Artifact — Attraction",
                     raw={"id": "different", "oracle_id": "oracle-0", **raw})
    ref = PrintingReference("different", "oracle-0", sha256(b"source").hexdigest())
    return AttractionPrinting(record, ref, b"source", back="Astrotorium", column="text-right",
                              circled=(1, 2, 3, 4, 5, 6), white=frozenset({1, 6}),
                              bright=frozenset({1, 2, 6}))


class AttractionValidationTests(unittest.TestCase):
    def test_catalog_lights(self):
        self.assertEqual(catalog(attraction_lights=[6, 1]).lights, {1, 6})
        for lights in ([True, 6], [1, 6, 6], [2, 6], None, [[], 6]):
            with self.subTest(lights=lights), self.assertRaises(ValueError):
                catalog(attraction_lights=lights)
        with self.assertRaises(ValueError):
            catalog(type_line="Artifact — Equipment")

    def test_main_partition(self):
        ordinary = replace(query_record(""), raw={"attraction_lights": None})
        self.assertEqual(partition_attractions("A", "limited", (ordinary,)), ((ordinary,), None))
        for raw in ({"type_line": "Artifact — Attraction"}, {"attraction_lights": [1, 6]}):
            with self.assertRaises(ValueError):
                partition_attractions("A", "limited", (ordinary, replace(ordinary, raw=raw)))

    def test_constructed_alias(self):
        cards = tuple(printing(i) for i in range(10))
        spec = AttractionDeckSpec("A", "constructed", cards)
        spec.validate(None)
        with self.assertRaisesRegex(ValueError, "Oracle"):
            replace(spec, entries=cards + (catalog("Disguised"),)).validate(None)

    def test_limited_pool_conflict(self):
        cards = (printing(0),) * 3
        spec = AttractionDeckSpec("A", "limited", cards)
        spec.validate(cards + (catalog(),))
        pool = cards + (printing(0, white=frozenset({6})),)
        with self.assertRaisesRegex(ValueError, "conflicting"):
            spec.validate(pool)
        rng = Random(718)
        before = rng.getstate()
        with self.assertRaisesRegex(ValueError, "conflicting"):
            prepare_attractions(players=("A", "B"), decks=(spec,), pools={"A": cards, "B": pool},
                                main_ids=frozenset(), opponents={}, actions=(), rng=rng)
        self.assertEqual(before, rng.getstate())
