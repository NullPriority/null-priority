"""Temporary pile membership (November CR 700.3a-d)."""

import unittest
from dataclasses import replace
from itertools import product

from quorune.public_library_piles_model import (
    DISTINCT_SEARCHED_PILE_VERSION,
    PublicLibraryPileState,
    RevealedPileCard,
    SearchedLibraryPileState,
    ZonePileSnapshot,
)
from quorune.rules.library_selection import LibrarySelectionObjectIdentity


class TemporaryPileTests(unittest.TestCase):
    def setUp(self):
        self.cards = tuple(
            RevealedPileCard(LibrarySelectionObjectIdentity(str(i), f"logical{i}", f"{i}@2"), "Island")
            for i in range(5)
        )
        self.state = PublicLibraryPileState("A", "spell", "divide", self.cards, "divide", "B")

    def test_all_five_card_splits_round_trip_without_changing_identities(self):
        for assignment in product(("first", "second"), repeat=5):
            with self.subTest(assignment=assignment):
                expected = {
                    key: tuple(card.identity.ref for card, side in zip(self.cards, assignment) if side == key)
                    for key in ("first", "second")
                }
                submitted = {key: list(reversed(group)) for key, group in expected.items()}
                groups = self.state.split(submitted)
                choice = replace(self.state, groups=groups, stage="choose_pile")
                self.assertEqual(expected, choice.to_dict()["groups"])
                self.assertEqual(choice, PublicLibraryPileState.from_dict(choice.to_dict()))
                self.assertEqual(choice, PublicLibraryPileState.from_dict(dict(choice.to_dict(), groups=submitted)))
                for card, original in zip(choice.looked, self.cards, strict=True):
                    self.assertIs(card, original)
                for key, other in (("first", "second"), ("second", "first")):
                    result = replace(choice, chosen=key, stage="commit")
                    self.assertEqual(expected[key], result.hand_refs())
                    self.assertEqual(expected[other], result.graveyard_refs())

    def test_missing_pile_omission_duplicate_and_stale_ref_fail_live_and_saved(self):
        refs = self.state.refs
        original = self.state.to_dict()
        for payload in (
            {"first": refs}, {"second": refs},
            {"first": refs, "second": None},
            {"first": refs[1:], "second": []},
            {"first": refs[:2], "second": refs[1:]},
            {"first": refs[:1] * 2, "second": refs[2:]},
            {"first": ["0@1"], "second": refs[1:]},
            {"first": ["second"], "second": refs[1:]},
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    self.state.split(payload)
                with self.assertRaises(ValueError):
                    PublicLibraryPileState.from_dict(dict(original, stage="choose_pile", groups=payload))
                self.assertEqual(original, self.state.to_dict())

    def test_graveyard_indices_survive_interleaving_and_reverse_submission(self):
        graveyard = ["unaffected", "a", "b", "middle", "c", "d", "tail"]
        before = dict(enumerate(graveyard))
        affected = tuple(graveyard[i] for i in (1, 2, 4, 5))
        snapshot = ZonePileSnapshot(tuple(graveyard))
        view = snapshot.split({"first": ["d", "a"], "second": ["c", "b"]}, affected=affected[::-1])
        self.assertEqual(("a", "d"), view.top_top_first)
        self.assertEqual(("b", "c"), view.destination_refs)
        self.assertEqual(affected, view.looked_top_first)
        with self.assertRaises(ValueError):
            snapshot.split({"first": ["middle", "d"], "second": ["c", "b"]}, affected=affected)
        with self.assertRaises(ValueError):
            snapshot.split({"first": ["gone"], "second": []}, affected=("gone",))
        with self.assertRaises(ValueError):
            snapshot.require_current(["middle", "a", "b", "unaffected", "c", "d", "tail"])
        del view  # Cancelling a choice discards the projection.
        snapshot.require_current(graveyard)
        self.assertEqual(before, dict(enumerate(snapshot.refs)))
        self.assertEqual(before, dict(enumerate(graveyard)))

    def test_searched_routes_validate_membership_and_retain_recorded_order(self):
        single = SearchedLibraryPileState("A", "spell", "search", "B", self.cards[:3], "choose_card", "B")
        pair = replace(single, looked=self.cards[:4], schema_version=DISTINCT_SEARCHED_PILE_VERSION)
        for state, selected, hand, graveyard in (
            (single, ["1@2"], ("1@2",), ("0@2", "2@2")),
            (pair, ["3@2", "1@2"], ("0@2", "2@2"), ("3@2", "1@2")),
        ):
            with self.subTest(selected=selected):
                result = state.select(selected)
                self.assertEqual(hand, result.hand_refs())
                self.assertEqual(graveyard, result.graveyard_refs())
                self.assertEqual(result, SearchedLibraryPileState.from_dict(result.to_dict()))
                with self.assertRaises(ValueError):
                    result.select(selected)
                for bad in ([], selected[:-1], selected + ["2@2"], ["0@2", "0@2"], ["1@1", *selected[1:]]):
                    with self.assertRaises(ValueError):
                        state.select(bad)
                stale = ["1@1", *selected[1:]] if state.chooses_for_graveyard else "1@1"
                with self.assertRaises(ValueError):
                    SearchedLibraryPileState.from_dict(dict(result.to_dict(), chosen=stale))
                self.assertIsNone(state.chosen)
