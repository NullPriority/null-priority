import unittest
from dataclasses import replace
from types import SimpleNamespace

from quorune.carddb import CardRecord
from quorune.commander_pairing import validated_commander_counts
from quorune.deck import CommanderColorDeclaration, DeckDefinition, DeckEntry, DeckLoader
from quorune.designated_construction import IdentitySnapshot


class DeclarationTests(unittest.TestCase):
    def setUp(self):
        self.card = CardRecord(
            oracle_id="leader", name="Leader", mana_cost="{2}", mana_value=2,
            type_line="Legendary Artifact Creature - Golem",
            oracle_text="If Leader is your commander, choose a color before the game begins.",
            power="2", toughness="2", loyalty=None, defense=None, colors=(), color_identity=(),
            keywords=(), produced_mana=(), layout="normal", released_at="2020-01-01",
            legalities={"commander": "legal"}, faces=(), raw={},
        )
        self.db = SimpleNamespace(lookup=lambda name: self.card)
        binding = IdentitySnapshot.declare(self.card, "commander:A:1", "U")
        self.deck = DeckDefinition("Deck", [DeckEntry("Leader", board="commander")], ["Leader"],
                                   color_declaration=CommanderColorDeclaration(binding, "U"))

    def test_registration_round_trip(self):
        wire = self.deck.to_dict()
        restored = DeckDefinition.from_dict(wire)
        self.assertEqual(restored.to_dict(), wire)
        issues = DeckLoader(self.db).validate_commander_deck(restored, expected_size=1, check_legality=False)
        self.assertTrue(any("unsupported pregame" in issue for issue in issues))
        with self.assertRaisesRegex(ValueError, "unsupported pregame"):
            validated_commander_counts(self.db, None, restored, registration_seat="A")
        with self.assertRaisesRegex(ValueError, "Mismatched"):
            validated_commander_counts(self.db, None, restored, registration_seat="B")

    def test_stale_or_unlicensed(self):
        self.card = replace(self.card, mana_cost="{R}")
        with self.assertRaisesRegex(ValueError, "Stale"):
            validated_commander_counts(self.db, None, self.deck)
        self.card = replace(self.card, oracle_text="", raw={"commander_color": "U"})
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            validated_commander_counts(self.db, None, self.deck)

    def test_invalid_reveal(self):
        for patch in ({"revealed": "G"}, {"chosen": "C"}, {"printed": "U"}, {"extra": True}):
            wire = self.deck.to_dict()
            wire["color_declaration"].update(patch)
            with self.assertRaises(ValueError):
                DeckDefinition.from_dict(wire)
