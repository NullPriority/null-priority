"""Reissue a CR 702.154d declaration by replaying the previous priority round."""

import unittest
from unittest.mock import patch

from common import ROOT  # activate the repository test imports
import test_impl242_16 as links
from quorune.engine import TURN_STEPS
from quorune.errors import GameRuleError
from quorune.rules import enlist
from quorune.record import authoritative_state_hash
from quorune.scalar_effect_amount_model import SCALAR_REFERENCE_CONTEXT, ScalarAmountOrigin


class EnlistReplayTests(unittest.TestCase):
    # Reuse the two independently compiled keyword instances without
    # inheriting or re-running the other class's test methods.
    setUpClass = classmethod(links.EnlistLinkTests.setUpClass.__func__)
    session = links.EnlistLinkTests.session
    add = links.EnlistLinkTests.add
    setup_attack = links.EnlistLinkTests.setup_attack
    checkpoint = links.EnlistLinkTests.checkpoint
    replay = links.EnlistLinkTests.replay
    declare = links.EnlistLinkTests.declare
    assert_trigger_log = links.EnlistLinkTests.assert_trigger_log
    order_triggers = links.EnlistLinkTests.order_triggers
    resolve = links.EnlistLinkTests.resolve
    stats = links.EnlistLinkTests.stats

    def before_declaration(self):
        game, source, left, right = self.setup_attack(154255)
        state = game.state
        state.started = True
        state.active_player = "A"
        state.phase, state.step = "combat", "beginning_combat"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)
        for seat in "ABCD":
            self.assertEqual("priority", game.state.pending_decision.kind)
            result = game.act("pilot:" + seat, {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual("combat.attackers", game.state.pending_decision.kind)
        return game, source, left, right

    def pending_row(self, game):
        before = authoritative_state_hash(game.state)
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        row, = game.packet("pilot:A", full=True)["decision"]["ctx"]["enlist"]
        self.assertEqual(before, authoritative_state_hash(game.state))
        return row

    def test_legacy_pending_checkpoint_paid_by_donor_list(self):
        game, source, left, right = self.setup_attack(154254)
        links.EnlistLinkTests.attacks(self, game)
        # Recreate the pending checkpoint schema before keyed offers.
        # This exercises resumption, not regeneration from older commands.
        captured, = game.state.pending_decision.payload_by_actor["A"]["enlist"]
        del captured["instance_keys"]
        self.checkpoint(game)
        row = self.pending_row(game)
        self.assertEqual({"value", "label", "options", "maximum"}, set(row))
        self.assertEqual(2, row["maximum"])
        self.assertEqual(source.ref, row["value"])
        self.assertCountEqual([left.ref, right.ref], [option["value"] for option in row["options"]])
        keys = sorted(p.key for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                      if p.provenance.get("template_id") == "printed-enlist-reflexive-growth-v1")
        self.assertEqual(2, len(keys))
        game = self.replay(game, load=True)
        self.assertEqual(row, self.pending_row(game))
        self.declare(game, source, [right.ref, right.ref], reject=True)
        self.declare(game, source, [right.ref, left.ref])
        self.order_triggers(game)
        game = self.replay(game, load=True)
        self.assert_trigger_log(game, source, keys)
        self.assertEqual({keys[0]: right.ref, keys[1]: left.ref}, {
            item.semantic_key: item.context[SCALAR_REFERENCE_CONTEXT][ScalarAmountOrigin.EVENT_OBJECT.value]["ref"]
            for item in game.state.stack
        })
        self.assertEqual([f"Enlist {source.ref}"] * 2, [item.label for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((5, 3), self.stats(game, source))
        self.replay(game, load=True)

    def test_current_offer_regenerated_and_only_second_instance_paid(self):
        game, source, left, right = self.before_declaration()
        row = self.pending_row(game)
        first, second = row["instance_keys"]
        game = self.replay(game, load=True)
        self.assertEqual(row, self.pending_row(game))
        for bad in ([left.ref, None], {first: left.ref, second: []},
                    {first: left.ref, second: left.ref}, [left.ref, right.ref, left.ref]):
            self.declare(game, source, bad, reject=True)
            self.assertEqual(row, self.pending_row(game))
        self.declare(game, source, {second: right.ref})
        game = self.replay(game, load=True)
        self.assertFalse(game.state.cards[left.object_id].tapped)
        self.assertTrue(game.state.cards[right.object_id].tapped)
        self.assert_trigger_log(game, source, [second])
        item, = game.state.stack
        self.assertEqual(second, item.semantic_key)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((3, 3), self.stats(game, source))
        self.replay(game, load=True)

    def test_invalid_second_payment_rejected_before_fixed_tap_preparation(self):
        game, source, left, right = self.setup_attack(154257)
        links.EnlistLinkTests.attacks(self, game)
        first, second = self.pending_row(game)["instance_keys"]
        chosen = [(source, "D")]
        before = authoritative_state_hash(game.state)
        with patch.object(enlist, "prepare_fixed_tap_cost", side_effect=AssertionError):
            for bad in ([left.ref, left.ref], [right.ref, None], {first: left.ref, second: left.ref},
                        {first: left.ref, second: source.ref}, {first: left.ref, second: [right.ref]}):
                with self.subTest(selection=bad), self.assertRaises(GameRuleError):
                    enlist.prepare_enlist_costs(game.engine, "A", chosen, {source.ref: bad})
        self.assertEqual(before, authoritative_state_hash(game.state))
