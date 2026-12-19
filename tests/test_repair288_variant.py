import unittest
from dataclasses import replace
from random import Random
from unittest.mock import patch

from quorune.commander import initial_review_state
from quorune.model import GameConfig, SeatingPlan
from quorune.rules.variant_spec import Attack, Variant, resolve_setup
from quorune.session import PlanechasePreparation
from quorune.variant_setup import Card, FirstChoice, Kind, Profile, Seat
from tests import test_closure273_join_start as start


class Registration(unittest.TestCase):
    def setUp(self):
        start.StartTests.setUp(self)
        self.names = tuple("ABCDEFGHIJKL")
        self.decks = dict.fromkeys(self.names, self.plain)
        self.seats = tuple(Seat(n, tuple(Card(n + str(i), str(i), Kind.PLANE, True)
                                         for i in range(10))) for n in self.names)
        self.die = ("planeswalker", "chaos") + ("blank",) * 4

    def test_repair288_variant_Registration_draw(self):
        config = GameConfig(seed=288, format_name="ordinary", max_players=12)
        order = list(self.names)
        Random("288|seating|1").shuffle(order)
        pivot = order.index("D")
        for variant in (Variant.FREE_FOR_ALL, Variant.GRAND_MELEE):
            state = initial_review_state(self.db, self.decks, config=config,
                                         decision=FirstChoice("C", "D"), random_seating=variant)
            self.assertEqual(state.turn_order, order[pivot:] + order[:pivot])
            self.assertFalse(state.config.multiplayer.groups)
            self.assertIsNone(config.multiplayer)
            with self.assertRaises(ValueError):
                initial_review_state(self.db, self.decks, config=state.config, random_seating=variant)
            with self.assertRaises(ValueError):
                initial_review_state(self.db, self.decks, config=replace(config, seed=True),
                                     random_seating=variant)

    def test_repair288_variant_Registration_gear(self):
        for variant in (Variant.GRAND_MELEE, Variant.FREE_FOR_ALL):
            with patch.object(SeatingPlan, "sample", side_effect=AssertionError):
                for seats, die in ((self.seats, ()), ((Seat("A", ()),) + self.seats[1:], self.die)):
                    with self.assertRaises(ValueError):
                        resolve_setup(Profile.PLANECHASE, seats, 288, die=die, multiplayer=variant)
            plan = resolve_setup(Profile.PLANECHASE, self.seats, 288, die=self.die,
                                 decision=FirstChoice("A", "B"), multiplayer=variant)
            self.assertIs(plan.multiplayer.variant, variant)
            self.assertEqual(plan.first, "B")

    def opening(self):
        pre = PlanechasePreparation.prepare(
            self.db, self.decks, self.seats, seed=288, decision=FirstChoice("A", "D"),
            die=self.die, multiplayer=Variant.GRAND_MELEE)
        for player in pre.state.players.values():
            player.mulligan_status = "kept"
        opening = pre.finish_opening()
        self.assertEqual(opening.order, tuple(pre.state.turn_order))
        self.assertEqual(opening.order[0], "D")
        self.assertEqual(opening.holders, opening.order[::4])
        return pre.plan, opening

    def test_repair288_variant_Registration_options(self):
        plan, opening = self.opening()
        ring = opening.order
        self.assertEqual(plan.melee_turns().defenders(1), (ring[1],))
        self.assertFalse(plan.multiplayer.deploy)
        with self.assertRaises(ValueError):
            replace(plan.multiplayer, attack=Attack.MULTIPLE)
        markers = opening.marker_plan
        markers.give_priority(1, ring[1])
        with self.assertRaises(ValueError):
            markers.give_priority(1, ring[2])
        self.assertEqual(markers.markers[1].priority, ring[1])
        markers.markers[1].holder = ring[1]
        with self.assertRaises(ValueError):
            markers.finish(1)
        with self.assertRaises(ValueError):
            markers.depart((ring[5],))
        self.assertEqual(markers.live, ring)

    def test_repair288_variant_Registration_pass(self):
        _, opening = self.opening()
        markers = opening.marker_plan
        self.assertTrue(all(m.active for m in markers.markers.values()))
        markers.finish(1)
        first = markers.markers[1]
        self.assertFalse(first.active)
        self.assertEqual(first.holder, opening.order[1])
        with self.assertRaises(ValueError):
            markers.finish(1)
        markers.finish(2)
        self.assertTrue(first.active)
        self.assertEqual(first.sequence, 2)
        markers.validate()

    def test_remove(self):
        _, opening = self.opening()
        markers = opening.marker_plan
        ring = opening.order
        markers.depart((ring[5], ring[1]))
        self.assertEqual([m.removals for m in markers.markers.values()], [1, 0, 0])
        with self.assertRaises(ValueError):
            markers.depart((ring[1],))
        markers.finish(1)
        self.assertEqual(tuple(markers.markers), (2, 3))
        markers.validate()
