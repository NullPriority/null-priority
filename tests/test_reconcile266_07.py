import unittest
from unittest.mock import patch

import test_reconcile261_07 as bands
from inherited_composition_fixture import InheritedNativeFixture
from quorune import block_transition_engine_adapter as adapter
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.record import authoritative_state_hash
from quorune.zone_transitions import ZoneTransitionOwner


class BlockingEntryTests(InheritedNativeFixture, unittest.TestCase):
    setUp = bands.BandEffectTests.setUp

    def enter(self, seat, stale=False):
        body = self.add(self.engine, "Generic Bound Body", seat=seat, zone="hand", ref=f"guard-{seat}-{stale}")
        target = self.engine.state.cards[self.ids[0]]
        identity = ContinuousObjectIdentity(target.object_id, "old" if stale else target.logical_object_id)
        with self.engine.transaction():
            ZoneTransitionOwner(self.engine).move_cards_simultaneously(
                [(body.object_id, "battlefield")], reason="specified blocker", tapped=True,
                destination_controllers={body.object_id: seat},
                blocking_entries={body.object_id: identity},
            )
        self.assertEqual("battlefield", body.zone)
        self.assertTrue(body.tapped)
        return body

    def test_specified_entry(self):
        self.assertIsNone(self.enter("C").blocking)
        self.assertIsNone(self.enter("B", stale=True).blocking)
        self.assertFalse(self.engine.state.combat.blockers)
        with patch.object(adapter, "_block_transition_trigger_items",
                          wraps=adapter._block_transition_trigger_items) as triggers:
            body = self.enter("B")
        self.assertEqual({oid: [body.object_id] for oid in self.ids}, self.engine.state.combat.blockers)
        triggers.assert_called_once()
        self.assertTrue(triggers.call_args.kwargs["put_blocking"])

    def test_entry_rollback(self):
        before = authoritative_state_hash(self.engine.state)
        with self.assertRaisesRegex(RuntimeError, "dispatch"), self.engine.transaction():
            with patch.object(adapter, "_block_transition_trigger_items", side_effect=RuntimeError("dispatch")):
                self.enter("B")
        self.assertEqual(before, authoritative_state_hash(self.engine.state))
