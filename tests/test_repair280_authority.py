from dataclasses import replace
import unittest

from quorune.commander import commander_designation_id
from quorune.deck import (CommanderColorDeclaration, CommanderDeckInventory,
                          DeckDefinition, DeckEntry, DeckLoader, MatchPool)
from quorune.designated_construction import IdentitySnapshot
from tests import test_impl248_20 as fixture


class Authority(unittest.TestCase):
    def setUp(self):
        self.db = fixture.DraftConstructionTests()
        self.db.setUp()

    def test_repair280_authority_Authority_reserve(self):
        loader = DeckLoader(self.db)
        pool = MatchPool("conspiracy", ("Spell",) * 43, product_counts=(3, 3))
        groups = {(s,): (pool, (range(40),)) for s in "AB"}
        setup = loader.prepare_match(groups)
        old = setup.boards[0]
        for row in ((41, 40, 42), (40, 40, 42), (39, 41, 42), (40., 41, 42)):
            with self.assertRaises(ValueError):
                replace(old, sides=(row,))
        projected = setup.review_decks({"A": 41})
        self.assertEqual([e.board for e in projected["A"].entries[40:]],
                         ["sideboard", "companion", "sideboard"])
        self.assertEqual([e.board for e in projected["B"].entries[40:]], ["sideboard"] * 3)
        with self.assertRaises(ValueError):
            setup.review_decks({"A": 41.0})
        changed = loader.prepare_match(
            {**groups, ("A",): (pool, (range(2, 42),))}, previous=setup)
        with self.assertRaises(ValueError):
            changed.review_decks({"A": 41})
        self.assertEqual(old.sides, ((40, 41, 42),))
        self.assertEqual(changed.boards[0].sides, ((0, 1, 42),))

    def test_repair280_authority_Authority_binding(self):
        clause = "If Lead is your commander, choose a color before the game begins."
        cda = "Lead is the chosen color."
        leader = self.db.cards["Lead"] = replace(
            self.db.cards["Lead"], oracle_text=clause + " " + cda)
        key = commander_designation_id("A", 1)
        claim = CommanderColorDeclaration(IdentitySnapshot.declare(leader, key, "R"), "R")
        inventory = CommanderDeckInventory.resolve(
            self.db, DeckDefinition("Solo", [DeckEntry("Lead")], ["Lead"]), preview=True)
        self.assertIn("R", inventory.preview_designation(seat="A", declarations=(claim,))[1].colors)
        for seat in (" A ", "B", None):
            with self.assertRaises(ValueError):
                inventory.preview_designation(seat=seat, declarations=(claim,))
        for text in (clause + "\n" + cda, clause + " " + clause):
            with self.assertRaises(ValueError):
                claim.verified_binding(replace(leader, oracle_text=text), key)
        with self.assertRaisesRegex(ValueError, "unsupported pregame"):
            inventory.commanders(required=True, seat="A")
