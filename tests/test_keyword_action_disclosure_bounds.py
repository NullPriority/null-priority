"""CR 701 keyword action boundaries under the November 2026 pin."""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import test_attacking_creature_exile_optional_search as settle
import test_library_search_dispatch_native as coordinated
import test_named_zone_searches as named
import test_transmute as transmute
import test_countered_ability_activation_lock as interdict
import test_creature_keyword_library_top_search as tracker
import test_fixed_draw_hand_putback as putback
import test_graveyard_recycling as recycling
import test_private_search_random_discard as random_discard
import test_alternative_private_discards as discard
import test_regeneration_rules as regeneration
import test_fixed_behold_additional_costs as behold
import test_library_search_rules as search
from quorune.effect_runtime.hand_inspection import (
    begin_stack_cost_hand_reveal,
    cleanup_stack_cost_hand_reveals,
    commit_hand_inspection,
    has_current_stack_reveal,
)
from quorune.semantic_runtime.values import resolve_semantic_value
from quorune.transmute import TRANSMUTE_CONTEXT, finalize_transmute_discard, transmute_search_effect
from quorune.deck import DeckDefinition, DeckEntry
from quorune.library_search_model import CAST_X_ZONE_SEARCH_VERSION
from quorune.model import StackItem
from quorune.rules.hand_inspection import InspectHandIntent
from quorune.selection.search_resolution import SemanticSearchCompletionContext
from quorune.selection.searching import HiddenSearchOwnerMixin
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.destruction import destroy_permanent_refs
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.errors import GameRuleError
from quorune.rules.behold_additional_cost import FixedBeholdAdditionalCost
from quorune.rules.casting.behold_costs import (
    behold_cost_selection,
    commit_behold_additional_costs,
)


