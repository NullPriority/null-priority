"""CR 701.20a-b. A reveal is public for its own duration and never moves a card."""

from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import test_fixed_reveal_additional_costs as costs
import test_miracle_model as miracles
from quorune.drawing.miracle_triggers import miracle_reveal_active
from quorune.effect_runtime.hand_inspection import (
    begin_stack_cost_hand_reveal,
    cleanup_stack_cost_hand_reveals,
    commit_hand_inspection,
    has_current_stack_reveal,
)
from quorune.errors import GameRuleError
from quorune.forecast import begin_forecast_reveal, end_forecast_reveal
from quorune.forecast_model import FORECAST_REVEAL_FIELD
from quorune.model import StackItem
from quorune.rules.hand_inspection import InspectHandIntent
from quorune.trigger_processing import begin_pending_trigger_batch
from quorune.record import authoritative_state_hash
from quorune.trigger_batches import create_pending_trigger_batch
from quorune.zone_trigger_events import ZoneTransitionKind


def selection(card):
    return dict(object_id=card.object_id, logical_object_id=card.logical_object_id,
                ref=card.ref, player=card.owner, oracle_id=card.oracle_id, name=card.printed_name)


class HandRevealScopeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    fixture = costs.FixedRevealCostRuntimeTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    add = fixture.add
    checkpoint = fixture.checkpoint
    resolve = fixture.resolve
    replay = fixture.replay
    fund = fixture.fund
    offered = fixture.offered

    def cast_revealing(self):
        game = self.session(7012001)
        spell = self.add(game.engine, "Goldmeadow Stalwart", zone="hand", ref="cast-source")
        shown = self.add(game.engine, "Goldmeadow Stalwart", zone="hand", ref="shown-card")
        hidden = self.add(game.engine, "Generic Bound Growth", zone="hand", ref="private-card")
        shown.revealed_to = ["C"]
        self.fund(game, {"W": 1})
        offer = self.offered(game, spell)
        option = next(o for o in offer["cost_options"] if "Reveal" in o["label"])
        identity = (shown.object_id, shown.logical_object_id, shown.ref, shown.zone_change_counter)
        start = len(game.state.events)
        result = game.act("pilot:A", {
            "action_id": offer["id"], "cost_option": option["id"],
            "reveal_cards": [shown.ref], "pay": "auto",
        })
        self.assertTrue(result.ok, result.summary)
        current = game.state.cards[shown.object_id]
        self.assertEqual(identity, (current.object_id, current.logical_object_id,
                                    current.ref, current.zone_change_counter))
        self.assertIn(current.object_id, game.state.players["A"].zones["hand"])
        self.assertEqual("hand", current.zone)
        changes = [e.code for e in game.state.events[start:] if shown.object_id in e.changed_objects]
        self.assertEqual(["card.reveal"], changes)
        self.assertTrue(has_current_stack_reveal(game.state.stack[-1], current))
        return game, current, hidden

    def test_reveal_preserves_hand_incarnation_but_discard_and_return_do_not(self):
        game, card, _ = self.cast_revealing()
        item = game.state.stack[-1]
        original = card.logical_object_id
        game.engine.move_card(card.object_id, "graveyard", reason="Discard revealed card",
                              semantic_events=True, transition_kind=ZoneTransitionKind.DISCARD)
        discarded = game.state.cards[card.object_id]
        self.assertEqual("graveyard", discarded.zone)
        self.assertNotIn(card.object_id, game.state.players["A"].zones["hand"])
        self.assertIn(card.object_id, game.state.players["A"].zones["graveyard"])
        self.assertNotEqual(original, discarded.logical_object_id)
        self.assertFalse(has_current_stack_reveal(item, discarded))
        grave_id = discarded.logical_object_id
        game.engine.move_card(card.object_id, "hand", reason="Return after discard")
        returned = game.state.cards[card.object_id]
        self.assertNotIn(returned.logical_object_id, (original, grave_id))
        self.assertFalse(has_current_stack_reveal(item, returned))
        returned.revealed_to = ["D"]
        cleanup_stack_cost_hand_reveals(game.engine, item)
        self.assertEqual(["D"], returned.revealed_to)

    def test_failed_stack_exit_rolls_back_reveal_and_can_resolve_again(self):
        game, card, _ = self.cast_revealing()
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "interrupted exit"), game.engine.transaction():
            item = game.state.stack.pop()
            cleanup_stack_cost_hand_reveals(game.engine, item)
            self.assertEqual(["C"], game.state.cards[card.object_id].revealed_to)
            raise GameRuleError("interrupted exit")
        self.assertEqual(before, authoritative_state_hash(game.state))
        restored = game.state.cards[card.object_id]
        self.assertTrue(has_current_stack_reveal(game.state.stack[-1], restored))
        self.assertEqual(list("ABCD"), restored.revealed_to)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["C"], game.state.cards[card.object_id].revealed_to)
        self.replay(game, load=True)

    def test_cost_visibility_replays_with_independent_private_hand(self):
        game, card, hidden = self.cast_revealing()
        resumed = self.replay(game, load=True)
        for branch in (game, resumed):
            self.assertEqual(set("ABCD"), set(branch.state.cards[card.object_id].revealed_to))
            for seat in "ABCD":
                hand = branch.packet("pilot:" + seat, full=True)["state"]["players"]["A"]
                refs = {r["id"] for r in hand["hand" if seat == "A" else "known_hand"]}
                self.assertIn(card.ref, refs)
                self.assertEqual(seat == "A", hidden.ref in refs)
            self.assertIsNone(self.resolve(branch))
            current = branch.state.cards[card.object_id]
            self.assertEqual(["C"], current.revealed_to)
            self.assertEqual(set("ABCD"), set(current.known_to))
            self.assertEqual(card.logical_object_id, current.logical_object_id)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(resumed.state))
        self.replay(resumed, load=True)


