import unittest
from dataclasses import replace
from types import SimpleNamespace

from quorune.carddb import CardRecord
from quorune.deck import (DeckLoader, DeckDefinition, DeckEntry, MatchPool, CommanderDeckConstraints,
                           CommanderDeckInventory, CommanderColorDeclaration)


class Boards(unittest.TestCase):
    def setUp(self):
        card = CardRecord("a", "A", "", 0, "Creature", "", "1", "1", None, None,
                          (), (), (), (), "normal", "2020-01-01", {"commander": "legal"}, (), {})
        self.cards = {"A": card, "Alias": replace(card, name="Alias"),
                      "B": replace(card, name="B", oracle_id="b", type_line="Basic Land"),
                      "P": replace(card, name="P", type_line="Plane")}
        self.loader = DeckLoader(SimpleNamespace(lookup=self.cards.__getitem__))

    def test_constructed(self):
        pool = MatchPool("constructed", ("A",) * 3 + ("B",) * 71 + ("Alias",))
        match = self.loader.validate_match(pool, [range(60)])
        self.assertEqual(len(match.sides[0]), 15)
        for bad in (replace(pool, cards=pool.cards + ("B",)),
                    replace(pool, cards=("Alias",) + pool.cards[:3] + pool.cards[4:])):
            with self.assertRaises(ValueError):
                self.loader.validate_match(bad, [range(60)])
        with self.assertRaises(ValueError):
            self.loader.validate_match(pool, [range(59)])
        self.loader.validate_match(MatchPool("constructed", ("B",) * 101), [range(101)])
        self.assertFalse(CommanderDeckConstraints(frozenset()).permits_size(101))

    def test_limited(self):
        pool = MatchPool("limited", ("A",) * 5 + ("B",) * 36,
                         product_counts=(6, 6), added_basics=tuple(range(5, 41)))
        match = self.loader.validate_match(pool, [range(40)])
        self.assertEqual(match.sides, ((40,),))
        for bad, main in ((pool, range(39)), (pool, range(2, 42)),
                          (replace(pool, product_counts=(6, 5)), range(40)),
                          (replace(pool, added_basics=(1,)), range(40))):
            with self.assertRaises(ValueError):
                self.loader.validate_match(bad, [main])
        updated = match.exchange(self.loader, [range(1, 41)], between_games=True)
        self.assertEqual(updated.sides, ((0,),))
        for kwargs in (dict(between_games=False), dict(between_games=True, tournament=lambda *_: False)):
            with self.assertRaises(ValueError):
                match.exchange(self.loader, [range(1, 41)], **kwargs)
        self.assertEqual(match.sides, ((40,),))

    def test_teams(self):
        pool = MatchPool("giant", ("A",) * 82, product_counts=(6, 6))
        mains = [range(40), range(40, 80)]
        self.assertEqual(self.loader.validate_match(pool, mains).sides, ((80, 81),))
        with self.assertRaises(ValueError):
            self.loader.validate_match(pool, [range(40), range(39, 79)])
        team = replace(pool, profile="team", owners=(0,) * 40 + (1,) * 40 + (0, 1))
        match = self.loader.validate_match(team, mains)
        self.assertEqual(match.sides, ((80,), (81,)))
        with self.assertRaises(ValueError):
            match.exchange(self.loader, [(*range(39), 81), mains[1]], between_games=True)

    def test_roles(self):
        self.loader.validate_supplement(DeckDefinition("P", [DeckEntry("P", board="supplemental")], []))
        with self.assertRaises(ValueError):
            self.loader.validate_match(MatchPool("constructed", ("B",) * 59 + ("P",)), [range(60)])

    def test_spires(self):
        self.cards["Cryptic Spires"] = replace(self.cards["A"], name="Cryptic Spires",
                                               oracle_id="s", type_line="Land")
        for colors in ("WW", "WUB"):
            with self.assertRaises(ValueError):
                DeckEntry("Cryptic Spires", circled=tuple(colors))
        slot = DeckEntry.from_dict(DeckEntry("Cryptic Spires", circled=("W", "U")).to_dict())
        record = slot.printed_record(self.loader.card_db)
        self.assertEqual(CommanderDeckConstraints.required_colors(record), frozenset("WU"))

    def test_closure273_join_decks_Boards_declaration(self):
        self.cards["A"] = replace(self.cards["A"], type_line="Legendary Creature",
                                  oracle_text="If A is your commander, choose a color before the game begins.")
        _, binding = CommanderDeckConstraints.preview_declared_color(self.cards["A"], "commander:p:1", "U")
        deck = DeckDefinition("D", [DeckEntry("A", board="commander")], ["A"],
                              color_declaration=CommanderColorDeclaration(binding, "U"))
        inv = CommanderDeckInventory.resolve(self.loader.card_db, deck)
        self.assertEqual(inv.preview_identity(seat="p").colors, frozenset("U"))
        with self.assertRaises(ValueError):
            inv.preview_identity(seat="q")
        with self.assertRaises(ValueError):
            inv.commanders(required=True, seat="p")
