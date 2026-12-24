from dataclasses import replace
import unittest

from quorune.carddb import CardRecord
from quorune.commander_pairing import (
    BrawlConstruction, CommanderPairingError, DraftPoolPolicy, validated_commander_counts,
)
from quorune.deck import CommanderDeckInventory, DeckDefinition, DeckEntry


class DraftConstructionTests(unittest.TestCase):
    def setUp(self):
        lead = CardRecord(
            oracle_id="lead", name="Lead", mana_cost="", mana_value=0,
            type_line="Legendary Creature — Wizard", oracle_text="", power="1",
            toughness="1", loyalty=None, defense=None, colors=(), color_identity=(),
            keywords=(), produced_mana=(), layout="normal", released_at="",
            legalities={}, faces=(), raw={},
        )
        self.cards = {
            "Lead": lead,
            "Mate": replace(lead, oracle_id="mate", name="Mate", color_identity=("U",)),
            "Spell": replace(lead, oracle_id="spell", name="Spell", type_line="Instant"),
        }
        self.deck = DeckDefinition("Review", [
            DeckEntry("Lead", board="commander"),
            DeckEntry("Mate", board="commander"),
            DeckEntry("Spell", 58),
        ], [])
        self.pool = DraftPoolPolicy(frozenset({"cmr", "cmm"}), ("lead", "mate") + ("spell",) * 59)

    def require_oracle_id(self, oracle_id):
        return next(card for card in self.cards.values() if card.oracle_id == oracle_id)

    def lookup(self, name, *, fuzzy=False):
        return self.cards[name]

    def review(self):
        return validated_commander_counts(self, None, self.deck, draft_pool=self.pool)

    def test_masters_partner_is_temporary(self):
        before = self.deck.to_dict()
        for _ in range(2):
            self.assertEqual(self.review(), {"Lead": 1, "Mate": 1})
            with self.assertRaises(CommanderPairingError):
                validated_commander_counts(self, None, self.deck)
            with self.assertRaisesRegex(ValueError, "restricted"):
                validated_commander_counts(
                    self, None, self.deck, draft_pool=self.pool, strict_profile="commander_duel",
                )
        self.pool = replace(self.pool, booster_sets=frozenset({"cmr"}))
        with self.assertRaises(CommanderPairingError):
            self.review()
        self.assertEqual(self.deck.to_dict(), before)

    def test_masters_needs_independent_eligibility_and_identity(self):
        mate = self.cards["Mate"]
        for changed in (
            replace(mate, type_line="Creature — Wizard"),
            replace(mate, color_identity=("U", "R")),
            replace(mate, mana_cost="{R}"),
        ):
            self.cards["Mate"] = changed
            with self.assertRaises(CommanderPairingError):
                self.review()
        self.cards["Mate"] = mate
        self.cards["Spell"] = replace(self.cards["Spell"], color_identity=("G",))
        with self.assertRaisesRegex(ValueError, "identity"):
            self.review()

    def test_repeated_names_and_exact_pool_debits(self):
        self.deck.entries[2].quantity = 57
        with self.assertRaisesRegex(ValueError, "at least 60"):
            self.review()
        for quantity in (58, 59):
            self.deck.entries[2].quantity = quantity
            self.assertEqual(self.review(), {"Lead": 1, "Mate": 1})
        self.deck.entries.append(DeckEntry("Spell"))
        with self.assertRaisesRegex(ValueError, "exceeds"):
            self.review()
        self.deck.entries.pop()
        self.deck.entries[1].name = "Lead"
        with self.assertRaisesRegex(ValueError, "exceeds"):
            self.review()
        self.pool = replace(self.pool, picks=self.pool.picks + ("lead",))
        self.assertEqual(self.review(), {"Lead": 2})

    def test_supplements_require_matching_boosters_and_designation(self):
        for code, name, wrong in (
            ("cmr", "The Prismatic Piper", "clb"),
            ("cmm", "The Prismatic Piper", "clb"),
            ("clb", "Faceless One", "cmm"),
        ):
            # Exercise allocation before eligibility and pregame color choices.
            self.cards[name] = replace(self.cards["Lead"], name=name, oracle_id="added")
            deck = DeckDefinition("Allocation", [
                DeckEntry(name, 2, "commander"), DeckEntry("Spell", 58),
            ], [])
            inventory = CommanderDeckInventory.resolve(self, deck)
            policy = DraftPoolPolicy(frozenset({code}), ("spell",) * 58, (name, name))
            policy.check_pool(inventory, inventory.board)
            with self.assertRaisesRegex(ValueError, "supplement"):
                replace(policy, booster_sets=frozenset({wrong}))
            with self.assertRaisesRegex(ValueError, "supplement"):
                replace(policy, additions=(name,) * 3)
            deck.entries[0].quantity = 1
            deck.entries.append(DeckEntry(name))
            inventory = CommanderDeckInventory.resolve(self, deck)
            with self.assertRaisesRegex(ValueError, "designated"):
                policy.check_pool(inventory, inventory.board)
            with self.assertRaisesRegex(ValueError, "exceeds"):
                replace(policy, additions=(name,)).check_pool(inventory, inventory.board)
            replace(policy, additions=(name,), picks=policy.picks + ("added",)).check_pool(
                inventory, inventory.board,
            )

    def brawl_deck(self):
        self.cards = {
            name: replace(card, legalities={"standard": "legal"})
            for name, card in self.cards.items()
        }
        for name, color in (("Plains", "W"), ("Island", "U")):
            self.cards[name] = replace(
                self.cards["Spell"], name=name, oracle_id=name.lower(),
                type_line=f"Basic Land — {name}", color_identity=(color,),
                produced_mana=(color,),
            )
        self.deck = DeckDefinition("Brawl review", [
            DeckEntry("Lead", board="commander"), DeckEntry("Plains", 59),
        ], [])

    def review_brawl(self, pool=BrawlConstruction()):
        return validated_commander_counts(self, None, self.deck, brawl=pool)

    def test_brawl_single_legendary_front(self):
        self.brawl_deck()
        original = self.cards["Lead"]
        for line in (
            "Legendary Planeswalker — Test", "Legendary Creature — Wizard",
            "Legendary Artifact — Vehicle", "Legendary Artifact — Spacecraft",
        ):
            self.cards["Lead"] = replace(original, type_line=line)
            self.assertEqual(self.review_brawl(), {"Lead": 1})
            self.cards["Lead"] = replace(original, type_line=line.removeprefix("Legendary "))
            with self.assertRaisesRegex(ValueError, "Ineligible"):
                self.review_brawl()
        self.cards["Lead"] = replace(
            original, type_line="Legendary Artifact — Spacecraft", power=None, toughness=None,
        )
        with self.assertRaisesRegex(ValueError, "Ineligible"):
            self.review_brawl()
        self.cards["Lead"] = replace(original, type_line="Legendary Planeswalker — Test")
        with self.assertRaisesRegex(ValueError, "single commander"):
            validated_commander_counts(self, None, self.deck, strict_profile="commander_duel")
        self.deck.entries.append(DeckEntry("Mate", board="commander"))
        with self.assertRaisesRegex(ValueError, "one commander"):
            self.review_brawl()

    def test_brawl_standard_or_explicit_pool(self):
        self.brawl_deck()
        self.assertEqual(self.review_brawl(), {"Lead": 1})
        with self.assertRaisesRegex(ValueError, "outside"):
            self.review_brawl(BrawlConstruction(frozenset()))
        self.cards["Lead"] = replace(self.cards["Lead"], legalities={})
        with self.assertRaisesRegex(ValueError, "outside"):
            self.review_brawl()
        self.assertEqual(
            self.review_brawl(BrawlConstruction(frozenset({"lead", "plains"}))), {"Lead": 1},
        )
        with self.assertRaisesRegex(ValueError, "separate"):
            validated_commander_counts(self, None, self.deck, brawl=BrawlConstruction(), draft_pool=self.pool)

    def test_brawl_size_singleton_and_colorless_land_exception(self):
        self.brawl_deck()
        for count in (58, 60):
            self.deck.entries[1].quantity = count
            with self.assertRaisesRegex(ValueError, "exactly 60"):
                self.review_brawl()
        self.deck.entries[1].quantity = 59
        self.assertEqual(self.review_brawl(), {"Lead": 1})
        self.deck.entries[1].quantity = 58
        self.deck.entries.append(DeckEntry("Island"))
        with self.assertRaisesRegex(ValueError, "one basic"):
            self.review_brawl()
        self.deck.entries.pop()
        self.deck.entries[1].quantity = 59
        self.cards["Lead"] = replace(self.cards["Lead"], color_identity=("U",))
        with self.assertRaisesRegex(ValueError, "identity"):
            self.review_brawl()
        self.deck.entries[1].name = "Island"
        self.assertEqual(self.review_brawl(), {"Lead": 1})
        self.deck.entries[1].name = "Spell"
        with self.assertRaisesRegex(ValueError, "Singleton"):
            self.review_brawl()
