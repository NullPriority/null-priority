from contextlib import nullcontext
from dataclasses import replace
import unittest

from quorune.commander_pairing import (
    BrawlConstruction, CommanderPairingDeclaration, CommanderPairingKind as Kind,
    PAIRING_CAPABILITY_BY_KIND, PartnerReference, effective_partner_effect_matches,
)
from quorune.deck import DeckDefinition, DeckEntry, DeckLoader
from quorune.draft import CommanderBuild, DraftSession, Instruction, Product
from quorune.variant_setup import Profile
from tests import test_impl248_20 as construction
from tests.test_draft import SEATS, boosters, finish, submit


class Leaders(unittest.TestCase):
    def setUp(self):
        self.db = construction.DraftConstructionTests()
        self.db.setUp()
        self.db.brawl_deck()
        self.db.pinned_reads = nullcontext

    def test_current_options(self):
        def ability(kind, name=None):
            return CommanderPairingDeclaration(kind, PAIRING_CAPABILITY_BY_KIND[kind], kind.value, name)

        plain = ability(Kind.PARTNER)
        tagged = ability(Kind.PARTNER_SURVIVORS)
        named = ability(Kind.PARTNER_WITH, "Alice")
        query = PartnerReference()
        for option in (plain, tagged, named):
            self.assertTrue(effective_partner_effect_matches(query, (option,)))
        for options in ((), None, (ability(Kind.DOCTORS_COMPANION),),
                        (ability(Kind.CHOOSE_A_BACKGROUND),), (plain, plain),
                        (plain, replace(tagged, capability_id="wrong"))):
            self.assertFalse(effective_partner_effect_matches(query, options))
        specific = PartnerReference(Kind.PARTNER_WITH, "Alice")
        self.assertTrue(effective_partner_effect_matches(specific, (plain, named)))
        self.assertFalse(effective_partner_effect_matches(specific, (plain, tagged)))

    def test_brawl_review(self):
        db = self.db
        loader = DeckLoader(db)
        deck = db.deck
        db.cards["Lead"] = replace(db.cards["Lead"], type_line="Legendary Planeswalker")
        review = lambda: loader.validate_commander_deck(deck, brawl=BrawlConstruction())
        self.assertEqual(review(), [])
        self.assertTrue(loader.validate_commander_deck(deck, brawl=BrawlConstruction(frozenset())))
        for size in (58, 60):
            deck.entries[1].quantity = size
            self.assertTrue(review())
        deck.entries[1].quantity = 58
        deck.entries.append(DeckEntry("Island"))
        self.assertTrue(review())
        deck.entries.pop()
        deck.entries[1].quantity = 59
        db.cards["Lead"] = replace(db.cards["Lead"], legalities={})
        self.assertTrue(review())
        self.assertEqual(loader.validate_commander_deck(
            deck, brawl=BrawlConstruction(frozenset({"lead", "plains"}))), [])
        db.cards["Lead"] = replace(db.cards["Lead"], type_line="Planeswalker",
                                   legalities={"standard": "legal"})
        self.assertTrue(review())

    def test_sealed_builds(self):
        db = self.db
        db.cards["Wastes"] = replace(db.cards["Spell"], name="Wastes",
                                     oracle_id="wastes", type_line="Basic Land")
        db.by_oracle_id = lambda key: db.cards[key.title()]
        rounds = tuple(tuple(replace(pack, product=Product.COMMANDER_MASTERS, cards=tuple(
            replace(card, english_name=name) for card, name in zip(pack.cards, ("Lead", "Mate"))
        )) for pack in row) for row in boosters(Profile.COMMANDER, 2))
        state = finish(DraftSession.open(Profile.COMMANDER, SEATS, rounds, seed=9))
        builds = tuple(CommanderBuild(actor, DeckDefinition(actor, [
            DeckEntry("Lead", board="commander"), DeckEntry("Mate", board="commander"),
            DeckEntry("Wastes", 58),
        ], []), basics=("wastes",) * 58) for actor in SEATS)
        self.assertEqual(state.prepare_commander(db, builds), state.prepare_commander())
        for bad in (replace(builds[0], basics=("wastes",) * 57),
                    replace(builds[0], additions=("Faceless One",)),
                    replace(builds[0], additions=("The Prismatic Piper",)),
                    replace(builds[0], basics=("spell",) * 58)):
            with self.assertRaises(ValueError):
                state.prepare_commander(db, (bad, *builds[1:]))
        with self.assertRaises(ValueError):
            replace(state, piles=state.piles[::-1]).prepare_commander(db, builds)
        self.assertEqual(state.prepare_commander(db, builds), state.prepare_commander())

    def test_simultaneous_effects(self):
        profile = Profile.CONSPIRACY_DRAFT
        state = submit(DraftSession.open(profile, SEATS, boosters(profile, 2), seed=4,
            instructions=(("1-0-0", Instruction.FACE_UP), ("1-1-0", Instruction.FACE_UP))))
        outcomes = (("A", "1-0-0", True), ("B", "1-1-0", False))
        votes = tuple((s, ("B", "A")) for s in "AB")
        ordered = state.resolve_face_up_effects(outcomes, votes)
        self.assertEqual([entry[1] for entry in ordered.history[-2:]], ["B", "A"])
        self.assertEqual(state.resolve_face_up_effects(outcomes).history,
                         state.resolve_face_up_effects(outcomes[::-1]).history)
        with self.assertRaises(ValueError):
            state.resolve_face_up_effects(outcomes, (votes[0], votes[0]))
        self.assertEqual(len(state.view()["face_up"]), 2)
        self.assertEqual(len(finish(ordered).pools()[0]), 5)
        with self.assertRaises(ValueError):
            replace(finish(ordered), piles=finish(ordered).piles[::-1]).pools()
