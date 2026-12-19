"""CR 701.59a–c. Exercise real zone transitions without granting card support."""

from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from quorune.errors import GameRuleError
from quorune.model import GameState, StackItem
from quorune.record import authoritative_state_hash
from quorune.rules.collect_evidence import (
    EvidenceCost, collect_evidence, evidence_collected, offer_evidence,
)
from quorune.zone_transitions import ZoneTransitionOwner


class CollectEvidenceTests(InheritedNativeFixture, unittest.TestCase):
    def setUp(self):
        self.game = self.session(7015901)
        self.engine = self.game.engine
        self.two = self.add(self.engine, "Grizzly Bears", zone="graveyard")
        self.four = self.add(self.engine, "Control Magic", zone="graveyard")
        self.other = self.add(self.engine, "Murder", zone="graveyard", seat="B")
        self.cost = EvidenceCost(5, "additional:1")
        self.blocked = set()

    def allowed(self, card):
        return card.object_id not in self.blocked

    def offer(self, spell=None):
        return offer_evidence(self.engine, "A", self.cost, can_exile=self.allowed, spell=spell)

    def pay(self, selection, spell=None):
        return collect_evidence(self.engine, "A", self.cost, selection,
                                can_exile=self.allowed, spell=spell)

    def views(self):
        for seat in "ABC":
            self.game.drop_projection_cursor("fresh:" + seat)
        return [json.dumps(self.game.packet("pilot:" + seat, full=True, cursor_key="fresh:" + seat),
                           sort_keys=True) for seat in "ABC"]

    def test_own_distinct_overpayment_in_one_batch(self):
        before = authoritative_state_hash(self.engine.state)
        initial = self.views()
        offer = self.offer()
        chosen = offer.choose((self.four.ref, self.two.ref))
        self.assertEqual(chosen, offer.choose((self.two.ref, self.four.ref)))
        self.assertEqual([2, 4], sorted(row.value for row in chosen.cards))
        self.assertEqual(before, authoritative_state_hash(self.engine.state))
        self.assertEqual(initial, self.views())
        self.assertIsNone(self.pay(chosen))
        self.assertEqual("graveyard", self.other.zone)
        self.assertEqual({"exile"}, {self.two.zone, self.four.zone})
        self.assertEqual(self.two.zone_timestamp, self.four.zone_timestamp)
        for view in self.views():
            self.assertIn("Control Magic", view)
            self.assertIn("Grizzly Bears", view)
            self.assertNotIn("additional:1", view)

    def test_repeated_insufficient_foreign_and_forged_choices(self):
        offer = self.offer()
        before = authoritative_state_hash(self.engine.state)
        for refs in ((self.four.ref,), (self.four.ref,) * 2, (), (self.other.ref, self.two.ref)):
            with self.subTest(refs=refs), self.assertRaises(GameRuleError):
                offer.choose(refs)
        with self.assertRaises(GameRuleError):
            self.pay(replace(offer, cards=(replace(offer.cards[0], value=99),)))
        with self.assertRaises(GameRuleError):
            collect_evidence(self.engine, "B", self.cost, offer, can_exile=self.allowed)
        self.assertEqual(before, authoritative_state_hash(self.engine.state))

    def test_only_four_exilable_suppresses_choice_and_invalidates_offer(self):
        selected = self.offer()
        self.blocked.add(self.two.object_id)
        self.assertIsNone(self.offer())
        before = authoritative_state_hash(self.engine.state)
        with self.assertRaises(GameRuleError):
            self.pay(selected)
        self.assertEqual(before, authoritative_state_hash(self.engine.state))
        self.cost = EvidenceCost(4, self.cost.link)
        self.assertEqual([self.four.ref], [row.ref for row in self.offer().cards])

    def test_same_card_back_in_graveyard_is_stale(self):
        selected = self.offer()
        for destination in ("exile", "graveyard"):
            self.engine.move_card(self.two.object_id, destination, reason="Fixture zone change")
        self.assertIsNotNone(self.offer())
        before = authoritative_state_hash(self.engine.state)
        with self.assertRaises(GameRuleError):
            self.pay(selected)
        self.assertEqual(before, authoritative_state_hash(self.engine.state))

    def test_partial_transition_rolls_back_events_and_zones(self):
        selected = self.offer()
        before = authoritative_state_hash(self.engine.state)
        move = ZoneTransitionOwner.move_cards_simultaneously

        def incomplete(owner, changes, **kwargs):
            return move(owner, changes[:1], **kwargs)

        with patch.object(ZoneTransitionOwner, "move_cards_simultaneously", incomplete):
            with self.assertRaisesRegex(GameRuleError, "did not reach exile"):
                self.pay(selected)
        self.assertEqual(before, authoritative_state_hash(self.engine.state))
        self.assertEqual(selected, self.offer())

    def test_receipt_round_trip_is_linked_and_cannot_repay(self):
        # Supply the descriptor explicitly at the rules boundary. The fixture
        # spell merely provides a real stack incarnation, never a new ability.
        card = self.add(self.engine, "Generic Bound Body", zone="hand")
        self.prepare(self.game, mana={"W": 1})
        self.checkpoint(self.game)
        self.cast(self.game, "A", card)
        item = self.engine.state.stack[-1]
        self.assertFalse(evidence_collected(item, self.cost))
        selected = self.offer(item)
        receipt = self.pay(selected, item)
        self.assertTrue(receipt.matches(item))
        finalized = replace(item, context={})
        receipt.bind(finalized)
        self.assertTrue(evidence_collected(finalized, self.cost))
        for wrong in (finalized, replace(item, context={}, stack_id="unpaid")):
            with self.assertRaises(GameRuleError):
                receipt.bind(wrong)
        checkpoint = GameState.from_dict(json.loads(json.dumps(self.engine.state.to_dict())))
        self.assertEqual(authoritative_state_hash(self.engine.state), authoritative_state_hash(checkpoint))
        self.assertTrue(evidence_collected(checkpoint.stack[-1], self.cost))
        self.assertEqual("exile", checkpoint.cards[self.two.object_id].zone)
        restored = StackItem.from_dict(json.loads(json.dumps(item.to_dict())))
        self.assertTrue(evidence_collected(restored, self.cost))
        self.assertTrue(evidence_collected(replace(restored, controller="B"), self.cost))
        self.assertFalse(evidence_collected(restored, EvidenceCost(5, "additional:2")))
        self.assertFalse(evidence_collected(replace(restored, stack_id="other"), self.cost))
        self.assertFalse(evidence_collected(replace(restored, card_object_id="other", mana_spent_counts=None), self.cost))
        self.assertFalse(evidence_collected(replace(restored, context={}), self.cost))
        before = authoritative_state_hash(self.engine.state)
        with self.assertRaises(GameRuleError):
            self.pay(selected, item)
        self.assertEqual(before, authoritative_state_hash(self.engine.state))

    def test_zero_does_not_require_a_card(self):
        self.cost = EvidenceCost(0, "optional")
        before = authoritative_state_hash(self.engine.state)
        self.pay(self.offer().choose(()))
        self.assertEqual(before, authoritative_state_hash(self.engine.state))

    def test_changed_value_rechecked_even_if_still_sufficient(self):
        selected = self.offer()
        lookup = self.engine.card_record

        def changed(engine, card):
            if card is self.two:
                return lookup(self.other)
            return lookup(card)

        before = authoritative_state_hash(self.engine.state)
        with patch.object(type(self.engine), "card_record", changed):
            self.assertEqual(7, sum(row.value for row in self.offer().cards))
            with self.assertRaisesRegex(GameRuleError, "stale"):
                self.pay(selected)
        self.assertEqual(before, authoritative_state_hash(self.engine.state))

    def test_private_card_cannot_enter_choice_or_receipt(self):
        private = self.add(self.engine, "Frost Lynx", zone="hand", seat="C")
        offer = self.offer()
        with self.assertRaises(GameRuleError):
            offer.choose((private.ref, self.four.ref))
        self.pay(offer)
        a, b, c = self.views()
        for packet in (a, b):
            self.assertNotIn(private.ref, packet)
            self.assertNotIn("Frost Lynx", packet)
        self.assertIn("Frost Lynx", c)
        self.assertEqual("hand", private.zone)

    def test_redirected_batch_has_no_partial_payment(self):
        move = ZoneTransitionOwner.move_cards_simultaneously

        def redirect(owner, changes, **kwargs):
            redirected = tuple((key, "hand" if key == self.two.object_id else zone)
                               for key, zone in changes)
            return move(owner, redirected, **kwargs)

        before = authoritative_state_hash(self.engine.state)
        with patch.object(ZoneTransitionOwner, "move_cards_simultaneously", redirect):
            with self.assertRaisesRegex(GameRuleError, "did not reach exile"):
                self.pay(self.offer())
        self.assertEqual(before, authoritative_state_hash(self.engine.state))

    def test_zero_receipt_blocks_duplicate_commit_with_eligible_cards_remaining(self):
        card = self.add(self.engine, "Generic Bound Body", zone="hand")
        self.prepare(self.game, mana={"W": 1})
        self.checkpoint(self.game)
        self.cast(self.game, "A", card)
        item = self.engine.state.stack[-1]
        self.cost = EvidenceCost(0, "zero")
        choice = self.offer(item).choose(())
        detached = StackItem.from_dict(json.loads(json.dumps(item.to_dict())))
        self.assertIsNone(self.offer(detached))
        with self.assertRaises(GameRuleError):
            self.pay(choice, detached)
        self.assertFalse(evidence_collected(item, self.cost))
        self.pay(choice, item)
        self.assertTrue(evidence_collected(item, self.cost))
        self.assertIsNone(self.offer(item))
        self.assertIsNotNone(self.offer())
        with self.assertRaises(GameRuleError):
            self.pay(choice, item)
        self.assertEqual("graveyard", self.four.zone)

    def test_missing_permission_or_card_value_does_not_enable_payment(self):
        self.assertIsNone(offer_evidence(self.engine, "A", self.cost, can_exile=lambda _: None))
        with patch.object(type(self.engine), "card_record", return_value=None):
            with self.assertRaisesRegex(GameRuleError, "mana value"):
                self.offer()
        for minimum in (True, -1, 1.5):
            with self.subTest(minimum=minimum), self.assertRaises(GameRuleError):
                EvidenceCost(minimum, "additional:1")

    def test_checkpoint_receipt_rejects_malformed_or_unrelated_links(self):
        item = StackItem("s1", "S1", "spell", "A", "Paid", card_object_id="paid")
        cost = EvidenceCost(1, "evidence:1")
        from quorune.rules.collect_evidence import EvidencePaymentReceipt

        receipt = EvidencePaymentReceipt("s1", "paid", cost)
        receipt.bind(item)
        self.assertTrue(evidence_collected(item, cost))
        saved = item.context["collect_evidence_payment"]
        for invalid in (
            None, True, {}, dict(saved, unexpected=True),
            dict(saved, cost={"minimum": True, "link": cost.link}),
            dict(saved, cost={"minimum": 1, "link": "different"}),
            dict(saved, stack_id="s2"), dict(saved, spell_id="other"),
        ):
            with self.subTest(invalid=invalid):
                replayed = replace(item, context={"collect_evidence_payment": invalid})
                self.assertFalse(evidence_collected(replayed, cost))
        unpaid = StackItem("s2", "S2", "spell", "A", "Paid", card_object_id="other")
        self.assertFalse(evidence_collected(unpaid, cost))
        with self.assertRaises(GameRuleError):
            receipt.bind(unpaid)
        self.assertEqual({}, unpaid.context)
        self.assertTrue(evidence_collected(item, cost))

    def test_payer_choice_revalidates_and_keeps_offer_private(self):
        original = self.views()
        offer = self.offer()
        schema = offer.choice_schema("A")
        self.assertCountEqual([self.two.ref, self.four.ref], schema["legal_refs"])
        self.assertEqual(5, schema["minimum_mana_value"])
        for viewer in "BC":
            self.assertEqual({}, offer.choice_schema(viewer))
            with self.assertRaises(GameRuleError):
                offer.submit(self.engine, viewer, schema["legal_refs"], can_exile=self.allowed)
        for bad in ([self.four.ref], [self.four.ref] * 2, [self.other.ref, self.two.ref],
                    [self.four.ref, True], {"refs": schema["legal_refs"]}):
            with self.assertRaises(GameRuleError):
                offer.submit(self.engine, "A", bad, can_exile=self.allowed)
        self.blocked.add(self.two.object_id)
        self.assertIsNone(self.offer())
        with self.assertRaises(GameRuleError):
            offer.submit(self.engine, "A", schema["legal_refs"], can_exile=self.allowed)
        self.assertEqual(original, self.views())
        self.blocked.clear()
        offer.submit(self.engine, "A", list(reversed(schema["legal_refs"])), can_exile=self.allowed)
        self.assertEqual(("exile", "exile"), (self.two.zone, self.four.zone))

    def test_response_pins_live_spell_and_replays_only_paid_link(self):
        card = self.add(self.engine, "Generic Bound Body", zone="hand")
        self.prepare(self.game, mana={"W": 1})
        self.checkpoint(self.game)
        self.cast(self.game, "A", card)
        paid = self.engine.state.stack[-1]
        card = self.engine.state.cards[paid.card_object_id]
        offer = self.offer(paid)
        refs = offer.choice_schema("A")["legal_refs"]
        duplicate = replace(paid, context={})
        self.engine.state.stack.append(duplicate)
        self.assertIsNone(self.offer(paid))
        with self.assertRaises(GameRuleError):
            offer.submit(self.engine, "A", refs, can_exile=self.allowed)
        self.engine.state.stack.pop()
        with patch.object(card, "zone_change_counter", card.zone_change_counter + 1):
            before = authoritative_state_hash(self.engine.state)
            with self.assertRaises(GameRuleError):
                offer.submit(self.engine, "A", refs, can_exile=self.allowed)
            self.assertEqual(before, authoritative_state_hash(self.engine.state))
        receipt = offer.submit(self.engine, "A", refs, can_exile=self.allowed)
        self.assertTrue(receipt.matches(paid))
        unpaid = replace(paid, stack_id="unpaid", ref="unpaid-ref", context={})
        self.engine.state.stack.append(unpaid)
        checkpoint = GameState.from_dict(json.loads(json.dumps(self.engine.state.to_dict())))
        restored, concurrent = checkpoint.stack[-2:]
        self.assertTrue(evidence_collected(restored, self.cost))
        self.assertFalse(evidence_collected(concurrent, self.cost))
        concurrent.context.update(restored.context)
        self.assertFalse(evidence_collected(concurrent, self.cost))
        before = authoritative_state_hash(self.engine.state)
        with self.assertRaises(GameRuleError):
            offer.submit(self.engine, "A", refs, can_exile=self.allowed)
        self.assertEqual(before, authoritative_state_hash(self.engine.state))

    def test_changed_spell_during_exile_aborts_payment(self):
        card = self.add(self.engine, "Generic Bound Body", zone="hand")
        self.prepare(self.game, mana={"W": 1})
        self.checkpoint(self.game)
        self.cast(self.game, "A", card)
        item = self.engine.state.stack[-1]
        card = self.engine.state.cards[item.card_object_id]
        offer = self.offer(item)
        move = ZoneTransitionOwner.move_cards_simultaneously

        def change_source(owner, changes, **kwargs):
            moved = move(owner, changes, **kwargs)
            card.zone_change_counter += 1
            return moved

        before = authoritative_state_hash(self.engine.state)
        with patch.object(ZoneTransitionOwner, "move_cards_simultaneously", change_source):
            with self.assertRaisesRegex(GameRuleError, "left the stack"):
                offer.submit(self.engine, "A", [self.two.ref, self.four.ref], can_exile=self.allowed)
        self.assertEqual(before, authoritative_state_hash(self.engine.state))
        self.assertFalse(evidence_collected(self.engine.state.stack[-1], self.cost))

    def test_graveyard_corruption_rejected_before_payment(self):
        zone = self.engine.state.players["A"].zones["graveyard"]
        offer = self.offer()
        for bad_key in ("missing-card", self.two.object_id):
            zone.append(bad_key)
            try:
                with self.assertRaisesRegex(GameRuleError, "Ambiguous"):
                    offer.submit(self.engine, "A", [self.two.ref, self.four.ref], can_exile=self.allowed)
                self.assertEqual(("graveyard", "graveyard"), (self.two.zone, self.four.zone))
            finally:
                zone.pop()