class KeywordDisclosureTests(unittest.TestCase):
    def setUp(self):
        host, source, hidden, wrong, borrowed, foreign, phased = behold.FixedBeholdCostModelTests.fixture(self)
        self.host = host
        self.source = source
        self.hidden = hidden
        self.borrowed = borrowed
        self.other = wrong
        self.forbidden = (source, wrong, foreign, phased)
        self.cost = FixedBeholdAdditionalCost("dragon")
        host.state.stack = []
        host.seats = host.active_seats = tuple("ABCD")
        host._log = Mock()
        hidden.revealed_to = ["C"]
        self.proposal = SimpleNamespace(seat="A")

    def select(self, card):
        return behold_cost_selection(
            self.host, seat="A", source=self.source, cost=self.cost,
            response={"behold_cards": [card.ref]}, hint=False, choice_schema={}, cost_position=0,
        )

    def payment(self, card):
        accepted, selected = self.select(card)
        self.assertTrue(accepted)
        return {
            "additional_costs": [self.cost.to_descriptor()],
            "selected_additional_costs": [selected],
        }

    def commit(self, item, payment):
        return commit_behold_additional_costs(self.host, self.proposal, self.source, item, payment)

    def test_behold_quality_is_checked_at_payment_then_frozen(self):
        """CR 701.4a-b / payment time only. Resolution consumers remain unverified."""
        # 701.4a-b. Ownership alone cannot admit an opponent-controlled permanent.
        item = SimpleNamespace(ref="cost", context={})
        for card in self.forbidden:
            with self.subTest(ref=card.ref):
                self.assertEqual((False, None), self.select(card))
        payment = self.payment(self.borrowed)
        self.borrowed.annotations["fixture_subtype"] = "Elf"
        with self.assertRaises(ValueError):
            self.commit(item, payment)
        self.host._log.assert_not_called()
        self.assertEqual({}, item.context)
        self.borrowed.annotations["fixture_subtype"] = "Dragon"
        receipt = self.commit(item, payment)
        self.borrowed.annotations["fixture_subtype"] = "Elf"
        self.assertFalse(self.select(self.borrowed)[0])
        self.assertEqual("dragon", receipt["payments"][0]["quality"])
        self.assertEqual(self.borrowed.logical_object_id, receipt["payments"][0]["logical_object_id"])
        self.assertEqual(["C"], self.hidden.revealed_to)
        self.assertFalse(has_current_stack_reveal(item, self.borrowed))

    def test_repeated_hand_cost_before_stack_insertion_restores_first_audience(self):
        """CR 701.4a, 701.20a-c / one card revealed twice before the spell joins the stack."""
        # 701.20a-c. Both occurrences publish a reveal but neither moves the card.
        item = SimpleNamespace(ref="proposal", context={})
        initial = self.hidden.logical_object_id
        for _ in range(2):
            self.commit(item, self.payment(self.hidden))
            self.assertTrue(has_current_stack_reveal(item, self.hidden))
            self.assertEqual(list("ABCD"), self.hidden.revealed_to)
            self.assertEqual(("hand", initial), (self.hidden.zone, self.hidden.logical_object_id))
            self.assertIn(self.hidden.object_id, self.host.state.players["A"].zones["hand"])
        rows = item.context["casting_hand_reveals"]["reveals"]
        self.assertEqual([["C"], ["C"]], [row["previous_revealed_to"] for row in rows])
        self.assertEqual(2, sum(call.args[1] == "card.reveal" for call in self.host._log.call_args_list))
        self.host.state.stack.append(item)
        cleanup_stack_cost_hand_reveals(self.host, item)
        self.assertFalse(has_current_stack_reveal(item, self.hidden))
        self.assertEqual(["C"], self.hidden.revealed_to)
        self.assertEqual(set("ABCD"), set(self.hidden.known_to))

    def test_loaded_duplicate_and_overlapping_reveals_release_in_either_order(self):
        """CR 701.20a-c / saved frames, counter and ordinary departure in either order."""
        for first_index in (0, 1):
            with self.subTest(first_index=first_index):
                stack = self.host.state.stack
                first = SimpleNamespace(ref="first", context={})
                second = SimpleNamespace(ref="second", context={})
                for item in (first, first, second):
                    self.commit(item, self.payment(self.hidden))
                    if item not in stack:
                        stack.append(item)
                stack[:] = deepcopy(stack)
                # Restore a legacy frame containing the old second baseline.
                stack[0].context["casting_hand_reveals"]["reveals"][1]["previous_revealed_to"] = list("ABCD")
                cleanup_stack_cost_hand_reveals(self.host, stack.pop(first_index))
                self.assertEqual(list("ABCD"), self.hidden.revealed_to)
                self.assertTrue(has_current_stack_reveal(stack[0], self.hidden))
                cleanup_stack_cost_hand_reveals(self.host, stack.pop())
                self.assertEqual(["C"], self.hidden.revealed_to)

    def test_old_reveal_neither_authorizes_nor_erases_new_incarnation(self):
        """CR 701.20a-b / departure releases only the originally revealed incarnation."""
        item = SimpleNamespace(ref="old", context={})
        self.commit(item, self.payment(self.hidden))
        stale = item.context["casting_hand_reveals"]["reveals"][0]["selection"]
        self.host.state.stack.append(item)
        copied = SimpleNamespace(ref="copy", context=deepcopy(item.context))
        self.assertFalse(has_current_stack_reveal(copied, self.hidden))
        cleanup_stack_cost_hand_reveals(self.host, copied)
        self.assertEqual(list("ABCD"), self.hidden.revealed_to)
        self.hidden.zone_change_counter += 1
        self.hidden.revealed_to = ["D"]
        self.assertFalse(has_current_stack_reveal(item, self.hidden))
        fresh = SimpleNamespace(ref="new", context={})
        self.host._log.reset_mock()
        with self.assertRaises(GameRuleError):
            begin_stack_cost_hand_reveal(self.host, stale, item=fresh, source_ref=self.source.ref)
        self.host._log.assert_not_called()
        self.assertEqual({}, fresh.context)
        self.assertEqual(["D"], self.hidden.revealed_to)
        self.commit(fresh, self.payment(self.hidden))
        self.host.state.stack.append(fresh)
        cleanup_stack_cost_hand_reveals(self.host, item)
        self.assertEqual(list("ABCD"), self.hidden.revealed_to)
        cleanup_stack_cost_hand_reveals(self.host, fresh)
        self.assertEqual(["D"], self.hidden.revealed_to)

    def test_malformed_survivor_does_not_consume_departing_reveal_or_change_audience(self):
        """CR 701.20a / invalid adjacent ledger cannot partially consume a reveal."""
        departing = SimpleNamespace(ref="departing", context={})
        self.commit(departing, self.payment(self.hidden))
        survivor = SimpleNamespace(ref="survivor", context={})
        self.host.state.stack.extend([departing, survivor])
        self.commit(survivor, self.payment(self.hidden))
        valid = deepcopy(survivor.context)
        survivor.context["casting_hand_reveals"]["schema_version"] = True
        before = deepcopy(departing.context)
        with self.assertRaises(GameRuleError):
            cleanup_stack_cost_hand_reveals(self.host, departing)
        self.assertEqual(before, departing.context)
        self.assertEqual(list("ABCD"), self.hidden.revealed_to)
        survivor.context = valid
        cleanup_stack_cost_hand_reveals(self.host, departing)
        self.assertEqual(list("ABCD"), self.hidden.revealed_to)
        cleanup_stack_cost_hand_reveals(self.host, survivor)
        self.assertEqual(["C"], self.hidden.revealed_to)

    def test_repeated_payment_does_not_skip_malformed_other_stack_frames(self):
        """CR 701.20c / re-revealing never bypasses ledger validation."""
        item = SimpleNamespace(ref="pay", context={})
        self.commit(item, self.payment(self.hidden))
        self.host.state.stack.extend([
            item,
            SimpleNamespace(ref="bad", context={"casting_hand_reveals": {"schema_version": 2}}),
        ])
        self.host._log.reset_mock()
        before = deepcopy(item.context)
        with self.assertRaises(GameRuleError):
            self.commit(item, self.payment(self.hidden))
        self.assertEqual(before, item.context)
        self.host._log.assert_not_called()
        self.assertEqual(list("ABCD"), self.hidden.revealed_to)
        self.host.state.stack.pop()
        self.commit(item, self.payment(self.hidden))
        cleanup_stack_cost_hand_reveals(self.host, item)
        self.assertEqual(["C"], self.hidden.revealed_to)

    def test_nested_reveal_of_different_cards_keeps_each_original_audience(self):
        """CR 701.20a-c / per-object baselines across multiple stack items."""
        first = SimpleNamespace(ref="two-card-payment", context={})
        second = SimpleNamespace(ref="one-card-payment", context={})
        other = self.other
        other.annotations["fixture_subtype"] = "Dragon"
        other.revealed_to = ["B", "D"]
        for card in (self.hidden, other, self.hidden):
            self.commit(first, self.payment(card))
        self.host.state.stack.append(first)
        self.commit(second, self.payment(other))
        self.host.state.stack.append(second)
        self.assertTrue(has_current_stack_reveal(first, self.hidden))
        self.assertFalse(has_current_stack_reveal(second, self.hidden))
        self.assertTrue(has_current_stack_reveal(second, other))
        cleanup_stack_cost_hand_reveals(self.host, first)
        self.assertEqual(["C"], self.hidden.revealed_to)
        self.assertEqual(list("ABCD"), other.revealed_to)
        cleanup_stack_cost_hand_reveals(self.host, second)
        self.assertEqual(["B", "D"], other.revealed_to)
        cleanup_stack_cost_hand_reveals(self.host, first)
        self.assertEqual(["C"], self.hidden.revealed_to)
        self.assertEqual(["B", "D"], other.revealed_to)

    def test_overlap_validates_later_frames_before_payment_or_departure(self):
        """CR 701.20a-c. Matching the first pending item cannot hide a corrupt next one."""
        first = SimpleNamespace(ref="first", context={})
        second = SimpleNamespace(ref="second", context={})
        third = SimpleNamespace(ref="third", context={})
        stack = self.host.state.stack
        self.hidden.revealed_to = []
        for item in (first, second, third):
            self.commit(item, self.payment(self.hidden))
            self.commit(item, self.payment(self.hidden))
            stack.append(item)
        stack[:] = deepcopy(stack)
        first, second, third = stack
        good = deepcopy(third.context["casting_hand_reveals"])
        self.assertEqual([[], []], [row["previous_revealed_to"] for row in good["reveals"]])
        saved = good["reveals"][1]
        for corrupt in (
            None,
            {"schema_version": 1, "reveals": []},
            {**good, "schema_version": True},
            {**good, "reveals": [saved, {**saved, "previous_revealed_to": ["B", "B"]}]},
            {**good, "reveals": [saved, {**saved, "previous_revealed_to": [""]}]},
            {**good, "reveals": [saved, {**saved, "stack_ref": ""}]},
            {**good, "reveals": [saved, {**saved, "selection": {**saved["selection"], "ref": 7}}]},
            *(
                {**good, "reveals": [saved, {**saved, "selection": {**saved["selection"], key: value}}]}
                for key, value in (
                    ("player", "B"), ("ref", self.other.ref), ("oracle_id", self.other.oracle_id),
                )
            ),
        ):
            with self.subTest(frame=corrupt):
                third.context["casting_hand_reveals"] = deepcopy(corrupt)
                self.host._log.reset_mock()
                before = deepcopy(stack)
                with self.assertRaises(GameRuleError):
                    has_current_stack_reveal(third, self.hidden)
                prior = (list(self.hidden.known_to), list(self.hidden.revealed_to))
                for departing in (first, second):
                    with self.assertRaises(GameRuleError):
                        cleanup_stack_cost_hand_reveals(self.host, departing)
                    self.assertEqual(before, stack)
                    with self.assertRaises(GameRuleError):
                        self.commit(departing, self.payment(self.hidden))
                    self.assertEqual(before, stack)
                    self.assertEqual(prior, (self.hidden.known_to, self.hidden.revealed_to))
                    self.host._log.assert_not_called()
        third.context["casting_hand_reveals"] = good
        valid = deepcopy(third)
        for context, ref in ((None, "third"), ([], "third"), (valid.context, "")):
            with self.subTest(context=context, ref=ref):
                third.context, third.ref = context, ref
                before = deepcopy(stack)
                with self.assertRaises(GameRuleError):
                    cleanup_stack_cost_hand_reveals(self.host, first)
                self.assertEqual(before, stack)
                self.assertEqual(list("ABCD"), self.hidden.revealed_to)
        third.context, third.ref = valid.context, valid.ref
        for item in (second, third, first):
            stack.remove(item)
            cleanup_stack_cost_hand_reveals(self.host, item)
            self.assertNotIn("casting_hand_reveals", item.context)
            self.assertEqual(list("ABCD") if stack else [], self.hidden.revealed_to)
            self.assertEqual(list("ABCD"), self.hidden.known_to)

    def test_stale_and_copied_rows_still_preflight_pending_ledgers_before_cleanup(self):
        """CR 701.20a-c. A reentered hand card retains its new audience."""
        original = SimpleNamespace(ref="old", context={})
        self.commit(original, self.payment(self.hidden))
        copied = SimpleNamespace(ref="copy", context=deepcopy(original.context))
        self.hidden.zone_change_counter += 1
        self.hidden.revealed_to = ["B"]
        current = SimpleNamespace(ref="current", context={})
        self.commit(current, self.payment(self.hidden))
        invalid = SimpleNamespace(ref="broken", context={"casting_hand_reveals": False})
        stack = self.host.state.stack
        stack.extend([original, copied, current, invalid])
        before = deepcopy(stack)
        for item in (original, copied):
            with self.assertRaises(GameRuleError):
                cleanup_stack_cost_hand_reveals(self.host, item)
            self.assertEqual(before, stack)
            self.assertEqual(list("ABCD"), self.hidden.revealed_to)
        stack.remove(invalid)
        cleanup_stack_cost_hand_reveals(self.host, current)
        self.assertEqual(["B"], self.hidden.revealed_to)
        for item in (copied, original):
            cleanup_stack_cost_hand_reveals(self.host, item)
            self.assertEqual(["B"], self.hidden.revealed_to)
            self.assertEqual("hand", self.hidden.zone)

    def test_decline_and_invalid_stack_reference_cannot_create_a_reveal(self):
        """CR 701.20a. Optional entry sentinels are never paid stack disclosures."""
        from types import MappingProxyType

        immutable = SimpleNamespace(ref="immutable", context=MappingProxyType({}))
        with self.assertRaises(GameRuleError):
            self.commit(immutable, self.payment(self.hidden))
        self.host._log.assert_not_called()
        self.assertEqual([], self.hidden.known_to)
        self.assertEqual(["C"], self.hidden.revealed_to)
        good = SimpleNamespace(ref="valid", context={})
        self.commit(good, self.payment(self.hidden))
        selected = good.context["casting_hand_reveals"]["reveals"][0]["selection"]
        cleanup_stack_cost_hand_reveals(self.host, good)
        self.host._log.reset_mock()
        for ref, selection in (("valid", None), ("valid", "declined"), ("", selected), (False, selected)):
            with self.subTest(ref=ref, selection=selection):
                item = SimpleNamespace(ref=ref, context={})
                with self.assertRaises(GameRuleError):
                    begin_stack_cost_hand_reveal(self.host, selection, item=item, source_ref=self.source.ref)
                self.host._log.assert_not_called()
                self.assertEqual({}, item.context)
                self.assertEqual(["C"], self.hidden.revealed_to)
                self.assertEqual("hand", self.hidden.zone)

    def _inspected_hand(self):
        self.host._require_seat = Mock()
        self.host.display_name = lambda oid: self.host.state.cards[oid].printed_name
        cards = tuple(self.host.state.cards[oid] for oid in self.host.state.players["A"].zones["hand"])
        item = StackItem(
            stack_id="selected-id", ref="selected", kind="spell", controller="B",
            label="Inspect hand", context={"currently_resolving": True},
        )
        intent = InspectHandIntent(
            actor="B", player="A", refs=tuple(card.ref for card in reversed(cards)),
            reason="Selected subset", public=True, scoped_stack_ref=item.ref,
        )
        self.host.state.stack.append(item)
        return cards, item, intent

    def test_selected_hand_preflights_the_last_audience_before_showing_the_first_card(self):
        """CR 701.20a-b. A malformed last snapshot cannot publish the first two."""
        cards, item, intent = self._inspected_hand()
        self.assertEqual(3, len(cards))
        for controller, resolving in (("A", True), ("B", False)):
            with self.subTest(controller=controller, resolving=resolving):
                item.controller = controller
                item.context["currently_resolving"] = resolving
                with self.assertRaises(GameRuleError):
                    commit_hand_inspection(self.host, intent)
                self.host._log.assert_not_called()
                self.assertEqual([[], ["C"], []], [card.revealed_to for card in cards])
                self.assertNotIn("casting_hand_reveals", item.context)
        item.controller = "B"
        item.context["currently_resolving"] = True
        for audience in (["D", False], ["C", "C"], ["B", ""]):
            with self.subTest(audience=audience):
                cards[-1].revealed_to = audience
                before = deepcopy([(card.known_to, card.revealed_to) for card in cards])
                with self.assertRaises(GameRuleError):
                    commit_hand_inspection(self.host, intent)
                self.assertEqual(before, [(card.known_to, card.revealed_to) for card in cards])
                self.assertEqual({"currently_resolving": True}, item.context)
                self.host._log.assert_not_called()
        cards[-1].revealed_to = ["B"]
        self.assertEqual(intent.refs, commit_hand_inspection(self.host, intent))
        rows = item.context["casting_hand_reveals"]["reveals"]
        self.assertEqual([card.ref for card in cards], [row["selection"]["ref"] for row in rows])
        self.assertEqual([[], ["C"], ["B"]], [row["previous_revealed_to"] for row in rows])
        self.assertEqual(3, self.host._log.call_count)
        cleanup_stack_cost_hand_reveals(self.host, item)
        self.assertEqual([[], ["C"], ["B"]], [card.revealed_to for card in cards])
        self.assertEqual({"currently_resolving": True}, item.context)

    def test_late_invalid_knowledge_and_single_payment_preserve_disclosure(self):
        """CR 701.20a-b. Neither path publishes with a malformed knowledge audience."""
        cards, item, intent = self._inspected_hand()
        last = cards[-1]
        selection = {
            "object_id": last.object_id, "logical_object_id": last.logical_object_id,
            "ref": last.ref, "player": "A", "oracle_id": last.oracle_id, "name": last.printed_name,
        }
        last.revealed_to = ["B"]
        for invalid in ([None], ["D", "D"], [""], "A"):
            last.known_to = invalid
            for batch in (True, False):
                with self.subTest(invalid=invalid, batch=batch):
                    before = deepcopy([(card.known_to, card.revealed_to) for card in cards])
                    context = deepcopy(item.context)
                    with self.assertRaisesRegex(GameRuleError, "audience"):
                        if batch:
                            commit_hand_inspection(self.host, intent)
                        else:
                            begin_stack_cost_hand_reveal(
                                self.host, selection, item=item, source_ref=item.ref,
                            )
                    self.assertEqual(before, [(card.known_to, card.revealed_to) for card in cards])
                    self.assertEqual(context, item.context)
                    self.host._log.assert_not_called()
        last.known_to = []
        begin_stack_cost_hand_reveal(self.host, selection, item=item, source_ref=item.ref)
        self.host._log.assert_called_once()
        self.assertEqual(list("ABCD"), last.revealed_to)
        cleanup_stack_cost_hand_reveals(self.host, item)
        self.assertEqual(["B"], last.revealed_to)
        self.assertEqual(list("ABCD"), last.known_to)
        self.assertEqual({"currently_resolving": True}, item.context)

    def test_selected_hand_and_payment_share_only_the_matching_disclosure(self):
        """CR 701.20a-c,e. A private look survives as knowledge, never a public duration."""
        cards, item, intent = self._inspected_hand()
        private = InspectHandIntent(
            actor="D", player="A", refs=intent.refs, reason="Look only", public=False,
        )
        before = [(card.object_id, card.logical_object_id, card.zone) for card in cards]
        self.assertEqual(private.refs, commit_hand_inspection(self.host, private))
        self.assertEqual([["D"], ["D"], ["D"]], [card.known_to for card in cards])
        self.assertEqual([[], ["C"], []], [card.revealed_to for card in cards])
        self.assertEqual(["D", "analyst"], self.host._log.call_args.kwargs["visibility"])
        self.assertFalse(any(has_current_stack_reveal(item, card) for card in cards))

        payment = StackItem(
            stack_id="paid-id", ref="paid", kind="spell", controller="A", label="Behold",
        )
        self.commit(payment, self.payment(self.hidden))
        self.host.state.stack.insert(0, payment)
        self.assertEqual(intent.refs, commit_hand_inspection(self.host, intent))
        self.assertEqual([list("ABCD")] * 3, [card.revealed_to for card in cards])
        self.assertTrue(all(has_current_stack_reveal(item, card) for card in cards))
        self.assertEqual([False, True, False], [has_current_stack_reveal(payment, card) for card in cards])
        saved = deepcopy(self.host.state.stack)
        # With one overlapping card and two independent restores, a late
        # failure must not consume any part of the departing effect.
        invalid = deepcopy(payment)
        invalid.ref = "broken"
        invalid.context["casting_hand_reveals"]["reveals"][0]["selection"]["logical_object_id"] = ""
        self.host.state.stack.append(invalid)
        with self.assertRaises(GameRuleError):
            cleanup_stack_cost_hand_reveals(self.host, item)
        self.assertEqual(saved, self.host.state.stack[:2])
        self.assertEqual([list("ABCD")] * 3, [card.revealed_to for card in cards])
        self.host.state.stack.pop()
        cleanup_stack_cost_hand_reveals(self.host, item)
        self.assertEqual([[], list("ABCD"), []], [card.revealed_to for card in cards])
        cleanup_stack_cost_hand_reveals(self.host, payment)
        self.assertEqual([[], ["C"], []], [card.revealed_to for card in cards])
        self.assertEqual([list("ABCD")] * 3, [card.known_to for card in cards])
        self.assertEqual(before, [(card.object_id, card.logical_object_id, card.zone) for card in cards])


