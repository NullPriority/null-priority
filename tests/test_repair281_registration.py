import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.commander import initial_review_state
from quorune.deck import (CommanderColorDeclaration, CommanderDeckInventory, DeckDefinition,
                          DeckEntry, DeckLoader, MatchPool)
from quorune.designated_construction import IdentitySnapshot
from quorune.model import GameConfig
from quorune.rules import activated_companion
from tests import test_impl248_20 as fixture


class Registration(unittest.TestCase):
    def setUp(self):
        self.db = fixture.DraftConstructionTests()
        self.db.setUp()
        self.deck = DeckDefinition("Review", [DeckEntry("Spell", 40)], [])

    def start(self, **kwargs):
        return initial_review_state(self.db, dict.fromkeys("AB", self.deck),
                                    config=GameConfig(format_name="ordinary", seed=281), **kwargs)

    def test_originals(self):
        self.db.cards["Lead"] = replace(self.db.cards["Lead"], layout="transform")
        self.deck.entries.extend([DeckEntry("Lead", 2), DeckEntry("Spell", board="sideboard")])
        self.deck.represented_slots = (41, 40)
        self.deck = DeckDefinition.from_dict(self.deck.to_dict())
        events = []
        state = self.start(review_events=events)
        self.assertEqual(events[0].references, ("A41", "A42"))
        self.assertEqual(len(state.cards), 84)
        self.assertEqual(sum(c.oracle_id == "lead" for c in state.cards.values()), 4)
        with self.assertRaises(ValueError):
            self.start(represented={"A": (), "B": ()})
        for slots in ((True,), (40, 40), (39,), (42,)):
            self.deck.represented_slots = slots
            with self.assertRaises(ValueError):
                self.start(review_events=events)
        self.assertEqual(len(events), 2)

    def test_qualification(self):
        loader = DeckLoader(self.db)
        pool = MatchPool("limited", ("Spell",) * 41, product_counts=(3, 3))
        setup = loader.prepare_match({(s,): (pool, (range(40),)) for s in "AB"})
        self.assertEqual(setup.review_decks({"A": 40})["A"].entries[-1].board, "companion")
        with self.assertRaises(ValueError):
            replace(setup, roster=(("A",), ("A",)))
        register = activated_companion.register_companion

        def mutate(*args, **kwargs):
            self.deck.entries.append(DeckEntry("Lead", board="companion"))
            self.deck.entries[0].quantity = 1
            return register(*args, **kwargs)

        with patch.object(activated_companion, "register_companion", side_effect=mutate):
            state = self.start()
        self.assertEqual(len(state.cards), 80)
        self.assertTrue(all(card.zone == "library" for card in state.cards.values()))
        with self.assertRaises(ValueError):
            self.start()

    def test_private_agenda(self):
        plan = replace(self.db.cards["Spell"], name="Plan", oracle_id="plan", type_line="Conspiracy")
        self.deck.entries.append(DeckEntry("Plan", 2, "sideboard"))
        selected = {"A": (1, 0), "B": ()}
        events = []
        for keyword in ("Hidden agenda", "Double agenda"):
            self.db.cards["Plan"] = replace(plan, keywords=(keyword,))
            with self.assertRaises(ValueError):
                self.start(conspiracy_draft=selected, review_events=events)
        self.assertEqual(events, [])
        self.db.cards["Plan"] = plan
        state = self.start(conspiracy_draft=selected)
        self.assertEqual(len(state.players["A"].zones["command"]), 2)
        self.assertEqual(state.players["B"].zones["command"], [])

    def test_paragraph(self):
        clause = "If Lead is your commander, choose a color before the game begins."
        cda = " Lead is the chosen color."
        leader = self.db.cards["Lead"] = replace(self.db.cards["Lead"], oracle_text=clause + cda)
        key = "commander:A:1"
        claim = CommanderColorDeclaration(IdentitySnapshot.declare(leader, key, "U"), "U")
        deck = DeckDefinition("Solo", [DeckEntry("Lead")], ["Lead"], color_declaration=claim)
        restored = DeckDefinition.from_dict(deck.to_dict())
        inv = CommanderDeckInventory.resolve(self.db, restored, preview=True)
        self.assertEqual(inv.preview_identity(seat="A").colors, {"U"})
        with self.assertRaisesRegex(ValueError, "unsupported pregame"):
            inv.commanders(required=True, seat="A")
        for text in (clause, clause + cda + cda, clause + "\n" + cda):
            with self.assertRaises(ValueError):
                claim.verified_binding(replace(leader, oracle_text=text), key)
        with self.assertRaises(ValueError):
            claim.verified_binding(leader, "commander:B:1")
