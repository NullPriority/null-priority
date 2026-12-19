from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.draft import DraftRegistration
from quorune.face_down_characteristics_model import (
    FACE_DOWN_DEPARTURE_REVEAL_VERSION,
    reveal_face_down_results,
)
from quorune.token_creation import _prohibited_token_types
from quorune.variant_setup import Card, Kind


class WaveB2nTailSweepATests(unittest.TestCase):
    def test_draft_rematch_rejects_duplicate_conspiracy_reserve_slots(self):
        conspiracy = Card("con1", "Power Play", Kind.CONSPIRACY)
        basic = Card("b1", "Plains", Kind.ORDINARY)
        pool = SimpleNamespace(cards=(basic, conspiracy))
        board = SimpleNamespace(pool=pool, sides=((1,),))
        setup = SimpleNamespace(roster=(("A",),), boards=(board,))
        registration = DraftRegistration((("A", (basic, conspiracy)),), (pool,), ())

        with self.assertRaisesRegex(ValueError, "Expected conspiracy reserve slots"):
            registration.rematch(setup, {"A": (0, 0)}, seed=42)

        with patch("quorune.conspiracies.ConspiracyPlacement.place") as place:
            place.return_value = SimpleNamespace(setup="ok")
            result = registration.rematch(setup, {"A": (0,)}, seed=42)
            self.assertEqual("ok", result)
            place.assert_called_once()

    def test_reveal_face_down_results_rejects_mapping_and_bytearray(self):
        state = SimpleNamespace(
            face_down_departure_reveal_version=FACE_DOWN_DEPARTURE_REVEAL_VERSION,
            game_over=False,
            players={"A": None, "B": None},
            cards={},
        )
        host = SimpleNamespace(state=state)
        for bad in ({"A": True}, bytearray(b"A"), "A", b"A"):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, "collection of seats"):
                    reveal_face_down_results(host, departing=bad)

    def test_prohibited_token_types_enforces_cr_110_4_and_110_4b(self):
        # Instants / sorceries cannot be tokens or permanent spells even with Kindred or Creature.
        for types in (
            {"instant"},
            {"sorcery"},
            {"instant", "kindred"},
            {"sorcery", "creature"},
        ):
            with self.subTest(types=types):
                self.assertTrue(_prohibited_token_types(types, spell=False))
                self.assertTrue(_prohibited_token_types(types, spell=True))
        # Land can be a token model, but land alone cannot be a permanent spell (CR 110.4b).
        self.assertFalse(_prohibited_token_types({"land"}, spell=False))
        self.assertTrue(_prohibited_token_types({"land"}, spell=True))
        # Artifact land is a permanent spell.
        self.assertFalse(_prohibited_token_types({"artifact", "land"}, spell=True))
        # Ordinary creature / artifact / enchantment allowed in both paths.
        for types in ({"creature"}, {"artifact"}, {"enchantment"}, {"planeswalker"}, {"battle"}):
            with self.subTest(ok=types):
                self.assertFalse(_prohibited_token_types(types, spell=False))
                self.assertFalse(_prohibited_token_types(types, spell=True))
        # Unspecified custom model differs from explicit spell type.
        self.assertFalse(_prohibited_token_types(set(), spell=False))
        self.assertTrue(_prohibited_token_types(set(), spell=True))