class OverlappingRevealTests(unittest.TestCase):
    def scope(self, baseline):
        card, trigger = miracles.MiracleRevealLifetimeTests().setup_card_and_trigger()
        card.revealed_to = list(baseline)
        card.known_to = ["A"]
        state = SimpleNamespace(
            stack=[], pending_trigger_batches=[], cards={card.object_id: card},
            players={"A": SimpleNamespace(zones={"hand": [card.object_id]})},
            turn_sequence=4, active_player="A", phase="beginning", step="upkeep",
        )
        host = SimpleNamespace(
            state=state, seats=tuple("ABCD"), active_seats=tuple("ABCD"), _log=Mock(),
            card_record=lambda c: SimpleNamespace(oracle_id=c.oracle_id, name=c.printed_name),
        )
        return host, card, trigger

    def pay(self, host, card, ref="S2"):
        item = StackItem(stack_id="stack-" + ref, ref=ref, kind="activated_ability",
                         controller="A", label="Reveal payment")
        begin_stack_cost_hand_reveal(host, selection(card), item=item, source_ref=card.ref)
        host.state.stack.append(item)
        return item

    def test_forecast_and_stack_cost_restore_original_audience_in_either_order(self):
        for baseline in ([], ["C"]):
            for forecast_first in (False, True):
                for end_forecast_first in (False, True):
                    with self.subTest(baseline=baseline, opened_first=forecast_first,
                                      closed_first=end_forecast_first):
                        host, card, _ = self.scope(baseline)
                        identity = selection(card)
                        if forecast_first:
                            begin_forecast_reveal(host, "A", card)
                        self.pay(host, card)
                        if not forecast_first:
                            begin_forecast_reveal(host, "A", card)
                        saved = deepcopy(host.state)
                        saved.stack = [StackItem.from_dict(row.to_dict()) for row in saved.stack]
                        saved.cards[card.object_id] = type(card).from_dict(card.to_dict())
                        self.assertEqual(baseline, saved.cards[card.object_id].annotations[
                            FORECAST_REVEAL_FIELD]["prior_revealed_to"])
                        for state in (host.state, saved):
                            host.state = state
                            current = state.cards[card.object_id]
                            if end_forecast_first:
                                end_forecast_reveal(host, current)
                            else:
                                cleanup_stack_cost_hand_reveals(host, state.stack.pop())
                            self.assertEqual(list("ABCD"), current.revealed_to)
                            if end_forecast_first:
                                cleanup_stack_cost_hand_reveals(host, state.stack.pop())
                            else:
                                end_forecast_reveal(host, current)
                            self.assertEqual(baseline, current.revealed_to)
                            self.assertEqual(list("ABCD"), current.known_to)
                            self.assertEqual(identity, selection(current))
                            self.assertNotIn(FORECAST_REVEAL_FIELD, current.annotations)
                        self.assertEqual(["card.reveal", "card.reveal"],
                                         [call.args[1] for call in host._log.call_args_list])

    def test_resolving_subset_and_cost_do_not_inherit_forecast_publicity(self):
        host, card, _ = self.scope(["C"])
        host._require_seat = Mock()
        host.display_name = lambda oid: host.state.cards[oid].printed_name
        begin_forecast_reveal(host, "A", card)
        paid = self.pay(host, card)
        resolving = StackItem(
            stack_id="resolve", ref="S3", kind="spell", controller="B",
            label="Select from hand", context={"currently_resolving": True},
        )
        host.state.stack.append(resolving)
        intent = InspectHandIntent(
            actor="B", player="A", refs=(card.ref,), reason="Select from hand",
            public=True, scoped_stack_ref=resolving.ref,
        )
        self.assertEqual((card.ref,), commit_hand_inspection(host, intent))
        self.assertTrue(has_current_stack_reveal(resolving, card))
        end_forecast_reveal(host, card)
        cleanup_stack_cost_hand_reveals(host, paid)
        self.assertFalse(has_current_stack_reveal(paid, card))
        self.assertEqual(list("ABCD"), card.revealed_to)
        cleanup_stack_cost_hand_reveals(host, resolving)
        self.assertEqual(["C"], card.revealed_to)
        self.assertEqual(list("ABCD"), card.known_to)
        self.assertEqual({"currently_resolving": True}, resolving.context)

    def test_copied_payment_is_not_an_owner_when_forecast_expires(self):
        host, card, _ = self.scope([])
        item = self.pay(host, card)
        copied = deepcopy(item)
        copied.stack_id, copied.ref = "copy", "S3"
        copied.context["copied_from_stack"] = item.ref
        host.state.stack.append(copied)
        begin_forecast_reveal(host, "A", card)
        cleanup_stack_cost_hand_reveals(host, item)
        self.assertEqual(list("ABCD"), card.revealed_to)
        self.assertFalse(has_current_stack_reveal(copied, card))
        end_forecast_reveal(host, card)
        self.assertEqual([], card.revealed_to)
        card.revealed_to = ["D"]
        cleanup_stack_cost_hand_reveals(host, copied)
        self.assertEqual(["D"], card.revealed_to)

    def test_old_forecast_and_cost_cannot_authorize_or_erase_a_returned_card(self):
        host, card, _ = self.scope(["C"])
        begin_forecast_reveal(host, "A", card)
        old_item = self.pay(host, card)
        previous = selection(card)
        # The movement owner normally removes Forecast at departure. Exercise
        # the saved-frame boundary with an obsolete annotation still present.
        card.zone_change_counter += 2
        card.ref = "returned-card"
        card.revealed_to = ["D"]
        card.known_to = ["A"]
        host._log.reset_mock()
        self.assertFalse(has_current_stack_reveal(old_item, card))
        with self.assertRaises(GameRuleError):
            self.pay(host, card, "S4")
        with self.assertRaises(GameRuleError):
            begin_stack_cost_hand_reveal(host, previous, item=old_item, source_ref=card.ref)
        host._log.assert_not_called()
        self.assertEqual(["A"], card.known_to)
        self.assertEqual(["D"], card.revealed_to)
        end_forecast_reveal(host, card)
        self.assertNotIn(FORECAST_REVEAL_FIELD, card.annotations)
        self.assertEqual(["D"], card.revealed_to)
        current = self.pay(host, card, "S4")
        cleanup_stack_cost_hand_reveals(host, old_item)
        self.assertTrue(has_current_stack_reveal(current, card))
        self.assertEqual(list("ABCD"), card.revealed_to)
        cleanup_stack_cost_hand_reveals(host, current)
        self.assertEqual(["D"], card.revealed_to)

    def test_failed_forecast_exit_preserves_its_frame_until_the_stack_is_valid(self):
        host, card, _ = self.scope(["B"])
        item = self.pay(host, card)
        begin_forecast_reveal(host, "A", card)
        ledger = item.context["casting_hand_reveals"]
        ledger["schema_version"] = True
        before = deepcopy(host.state)
        host._log.reset_mock()
        with self.assertRaises(GameRuleError):
            end_forecast_reveal(host, card)
        self.assertEqual(before, host.state)
        host._log.assert_not_called()
        ledger["schema_version"] = 1
        end_forecast_reveal(host, card)
        self.assertEqual(list("ABCD"), card.revealed_to)
        cleanup_stack_cost_hand_reveals(host, item)
        self.assertEqual(["B"], card.revealed_to)

    def test_never_stacked_trigger_expires_at_placement_without_ending_cost(self):
        host, card, trigger = self.scope(["C"])
        trigger.controller = "B"  # Control changed without moving the drawn card.
        batch = create_pending_trigger_batch(
            batch_id="batch-1", ref="TB1", items=[trigger.to_dict()],
            apnap_order=tuple("ABCD"), turn_sequence=4, priority_epoch=1,
        )
        host.state.pending_trigger_batches.append(batch)
        paid = self.pay(host, card)
        self.assertTrue(miracle_reveal_active(host.state, card))
        # The trigger controller no longer participates at the priority check.
        host.apnap_order = lambda: tuple("ACD")
        self.assertFalse(begin_pending_trigger_batch(host))
        self.assertEqual([], host.state.pending_trigger_batches)
        self.assertEqual([paid], host.state.stack)
        self.assertFalse(miracle_reveal_active(host.state, card))
        self.assertTrue(has_current_stack_reveal(paid, card))
        self.assertEqual(list("ABCD"), card.revealed_to)
        cleanup_stack_cost_hand_reveals(host, host.state.stack.pop())
        self.assertEqual(["C"], card.revealed_to)
        self.assertEqual(list("ABCD"), card.known_to)

    def test_original_trigger_survives_cost_and_copy_cannot_extend_it(self):
        host, card, trigger = self.scope([])
        host.state.stack.append(trigger)
        self.pay(host, card)
        cleanup_stack_cost_hand_reveals(host, host.state.stack.pop())
        self.assertEqual([], card.revealed_to)
        self.assertTrue(miracle_reveal_active(host.state, card))
        copied = deepcopy(trigger)
        copied.stack_id, copied.ref = "stack-copy", "S3"
        host.state.stack.append(copied)
        host.state.stack.remove(trigger)
        self.assertFalse(miracle_reveal_active(host.state, card))
        self.assertEqual(list("ABCD"), card.known_to)

    def test_malformed_forecast_does_not_consume_any_cost_or_leak_new_information(self):
        host, first, _ = self.scope(["C"])
        second = deepcopy(first)
        second.object_id = "card-2"
        second.ref = "P3"
        second.revealed_to = ["D"]
        host.state.cards[second.object_id] = second
        host.state.players["A"].zones["hand"].append(second.object_id)
        item = self.pay(host, first)
        begin_forecast_reveal(host, "A", second)
        begin_stack_cost_hand_reveal(host, selection(second), item=item, source_ref=second.ref)
        frame = second.annotations[FORECAST_REVEAL_FIELD]
        frame["subject"]["logical_object_id"] = "stale"
        before = deepcopy(host.state)
        host._log.reset_mock()
        with self.assertRaises(GameRuleError):
            cleanup_stack_cost_hand_reveals(host, item)
        self.assertEqual(before, host.state)
        with self.assertRaises(GameRuleError):
            self.pay(host, second, "S4")
        self.assertEqual(before, host.state)
        host._log.assert_not_called()
        frame["subject"]["logical_object_id"] = second.logical_object_id
        cleanup_stack_cost_hand_reveals(host, item)
        self.assertEqual(["C"], first.revealed_to)
        self.assertEqual(list("ABCD"), second.revealed_to)
        end_forecast_reveal(host, second)
        self.assertEqual(["D"], second.revealed_to)
