import unittest
from unittest.mock import patch

from quorune.variant_setup import Profile, Seat, VariantSetup
import test_impl244_10 as fixture


class Visits(unittest.TestCase):
    def setUp(self):
        self.f = fixture.AttractionInstructionTests()
        self.f.setUp()
        self.host = self.f.host

    def plan(self):
        pool = self.f.piles[0].cards
        _, seat = Seat("A").partition("limited", pool, pool=pool)
        return VariantSetup.resolve(Profile.LIMITED, (seat, Seat("B"), Seat("C")), 71)

    def test_private_order(self):
        plan = self.plan()
        setup = plan.bind_main_actions(self.host)
        top = plan.attraction_piles[0].cards[-1]
        self.assertEqual(setup.attractions._top(self.host, "A").printing, top)
        self.assertIsNone(setup.attractions._top(self.host, "B"))
        self.assertNotIn("private-", repr(plan.view("B")))

    def test_short_pool(self):
        plan = self.plan()
        ids = self.host.state.players["A"].zones
        oid = ids["command"].pop()
        for zone in ("library", "hand", "exile"):
            self.f.cards[oid].zone = zone
            ids[zone].append(oid)
            with self.assertRaises(ValueError):
                plan.bind_main_actions(self.host)
            self.assertIsNone(getattr(self.host, "main_action_setup", None))
            ids[zone].remove(oid)

    def test_omitted(self):
        self.f.run_action()
        unbound = fixture.AttractionTable("table", ())
        with patch.object(self.host, "_semantic_event_sources", return_value=()), self.assertRaises(ValueError):
            unbound.visit_precombat(self.host, self.f.item, trigger_batch=[])
        self.assertFalse(self.host.logs)
        self.assertEqual(len(self.f.table.visit_subjects(self.host, "A")), 1)

    def test_transition(self):
        original = self.host.move_card
        def corrupt(*args, **kwargs):
            moved = original(*args, **kwargs)
            self.f.cards[self.f.ids["A"][0]].face_down = False
            return moved
        with patch.object(self.host, "move_card", side_effect=corrupt), self.assertRaises(ValueError):
            self.f.run_action()
        self.assertFalse(self.host.events)
        self.assertNotIn("attraction_resolution_0", self.f.item.context)

    def test_repair285_visits_Visits_redirect(self):
        self.host.destination = "command"
        self.assertEqual(self.f.run_action(), (None, ()))
        self.assertEqual(self.f.run_action(item=fixture.restored(self.f.item)), (None, ()))
        self.assertEqual(len(self.host.moves), 1)
        self.assertFalse(self.host.events)
        top = self.f.cards[self.f.ids["A"][-1]]
        top.zone = "graveyard"
        with self.assertRaises(ValueError):
            self.f.run_action(pointer=1)
        self.assertEqual(len(self.host.moves), 1)
