import unittest
from unittest.mock import patch

import test_reconcile261_07 as bands
from inherited_composition_fixture import InheritedNativeFixture
from quorune import block_transition_engine_adapter as adapter
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.record import authoritative_state_hash
from quorune.zone_transitions import ZoneTransitionOwner


class BlockingArrival(InheritedNativeFixture, unittest.TestCase):
    def setUp(self):
        bands.BandEffectTests.setUp(self)
        if self.engine.state.pending_decision:
            self.engine.permissions.close_decision()
        self.body = self.add(self.engine, "Generic Bound Body", seat="B", zone="hand")
        self.refs = [self.engine.state.cards[oid].ref for oid in self.ids]

    def start(self, attacker=None, controller="B"):
        with self.engine.transaction():
            ZoneTransitionOwner(self.engine).move_card_blocking(
                self.body.object_id, controller=controller, reason="blocking arrival",
                tapped=True, attacker=attacker)

    def test_repair290_block_BlockingArrival_choice(self):
        engine = self.engine
        self.start()
        pending = engine.state.pending_decision
        self.assertEqual(["B"], pending.actors)
        self.assertEqual({"B": {"attacker_refs": self.refs}}, pending.payload_by_actor)
        self.assertEqual("hand", self.body.zone)
        token = engine.permissions.capability_for("pilot:B").token
        before = authoritative_state_hash(engine.state)
        def answer(principal, ref):
            return engine.try_submit(token=token, principal=principal,
                                     action="choose", payload={"attacker": ref})
        self.assertFalse(answer("pilot:A", self.refs[0]).ok)
        self.assertFalse(answer("pilot:B", "unknown").ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        with patch.object(engine, "pump"), patch.object(
                adapter, "_block_transition_trigger_items",
                wraps=adapter._block_transition_trigger_items) as triggers:
            self.assertTrue(answer("pilot:B", self.refs[1]).ok)
            self.assertFalse(answer("pilot:B", self.refs[0]).ok)
        self.assertTrue(triggers.call_args.kwargs["put_blocking"])
        self.assertEqual({oid: [self.body.object_id] for oid in self.ids}, engine.state.combat.blockers)
        self.assertTrue(engine.state.cards[self.body.object_id].tapped)

    def test_repair290_block_BlockingArrival_stale(self):
        self.start()
        engine = self.engine
        decision = engine.state.pending_decision
        decision.continuation["choices"][self.refs[0]][1] = "old"
        before = authoritative_state_hash(engine.state)
        result = engine.try_submit(token=engine.permissions.capability_for("pilot:B").token,
                                   principal="pilot:B", action="choose", payload={"attacker": self.refs[0]})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_repair290_block_BlockingArrival_fixed(self):
        self.start(ContinuousObjectIdentity(self.ids[0], "old"))
        self.assertIsNone(self.engine.state.pending_decision)
        self.assertEqual("battlefield", self.body.zone)
        self.assertFalse(self.engine.state.combat.blockers)

    def test_no_defense(self):
        self.start(controller="A")
        self.assertIsNone(self.engine.state.pending_decision)
        self.assertEqual("battlefield", self.body.zone)
        self.assertFalse(self.engine.state.combat.blockers)
