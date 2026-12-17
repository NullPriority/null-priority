from dataclasses import replace
from hashlib import sha256
from random import Random
import unittest

from quorune.carddb import PrintingReference
from quorune.deck import CommanderDeckConstraints
from quorune.rules.attractions import (
    AttractionDeckSpec, AttractionPrinting, OpponentAction, partition_attractions, prepare_attractions,
)
from test_qualified_zone_event_queries import query_record


def printing(index, variant="a", **changes):
    oracle = f"oracle-{index}"
    identity = f"printing-{index}-{variant}"
    source = identity.encode()
    record = replace(query_record(""), name=f"Ride {index}", oracle_id=oracle,
                     raw={"id": identity, "oracle_id": oracle}, type_line="Artifact — Attraction")
    ref = PrintingReference(identity, oracle, sha256(source).hexdigest())
    facts = dict(back="Astrotorium", column="text-right", circled=(1, 2, 3, 4, 5, 6),
                 white=frozenset({2 if variant == "a" else 3, 4, 6}), bright=frozenset({2, 3, 6}))
    return AttractionPrinting(record, ref, source, **{**facts, **changes})


class AttractionSetupTests(unittest.TestCase):
    def setUp(self):
        self.cards = tuple(printing(i) for i in range(10))
        self.first = AttractionDeckSpec("A", "constructed", self.cards)
        self.second = replace(self.first, owner="C", entries=self.cards[::-1])
        self.rng = Random(718)

    def prepare(self, *decks, **changes):
        args = dict(players=tuple("ABCD"), decks=decks, pools={}, main_ids=frozenset(),
                    opponents={"A": frozenset("BC"), "C": frozenset("AD")},
                    actions=(), rng=self.rng)
        return prepare_attractions(**{**args, **changes})

    def reject(self, *decks, **changes):
        before = self.rng.getstate()
        with self.assertRaises(ValueError):
            self.prepare(*decks, **changes)
        self.assertEqual(before, self.rng.getstate())

    def test_printing_specific_light_intersection(self):
        a, b = printing(0), printing(0, "b")
        self.assertEqual(a.english_name, b.english_name)
        self.assertEqual(a.lights, {2, 6})
        self.assertEqual(b.lights, {3, 6})
        for changes in (dict(back="Magic"), dict(column="text-left"), dict(circled=(1, 2, 3)),
                        dict(white=frozenset({True})), dict(bright=frozenset({1}))):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                printing(0, **changes)

    def test_constructed_checks_all_owners_before_shuffle(self):
        self.assertEqual(len(self.prepare(self.first)[0].cards), 10)
        self.reject(self.first, replace(self.second, entries=self.cards[:9]))
        self.reject(replace(self.first, entries=self.cards + (printing(0, "b"),)))
        self.reject(self.first, self.first)
        self.reject(self.first, main_ids=frozenset({self.cards[0].reference.printing_id}))
        self.reject(replace(self.first, mode="unknown"))
        self.reject(self.first, actions=(OpponentAction("A", "A", 1),))
        self.reject(self.first, actions=(OpponentAction("D", "A", 1),))
        self.reject(self.first, actions=(OpponentAction("B", "A", 10),))

    def test_supplement_cannot_fill_a_short_main_list(self):
        constraints = CommanderDeckConstraints(frozenset({"W"}))
        base = (query_record(""),) * 91
        main, supplement = partition_attractions("A", "constructed", base + self.cards[:9])
        self.assertEqual(main, base)
        self.assertFalse(constraints.permits_size(len(main)))
        self.reject(supplement)
        main, supplement = partition_attractions("A", "constructed", self.cards + base + base[:9])
        self.assertTrue(constraints.permits_size(len(main)))
        self.assertEqual(supplement, self.first)
        self.assertEqual(partition_attractions("B", "constructed", base), (base, None))
        raw = replace(base[0], type_line="Artifact — Attraction")
        with self.assertRaisesRegex(ValueError, "Unverified"):
            partition_attractions("A", "constructed", base + (raw,))

    def test_limited_counts_owned_printings(self):
        copies = (printing(1),) * 3
        spec = AttractionDeckSpec("B", "limited", copies)
        self.assertEqual(self.prepare(spec, pools={"B": copies})[0].cards, copies)
        self.reject(replace(spec, entries=copies[:2]), pools={"B": copies})
        self.reject(spec, pools={"A": copies})
        self.reject(spec, pools={"B": copies[:2] + (printing(1, "b"),)})

    def test_printing_conflicts_and_mixed_formats_rollback(self):
        alternate = printing(0, white=frozenset({6}))
        conflicting = replace(self.second, entries=self.cards[1:] + (alternate,))
        self.reject(self.first, conflicting)
        copies = (self.cards[0],) * 3
        limited = AttractionDeckSpec("C", "limited", copies)
        self.reject(self.first, limited, pools={"C": copies})
        self.reject(limited, pools={"C": copies, "A": (alternate,)})
        self.reject(self.first, actions=(OpponentAction("B", "A"), OpponentAction("B", "A", 1)))
        self.reject(self.first, actions=(OpponentAction("B", "C"),))

    def test_two_private_piles_cut_shuffle_and_replay(self):
        before = self.rng.getstate()
        self.assertEqual(self.prepare(), ())
        self.assertEqual(self.rng.getstate(), before)
        actions = (OpponentAction("B", "A", 3), OpponentAction("D", "C"))
        a, c = self.prepare(self.second, self.first, actions=actions)
        expected = Random(718)
        left, right = list(self.cards), list(reversed(self.cards))
        expected.shuffle(left)
        expected.shuffle(right)
        expected.shuffle(right)
        self.assertEqual(a.cards, tuple(left[-3:] + left[:-3]))
        self.assertEqual(c.cards, tuple(right))
        for owner, pile in zip("AC", (a, c)):
            self.assertEqual(pile.public_view(), dict(owner=owner, zone="command",
                                                      face_down=True, count=10))
            self.assertNotIn("Ride", repr(pile))
        self.rng.setstate(before)
        self.assertEqual((a, c), self.prepare(self.first, self.second, actions=actions))
        self.assertEqual(self.rng.getstate(), expected.getstate())
