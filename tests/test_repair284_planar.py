import unittest
from dataclasses import replace
from unittest.mock import patch

from common import keep_all, load_assets
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import StackItem
from quorune.planar import PlanarSetup
from quorune.rules.planes import Ability, PlanarAbility, Position
from quorune.session import CommanderSession, PlanechasePreparation
from quorune.variant_setup import Card, Kind, Seat
from tests import test_repair274_planar as fixtures
from tests.test_planar_roll import SAMPLE


class CatalogSession(unittest.TestCase):
    def test_repair284_planar_CatalogSession_open(self):
        db, _, _ = load_assets()
        decks = dict.fromkeys("ABCD", DeckDefinition("Deck", [DeckEntry("Wastes", 60)], []))
        seats = tuple(Seat(s, tuple(Card(s + str(i), str(i), Kind.PLANE, True)
                                    for i in range(10))) for s in decks)
        slot = PlanarAbility("observe", Ability.STATIC)
        printed = {c.uid: (slot,) for seat in seats for c in seat.supplement}
        engine = PlanechasePreparation.open_engine(
            db, decks, seats, seed=4, printed=printed, die=("planeswalker", "chaos") + ("blank",) * 4,
        )
        self.assertIsNone(engine.state.planar_table)
        printed.clear()
        session = CommanderSession._from_opening(db, decks, engine)
        keep_all(session)
        table = session.state.planar_table
        grant, = table.planes.grants(Ability.STATIC)
        self.assertEqual(grant.ability, slot)
        self.assertEqual(grant.source.controller, session.state.active_player)
        self.assertEqual(grant.source.ref.uid, table.deck_for(session.state.active_player).placed[0].uid)
        self.assertFalse(table.walks)

    def setUp(self):
        f = self.f = fixtures.PlanarRepair()
        f.setUp()
        plan = f.unopened()
        zone = next(z for z in plan.command if z.owner == f.a)
        face = replace(zone.deck[1], kind=Kind.PHENOMENON)
        plan = plan.with_zone(replace(zone, deck=(zone.deck[0], face) + zone.deck[2:]))
        catalog = {c.uid: () for z in plan.command for c in z.deck}
        catalog[face.uid] = (PlanarAbility("encounter", Ability.TRIGGERED),)
        self.table = PlanarSetup.open_table(plan, f.state, printed=catalog)
        f.state.planar_table = self.table
        f.turn(f.a)

    def test_repair284_planar_CatalogSession_encounter(self):
        f = self.f
        table = self.table.instruct_walk(f.host, f.a)
        uid = table.walks[-1].destination.uid
        item = StackItem("e", "e", "triggered_ability", f.a, "Encounter",
                         source_object_id=uid, semantic_key="foreign", context={"planar_generation": 0})
        f.state.stack.append(item)
        with self.assertRaises(ValueError):
            table.stabilize_phenomena(f.host)
        with self.assertRaises(ValueError):
            table.commit_departure(f.host, (f.a,))
        self.assertIs(f.state.planar_table, table)
        self.assertEqual(item.controller, f.a)
        item.semantic_key = "encounter"
        self.assertFalse(table.stabilize_phenomena(f.host))
        table.commit_departure(f.host, (f.a,))
        self.assertEqual(item.controller, f.b)
        self.assertEqual(f.state.planar_table.walks[-1].controller, f.b)

    def test_repair284_planar_CatalogSession_origins(self):
        f = self.f
        zone = self.table.deck_for(f.b)
        ref = self.table._ref(zone.deck[0].uid, Position.DECK)
        table = replace(self.table, plan=self.table.plan.with_zone(zone.reveal_after(0)),
                        planes=self.table.planes.transition(ref, Position.FACE_UP))
        f.state.planar_table = table
        walked = table.instruct_walk(f.host, f.a)
        self.assertIn(ref, walked.walks[-1].origins)
        self.assertEqual(len(walked.walks[-1].origins), 2)
        self.assertEqual(walked.deck_for(f.b).deck[-1], zone.deck[0])
        edited = replace(zone.deck[0], english_name="changed")
        zone = replace(walked.deck_for(f.b), deck=zone.deck[1:] + (edited,))
        for bad in (replace(walked, walks=()), replace(walked, plan=walked.plan.with_zone(zone))):
            f.state.planar_table = bad
            with self.assertRaises(ValueError):
                bad.instruct_walk(f.host, f.a)
            self.assertIs(f.state.planar_table, bad)

    def test_repair284_planar_CatalogSession_alias(self):
        f = self.f
        with patch(SAMPLE, return_value=2):
            rolled, host = self.table.forced(f.host, f.a)
        item, = host.state.stack
        host.state.stack.insert(0, replace(item, stack_id="duplicate"))
        with self.assertRaises(ValueError):
            rolled.commit_departure(host, (f.a,))
        self.assertEqual(len(host.state.stack), 2)
        host.state.stack.pop(0)
        rolled.commit_departure(host, (f.a,))
        self.assertFalse(host.state.stack)