class KeywordActionBoundaryTests(unittest.TestCase):
    def fixture(self, case):
        # Reuse the dedicated database and actual command drivers without
        # inheriting every test from each card's independent suite.
        case.setUpClass()
        self.addCleanup(case.tearDownClass)
        return case()

    def reject_unchanged(self, session, seat, command):
        before = authoritative_state_hash(session.state)
        denied = session.act("pilot:" + seat, command)
        self.assertFalse(denied.ok, denied.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def assert_private(self, session, card, viewers):
        for viewer in viewers:
            packet = session.packet("pilot:" + viewer, full=True)
            self.assertNotIn(card.ref, json.dumps(packet), viewer)

    def test_counter_either_behold_spell_replays_survivor_then_restores_hand(self):
        """CR 701.4a, 701.20a-c. Counter either of two spells sharing one hand reveal."""
        driver = self.fixture(behold.FixedBeholdCostNativeTests)
        for index in (0, 1):
            with self.subTest(countered=index):
                session = driver.session(70122980 + index)
                spells = [
                    driver.add(session.engine, "Lys Alana Dignitary", zone="hand", ref=f"overlap-{n}")
                    for n in range(2)
                ]
                shared = driver.add(session.engine, "Elvish Promenade", zone="hand")
                counter = driver.add(session.engine, "Counterspell", seat="B", zone="hand")
                private = driver.add(
                    session.engine, "Counterspell", seat="C", zone="hand", ref="unrelated-private-c",
                )
                driver.add(session.engine, "Vedalken Orrery")
                for spell in spells:
                    driver.assert_closed(session, spell)
                driver.prepare(session, mana={"C": 2, "G": 2})
                session.state.players["B"].mana_pool.update({"U": 2})
                initial = shared.logical_object_id
                audience = list(shared.revealed_to)
                driver.checkpoint(session)
                driver.cast_beholding(session, spells[0], shared, reserve={"G": 1})
                driver.cast_beholding(session, spells[1], shared)
                refs = [entry.ref for entry in session.state.stack]
                self.assertEqual(2, len(refs))
                resumed = driver.replay(session, load=True)
                # Branch the unmodified checkpoint through the direct zone path.
                # The new hand object is disclosed to D alone. Neither stale
                # duration may remove that visibility or publish it again.
                session.engine.move_card(shared.object_id, "graveyard", reason="Hand departure")
                returned = session.engine.move_card(
                    shared.object_id, "hand", reveal_to=("D",), reason="New hand incarnation",
                )
                self.assertNotEqual(initial, returned.logical_object_id)
                self.assertEqual(["D"], returned.revealed_to)
                for position in (index, 1 - index):
                    pending = next(entry for entry in session.state.stack if entry.ref == refs[position])
                    self.assertFalse(has_current_stack_reveal(pending, returned))
                    session.engine.move_card(
                        spells[position].object_id, "exile", reason="Direct stack departure",
                    )
                    self.assertNotIn(refs[position], [entry.ref for entry in session.state.stack])
                    self.assertEqual(["D"], session.state.cards[shared.object_id].revealed_to)
                self.assertFalse(session.state.stack)
                session = resumed
                current = session.state.cards[shared.object_id]
                self.assertEqual(list("ABCD"), current.revealed_to)
                self.assertEqual(("hand", initial), (current.zone, current.logical_object_id))
                for entry in session.state.stack:
                    self.assertTrue(has_current_stack_reveal(entry, current))
                self.assert_private(session, private, "ABD")
                # A broken late ledger must abort the real zone departure even
                # though another live spell still covers the same hand card.
                before = authoritative_state_hash(session.state)
                with self.assertRaisesRegex(GameRuleError, "Casting hand reveal frame"), session.engine.transaction():
                    bad = StackItem(
                        stack_id="corrupt", ref="corrupt", kind="triggered_ability", controller="C",
                        label="Invalid saved disclosure", context={"casting_hand_reveals": None},
                    )
                    session.state.stack.append(bad)
                    ZoneTransitionOwner(session.engine)._depart_stack_object(
                        session.state.cards[spells[index].object_id],
                    )
                self.assertEqual(before, authoritative_state_hash(session.state))
                self.assertEqual(refs, [entry.ref for entry in session.state.stack])
                driver.cast(session, "B", session.state.cards[counter.object_id], [refs[index]])
                driver.resolve_top(session)
                self.assertEqual("graveyard", session.state.cards[spells[index].object_id].zone)
                self.assertEqual([refs[1 - index]], [entry.ref for entry in session.state.stack])
                session = driver.replay(session, load=True)
                current = session.state.cards[shared.object_id]
                self.assertTrue(has_current_stack_reveal(session.state.stack[0], current))
                self.assertEqual(list("ABCD"), current.revealed_to)
                self.assertEqual(("hand", initial), (current.zone, current.logical_object_id))
                self.assert_private(session, private, "ABD")
                self.assertIsNone(driver.resolve(session))
                self.assertFalse(session.state.stack)
                self.assertEqual("battlefield", session.state.cards[spells[1 - index].object_id].zone)
                session = driver.replay(session, load=True)
                current = session.state.cards[shared.object_id]
                self.assertEqual(audience, current.revealed_to)
                self.assertEqual(("hand", initial), (current.zone, current.logical_object_id))
                self.assertEqual(set("ABCD"), set(current.known_to))
                self.assert_private(session, private, "ABD")
                self.assertNotIn(private.ref, json.dumps(session.packet("spectator", full=True)))

    def test_revealed_hand_still_allows_hidden_quality_search_to_find_nothing(self):
        """CR 701.20b, 701.23a-b,d. Disclosure cannot turn a hand into a public zone."""
        driver = self.fixture(behold.FixedBeholdCostNativeTests)
        session = driver.session(70122982)
        engine = session.engine
        match = driver.add(engine, "Shivan Dragon", zone="hand", ref="revealed-hand-match")
        nonmatch = driver.add(engine, "Counterspell", zone="hand", ref="revealed-hand-miss")
        other = driver.add(engine, "Shivan Dragon", seat="B", zone="hand", ref="other-hand-match")
        for oid in session.state.players["A"].zones["hand"]:
            session.state.cards[oid].revealed_to = list("ABCD")
        effect = {
            "op": "search", "zone": "hand", "selector": {"types": ["creature"]},
            "count": {"minimum": 1, "maximum": 1},
        }
        before = authoritative_state_hash(session.state)
        options = engine._semantic_search_options("A", effect)
        refs = frozenset(row["id"] for row in options)
        self.assertIn(match.ref, refs)
        self.assertNotIn(nonmatch.ref, refs)
        self.assertNotIn(other.ref, refs)
        self.assertEqual((("hand",), 0, 1, True), engine._semantic_search_bounds("A", effect, options))
        item = StackItem(stack_id="search-id", ref="search", kind="spell", controller="A", label="Search")
        for choice in ([], [match.ref], [nonmatch.ref], [other.ref]):
            context = SemanticSearchCompletionContext(
                seat="A", response={"search_cards": choice}, continuation={}, stack_ref=item.ref,
                item=item, frame={}, effect=effect, options=refs,
            )
            if choice in ([], [match.ref]):
                self.assertEqual((choice, ["hand"]), engine._semantic_search_selected_values(context))
            else:
                with self.assertRaises(GameRuleError):
                    engine._semantic_search_selected_values(context)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def test_paid_behold_spell_countered_before_token_entry(self):
        """CR 701.4a, 701.5a-b, 701.6a-b, 701.7a, 701.20a-b / counter versus entry."""
        # 701.4a, 701.5a-b, 701.6a-b, 701.7a, 701.20a-b.
        driver = self.fixture(behold.FixedBeholdCostNativeTests)
        for countered in (False, True):
            with self.subTest(countered=countered):
                session = driver.session(7012200 + countered)
                mentor = driver.add(session.engine, "Silvergill Mentor", zone="hand")
                card = driver.add(session.engine, "Changeling Outcast", zone="hand")
                counter = driver.add(session.engine, "Counterspell", seat="B", zone="hand")
                driver.assert_closed(session, mentor)
                driver.prepare(session, mana={"C": 1, "U": 1})
                session.state.players["B"].mana_pool.update({"U": 2})
                driver.checkpoint(session)
                original = card.logical_object_id
                audience = set(card.revealed_to)
                driver.cast_beholding(session, mentor, card)
                stack_item = session.state.stack[-1]
                self.assertEqual(("spell", mentor.object_id), (stack_item.kind, stack_item.card_object_id))
                self.assertEqual("stack", session.state.cards[mentor.object_id].zone)
                self.assertNotIn(mentor.object_id, session.state.players["A"].zones["hand"])
                self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
                current = session.state.cards[card.object_id]
                self.assertTrue(has_current_stack_reveal(stack_item, current))
                self.assertEqual(set("ABCD"), set(current.revealed_to))
                self.assertEqual(("hand", original), (current.zone, current.logical_object_id))
                self.assertFalse(any(c.is_token for c in session.state.cards.values() if c.zone == "battlefield"))
                if countered:
                    driver.cast(session, "B", counter, [stack_item.ref])
                self.assertIsNone(driver.resolve(session))
                self.assertFalse(session.state.stack)
                self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
                current = session.state.cards[card.object_id]
                self.assertEqual(audience, set(current.revealed_to))
                self.assertEqual(("hand", original), (current.zone, current.logical_object_id))
                tokens = [c for c in session.state.cards.values() if c.zone == "battlefield" and c.is_token]
                if countered:
                    self.assertEqual([], tokens)
                    self.assertIn(mentor.object_id, session.state.players["A"].zones["graveyard"])
                    self.assertIn(counter.object_id, session.state.players["B"].zones["graveyard"])
                else:
                    self.assertEqual("battlefield", session.state.cards[mentor.object_id].zone)
                    self.assertEqual(1, len(tokens))
                    token = tokens[0]
                    self.assertEqual("A", token.controller)
                    data = session.engine._effective_card_data(token)
                    self.assertEqual({"W", "U"}, set(data["colors"]))
                    self.assertIn("merfolk", session.engine._type_parts(data["type_line"])[1])
                    self.assertEqual((1, 1), tuple(
                        session.engine._numeric_stat(token.object_id, key) for key in ("power", "toughness")
                    ))
                driver.replay(session, load=True)

    def test_activation_permission_follows_control_even_at_the_same_priority(self):
        """CR 701.2a / current controller versus owner with priority."""
        # 701.2a. A owns one and controls the other. Both are untapped,
        # both have the same ability, and the same payment is available.
        driver = self.fixture(regeneration.RegenerationRuntimeTests)
        session = driver.session(7012209, players=4)
        owned = driver.add_skeleton(session, owner="A", ref="owned-by-a")
        borrowed = driver.add_skeleton(session, owner="B", ref="controlled-by-a")
        session.engine.change_control(owned.object_id, "C", reason="lend permanent")
        session.engine.change_control(borrowed.object_id, "A", reason="borrow permanent")
        session.state.players["A"].mana_pool["B"] = 1
        driver.prepare_priority(session)
        offered = {row["id"] for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]}
        owned_action = f"activate:{owned.ref}:ab1"
        borrowed_action = f"activate:{borrowed.ref}:ab1"
        self.assertNotIn(owned_action, offered)
        self.assertIn(borrowed_action, offered)
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()
        self.reject_unchanged(session, "A", {"action_id": owned_action})
        self.reject_unchanged(session, "B", {"action_id": borrowed_action})
        result = session.act("pilot:A", {"action_id": borrowed_action})
        self.assertTrue(result.ok, result.summary)
        ability, = session.state.stack
        self.assertEqual(("A", borrowed.object_id), (ability.controller, ability.source_object_id))
        self.assertEqual(0, session.state.players["A"].mana_pool.get("B", 0))
        driver.pass_until_resolved(session)
        self.assertEqual(0, session.state.cards[owned.object_id].regeneration_shields)
        self.assertEqual(1, session.state.cards[borrowed.object_id].regeneration_shields)
        driver.assert_replays(session)

    def test_paid_activation_protects_once_and_only_from_destruction(self):
        """CR 701.2a, 701.8a-c / shield, destruction, and sacrifice after control changes."""
        # 701.2a, 701.8a-c. Route the same shield through destruction
        # and sacrifice with a new controller and an unchanged owner.
        driver = self.fixture(regeneration.RegenerationRuntimeTests)
        for sacrifice in (False, True):
            with self.subTest(sacrifice=sacrifice):
                session = driver.session(7012210 + sacrifice, players=4)
                creature = driver.add_skeleton(session)
                session.state.players["A"].mana_pool["B"] = 1
                driver.prepare_priority(session)
                session.initial_checkpoint = checkpoint_envelope(session.state)
                session.commands.clear()
                session.decisions.clear()
                command = {"action_id": f"activate:{creature.ref}:ab1"}
                self.reject_unchanged(session, "B", command)
                result = session.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(creature.object_id, session.state.stack[-1].source_object_id)
                self.assertEqual(0, session.state.players["A"].mana_pool.get("B", 0))
                self.assertEqual(0, session.state.cards[creature.object_id].regeneration_shields)
                driver.pass_until_resolved(session)
                driver.assert_replays(session)
                live = session.state.cards[creature.object_id]
                self.assertEqual(1, live.regeneration_shields)
                session.engine.change_control(live.object_id, "C", reason="borrowed shield")
                if sacrifice:
                    session.engine.apply_effect({"op": "sacrifice", "card": live.ref}, actor="C")
                else:
                    original = live.logical_object_id
                    event = destroy_permanent_refs(session.engine, (live.ref,), actor="B", reason="first destroy")
                    self.assertEqual((live.object_id,), event.regenerated_object_ids)
                    self.assertEqual(("battlefield", original), (live.zone, live.logical_object_id))
                    self.assertTrue(live.tapped)
                    self.assertEqual(0, live.regeneration_shields)
                    second = destroy_permanent_refs(session.engine, (live.ref,), actor="B", reason="next destroy")
                    self.assertEqual((), second.regenerated_object_ids)
                self.assertEqual("graveyard", live.zone)
                self.assertIn(live.object_id, session.state.players["A"].zones["graveyard"])
                self.assertNotIn(live.object_id, session.state.players["C"].zones["graveyard"])

    def test_affected_discarder_routes_only_chosen_cards_to_own_graveyard(self):
        """CR 701.9a-b / private choice belongs to the affected player."""
        # 701.9a-b. The caster cannot select even a valid subset on B's behalf.
        driver = self.fixture(discard.AlternativeDiscardNativeTests)
        session = driver.session(7012220)
        spell = driver.add(session.engine, "Wrench Mind", zone="hand")
        choices = [driver.add(session.engine, name, seat="B", zone="hand")
                   for name in ("Counterspell", "Plains", "Memnite")]
        driver.prepare(session, mana={"B": 2})
        driver.checkpoint(session)
        driver.cast(session, "A", spell, ["B"])
        self.assertEqual("choice.apnap", driver.resolve(session).kind)
        for card in choices:
            self.assert_private(session, card, "ACD")
        session = driver.replay(session, load=True)
        refs = [card.ref for card in choices[:2]]
        command = {"action_id": "choose", "cards": refs, "discard_mode": "normal"}
        self.reject_unchanged(session, "A", command)
        self.reject_unchanged(session, "B", {**command, "cards": [refs[0], refs[0]]})
        previous = set(session.state.players["B"].zones["hand"])
        driver.choose(session, "B", refs, "normal")
        self.assertIsNone(driver.resolve(session))
        departed = {card.object_id for card in choices[:2]}
        self.assertEqual(previous - departed, set(session.state.players["B"].zones["hand"]))
        self.assertTrue(departed.issubset(session.state.players["B"].zones["graveyard"]))
        self.assertTrue(departed.isdisjoint(session.state.players["A"].zones["graveyard"]))
        self.assert_private(session, choices[2], "ACD")
        driver.replay(session, load=True)

    def test_private_quantity_search_requires_one_and_shuffles_the_remainder(self):
        """CR 701.23a,d,e, 701.24a / compulsory private unrestricted find."""
        # 701.23a,d,e; 701.24a. No quality is specified for Demonic Tutor.
        driver = self.fixture(search.LibrarySearchRuleTests)
        session = driver.session(7012230)
        tutor = driver.add(session.engine, "Demonic Tutor", zone="hand")
        deep = driver.add(session.engine, "Lightning Bolt", zone="library", ref="private-deep-tutor")
        for index in range(5):
            driver.add(session.engine, "Plains", zone="library", ref=f"private-cover-{index}")
        driver.prepare(session, mana={"B": 1, "C": 1})
        driver.checkpoint(session)
        player = session.state.players["A"]
        initial = tuple(player.zones["library"])
        count = player.stats.get("shuffle_count", 0)
        driver.cast(session, tutor, {"B": 1, "C": 1})
        self.assertIsNotNone(driver.resolve(session))
        options = driver.search_options(session, "A")
        self.assertCountEqual([session.state.cards[oid].ref for oid in initial], [row["id"] for row in options])
        self.assert_private(session, deep, "BCD")
        command = {"action_id": "choose", "search_cards": [deep.ref]}
        self.reject_unchanged(session, "A", {**command, "search_cards": []})
        self.reject_unchanged(session, "A", {**command, "search_cards": [deep.ref, deep.ref]})
        self.reject_unchanged(session, "D", command)
        session = driver.replay(session, load=True)
        driver.select_search(session, "A", [deep.ref])
        player = session.state.players["A"]
        self.assertIn(deep.object_id, player.zones["hand"])
        self.assert_private(session, deep, "BCD")
        remainder = [oid for oid in initial if oid != deep.object_id]
        self.assertCountEqual(remainder, player.zones["library"])
        self.assertNotEqual(tuple(remainder), tuple(player.zones["library"]))
        self.assertEqual(count + 1, player.stats.get("shuffle_count", 0))
        driver.replay(session, load=True)

    def test_qualified_search_may_find_none_while_nonbasic_is_visible_only_to_searcher(self):
        """CR 701.20e, 701.23a-b / inspect an ineligible card without selecting it."""
        # 701.20e, 701.23a-b, 701.24a. The searched window and legal
        # matches differ. Looking does not transfer knowledge to opponents.
        driver = self.fixture(search.LibrarySearchRuleTests)
        session = driver.session(7012231)
        driver.add(session.engine, "Aven Mindcensor", seat="B")
        source = driver.add(session.engine, "Fabled Passage")
        forest = driver.add(session.engine, "Forest", zone="library", ref="qualifying-basic")
        dual = driver.add(session.engine, "Tropical Island", zone="library", ref="private-nonbasic")
        driver.prepare(session)
        driver.checkpoint(session)
        initial = tuple(session.state.players["A"].zones["library"])
        count = session.state.players["A"].stats.get("shuffle_count", 0)
        driver.activate(session, source)
        self.assertIsNotNone(driver.resolve(session))
        options = {row["id"] for row in driver.search_options(session, "A")}
        self.assertIn(forest.ref, options)
        self.assertNotIn(dual.ref, options)
        window = session.packet("pilot:A", full=True)["decision"]["ctx"]["search_window"]
        self.assertIn(dual.ref, {row["id"] for row in window})
        for card in (forest, dual):
            self.assert_private(session, card, "BCD")
        self.reject_unchanged(session, "A", {"action_id": "choose", "search_cards": [dual.ref]})
        session = driver.replay(session, load=True)
        driver.select_search(session, "A", [])
        player = session.state.players["A"]
        self.assertCountEqual(initial, player.zones["library"])
        self.assertEqual(count + 1, player.stats.get("shuffle_count", 0))
        self.assertIn(source.object_id, player.zones["graveyard"])
        for card in (forest, dual):
            self.assert_private(session, card, "BCD")
        driver.replay(session, load=True)

    def test_restricted_search_still_shuffles_library_beyond_the_window(self):
        """CR 701.23f, 701.24a / the restricted window does not limit the shuffle."""
        # 701.23f. Restrict the inspection to four cards, not the shuffle.
        driver = self.fixture(search.LibrarySearchRuleTests)
        session = driver.session(7012232)
        driver.add(session.engine, "Aven Mindcensor")
        tutor = driver.add(session.engine, "Demonic Tutor", seat="B", zone="hand")
        driver.prepare(session, actor="B", active="B", mana={"B": 1, "C": 1})
        driver.checkpoint(session)
        player = session.state.players["B"]
        initial = tuple(player.zones["library"])
        self.assertGreater(len(initial), 5)
        count = player.stats.get("shuffle_count", 0)
        driver.cast(session, tutor, {"B": 1, "C": 1}, seat="B")
        self.assertIsNotNone(driver.resolve(session))
        options = driver.search_options(session, "B")
        self.assertCountEqual([session.state.cards[oid].ref for oid in initial[-4:]], [row["id"] for row in options])
        denied = session.state.cards[initial[-5]]
        self.assert_private(session, denied, "ACD")
        self.reject_unchanged(session, "B", {"action_id": "choose", "search_cards": [denied.ref]})
        driver.select_search(session, "B", [session.state.cards[initial[-1]].ref])
        player = session.state.players["B"]
        self.assertEqual(count + 1, player.stats.get("shuffle_count", 0))
        self.assertIn(initial[-1], player.zones["hand"])
        self.assertCountEqual(initial[:-1], player.zones["library"])
        self.assertNotEqual(initial[:-4], tuple(player.zones["library"][:len(initial)-4]))
        self.assert_private(session, denied, "ACD")
        driver.replay(session, load=True)

    def test_selected_search_result_is_still_in_library_but_excluded_during_shuffle(self):
        """CR 701.23b, 701.24b / exclusion before placement versus legal empty result."""
        # 701.24b. Observe the exact exclusion supplied to the shared owner,
        # and keep the negative path where a legal failure to find excludes nothing.
        driver = self.fixture(tracker.CreatureKeywordLibraryTopSearchTests)
        for find in (False, True):
            with self.subTest(find=find):
                game, options, exclusions = driver.scene(7012240 + find)
                driver.assert_private_offer(game, options, exclusions)
                game = driver.replay(game, load=True)
                selected = options[-1] if find else None
                expected_count, expected_order = driver.result_order(game, selected)
                before = tuple(game.state.players["A"].zones["library"])
                reached = []
                shuffle = ZoneTransitionOwner.shuffle_library

                def observe(owner, seat, **kwargs):
                    library = tuple(owner.state.players[seat].zones["library"])
                    ids = tuple(kwargs.get("excluded_object_ids", ()))
                    reached.append((seat, library, ids))
                    return shuffle(owner, seat, **kwargs)

                with patch.object(ZoneTransitionOwner, "shuffle_library", observe):
                    driver.choose(game, [selected] if find else [])
                expected_ids = (selected.object_id,) if find else ()
                self.assertEqual([("A", before, expected_ids)], reached)
                self.assertEqual(expected_order, game.state.players["A"].zones["library"])
                self.assertEqual(expected_count, game.state.players["A"].stats["shuffle_count"])
                restored = driver.replay(game, load=True)
                self.assertEqual(expected_order, restored.state.players["A"].zones["library"])
                if find:
                    driver.assert_public_reveal(restored, selected, options[:-1], "excluded search result ")
                else:
                    for card in options:
                        self.assert_private(restored, card, "BCD")

    def test_commander_replacement_changes_shuffle_population_without_cancelling_shuffle(self):
        """CR 701.24c / Commander redirection removes the object but preserves the shuffle."""
        # 701.24c. Count and inspect the population at commit, including
        # the case where the single specific object never enters the library.
        driver = self.fixture(putback.FixedPutbackGameplayTests)
        commander_name = "Isamaru, Hound of Konda"
        driver.deck = DeckDefinition("Redirected shuffle", [
            DeckEntry(commander_name, 1, "commander"), DeckEntry("Generic Bound Plains", 30)
        ], [commander_name])
        for redirect in (False, True):
            with self.subTest(redirect=redirect):
                session = driver.start(7012250 + redirect)
                source = driver.add(session.engine, "See Beyond", zone="hand")
                commander = driver.commander_in_hand(session)
                driver.ready(session)
                count = session.state.players["A"].stats.get("shuffle_count", 0)
                driver.cast(session, source)
                self.assertEqual("semantic.choice", driver.resolve(session).kind)
                initial = tuple(session.state.players["A"].zones["library"])
                driver.choose_cards(session, [commander.ref])
                self.assertEqual("replacement.order", session.state.pending_decision.kind)
                self.assertEqual(initial, tuple(session.state.players["A"].zones["library"]))
                self.assertEqual(count, session.state.players["A"].stats.get("shuffle_count", 0))
                session = driver.commander_replacement(session, redirect)
                self.assertIsNone(driver.resolve(session))
                player = session.state.players["A"]
                self.assertEqual(count + 1, player.stats.get("shuffle_count", 0))
                expected = list(initial)
                if not redirect:
                    expected.append(commander.object_id)
                self.assertCountEqual(expected, player.zones["library"])
                self.assertNotEqual(initial, tuple(oid for oid in player.zones["library"] if oid != commander.object_id))
                self.assertEqual("command" if redirect else "library", session.state.cards[commander.object_id].zone)
                driver.private(session)
                driver.replay(session, load=True)

    def test_empty_graveyard_sets_shuffle_independently_in_multiplayer(self):
        """CR 701.24d / simultaneous empty and populated graveyards."""
        # 701.24d. Empty and nonempty sets share the same simultaneous instruction.
        driver = self.fixture(recycling.GraveyardRecyclingNativeTests)
        game, source, private = driver.start("Mnemonic Nexus", 7012260)
        old = driver.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard")
        initial = {}
        counts = {}
        for seat in "ABCD":
            player = game.state.players[seat]
            self.assertEqual([old.object_id] if seat == "B" else [], player.zones["graveyard"])
            initial[seat] = tuple(player.zones["library"])
            counts[seat] = player.stats.get("shuffle_count", 0)
        driver.checkpoint(game)
        driver.cast(game, "A", source)
        game = driver.replay(game, load=True)
        self.assertIsNone(driver.resolve(game))
        for seat in "ABCD":
            player = game.state.players[seat]
            self.assertEqual(counts[seat] + 1, player.stats.get("shuffle_count", 0))
            expected = list(initial[seat])
            if seat == "B":
                expected.append(old.object_id)
            self.assertCountEqual(expected, player.zones["library"])
            self.assertNotEqual(initial[seat], tuple(oid for oid in player.zones["library"] if oid != old.object_id))
        self.assertIn(source.object_id, game.state.players["A"].zones["graveyard"])
        self.assertFalse(game.state.cards[old.object_id].known_to)
        driver.finish(game, private)

    def test_quantity_search_includes_just_found_card_in_random_discard_pool(self):
        """CR 701.9a-b, 701.23d-e / random discard after a mandatory private find."""
        # 701.9b and 701.23d-e. The player controls the search, then the
        # random discard includes both the just-found and prior hand cards.
        driver = self.fixture(random_discard.PrivateSearchRandomDiscardTests)
        game, spell, library, old = driver.scene(7012270)
        stack_ref = driver.cast_to_search(game, spell, library)
        game = driver.replay(game, load=True)
        selected = library[0]
        command = {"action_id": "choose", "search_cards": [selected.ref]}
        self.reject_unchanged(game, "A", {**command, "search_cards": []})
        self.reject_unchanged(game, "A", {**command, "search_cards": [old.ref]})
        self.reject_unchanged(game, "B", command)
        self.assert_private(game, selected, "BCD")
        cards = (old, selected)
        loser = driver.expected_discard(game, stack_ref, cards)
        driver.resolve_and_check_order(
            game, selected=selected, discard=loser, cards=cards,
            library=library, start=game.state.event_sequence,
        )
        self.assertIn(loser, game.state.players["A"].zones["graveyard"])
        survivor, = [card for card in cards if card.object_id != loser]
        self.assertIn(survivor.object_id, game.state.players["A"].zones["hand"])
        self.assert_private(game, survivor, "BCD")

    def test_countering_paid_untap_removes_ability_without_refunding_mana(self):
        """CR 701.2a, 701.6a-b / ability cancellation and nonrefundable activation price."""
        # 701.2a, 701.6a-b. Same payment and source in both branches.
        driver = self.fixture(interdict.CounteredAbilityActivationLockTests)
        for countered in (False, True):
            with self.subTest(countered=countered):
                game = driver.playing(7012280 + countered)
                spell = driver.add(game.engine, "Interdict", zone="hand")
                basalt = driver.add(game.engine, "Basalt Monolith", seat="B")
                basalt.tapped = True
                driver.prepare(game, actor="B", active="B", mana={"C": 3})
                game.state.players["A"].mana_pool.update({"U": 2})
                driver.checkpoint(game)
                action_id = driver.activation_id(game, basalt, mana=False)
                self.reject_unchanged(game, "A", {"action_id": action_id, "pay": "auto"})
                ability_ref = driver.activate_basalts_untap(game, basalt)
                self.assertEqual(0, game.state.players["B"].mana_pool.get("C", 0))
                self.assertTrue(game.state.cards[basalt.object_id].tapped)
                if countered:
                    driver.cast_for(game, "A", spell, [ability_ref])
                self.assertIsNone(driver.resolve(game))
                self.assertFalse(game.state.stack)
                self.assertEqual(0, game.state.players["B"].mana_pool.get("C", 0))
                current = game.state.cards[basalt.object_id]
                self.assertEqual("battlefield", current.zone)
                self.assertEqual(countered, current.tapped)
                self.assertEqual("graveyard" if countered else "hand", game.state.cards[spell.object_id].zone)
                driver.replay(game, load=True)

    def test_private_look_is_single_viewer_and_does_not_move_the_top_card(self):
        """CR 701.20b,e / a look exposes one card only to the intended player."""
        # 701.20b,e. Pause during the look, reject a forged partition,
        # then confirm it is the subsequent instruction that draws.
        driver = self.fixture(search.LibrarySearchRuleTests)
        game = driver.session(7012289)
        spell = driver.add(game.engine, "Opt", zone="hand")
        top = driver.add(game.engine, "Lightning Bolt", zone="library", ref="private-scry-top")
        top.known_to.clear()
        top.revealed_to.clear()
        driver.prepare(game, mana={"U": 1})
        driver.checkpoint(game)
        initial = top.logical_object_id
        library = tuple(game.state.players["A"].zones["library"])
        self.assertEqual(top.object_id, library[-1])
        driver.cast(game, spell, {"U": 1})
        self.assertIsNotNone(driver.resolve(game))
        self.assertEqual(library, tuple(game.state.players["A"].zones["library"]))
        self.assertEqual(initial, game.state.cards[top.object_id].logical_object_id)
        actor = game.packet("pilot:A", full=True)["decision"]
        self.assertIn(top.ref, json.dumps(actor))
        self.assert_private(game, top, "BCD")
        self.assertNotIn(top.ref, json.dumps(game.packet("spectator", full=True)))
        pick = {"action_id": "choose", "cards": {"top": [top.ref], "bottom": []}}
        self.reject_unchanged(game, "B", pick)
        self.reject_unchanged(game, "A", {**pick, "cards": {"top": [], "bottom": []}})
        game = driver.replay(game, load=True)
        self.assert_private(game, top, "BCD")
        accepted = game.act("pilot:A", pick)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(driver.resolve(game))
        self.assertEqual("hand", game.state.cards[top.object_id].zone)
        self.assertNotEqual(initial, game.state.cards[top.object_id].logical_object_id)
        self.assert_private(game, top, "BCD")
        driver.replay(game, load=True)

    def test_named_search_uses_public_match_for_offer_and_resumed_commit(self):
        """CR 701.23b / matching public candidate changes the minimum after reload."""
        # 701.23b,d. Same named quality, same two zones, only the public
        # match changes. Hiding the selected zone must not erase the obligation.
        driver = self.fixture(named.NamedZoneSearchRuntimeTests)
        for public_match in (False, True):
            with self.subTest(public_match=public_match):
                game, spell, private, public, _, _ = driver.world(
                    7012290 + public_match, graveyard=public_match,
                )
                driver.checkpoint(game)
                driver.zones(game, spell, "both")
                ctx = driver.packet(game)
                schema = ctx["legal_actions"][0]["choice_schema"]
                self.assertEqual(int(public_match), schema["minimum"])
                self.assertEqual(int(public_match), ctx["search_spec"]["count"]["minimum"])
                self.assertEqual(not public_match, ctx["search_spec"]["rules_may_fail_to_find"])
                self.assertIn(private.ref, schema["legal_refs"])
                expected_refs = {private.ref, public.ref} if public_match else {private.ref}
                self.assertEqual(expected_refs, set(schema["legal_refs"]))
                self.assert_private(game, private, "BCD")
                game = driver.replay(game, load=True)
                self.reject_unchanged(game, "B", {"action_id": "choose", "search_cards": []})
                if public_match:
                    self.reject_unchanged(game, "A", {"action_id": "choose", "search_cards": []})
                    driver.take(game, [public.ref])
                    self.assertIn(public.object_id, game.state.players["A"].zones["hand"])
                else:
                    driver.take(game, [])
                self.assertIn(private.object_id, game.state.players["A"].zones["library"])
                driver.replay(game, load=True)

    def test_unrevealed_discard_is_undefined_not_a_zero_mana_search(self):
        """CR 701.9c, 701.23c / undefined discard versus zero. No cost rollback claim."""
        # 701.9c and 701.23c. A zero value matches lands. An undefined
        # value produces a legal search with no possible find.
        driver = self.fixture(transmute.TransmuteRuntimeTests)
        game = driver.session(7012293)
        engine = game.engine
        land = driver.add(engine, "Generic Bound Plains", zone="library", ref="zero-match")
        other = driver.add(engine, "Generic Bound Body", zone="library", ref="nonzero-decoy")
        for zone, viewers, defined in (
            ("library", "A", False), ("library", "ABC", False),
            ("library", "ABCD", True), ("graveyard", "", True),
        ):
            with self.subTest(zone=zone, viewers=viewers):
                source = SimpleNamespace(zone=zone, face_down=False, revealed_to=list(viewers))
                item = SimpleNamespace(source_object_id="discarded", context={
                    "source_logical_object_id": "discarded@0",
                    TRANSMUTE_CONTEXT: {
                        "schema_version": 1, "source_object_id": "discarded",
                        "source_logical_object_id": "discarded@0",
                        "mana_value": 0, "characteristics_defined": True,
                    },
                })
                before = authoritative_state_hash(game.state)
                finalize_transmute_discard(engine, source, item.context)
                effect = resolve_semantic_value(engine, transmute_search_effect(), item)
                self.assertEqual({"mana_value": {"equal": 0 if defined else None}}, effect["selector"])
                rows = engine._semantic_search_options("A", effect)
                refs = {row["id"] for row in rows}
                self.assertNotIn(other.ref, refs)
                self.assertEqual(defined, land.ref in refs)
                if not defined:
                    self.assertEqual(set(), refs)
                limits = engine._semantic_search_bounds("A", effect, refs)
                self.assertEqual((0, int(defined), True), (limits.minimum, limits.maximum, limits.may_fail))
                self.assertEqual(before, authoritative_state_hash(game.state))

    def test_simultaneous_search_defers_disclosure_and_respects_apnap_after_decline(self):
        """CR 701.23i / APNAP staging with one nonparticipant."""
        # 701.23i. B and D participate. C declines and cannot observe or
        # answer either private find. Both selections commit at the same boundary.
        driver = self.fixture(coordinated.OpponentLandSearchNativeTests)
        game, cards = driver.prepare_discovery(7012294, objects=tuple(
            (seat, "Generic Bound Plains", "library", f"hidden-{seat}") for seat in "BCD"
        ))
        counts = driver.shuffle_counts(game)
        driver.outcome(game, "A", "semantic.search")
        driver.choose(game, "A", search_cards=[])
        for seat, participation in (("B", "search"), ("C", "decline"), ("D", "search")):
            driver.outcome(game, seat, "choice.apnap")
            driver.choose(game, seat, choice=participation)
        driver.outcome(game, "B", "semantic.search")
        driver.reject(game, "D", search_cards=["hidden-D"])
        driver.reject(game, "B", search_cards=["hidden-C"])
        driver.choose(game, "B", search_cards=["hidden-B"])
        driver.outcome(game, "D", "semantic.search")
        game = driver.replay(game, load=True)
        self.assert_private(game, cards["hidden-B"], "ACD")
        self.assert_private(game, cards["hidden-D"], "ABC")
        self.assertEqual("library", game.state.cards[cards["hidden-B"].object_id].zone)
        self.assertEqual(counts, driver.shuffle_counts(game))
        driver.reject(game, "C", search_cards=["hidden-C"])
        driver.choose(game, "D", search_cards=["hidden-D"])
        for seat in "BD":
            self.assertIn(cards[f"hidden-{seat}"].object_id, game.state.players[seat].zones["battlefield"])
        self.assertIn(cards["hidden-C"].object_id, game.state.players["C"].zones["library"])
        for _ in range(2):
            driver.outcome(game, "A", "semantic.search")
            driver.choose(game, "A", search_cards=[])
        self.assertIsNone(driver.resolve(game))
        self.assertEqual({seat: count + int(seat != "C") for seat, count in counts.items()},
                         driver.shuffle_counts(game))
        driver.replay(game, load=True)

    def test_restricted_repeated_search_commits_one_observation_and_one_shuffle(self):
        """CR 701.23f,h / repeated finds produce one observer trigger despite restriction."""
        # 701.23f,h. The bonus find reuses the original four-card window.
        # The observing opponent also participates, so their own search
        # cannot supply the one qualifying trigger.
        driver = self.fixture(coordinated.ArchivistSearchNativeTests)
        game, cards = driver.prepare_discovery(7012295, objects=(
            ("B", "Aven Mindcensor", "battlefield", "restrict-a"),
            ("B", "Archivist of Oghma", "battlefield", "observe-a"),
            *[("A", "Generic Bound Plains", "library", f"bounded-{i}") for i in range(5)],
        ))
        count = game.state.players["A"].stats.get("shuffle_count", 0)
        driver.outcome(game, "A", "semantic.search")
        visible = {f"bounded-{index}" for index in range(1, 5)}
        self.assertEqual(visible, {row["id"] for row in driver.context(game, "A")["search_window"]})
        self.assertFalse(driver.retained_observations(game))
        driver.reject(game, "A", search_cards=["bounded-0"])
        driver.choose(game, "A", search_cards=["bounded-4"])
        for seat, choice in (("B", "search"), ("C", "decline"), ("D", "decline")):
            driver.outcome(game, seat, "choice.apnap")
            driver.choose(game, seat, choice=choice)
        driver.outcome(game, "B", "semantic.search")
        driver.choose(game, "B", search_cards=[])
        driver.outcome(game, "A", "semantic.search")
        game = driver.replay(game, load=True)
        retained = driver.retained_observations(game)
        self.assertEqual(["A"], [row.event_facts["player"] for row in retained])
        self.assertEqual(count, game.state.players["A"].stats.get("shuffle_count", 0))
        self.assertEqual(visible - {"bounded-4"},
                         {row["id"] for row in driver.context(game, "A")["search_window"]})
        self.assert_private(game, cards["bounded-0"], "BCD")
        driver.reject(game, "A", search_cards=["bounded-0"])
        driver.choose(game, "A", search_cards=["bounded-3"])
        self.assertEqual(count + 1, game.state.players["A"].stats.get("shuffle_count", 0))
        triggers = [item for item in game.state.stack if item.context.get("event") == "library.searched"]
        self.assertEqual([("B", "A")], [(item.controller, item.context["player"]) for item in triggers])
        before = game.state.players["B"].life
        hand = len(game.state.players["B"].zones["hand"])
        self.assertIsNone(driver.resolve(game))
        self.assertEqual(before + 1, game.state.players["B"].life)
        self.assertEqual(hand + 1, len(game.state.players["B"].zones["hand"]))
        driver.replay(game, load=True)

    def test_optional_search_with_zero_possible_placements_is_still_a_choice(self):
        """CR 701.23g / zero placements. Other impossible follow-up cases remain open."""
        # 701.23g. At zero attacking creatures, no basic land can enter.
        # Accept and decline are distinct, even with identical final membership.
        driver = self.fixture(settle.AttackingCreatureExileOptionalSearchTests)
        for accept in (False, True):
            with self.subTest(accept=accept):
                game = driver.session(7012296 + accept)
                spell = driver.add(game.engine, settle.SETTLE, seat="C", zone="hand")
                land = driver.add(game.engine, "Plains", zone="library", ref="zero-possible-placement")
                land.known_to.clear()
                driver.start(game, spell)
                counts = driver.shuffles(game)
                before = tuple(game.state.players["A"].zones["library"])
                driver.cast(game, "C", spell, ["A"])
                driver.expect_optional(driver.resolve(game))
                game = driver.replay(game, load=True)
                command = {"action_id": "choose", "choice": "apply" if accept else "decline"}
                self.reject_unchanged(game, "C", command)
                driver.act_ok(game, "A", command)
                if accept:
                    driver.expect_search(game, 0)
                    self.reject_unchanged(game, "A", {"action_id": "choose", "search_cards": [land.ref]})
                    game = driver.replay(game, load=True)
                    self.assert_private(game, land, "BCD")
                    driver.act_ok(game, "A", {"action_id": "choose", "search_cards": []})
                self.assertIsNone(driver.resolve(game))
                self.assertCountEqual(before, game.state.players["A"].zones["library"])
                self.assertEqual("library", game.state.cards[land.object_id].zone)
                self.assertEqual({seat: n + int(accept and seat == "A") for seat, n in counts.items()},
                                 driver.shuffles(game))
                driver.replay(game, load=True)


