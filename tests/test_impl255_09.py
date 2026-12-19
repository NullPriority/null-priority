"""Adverse controls for private catalog submissions (CR 702.106a, b, f)."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.hidden_agenda import ConspiracyAgenda, SecretNameCommitment
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup


class _Catalog:
    def __init__(self, keywords):
        self.keywords = keywords
        self.lookups = []

    def lookup(self, name, *, fuzzy, nameable_only=False):
        self.lookups.append((name, fuzzy, nameable_only))
        if name == "Secret Plan":
            return SimpleNamespace(name=name, type_line="Conspiracy", keywords=self.keywords)
        if name.casefold() in {"fire", "ice"}:
            return SimpleNamespace(faces=(
                {"name": "Fire", "type_line": "Instant"},
                {"name": "Ice", "type_line": "Instant"},
            ))
        if name.casefold() == "forest":
            return SimpleNamespace(name="Forest", type_line="Basic Land — Forest", faces=())
        raise KeyError(name)


class AgendaCatalogTests(unittest.TestCase):
    def setUp(self):
        self.card = Card("secret", "Secret Plan", Kind.CONSPIRACY, hidden_agenda=True)
        self.setup = VariantSetup.resolve(Profile.LIMITED, (
            Seat("A", sideboard=(self.card,), selected=(self.card.uid,)), Seat("B"),
        ), 83)
        self.database = _Catalog(("Double agenda",))

    def choose(self, submitted, actor="A"):
        return SecretNameCommitment.choose(
            self.database, card=self.card, incarnation="secret@1", ability="effect",
            owner="A", actor=actor, submitted=submitted,
        )

    def test_authenticated_owner_and_two_canonical_faces(self):
        with self.assertRaises(ValueError):
            self.choose(("Fire", "Ice"), actor="B")
        self.assertEqual(self.database.lookups, [])
        note = self.choose(("fire", "ICE"))
        self.assertEqual(self.database.lookups, [
            ("Secret Plan", False, False), ("fire", False, True), ("ICE", False, True),
        ])
        plan = ConspiracyAgenda.seal(self.setup, (note,))
        self.assertIsNone(plan.view("B")["agendas"][0]["names"])
        self.assertEqual(plan.view("A")["agendas"][0]["names"], ("Fire", "Ice"))
        flipped = plan.reveal("A", "A", "secret", "secret@1")
        self.assertEqual(flipped.linked_names("secret", "secret@1", "effect"), ("Fire", "Ice"))
        self.assertEqual(flipped.view()["agendas"][0]["names"], ("Fire", "Ice"))

    def test_rejected_pair_does_not_seal_a_partial_choice(self):
        before = self.setup.view()
        for submitted in (
            (), ("Fire",), ("Fire", "fire"), ("Forest", "FOREST"), ("Fire", "Unknown"),
            ("Forest", "Fire // Ice"), ("Fire", "Ice", "Forest"), ["Fire", "Ice"],
        ):
            with self.assertRaisesRegex(ValueError, "^Invalid agenda submission$"):
                self.choose(submitted)
            self.assertEqual(self.setup.view(), before)
        retry = ConspiracyAgenda.seal(self.setup, (self.choose(("Forest", "Ice")),))
        self.assertEqual(retry.view("A")["agendas"][0]["names"], ("Forest", "Ice"))
        self.assertEqual(retry.view()["agenda_history"], ())

    def test_keyword_controls_arity_and_physical_binding(self):
        for keywords in ((), ("Hidden agenda", "Double agenda"), ("Flying",)):
            self.database.keywords = keywords
            with self.assertRaises(ValueError):
                self.choose(("Forest",))
        self.database.keywords = ("Hidden agenda",)
        with self.assertRaises(ValueError):
            self.choose(("Fire", "Ice"))
        note = self.choose(("forest",))
        plan = ConspiracyAgenda.seal(self.setup, (note,))
        self.assertEqual(plan.view("A")["agendas"][0]["names"], ("Forest",))
        forged = replace(self.card, english_name="Another Plan")
        other = VariantSetup.resolve(Profile.LIMITED, (
            Seat("A", sideboard=(forged,), selected=(forged.uid,)), Seat("B"),
        ), 83)
        with self.assertRaises(ValueError):
            ConspiracyAgenda.seal(other, (note,))

    def test_trusted_inputs_still_require_distinct_immutable_choices(self):
        for names, double in (
            (("Forest", "forest"), True), (("A’s Plan", "A's Plan"), True),
            (("Origin of Spider-Man", "A Most Helpful Weaver"), True),
            (("Forest",), True), (("Forest", "Fire"), False),
            (("Fire // Ice",), False), ((" Forest",), False),
            (["Forest"], False), (("Forest",), 0), ((None,), False),
        ):
            with self.assertRaisesRegex(ValueError, "^Invalid secret choice$"):
                SecretNameCommitment("secret", "secret@1", "effect", "A", names, double)
