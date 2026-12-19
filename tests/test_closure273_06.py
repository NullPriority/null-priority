import unittest
from dataclasses import replace

from quorune.carddb import CardRecord
from quorune.commander_pairing import BrawlConstruction, validated_commander_counts
from quorune.deck import DeckDefinition, DeckEntry, DeckLoader


class ConstructionBoundary(unittest.TestCase):
    def setUp(self):
        self.lead = CardRecord(
            oracle_id="lead", name="Lead", mana_cost="", mana_value=0,
            type_line="Legendary Creature", oracle_text="", power="1",
            toughness="1", loyalty=None, defense=None, colors=(), color_identity=(),
            keywords=(), produced_mana=(), layout="normal", released_at="",
            legalities={"standard": "legal", "commander": "legal"}, faces=(), raw={},
        )
        self.land = replace(self.lead, name="Island", oracle_id="island",
                            type_line="Basic Land — Island", produced_mana=("U",))
        self.deck = DeckDefinition("Review", [
            DeckEntry("Lead", board="commander"), DeckEntry("Island", 59),
        ], [])

    def lookup(self, name, **kwargs):
        return self.lead if name == "Lead" else self.land

    def test_nontraditional_faces(self):
        for line in ("Scheme", "Ongoing Scheme", "Vanguard", "Dungeon"):
            with self.subTest(line=line):
                self.land = replace(self.land, faces=({"type_line": line},))
                with self.assertRaisesRegex(ValueError, "nontraditional"):
                    validated_commander_counts(self, None, self.deck)
                self.assertTrue(any(issue["code"] == "commander_invalid_card_type"
                                    for issue in DeckLoader(self).commander_legality_issues(self.deck)))
        self.land = replace(self.land, faces=(), type_line="Kindred Instant — Elf")
        self.assertEqual(validated_commander_counts(self, None, self.deck), {"Lead": 1})

    def test_brawl_basic_exception(self):
        policy = BrawlConstruction()
        self.assertEqual(validated_commander_counts(self, None, self.deck, brawl=policy), {"Lead": 1})
        self.land = replace(self.land, produced_mana=("U", "R"))
        with self.assertRaisesRegex(ValueError, "color identity"):
            validated_commander_counts(self, None, self.deck, brawl=policy)

    def test_brawl_front_only(self):
        self.lead = replace(self.lead, type_line="Legendary Artifact // Creature", layout="transform")
        with self.assertRaisesRegex(ValueError, "Ineligible Brawl"):
            validated_commander_counts(self, None, self.deck, brawl=BrawlConstruction())

    def test_unrecorded_choices(self):
        self.land = replace(
            self.land,
            name="Cryptic Spires",
            oracle_text="As you create your deck, circle two of the colors below.",
        )
        self.deck.entries[1] = DeckEntry("Cryptic Spires")
        with self.assertRaisesRegex(ValueError, "circled colors"):
            validated_commander_counts(self, None, self.deck)
        self.deck.entries.pop()
        self.lead = replace(self.lead, oracle_text="Choose a color before\nthe game begins.")
        with self.assertRaisesRegex(ValueError, "pregame commander color"):
            validated_commander_counts(self, None, self.deck)
