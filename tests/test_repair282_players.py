import unittest
from dataclasses import replace

from quorune.rules.variant_spec import Variant
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup
from tests.test_impl255_01 import prepare


class Players(unittest.TestCase):
    def test_repair282_players_Players_team(self):
        deck = tuple(Card(str(i), str(i), Kind.SCHEME, True) for i in range(20))
        plan = VariantSetup.resolve(Profile.ARCHENEMY, (Seat("A"), Seat("B", deck), Seat("C")),
                                    1, archenemy="B")
        self.assertEqual(plan.view()["primary_players"], ("B", "C"))
        orders = (("B",), ("A", "C"))
        self.assertEqual(plan.choice_groups(orders), orders)
        for bad in (replace(plan, first="A"), replace(plan, teams=(("B", "A"), ("C",))),
                    replace(plan, teams=())):
            with self.assertRaises(ValueError):
                bad.choice_groups(orders)
            with self.assertRaises(ValueError):
                bad.view()

    def test_repair282_players_Players_opening(self):
        setup = prepare(tuple("ABCDEFGHIJKL"), Variant.GRAND_MELEE)
        order = setup.turn_order
        self.assertEqual(setup.decision.selected, order[0])
        with self.assertRaises(ValueError):
            replace(setup, first=order[1]).melee_turns()
        start = setup.melee_turns()
        self.assertEqual(start.holders, order[::4])
        self.assertEqual(start.defenders(1), (order[1],))
        self.assertEqual(start.markers[0].turn.opponents(order[0]),
                         setup.opening.opponents(order[0]))
        self.assertFalse(setup.multiplayer.deploy or setup.attack_multiple)
        self.assertEqual(setup.range_of_influence, 1)
        self.assertEqual(start, prepare(tuple("ABCDEFGHIJKL"), Variant.GRAND_MELEE).melee_turns())
        moved = replace(start.markers[0], holder=order[1])
        with self.assertRaises(ValueError):
            replace(start, markers=(moved, *start.markers[1:])).defenders(1)

    def test_repair282_players_Players_pass(self):
        start = prepare(tuple("ABCDEFGHIJKL"), Variant.GRAND_MELEE).melee_turns()
        waiting = start.end(1)
        self.assertEqual(waiting.holders[0], start.live[1])
        wrong = replace(waiting.markers[0], holder=start.live[2])
        with self.assertRaises(ValueError):
            replace(waiting, markers=(wrong, *waiting.markers[1:])).end(2)
        resumed = waiting.end(2)
        self.assertEqual(resumed.defenders(1), (start.live[2],))
        gone = resumed.depart((start.live[2],))
        self.assertEqual(gone.markers[0].removals, 1)
        self.assertEqual(gone.defenders(1), ())
        again = gone.depart((start.live[3],))
        self.assertEqual(sum(m.removals for m in again.markers), 1)
        self.assertEqual(len(again.end(1).holders), 2)
        self.assertEqual(start.holders, start.live[::4])