class SearchBoundParityTests(unittest.TestCase):
    def test_hand_quality_exception_matches_library_without_waiving_public_or_quantity_minimum(self):
        """CR 701.23b,d. Hidden quality choices allow partial finds. Quantity still binds."""
        owner = HiddenSearchOwnerMixin()
        item = StackItem(stack_id="search", ref="search", kind="spell", controller="A", label="Search")
        rows = [{"id": "one"}, {"id": "two"}]
        refs = frozenset(row["id"] for row in rows)
        for raw in ("library", "hand", ["hand"], ("library", "hand"), "graveyard", "exile"):
            zones = [raw] if isinstance(raw, str) else list(raw)
            for qualified in (False, True):
                with self.subTest(zones=zones, qualified=qualified):
                    effect = {
                        "op": "search", "zone": raw,
                        "count": {"minimum": 3, "maximum": 3},
                        "selector": {"types": ["creature"]} if qualified else {},
                    }
                    before = deepcopy(effect)
                    may_fail = qualified and zones[0] in ("hand", "library")
                    offered = owner._semantic_search_bounds("A", effect, rows)
                    self.assertEqual(offered, owner._semantic_search_bounds("A", effect, refs))
                    self.assertEqual((tuple(zones), 0 if may_fail else 2, 2, may_fail), offered)
                    for chosen in ([], ["one"], ["two", "one"], ["one", "one"], ["other"]):
                        context = SemanticSearchCompletionContext(
                            seat="A", response={"search_cards": chosen}, continuation={},
                            stack_ref=item.ref, item=item, frame={}, effect=effect, options=refs,
                        )
                        if chosen == ["two", "one"] or (may_fail and chosen in ([], ["one"])):
                            self.assertEqual((chosen, zones), owner._semantic_search_selected_values(context))
                        else:
                            with self.assertRaises(GameRuleError):
                                owner._semantic_search_selected_values(context)
                    self.assertEqual(before, effect)

    def test_hidden_search_shortfall_and_quality_match_both_option_representations(self):
        """CR 701.23b,d / cardinality parity for advertised rows and submitted references."""
        # 701.23a-d. The offer has option rows, the resumed choice has a
        # set of refs. Neither may infer quantity from the requested maximum.
        owner = HiddenSearchOwnerMixin()
        for size in (0, 1, 2, 3, 5):
            rows = [{"id": f"candidate-{i}"} for i in range(size)]
            refs = {row["id"] for row in rows}
            for quality, optional in ((False, False), (True, False), (False, True)):
                with self.subTest(size=size, quality=quality, optional=optional):
                    effect = {
                        "count": {"minimum": 3, "maximum": 3},
                        "optional": optional,
                        "selector": {"types": ["creature"]} if quality else {},
                    }
                    before = deepcopy(effect)
                    offered = owner._semantic_search_bounds("A", effect, rows)
                    current = owner._semantic_search_bounds("A", effect, refs)
                    self.assertEqual(before, effect)
                    self.assertEqual(offered, current)
                    self.assertEqual(("library",), current.zones)
                    self.assertEqual(min(3, size), current.maximum)
                    self.assertEqual(quality or optional, current.may_fail)
                    self.assertEqual(0 if quality or optional else min(3, size), current.minimum)

    def test_commit_rechecks_quantity_despite_an_earlier_optional_preview(self):
        """CR 701.23b,d / live quantity enforcement despite stale offer."""
        # A stale minimum of zero must never leak from a prior optional offer.
        owner = HiddenSearchOwnerMixin()
        refs = {"one", "two"}
        effect = {"op": "search", "zone": "library", "selector": {}, "count": {"minimum": 3, "maximum": 3}}
        optional = owner._semantic_search_bounds("A", {**effect, "optional": True}, refs)
        self.assertEqual(0, optional.minimum)
        context = SimpleNamespace(effect=effect, options=refs, seat="A", response={})
        for invalid in ([], ["one"], ["one", "one"], ["one", "outside"]):
            with self.subTest(invalid=invalid):
                context.response = {"search_cards": invalid}
                with self.assertRaises(GameRuleError):
                    owner._semantic_search_selected_values(context)
                self.assertEqual({"one", "two"}, refs)
        context.response = {"search_cards": ["two", "one"]}
        self.assertEqual((["two", "one"], ["library"]), owner._semantic_search_selected_values(context))
        context.effect = {**effect, "selector": {"types": ["creature"]}}
        context.response = {"search_cards": []}
        self.assertEqual(([], ["library"]), owner._semantic_search_selected_values(context))

    def test_public_only_does_not_inherit_hidden_quality_exception(self):
        """CR 701.23b / public zones have no hidden find exception."""
        owner = HiddenSearchOwnerMixin()
        effect = {"selector": {"types": ["creature"]}, "count": {"minimum": 1}}
        for zone in ("graveyard", ["graveyard"]):
            with self.subTest(zone=zone):
                public = owner._semantic_search_bounds("A", {**effect, "zone": zone}, {"match"})
                self.assertEqual(("graveyard",), public.zones)
                self.assertEqual((1, 1, False), (public.minimum, public.maximum, public.may_fail))
        hidden = owner._semantic_search_bounds("A", effect, {"match"})
        self.assertEqual((0, 1, True), (hidden.minimum, hidden.maximum, hidden.may_fail))

    def test_public_override_recomputes_against_only_qualified_refs(self):
        """CR 701.23b / only the searched player’s eligible public cards affect the minimum."""
        # The public obligation is about an actual matching graveyard object,
        # not merely a nonempty graveyard or another player's graveyard.
        owner = HiddenSearchOwnerMixin()
        owner.state = SimpleNamespace(
            players={
                "A": SimpleNamespace(zones={"graveyard": ["own"]}),
                "B": SimpleNamespace(zones={"graveyard": ["other"]}),
            },
            cards={"own": SimpleNamespace(ref="a-match"), "other": SimpleNamespace(ref="b-match")},
        )
        effect = {
            "schema_version": CAST_X_ZONE_SEARCH_VERSION,
            "zone": ["library", "graveyard"],
            "selector": {"types": ["creature"]},
            "count": {"minimum": 1, "maximum": 1},
        }
        for seat, refs, mandatory in (
            ("A", set(), False),
            ("A", {"library-match"}, False),
            ("A", {"library-match", "a-match"}, True),
            ("B", {"library-match", "b-match"}, True),
            ("B", {"library-match"}, False),
        ):
            with self.subTest(seat=seat, refs=refs):
                rows = [{"id": ref} for ref in sorted(refs)]
                advertised = owner._semantic_search_bounds(seat, effect, rows)
                submitted = owner._semantic_search_bounds(seat, effect, refs)
                self.assertEqual(advertised, submitted)
                self.assertEqual(("library", "graveyard"), submitted.zones)
                self.assertEqual(int(mandatory), submitted.minimum)
                self.assertEqual(not mandatory, submitted.may_fail)
                self.assertEqual(min(1, len(refs)), submitted.maximum)
