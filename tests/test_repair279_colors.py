from dataclasses import replace
import unittest
from unittest.mock import patch

from quorune.commander import LimitedSheets, commander_designation_id
from quorune.deck import (
    CommanderColorDeclaration, CommanderDeckInventory, DeckDefinition, DeckEntry, DeckLoader,
    MatchPool,
)
from quorune.designated_construction import IdentitySnapshot
from quorune.model import GameConfig
from quorune.rules.name_stickers import NAME_STICKER_SHEETS
from quorune.session import CommanderSession
from tests import test_impl248_20 as fixture


class Colors(unittest.TestCase):
    def setUp(self):
        self.db = fixture.DraftConstructionTests()
        self.db.setUp()

    def test_physical(self):
        leader = self.db.cards["Lead"] = replace(
            self.db.cards["Lead"],
            oracle_text="If Lead is your commander, choose a color before the game begins. "
                        "Lead is the chosen color.",
        )
        deck = DeckDefinition("Pair", [DeckEntry("Mate"), DeckEntry("Lead", board="commander")],
                              ["Lead", "Mate"])
        inventory = CommanderDeckInventory.resolve(self.db, deck, preview=True)

        def choice(seat, n):
            binding = IdentitySnapshot.declare(leader, commander_designation_id(seat, n), "R")
            return CommanderColorDeclaration(binding, "R")

        proposal = choice("A", 2)
        records, constraints = inventory.preview_designation(seat="A", declarations=(proposal,))
        self.assertEqual(tuple(r.name for r in records), ("Lead", "Mate"))
        self.assertEqual(constraints.colors, {"R", "U"})
        for other in (choice("A", 1), choice("B", 2)):
            with self.assertRaisesRegex(ValueError, "Mismatched"):
                inventory.preview_designation(seat="A", declarations=(other,))
        with self.assertRaisesRegex(ValueError, "unsupported pregame"):
            inventory.commanders(required=True, seat="A")
        with self.assertRaises(ValueError):
            proposal.binding.to_dict()
        with self.assertRaises(ValueError):
            IdentitySnapshot.from_dict(proposal.to_dict())

    def test_reserve(self):
        self.db.cards["Plan"] = replace(self.db.cards["Lead"], name="Plan",
                                         type_line="Conspiracy", oracle_id="plan")
        pool = MatchPool("conspiracy", ("Spell",) * 41 + ("Plan",), product_counts=(3, 3))
        loader = DeckLoader(self.db)
        groups = {(seat,): (pool, (range(40),)) for seat in "AB"}
        setup = loader.prepare_match(groups)
        self.assertEqual(setup.boards[0].sides, ((40, 41),))
        for bad in ({"A": 39}, {"C": 40}, {"A": True}, {"B": None}):
            with self.assertRaises(ValueError):
                setup.review_decks(bad)
        for trial, main in ((pool, range(2, 42)), (replace(pool, profile="limited"), range(40))):
            with self.assertRaisesRegex(ValueError, "conspiracy"):
                loader.validate_match(trial, (main,))
        self.assertEqual(setup.decks["A"].entries[-1].board, "sideboard")
        self.assertEqual(setup.decks["A"].total_cards(), 40)

    def test_session(self):
        from tests.test_activated_companion import ActivatedCompanionTests

        class Harness(ActivatedCompanionTests):
            pass

        Harness.setUpClass()
        self.addCleanup(Harness.tearDownClass)
        db = Harness.db
        lookup = db.lookup
        plan = replace(lookup("Generic Bound Body"), name="Plan", type_line="Conspiracy",
                       oracle_text="", faces=(), keywords=())

        def catalog(name, *args, **kwargs):
            return plan if name == "Plan" else lookup(name, *args, **kwargs)

        sheet = next(iter(NAME_STICKER_SHEETS))
        events = []

        def start(selected, companion=40, bad=False):
            cards = ("Generic Bound Plains",) * 39 + (
                "Generic Bound Body" if bad else "Generic Bound Plains",
                "Zirda, the Dawnwaker", "Plan", "Plan",
            )
            pool = MatchPool("conspiracy", cards, product_counts=(3, 3))
            return CommanderSession.create_private_match(
                db, {(s,): (pool, (range(40),)) for s in "AB"},
                config=GameConfig(format_name="ordinary", seed=279), review_events=events,
                limited_sheets=dict.fromkeys("AB", LimitedSheets((sheet,), (sheet,))),
                conspiracy_draft={"A": selected, "B": ()}, companions={"A": companion},
            )

        with patch.object(db, "lookup", side_effect=catalog):
            for selected in ((0,), (1, 1), (3,), (True,)):
                with self.assertRaises(ValueError):
                    start(selected)
            with self.assertRaises(ValueError):
                start((), bad=True)
            with self.assertRaises(ValueError):
                start((), companion=41)
            self.assertEqual(events, [])
            game = start((2, 1))
            state = game.state
            self.assertEqual([(e.rule, e.seat) for e in events], [
                ("103.2" + stage, seat) for stage in "abde"
                for seat in (["A"] if stage == "b" else state.turn_order)
            ])
            outside, = [card for card in state.cards.values() if card.zone == "outside"]
            self.assertEqual((outside.owner, outside.ref), ("A", "A-companion"))
            self.assertEqual(set(outside.revealed_to), {"A", "B"})
            self.assertEqual(len(state.players["A"].zones["command"]), 2)
            self.assertFalse(state.players["B"].zones["command"])
            self.assertEqual(len(state.cards), 83)
            previous = tuple(events)
            start((2, 1))
            self.assertEqual(tuple(events), previous * 2)
