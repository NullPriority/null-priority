import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from quorune.model import StackItem
from quorune.planar import PlanarSetup
from quorune.rules.planes import Ability, PlanarAbility, PlanarGrant, Position
from quorune.rules.variant_spec import Variant, VariantSpec, resolve_setup
from quorune.team import TeamLedger
from quorune.variant_setup import Card, Kind, Profile, Seat
from tests import test_planar_roll as rolls
from tests.test_impl255_01 import DIE, prepare


class JoinedPlanar(unittest.TestCase):
    def setUp(self):
        fixture = rolls.PlanarRollTests()
        fixture.setUp()
        self.table, self.host = fixture.table, fixture.host
        self.a, self.b, self.c, self.d = self.table.plan.turn_order

    def test_gear(self):
        cards = tuple(Card(str(i), str(i), Kind.PHENOMENON if i < 2 else Kind.PLANE, True)
                      for i in range(10))
        other = Seat("B", tuple(Card(f"B{i}", str(i), Kind.PLANE, True) for i in range(11)))

        def resolve(deck, die):
            return resolve_setup(Profile.PLANECHASE, (Seat("A", deck), other), 23, die=die)

        self.assertEqual([len(z.deck) for z in resolve(cards, DIE).command], [10, 11])
        with patch("quorune.variant_setup.Random") as rng:
            for deck, die in (((), DIE), (cards[:-1], DIE), (cards, ()),
                              (cards, DIE[:-1] + ("chaos",)),
                              (cards + (Card("x", "X", Kind.PHENOMENON, True),), DIE),
                              (cards + (Card("x", "1", Kind.PLANE, True),), DIE),
                              (cards + (Card("x", "X", Kind.ORDINARY),), DIE)):
                with self.assertRaises(ValueError):
                    resolve(deck, die)
            rng.assert_not_called()

    def test_closure273_join_planar_JoinedPlanar_melee(self):
        for count in (8, 10):
            ring = tuple("ABCDEFGHIJ"[:count])
            plan = prepare(ring, VariantSpec.resolve(Variant.GRAND_MELEE, ring))
            state = SimpleNamespace(started=False, pending_decision=None, current_turn=None,
                                    turn_order=plan.turn_order,
                                    players={s: SimpleNamespace(mulligan_status="kept") for s in ring})
            opened = PlanarSetup.open_melee(plan, state)
            self.assertEqual(opened, PlanarSetup.open_melee(plan, state))
            self.assertEqual(tuple(s.controller for s in opened.sources()), plan.turn_order[:8:4])
            self.assertNotIn("unseen-", repr(opened))
            if count == 8:
                self.assertEqual(opened.reduce_on_exit(plan.first).sources(), opened.sources()[1:])
            else:
                with self.assertRaises(ValueError):
                    opened.reduce_on_exit(plan.first)

    def test_team(self):
        plan = self.table.plan
        zone = next(z for z in plan.command if z.placed)
        plan = plan.with_zone(replace(zone, deck=zone.placed + zone.deck, placed=()))
        state = self.host.state
        state.started, state.current_turn = False, None
        ledger = TeamLedger(((self.b, self.a), (self.d, self.c)))
        table = PlanarSetup.open_table(plan, state, ledger=ledger)
        self.assertEqual(table.planes.control.seat, self.b)
        self.assertEqual(sum(len(z.deck) for z in table.plan.command), 39)
        grant = PlanarGrant(table.planes.sources(Ability.STATIC)[0], PlanarAbility("you", Ability.STATIC))
        self.assertEqual(table.recipients(grant), (self.b, self.a))
        with self.assertRaises(ValueError):
            PlanarSetup.open_table(plan, state, ledger=TeamLedger(((self.b, self.a),)))

    def test_exit(self):
        with patch(rolls.SAMPLE, return_value=2):
            table, host = self.table.forced(self.host, self.a)
        host.state.stack.append(StackItem("x", "x", "triggered_ability", self.b, "Other"))
        result, staged = table.depart(host, (self.a,))
        self.assertEqual([i.stack_id for i in staged.state.stack], ["x"])
        self.assertEqual(len(host.state.stack), 2)
        self.assertEqual([z.owner for z in result.plan.command if z.placed], [self.b])
        hidden, _ = table.depart(host, (self.c,))
        self.assertEqual([z.owner for z in hidden.plan.command if z.placed], [self.a])

    def test_phenomenon(self):
        table = self.table
        zone = next(z for z in table.plan.command if z.placed)
        face = replace(zone.placed[0], kind=Kind.PHENOMENON)
        planes = replace(table.planes, cards=tuple(
            replace(c, phenomenon=True) if c.ref.uid == face.uid else c for c in table.planes.cards))
        table = replace(table, planes=planes, plan=table.plan.with_zone(replace(zone, placed=(face,))))
        source = planes.sources(Ability.TRIGGERED)[0]
        grant = PlanarGrant(source, PlanarAbility("encounter", Ability.TRIGGERED))
        self.assertIs(table.before_priority(self.host, pending=(grant,)), table)
        item = StackItem("x", "x", "triggered_ability", self.a, "Encounter",
                         source_object_id=face.uid, context={"planar_generation": 0})
        self.host.state.stack.append(item)
        self.assertIs(table.before_priority(self.host, pending=()), table)
        _, staged = table.depart(self.host, (self.a,))
        self.assertEqual(staged.state.stack[0].controller, self.b)
        self.assertEqual(item.controller, self.a)
        item.source_object_id = "other"
        result = table.before_priority(self.host, pending=())
        self.assertEqual(next(c for c in result.planes.cards if c.ref.uid == face.uid).position,
                         Position.DECK)
        self.assertIs(result.before_priority(self.host, pending=()), result)
