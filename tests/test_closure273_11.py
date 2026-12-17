from unittest import TestCase
import test_hand_exile_mana_source as guides
from quorune.mana_activation import complete_mana_plan_activations
from quorune.mana_provenance import (
    ManaProvenanceError, PlanningManaPool, mana_origin_lots, transfer_unspent_mana,
)


class ProducerTests(TestCase):
    def test_exile_origin(self):
        fixture = guides.HandExileManaNativeTests()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        session = fixture.session(60561)
        guide = fixture.card(session, "A", "Elvish Spirit Guide")
        ref = guide.ref
        offer = fixture.offer(session, "A", source=ref)

        def activate():
            result = session.act("pilot:A", {"action_id": offer["id"]})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("exile", session.state.cards[guide.object_id].zone)
            lot, = mana_origin_lots(session.state.players["A"])
            self.assertEqual(ref, lot.source_ref)
            self.assertEqual({"G": 1}, dict(lot.bundle))

        fixture.replay_after(session, activate)

    def test_invalid_restriction_before_transfer(self):
        sender = PlanningManaPool({"U": 1}, {})
        recipient = PlanningManaPool({"R": 1}, {"restricted_mana": {False: {"R": 1}}})
        with self.assertRaises(ManaProvenanceError):
            transfer_unspent_mana(sender, recipient)
        self.assertEqual({"U": 1}, sender.mana_pool)
        self.assertEqual({"R": 1}, recipient.mana_pool)

    def test_invalid_journal_before_tap(self):
        import test_impl247_17 as origins
        from common import find_fixture_card

        fixture = origins.OriginRuntimeTests()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        engine = fixture.engine()
        island = find_fixture_card(engine, "A", "Island")
        engine.move_card(island.object_id, "battlefield", controller="A", log=False)
        engine.state.players["A"].stats["mana_provenance_v1"] = {}
        with self.assertRaises(ManaProvenanceError):
            complete_mana_plan_activations(engine, "A", [
                {"source": island.object_id, "source_ref": island.ref, "bundle": {"U": 1}},
            ])
        self.assertFalse(island.tapped)
