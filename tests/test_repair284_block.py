import unittest
from unittest.mock import patch

import test_opponent_block_control as delegated
import test_impl241_02 as entry
from inherited_composition_fixture import InheritedNativeFixture
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.opponent_block_control import commit_accepted_block_payment
from quorune.zone_transitions import ZoneTransitionOwner


class PaymentTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(delegated.OpponentBlockControlTests.setUpClass.__func__)
    scene = delegated.OpponentBlockControlTests.scene

    def open_payment(self):
        taxes = []
        add = self.add

        def track(engine, name, *args, **kwargs):
            card = add(engine, name, *args, **kwargs)
            if name == "Block Cost Rule":
                taxes.append(card)
            return card

        with patch.object(self, "add", side_effect=track):
            game, _, attacker, blocker = self.scene(921908, taxed=True)
        result = game.act("pilot:A", {"action_id": "block", "blocks": {blocker.ref: attacker.ref}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("combat.block_payment", game.state.pending_decision.kind)
        return game, taxes[0], attacker, blocker

    def test_departed_tax_still_charges(self):
        game, tax, attacker, blocker = self.open_payment()
        ZoneTransitionOwner(game.engine).move_card(tax.object_id, "graveyard", reason="tax ends")
        result = game.act("pilot:B", {"action_id": "choose", "pay": True})
        self.assertTrue(result.ok, result.summary)
        land = next(card for card in game.state.cards.values() if card.ref == "block-cost-mana")
        self.assertTrue(land.tapped)
        self.assertEqual([blocker.object_id], game.state.combat.blockers[attacker.object_id])

    def test_resume_rejects_boolean_cursor_before_commit(self):
        game, _, _, _ = self.open_payment()
        decision = game.state.pending_decision
        frame = dict(decision.continuation)
        frame["blocker_cursor"] = bool(frame["blocker_cursor"])
        quote = decision.payload_by_actor["B"]
        before = authoritative_state_hash(game.state)
        with patch.object(game.engine, "_complete_blockers") as commit:
            with self.assertRaises(GameRuleError):
                commit_accepted_block_payment(game.engine, "B", {
                    "_delegated_blocker_frame": frame,
                    "_block_cost_lock": {key: quote[key] for key in ("costs", "requirements")},
                })
            commit.assert_not_called()
        self.assertEqual(before, authoritative_state_hash(game.state))


class EntryTests(InheritedNativeFixture, unittest.TestCase):
    setUp = entry.CombatEntryTests.setUp
    token = entry.CombatEntryTests.token
    put = entry.CombatEntryTests.put

    def test_simultaneous_entry_one_count_observation(self):
        attacker = self.token("A", attacking="B")
        self.put(attacker, self.token("B"))
        second, third = self.token("B"), self.token("B")
        with patch.object(self.engine, "_dispatch_semantic_event",
                          wraps=self.engine._dispatch_semantic_event) as dispatch:
            self.put(attacker, second, third)
        calls = dispatch.call_args_list
        self.assertEqual(["creature.becomes_blocked_by"] * 2, [call.args[0] for call in calls])
        self.assertEqual([(1, 3, True), (1, 3, False)], [
            (ctx["previous_block_counterpart_count"], ctx["block_counterpart_count"],
             ctx["first_block_count_observation"]) for ctx in (call.args[1] for call in calls)
        ])
