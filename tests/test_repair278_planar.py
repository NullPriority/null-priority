import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.model import StackItem
from quorune.rules.variant_spec import Variant, VariantSpec
from quorune.session import PlanechasePreparation
from quorune.variant_setup import Card, FirstChoice, Kind, Seat
from tests import test_closure273_join_start as start
from tests import test_planar_roll as rolls
from tests import test_repair274_planar_host as hosts


class PlanarCallers(unittest.TestCase):
    def setUp(self):
        f = hosts.PlanarHostTests()
        f.setUp()
        self.host, self.table = f.engine, f.table
        self.a, self.b = self.table.plan.turn_order[:2]

    def test_repair278_planar_PlanarCallers_melee(self):
        start.StartTests.setUp(self)
        names = tuple("ABCDEFGH")
        seats = tuple(Seat(n, tuple(Card(n + str(i), str(i), Kind.PLANE, True)
                                   for i in range(10))) for n in names)
        pre = PlanechasePreparation.prepare(
            self.db, dict.fromkeys(names, self.plain), seats, seed=4,
            decision=FirstChoice("B", "A"), die=self.table.plan.die,
            multiplayer=VariantSpec.resolve(Variant.GRAND_MELEE, names))
        for player in pre.state.players.values():
            player.mulligan_status = "kept"
        uid = pre.plan.command[-1].deck[0].uid
        pre.state.cards[uid] = object()
        with self.assertRaises(ValueError):
            pre.finish_opening()
        del pre.state.cards[uid]
        opening = pre.finish_opening()
        self.assertIsNone(pre.state.planar_table)
        self.assertEqual(opening.holders, pre.plan.melee_turns().holders)
        self.assertEqual(len(opening.sources()), 2)
        self.assertNotIn(uid, repr(opening))
        self.assertEqual(opening.reduce_on_exit(opening.holders[0]).sources(), opening.sources()[1:])
        with self.assertRaises(ValueError):
            pre.finish_opening()

    def test_publish(self):
        state = self.host.state
        for face in (1, 2, 3):
            def observe(staged, occurrence):
                current = staged.state.planar_table
                self.assertIs(staged.card_db, self.host.card_db)
                self.assertIs(current.events[-1].occurrence, occurrence)
                self.assertEqual(current.events[-1].results, ())
                self.assertEqual(bool(current.events[-1].chaos), face == 1)
                self.assertEqual(bool(staged.state.stack), face == 2)
                self.assertEqual(current.events[-1].price, 0)
                raise RuntimeError("publication failed")
            with patch(rolls.SAMPLE, return_value=face), patch(
                    "quorune.rules.die_roll_occurrence.publish_roll_event", observe):
                with self.assertRaisesRegex(RuntimeError, "publication failed"):
                    self.table.special(self.host, self.a)
            self.assertFalse(state.stack)
            self.assertIs(state.planar_table, self.table)
            self.assertEqual(self.table.offer(state, self.a), 0)

    def test_elimination(self):
        state = self.host.state
        zone = self.table.deck_for(self.a)
        top = replace(zone.deck[0], kind=Kind.PHENOMENON)
        state.planar_table = replace(self.table,
            plan=self.table.plan.with_zone(replace(zone, deck=(top,) + zone.deck[1:])),
            planes=replace(self.table.planes, cards=tuple(
                replace(c, phenomenon=True) if c.ref.uid == top.uid else c
                for c in self.table.planes.cards)))
        table = state.planar_table.instruct_walk(self.host, self.a)
        item = StackItem("p", "p", "triggered_ability", self.a, "Encounter",
                         source_object_id=top.uid, context={"planar_generation": 1})
        state.stack.extend([item, StackItem("o", "o", "triggered_ability", self.a, "Other")])
        with self.assertRaises(ValueError):
            self.host._eliminate_players([self.a], reason="test")
        self.assertIs(state.planar_table, table)
        self.assertTrue(state.players[self.a].in_game)
        item.context["planar_generation"] = 0
        self.assertFalse(table.stabilize_phenomena(self.host))
        self.host._eliminate_players([self.a], reason="test")
        self.assertEqual(state.stack, [item])
        self.assertEqual(item.controller, self.b)
        event = state.planar_table.walks[-1]
        self.assertEqual(event.origins, (table.walks[-1].destination,))
        self.assertEqual(event.destination.uid, table.deck_for(self.b).deck[0].uid)
        self.assertEqual(event.cause, "departure")

    def test_multiple_origins(self):
        from quorune.rules.planes import Position

        zone = self.table.deck_for(self.b)
        second = self.table._ref(zone.deck[0].uid, Position.DECK)
        table = replace(self.table, plan=self.table.plan.with_zone(zone.reveal_after(0)),
                        planes=self.table.planes.transition(second, Position.FACE_UP))
        self.host.state.planar_table = table
        with patch(rolls.SAMPLE, return_value=2):
            rolled, staged = table.forced(self.host, self.a)
        rolled.commit_walk(staged, staged.state.stack[-1])
        result = staged.state.planar_table
        self.assertEqual({ref.uid for ref in result.walks[-1].origins},
                         {second.uid, table.deck_for(self.a).placed[0].uid})
        self.assertEqual(result.deck_for(self.b).deck[-1].uid, second.uid)
        self.assertFalse(result.deck_for(self.b).placed)
        self.assertFalse(self.host.state.stack)
