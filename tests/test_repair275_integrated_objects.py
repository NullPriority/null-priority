import unittest
from dataclasses import replace
from unittest.mock import patch

from tests import test_source_death_legendary_counters as death
from tests import test_closure273_activation as activation
from tests.test_repair275_identity import make, row
from quorune.damage_source import DamageSourceSnapshot
from quorune.object_query import (ObjectDescription, ObjectQueryError, ObjectQuerySpec,
                                  contextual_you, query_objects)
from quorune.triggered_mana import ManaProduction, TapManaSource
from quorune.trigger_batches import TriggerBatchError, TriggerOccurrence


class Sources(unittest.TestCase):
    def test_production(self):
        card = row(make("battlefield"))
        tap = TapManaSource(card.object_id, card.logical_object_id, card.ref,
                            frozenset({"land"}), frozenset(), frozenset())
        mana = ManaProduction("B", {"G": 1}, tap)
        self.assertEqual((), mana.outputs(()))
        damage = DamageSourceSnapshot(card.ref, card.object_id, card.logical_object_id,
                                      "B", "A", "graveyard")
        self.assertEqual(card.logical_object_id + "|graveyard", damage.identity_key)
        for event, current in ((mana, card), (damage, replace(card, zone="graveyard"))):
            description = ObjectDescription.for_source(ObjectQuerySpec(), event)
            self.assertEqual((current,), query_objects((
                replace(current, known_to_actor=False), current,
                replace(current, logical_object_id="other")), description))
        for invalid in (replace(mana, tap=None), replace(mana, bundle={"G": 0})):
            with self.assertRaises(ObjectQueryError):
                ObjectDescription.for_source(ObjectQuerySpec(), invalid)


class Context(unittest.TestCase):
    def fixture(self, cls):
        cls.setUpClass()
        self.addCleanup(cls.doClassCleanups)
        self.addCleanup(cls.tearDownClass)
        return cls()

    def test_repair275_integrated_objects_Context_announcement(self):
        case = self.fixture(activation.AnnouncementTests)
        with patch("quorune.object_query.contextual_you", wraps=contextual_you) as read:
            engine, source, plan, response = case.channel()
        read.assert_any_call(source, attempting_player="B")
        self.assertEqual("B", plan.seat)
        with self.assertRaises(ObjectQueryError):
            contextual_you(source, attempting_player=" ")

    def test_waiting(self):
        case = self.fixture(death.SourceDeathLegendaryCountersTests)
        game = case.session(1341011)
        source = case.aerith(game, seat="B", plus=3)
        case.add(game.engine, "Isamaru, Hound of Konda")
        case.add(game.engine, "Garth One-Eye", seat="B")
        spells = [case.add(game.engine, name, zone="hand") for name in
                  ("Act of Treason", "Feign Death", "Go for the Throat")]
        case.ready(game, {"R": 1, "B": 2, "C": 3})
        for spell in spells[:2]:
            case.cast(game, "A", spell, [source.ref])
            case.settle(game)
        case.cast(game, "A", spells[2], [source.ref])
        case.resolve_top(game)
        batch, = game.state.pending_trigger_batches
        group, = batch.groups
        dying = next(i for i in group.items if i.payload["semantic_key"].startswith(source.oracle_id + ":"))
        returning = next(i for i in group.items if i.ref != dying.ref)
        self.assertEqual("A", contextual_you(dying))
        with self.assertRaises(TriggerBatchError):
            TriggerOccurrence.from_dict(dict(dying.to_dict(), controller=" "))
        result = game.act("pilot:A", {"action_id": "order", "triggers": [dying.ref, returning.ref]})
        self.assertTrue(result.ok, result.summary)
        case.resolve_top(game)
        self.assertEqual("B", contextual_you(game.state.cards[source.object_id]))
        self.assertEqual("A", contextual_you(case.death_trigger(game, source)))
        self.assertEqual("A", contextual_you(TriggerOccurrence.from_dict(dying.to_dict())))
