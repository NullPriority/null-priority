from dataclasses import replace
import unittest
from unittest.mock import patch

from quorune.variant_setup import Profile, Seat, VariantSetup
from test_attraction_decks import printing
import test_impl244_10 as fixture


class SupplementTests(unittest.TestCase):
    def test_repair279_supplement_SupplementTests_partition(self):
        cards = tuple(printing(i) for i in range(10))
        main, seat = Seat("A").partition("constructed", cards)
        self.assertEqual(main, ())
        seats = (seat, Seat("B"))
        plan = VariantSetup.resolve(Profile.CONSTRUCTED, seats, 77)
        self.assertEqual(plan, VariantSetup.resolve(Profile.CONSTRUCTED, seats, 77))
        self.assertEqual(plan.view("B")["attractions"][0]["count"], 10)
        self.assertNotIn("Ride", repr(plan.view("A")))
        self.assertFalse(plan.command[0].deck)
        for entries in (cards[:9], cards + (printing(0, "b"),)):
            with self.assertRaises(ValueError):
                VariantSetup.resolve(Profile.CONSTRUCTED, (
                    Seat("A").partition("constructed", entries)[1], seats[1]), 77)

    def test_private_binding(self):
        f = fixture.AttractionInstructionTests()
        f.setUp()
        cards = (printing(0),) * 3
        _, seat = Seat("A").partition("limited", cards, pool=cards)
        def plan(first):
            return VariantSetup.resolve(Profile.LIMITED, (first, Seat("B"), Seat("C")), 71)
        for invalid in (replace(seat, attraction_pool=cards[:2]), replace(seat, name="D")):
            with self.assertRaises(ValueError):
                plan(invalid)
        with self.assertRaises(ValueError):
            plan(seat).bind_main_actions(f.host, {"A": (f.ids["A"][0],) * 3})
        self.assertIsNone(getattr(f.host, "main_action_setup", None))
        for oid in f.ids["A"]:
            f.cards[oid].printing = fixture.CardPrinting(scryfall_id="printing-0-a")
        setup = plan(seat).bind_main_actions(f.host, {"A": f.ids["A"]})
        self.assertIs(f.host.main_action_setup, setup)
        self.assertEqual(setup.attractions.visit_subjects(f.host, "A"), ())
        with self.assertRaises(ValueError):
            plan(seat).bind_main_actions(f.host, {"A": f.ids["A"]})

    def test_source(self):
        f = fixture.AttractionInstructionTests()
        f.setUp()
        card = f.cards[f.ids["A"][-1]]
        card.printed_name = "Wrong"
        with self.assertRaises(ValueError):
            f.run_action()
        self.assertEqual(f.host.moves, [])
        card.printed_name = "Ride 0"
        f.run_action()
        self.assertEqual(len(f.table.visit_subjects(f.host, "A")), 1)
        with patch.object(f.host, "_semantic_event_sources", return_value=()), self.assertRaises(ValueError):
            f.table.visit_precombat(f.host, f.item, trigger_batch=[])

    def test_repair279_supplement_SupplementTests_redirect(self):
        f = fixture.AttractionInstructionTests()
        f.setUp()
        f.host.destination = "graveyard"
        with self.assertRaises(ValueError):
            f.run_action()
        self.assertEqual(f.host.events, [])
        f.setUp()
        f.host.destination = "command"
        self.assertEqual(f.run_action(), (None, ()))
        self.assertEqual(f.table._top(f.host, "A").object_id, f.ids["A"][-2])
        f.host.state.players["B"].zones["command"].append(f.ids["A"][-1])
        with self.assertRaises(ValueError):
            f.table._top(f.host, "A")
