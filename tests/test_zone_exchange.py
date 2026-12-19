"""Exercise private exchange snapshots without admitting new card syntax."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_fixed_attachment_actions as fixed
from quorune.model import PlayerState
from quorune.record import authoritative_state_hash
from quorune.rules.zone_exchange import ZoneExchangePlan


class ZoneExchangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixed.FixedAttachmentActionRuntimeTests.setUpClass()
        cls.addClassCleanup(fixed.FixedAttachmentActionRuntimeTests.tearDownClass)

    def test_exchange_with_empty_group_rechecks_owners_and_incarnations(self):
        game = fixed.FixedAttachmentActionRuntimeTests().session(70112041, players=4)
        engine = game.engine
        left = tuple(engine.state.players["A"].zones["hand"])
        foreign = engine.state.players["B"].zones["hand"][0]
        self.assertTrue(left)
        before = authoritative_state_hash(engine.state)
        mixed = ZoneExchangePlan.hand_and_exile(engine.state, "A", (*left, foreign), ())
        self.assertFalse(mixed.commit(engine, reason="mixed"))
        duplicate = ZoneExchangePlan.hand_and_exile(engine.state, "A", (*left, left[0]), ())
        self.assertFalse(duplicate.commit(engine, reason="duplicate"))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        plan = ZoneExchangePlan.hand_and_exile(engine.state, "A", left, ())
        for oid in left:
            self.assertNotIn(oid, repr(plan))
        self.assertTrue(plan.commit(engine, reason="exchange"))
        self.assertEqual([], engine.state.players["A"].zones["hand"])
        self.assertCountEqual(left, engine.state.players["A"].zones["exile"])
        back = ZoneExchangePlan.hand_and_exile(engine.state, "A", (), left)
        self.assertTrue(back.commit(engine, reason="return"))
        self.assertCountEqual(left, engine.state.players["A"].zones["hand"])
        before = authoritative_state_hash(engine.state)
        self.assertFalse(plan.commit(engine, reason="stale"))
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_partial_batch_rolls_back_and_empty_hand_receives_library(self):
        game = fixed.FixedAttachmentActionRuntimeTests().session(70112061, players=4)
        engine = game.engine
        hand = tuple(engine.state.players["A"].zones["hand"])
        plan = ZoneExchangePlan.hand_and_exile(engine.state, "A", hand, ())
        move = engine._move_cards_simultaneously
        before = authoritative_state_hash(engine.state)
        with patch.object(engine, "_move_cards_simultaneously",
                          side_effect=lambda changes, **kw: move(changes[:1], **kw)):
            self.assertFalse(plan.commit(engine, reason="partial"))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertTrue(plan.commit(engine, reason="empty hand"))
        library = tuple(engine.state.players["A"].zones["library"])
        self.assertTrue(library)
        swap = ZoneExchangePlan.whole_hand_and_library(engine.state, "A")
        self.assertTrue(swap.commit(engine, reason="whole zones"))
        self.assertEqual([], engine.state.players["A"].zones["library"])
        self.assertCountEqual(library, engine.state.players["A"].zones["hand"])
        for seat in "BCD":
            rendered = str(game.projector._snapshot("pilot:" + seat))
            self.assertNotIn(engine.state.cards[library[0]].ref, rendered)

    def test_both_empty_do_not_request_movement(self):
        state = SimpleNamespace(players={"A": PlayerState("A", "Alice")}, cards={})
        host = SimpleNamespace(state=state, active_seats=("A",))
        plan = ZoneExchangePlan.whole_hand_and_library(state, "A")
        self.assertFalse(plan.commit(host, reason="empty"))
        self.assertEqual([], state.players["A"].zones["library"])
        self.assertEqual([], state.players["A"].zones["hand"])
