from dataclasses import replace
import unittest

import test_impl244_10 as fixture
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup


class Routes(unittest.TestCase):
    def setUp(self):
        self.f = fixture.AttractionInstructionTests()
        self.f.setUp()

    def test_explicit(self):
        f = self.f
        oid = f.ids["A"][0]
        command = f.host.state.players["A"].zones["command"]
        f.cards["extra"] = replace(f.cards[oid], object_id="extra")
        command.append("extra")
        for ids in (None, f.ids):
            with self.assertRaises(ValueError):
                fixture.AttractionTable.bind(f.host, f.piles, ids)
        command.pop()
        del f.cards["extra"]
        self.assertEqual(f.table, fixture.AttractionTable.bind(f.host, f.piles))

    def test_repair289_attraction_Routes_movement(self):
        f = self.f
        f.run_action()
        oid = f.ids["A"][-1]
        f.host.destination = "command"
        f.host.move_card(oid, "command", controller="A")
        saved = fixture.restored(f.item)
        self.assertEqual(f.run_action(item=saved), (None, (oid + "@1",)))
        f.host.destination = "hand"
        f.host.move_card(oid, "hand", controller="A")
        with self.assertRaises(ValueError):
            f.run_action(item=saved)
        with self.assertRaises(ValueError):
            f.table.visit_precombat(f.host, f.item, trigger_batch=[])
        with self.assertRaises(ValueError):
            f.run_action("Roll to visit your Attractions.", pointer=2)
        self.assertFalse(f.host.logs)
        self.assertEqual(len(f.host.events), 1)

    def test_repair289_attraction_Routes_avatar(self):
        seats = tuple(Seat(x, (Card(x, "Avatar", Kind.VANGUARD, True),)) for x in "ABC")
        plan = VariantSetup.resolve(Profile.VANGUARD, seats, 71)
        zone = plan.command[1]
        self.assertEqual(plan.with_zone(zone), plan)
        with self.assertRaises(ValueError):
            plan.with_zone(replace(zone, remaining_sideboard=(Card("A", "Other", Kind.ORDINARY),)))
        with self.assertRaises(ValueError):
            plan.with_zone(replace(zone, remaining_sideboard=[]))
        with self.assertRaises(ValueError):
            VariantSetup.resolve(Profile.CONSTRUCTED, seats, 71)
