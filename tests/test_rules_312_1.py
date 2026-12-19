"""CR 312.1 through the physical-copy catalog and per-seat setup boundary."""
import json
import random
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from quorune.carddb import CardDatabase, build_card_database
from quorune.rules.variant_setup import PlanarCopy, PlanarDeck, prepare_planar_decks
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup


_DIE = ("chaos", "planeswalker") + ("blank",) * 4


def _oid(number):
    return f"00000000-0000-4000-8000-{number:012d}"


def _deck(owner):
    return PlanarDeck(owner, tuple(
        PlanarCopy(f"{owner}-private-{index}", _oid(index)) for index in range(10)
    ))


def _last_copy(deck, number):
    return replace(deck, cards=deck.cards[:-1] + (
        replace(deck.cards[-1], oracle_id=_oid(number)),
    ))


class PhenomenonSetupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        root = Path(directory.name)
        cards = root / "oracle.jsonl"
        rulings = root / "rulings.jsonl"
        rows = [
            ("Private event A", "planar", "Phenomenon"),
            ("Private event B", "planar", "Phenomenon"),
            *((f"Private site {index}", "planar", "Plane — New Earth") for index in range(2, 10)),
            ("Private event C", "planar", "Phenomenon"),
            ("Private event A", "normal", "Phenomenon"),
            ("Private token", "token", "Phenomenon"),
            ("Private walker", "planar", "Planeswalker — Test"),
            ("Private impostor", "planar", "Creature — Phenomenon"),
            ("Private hybrid", "planar", "Plane Phenomenon"),
            ("Private subtype", "planar", "Phenomenon — New Earth"),
            ("PRIVATE EVENT A", "planar", "Plane — New Earth"),
            ("Private event A", "normal", "Instant"),
        ]
        cards.write_text("".join(
            json.dumps(dict(oracle_id=_oid(index), name=name, layout=layout, type_line=line)) + "\n"
            for index, (name, layout, line) in enumerate(rows)
        ), encoding="utf-8")
        rulings.write_text("", encoding="utf-8")
        catalog = root / "cards.sqlite3"
        build_card_database(cards, rulings, catalog)
        cls.database = CardDatabase(catalog)
        cls.addClassCleanup(cls.database.close)

    def test_phenomena_resolve_by_identity_and_replay_privately(self):
        for owners in ("AB", "ABCD"):
            with self.subTest(owners=owners):
                decks = tuple(_deck(owner) for owner in owners)
                plan = prepare_planar_decks(
                    self.database, Profile.PLANECHASE, decks, die=_DIE, seed=3121,
                )
                replay = prepare_planar_decks(
                    self.database, Profile.PLANECHASE, tuple(_deck(owner) for owner in owners),
                    die=_DIE, seed=3121,
                )
                self.assertEqual(plan, replay)
                self.assertIs(plan.profile, Profile.PLANECHASE)
                self.assertEqual(tuple(zone.owner for zone in plan.command), tuple(owners))
                for zone in plan.command:
                    self.assertFalse(zone.placed)
                    self.assertTrue(all(card.nontraditional for card in zone.deck))
                    self.assertCountEqual(
                        (card.uid for card in zone.deck),
                        (copy.uid for copy in _deck(zone.owner).cards),
                    )
                    self.assertCountEqual(
                        [(card.uid, card.english_name) for card in zone.deck
                         if card.kind is Kind.PHENOMENON],
                        [(f"{zone.owner}-private-0", "Private event A"),
                         (f"{zone.owner}-private-1", "Private event B")],
                    )
                    self.assertEqual(sum(card.kind is Kind.PLANE for card in zone.deck), 8)
                for viewer in (None, *owners):
                    view = plan.view(viewer)
                    self.assertEqual(view, replay.view(viewer))
                    self.assertEqual(view["command"], tuple(
                        dict(owner=name, placed=(), deck_size=10,
                             sideboard=() if name == viewer else None)
                        for name in owners
                    ))
                    self.assertNotIn("private", repr(view).casefold())
                    self.assertNotIn(_oid(0), repr(view))

    def test_commander_and_unknown_profiles_reject_before_catalog_access(self):
        decks = (_deck("A"), _deck("B"))
        with patch.object(self.database, "by_oracle_id") as lookup:
            for profile in (*Profile, "planechase", None):
                if profile is Profile.PLANECHASE:
                    continue
                with self.subTest(profile=profile), self.assertRaisesRegex(
                    ValueError, "require Planechase"
                ):
                    prepare_planar_decks(self.database, profile, decks, die=(), seed=19)
            lookup.assert_not_called()

    def test_mismatched_printings_and_missing_identity_never_shuffle(self):
        decks = tuple(_deck(owner) for owner in "ABCD")
        original_rng = random.getstate()
        with patch("quorune.variant_setup.Random") as rng:
            for number in (11, 12, 13, 14, 15, 16, 18, 99):
                # Replace an existing phenomenon so neither duplicate names
                # nor an excess phenomenon could explain rejection.
                last = decks[-1]
                edited = replace(last, cards=(
                    replace(last.cards[0], oracle_id=_oid(number)), *last.cards[1:],
                ))
                with self.subTest(number=number), self.assertRaises(ValueError) as error:
                    prepare_planar_decks(
                        self.database, Profile.PLANECHASE, decks[:-1] + (edited,),
                        die=_DIE, seed=11,
                    )
                self.assertNotIn("private", str(error.exception).casefold())
                self.assertNotIn(_oid(number), str(error.exception))
            rng.assert_not_called()
        self.assertEqual(random.getstate(), original_rng)
        self.assertFalse(self.database.connection.in_transaction)

    def test_catalog_feeds_canonical_deck_limits_atomically(self):
        decks = tuple(_deck(owner) for owner in "ABCD")
        before = prepare_planar_decks(
            self.database, Profile.PLANECHASE, decks, die=_DIE, seed=301,
        )
        last = decks[-1]
        reused = replace(last, cards=last.cards[:-1] + (decks[0].cards[-1],))
        with patch("quorune.variant_setup.Random") as rng:
            for invalid, reason in (
                (_last_copy(last, 10), "Too many phenomena"),
                (_last_copy(last, 17), "Duplicate English name"),
                (reused, "reused physical card"),
                (replace(last, cards=last.cards[:-1]), "Insufficient or invalid planar cards"),
            ):
                with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                    prepare_planar_decks(
                        self.database, Profile.PLANECHASE, decks[:-1] + (invalid,),
                        die=_DIE, seed=301,
                    )
            rng.assert_not_called()
        self.assertEqual(decks, tuple(_deck(owner) for owner in "ABCD"))
        self.assertEqual(before, prepare_planar_decks(
            self.database, Profile.PLANECHASE, decks, die=_DIE, seed=301,
        ))

    def test_pre_resolved_phenomenon_cannot_bypass_profile_or_sideboard(self):
        with self.assertRaisesRegex(ValueError, "Incompatible card format"):
            Card("p", "Private event", Kind.PHENOMENON, nontraditional=False)
        phenomenon = Card("p", "Private event", Kind.PHENOMENON, nontraditional=True)
        with patch("quorune.variant_setup.Random") as rng:
            with self.assertRaisesRegex(ValueError, "Supplement unavailable"):
                VariantSetup.resolve(
                    Profile.COMMANDER, (Seat("A"), Seat("B", supplement=(phenomenon,))), 19,
                )
            with self.assertRaisesRegex(ValueError, "Invalid sideboard"):
                VariantSetup.resolve(
                    Profile.LIMITED, (Seat("A"), Seat("B", sideboard=(phenomenon,))), 19,
                )
            rng.assert_not_called()
