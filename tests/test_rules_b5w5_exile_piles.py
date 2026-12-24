"""Focused conformance tests for reusable face-down exile piles (CR 406.3b, 406.4, 406.5)."""

from __future__ import annotations

import json
import random
from types import SimpleNamespace
import unittest

from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.model import CardInstance
from quorune.rules.exile_piles import (
    EXILE_PILE_TAG_ANNOTATION,
    ExilePileError,
    ExilePileKey,
    ExilePileMembership,
    ExilePileRandomReceipt,
    ExilePileRngState,
    ExileProvenanceKind,
    PENDING_POST_PAYMENT_REVEAL_ANNOTATION,
    PendingPostPaymentReveal,
    build_pile_choice_request,
    cancel_post_payment_reveal,
    card_exile_pile_memberships,
    clear_stale_exile_pile_tags,
    commit_post_payment_reveal,
    mark_pending_post_payment_reveal,
    partition_cards_by_exile_face_status,
    partition_cross_source_provenance,
    partition_exile_piles,
    pending_post_payment_reveal,
    project_exile_pile_for_viewer,
    select_random_from_exile_pile,
    tag_card_for_exile_pile,
    tag_exile_pile_batch,
    untag_card_from_exile_pile,
    validate_pile_choice,
    validate_quality_constrained_face_down_cast,
    verify_random_pile_receipt,
)
from quorune.zone_object_state import (
    face_down_exile_viewers,
    mark_library_card_exiled_face_down,
)


def _make_card(
    object_id: str,
    *,
    owner: str = "A",
    controller: str | None = None,
    zone: str = "exile",
    object_kind: str = "card",
    is_token: bool = False,
    zone_change_counter: int = 1,
    zone_timestamp: int = 10,
    face_down: bool = True,
    known_to: list[str] | None = None,
    revealed_to: list[str] | None = None,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=f"ref-{object_id}",
        oracle_id=f"oracle-{object_id}",
        printed_name=f"Secret Card {object_id}",
        owner=owner,
        controller=owner if controller is None else controller,
        zone=zone,
        object_kind=object_kind,
        is_token=is_token,
        zone_change_counter=zone_change_counter,
        zone_timestamp=zone_timestamp,
        face_down=face_down,
        known_to=list(known_to or []),
        revealed_to=list(revealed_to or []),
    )


def _make_state(cards: list[CardInstance], *, active_seats: tuple[str, ...] = ("A", "B", "C")) -> SimpleNamespace:
    players = {seat: SimpleNamespace(in_game=True) for seat in active_seats}
    return SimpleNamespace(
        players=players,
        cards={card.object_id: card for card in cards},
    )


def _pile_key(
    pile_id: str = "pile_1",
    *,
    source_object_id: str = "SRC1",
    source_logical_object_id: str = "SRC1@1",
    provenance_kind: ExileProvenanceKind = ExileProvenanceKind.FACE_DOWN_PILE,
    owner: str | None = "A",
    instruction_id: str | None = None,
) -> ExilePileKey:
    return ExilePileKey(
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
        pile_id=pile_id,
        provenance_kind=provenance_kind,
        owner=owner,
        instruction_id=instruction_id,
    )


class RulesB5w5ExilePilesTests(unittest.TestCase):
    def test_tag_batch_and_dual_pile_partition(self):
        c1 = _make_card("C1", zone_timestamp=1, face_down=True, known_to=["A"])
        c2 = _make_card("C2", zone_timestamp=2, face_down=True, known_to=["A"])
        c3 = _make_card("C3", zone_timestamp=3, face_down=False, known_to=["A", "B", "C"])
        c4 = _make_card("C4", zone_timestamp=4, face_down=True, known_to=["A"])
        state = _make_state([c1, c2, c3, c4])

        p1 = _pile_key("pile_1")
        p2 = _pile_key("pile_2")

        m1 = tag_exile_pile_batch([c1, c2], pile=p1, assign_positions=True)
        m2 = tag_exile_pile_batch([c3, c4], pile=p2, assign_positions=True)
        self.assertEqual([m.pile_position for m in m1], [0, 1])
        self.assertEqual([m.pile_position for m in m2], [0, 1])

        # Idempotent identical re-tag does not duplicate.
        again = tag_card_for_exile_pile(c1, pile=p1, pile_position=0)
        self.assertEqual(again, m1[0])
        self.assertEqual(len(card_exile_pile_memberships(c1)), 1)

        part1 = partition_cards_by_exile_face_status(state, pile=p1)
        part2 = partition_cards_by_exile_face_status(state, pile=p2)
        self.assertEqual([x.object_id for x in part1.face_down], ["C1", "C2"])
        self.assertEqual(part1.face_up, ())
        self.assertEqual([x.object_id for x in part2.face_down], ["C4"])
        self.assertEqual([x.object_id for x in part2.face_up], ["C3"])
        self.assertEqual(part2.total_count, 2)
        self.assertFalse(part2.is_empty)

    def test_cross_source_provenance_and_return_instruction_partition(self):
        # CR 406.5: one exiled card can carry distinct return-instruction,
        # own-ability, and linked-exile provenance tags independently.
        c1 = _make_card("C1", owner="A", face_down=False)
        c2 = _make_card("C2", owner="B", face_down=False)
        state = _make_state([c1, c2])

        ret_a = _pile_key(
            "ret_1",
            source_object_id="S_RET_A",
            source_logical_object_id="S_RET_A@1",
            provenance_kind=ExileProvenanceKind.RETURN_INSTRUCTION,
            owner="A",
            instruction_id="delayed-eot-1",
        )
        ret_b = _pile_key(
            "ret_2",
            source_object_id="S_RET_B",
            source_logical_object_id="S_RET_B@2",
            provenance_kind=ExileProvenanceKind.RETURN_INSTRUCTION,
            owner="B",
            instruction_id="ltb-2",
        )
        own = _pile_key(
            "own_ability",
            source_object_id="C1",
            source_logical_object_id=c1.logical_object_id,
            provenance_kind=ExileProvenanceKind.OWN_ABILITY,
            owner="A",
        )
        linked = _pile_key(
            "imprint",
            source_object_id="S_LINK",
            source_logical_object_id="S_LINK@1",
            provenance_kind=ExileProvenanceKind.LINKED_EXILE,
            owner=None,
        )

        tag_card_for_exile_pile(c1, pile=ret_a)
        tag_card_for_exile_pile(c1, pile=own)
        tag_card_for_exile_pile(c1, pile=linked)
        tag_card_for_exile_pile(c2, pile=ret_b)

        grouped = partition_cross_source_provenance(c1)
        self.assertEqual(grouped[ExileProvenanceKind.RETURN_INSTRUCTION], (ret_a,))
        self.assertEqual(grouped[ExileProvenanceKind.OWN_ABILITY], (own,))
        self.assertEqual(grouped[ExileProvenanceKind.LINKED_EXILE], (linked,))

        only_returns = partition_exile_piles(state, provenance_kind=ExileProvenanceKind.RETURN_INSTRUCTION)
        self.assertEqual(set(only_returns), {ret_a, ret_b})
        only_owner_b = partition_exile_piles(state, owner="B")
        self.assertEqual(set(only_owner_b), {ret_b})

        # Untagging one provenance key leaves the others intact.
        self.assertTrue(untag_card_from_exile_pile(c1, pile=ret_a))
        self.assertFalse(untag_card_from_exile_pile(c1, pile=ret_a))
        remaining = partition_cross_source_provenance(c1)
        self.assertNotIn(ExileProvenanceKind.RETURN_INSTRUCTION, remaining)
        self.assertEqual(remaining[ExileProvenanceKind.OWN_ABILITY], (own,))
        self.assertEqual(remaining[ExileProvenanceKind.LINKED_EXILE], (linked,))

    def test_stale_reexile_and_zone_exit_invalidate_memberships(self):
        c1 = _make_card("C1", zone_change_counter=1, zone_timestamp=10, face_down=True)
        state = _make_state([c1])
        pile = _pile_key("pile_1")
        tag_card_for_exile_pile(c1, pile=pile)
        self.assertEqual(len(card_exile_pile_memberships(c1)), 1)

        # CR 406.7 re-exile bumps zone_change_counter (new logical_object_id) and timestamp.
        c1.zone_change_counter = 2
        c1.zone_timestamp = 15
        self.assertEqual(card_exile_pile_memberships(c1), ())
        self.assertTrue(partition_cards_by_exile_face_status(state, pile=pile).is_empty)
        self.assertEqual(clear_stale_exile_pile_tags(c1), 1)
        self.assertNotIn(EXILE_PILE_TAG_ANNOTATION, c1.annotations)

        # Re-tag new incarnation, then leave exile.
        tag_card_for_exile_pile(c1, pile=pile)
        c1.zone = "graveyard"
        self.assertEqual(card_exile_pile_memberships(c1), ())
        self.assertEqual(clear_stale_exile_pile_tags(c1), 1)

    def test_negative_validation_and_atomic_batch_rollback(self):
        good = _make_card("GOOD", zone="exile")
        in_hand = _make_card("HAND", zone="hand")
        token = _make_card("TOK", zone="exile", is_token=True, object_kind="token")
        spell_copy = _make_card("COPY", zone="exile", object_kind="spell_copy")
        pile = _pile_key("pile_1")

        # Atomic batch must not tag GOOD when HAND is invalid.
        with self.assertRaises(ExilePileError):
            tag_exile_pile_batch([good, in_hand], pile=pile)
        self.assertNotIn(EXILE_PILE_TAG_ANNOTATION, good.annotations)

        # Reject token, spell copy, duplicate batch entry, and conflicting position.
        for bad in (in_hand, token, spell_copy):
            with self.assertRaises(ExilePileError):
                tag_card_for_exile_pile(bad, pile=pile)
        with self.assertRaises(ExilePileError):
            tag_exile_pile_batch([good, good], pile=pile)
        tag_card_for_exile_pile(good, pile=pile, pile_position=0)
        with self.assertRaises(ExilePileError):
            tag_card_for_exile_pile(good, pile=pile, pile_position=2)

        # Corrupt annotation payload and wrong physical card ID fail closed.
        good.annotations[EXILE_PILE_TAG_ANNOTATION] = "not-a-list"
        with self.assertRaises(ExilePileError):
            card_exile_pile_memberships(good)

        other_membership = ExilePileMembership(
            pile=pile,
            exile_identity=ExiledObjectIdentity("OTHER", "ref-OTHER", "OTHER@1"),
            zone_timestamp=good.zone_timestamp,
        )
        good.annotations[EXILE_PILE_TAG_ANNOTATION] = [other_membership.to_dict()]
        with self.assertRaises(ExilePileError):
            card_exile_pile_memberships(good)

    def test_viewer_projection_and_choice_privacy_invariants(self):
        viewed = _make_card("V1", owner="A", zone_timestamp=5, face_down=True)
        unviewed = _make_card("U1", owner="A", zone_timestamp=6, face_down=True)
        face_up = _make_card("F1", owner="A", zone_timestamp=7, face_down=False)
        state = _make_state([viewed, unviewed, face_up], active_seats=("A", "B", "C"))

        mark_library_card_exiled_face_down(viewed, viewer="A")
        mark_library_card_exiled_face_down(unviewed, viewer=None)
        pile = _pile_key("pile_1")
        tag_exile_pile_batch([viewed, unviewed, face_up], pile=pile)

        # Owner A sees only the viewed face-down card; unviewed card stays hidden.
        view_a = project_exile_pile_for_viewer(state, pile=pile, viewer="A")
        self.assertEqual(view_a.face_down_count, 2)
        self.assertEqual(view_a.hidden_face_down_count, 1)
        self.assertEqual([m.object_id for m in view_a.visible_face_down_members], ["V1"])
        self.assertEqual([m.object_id for m in view_a.face_up_members], ["F1"])

        # Unauthorized opponent B sees zero face-down identities.
        view_b = project_exile_pile_for_viewer(state, pile=pile, viewer="B")
        self.assertEqual(view_b.visible_face_down_members, ())
        self.assertEqual(view_b.hidden_face_down_count, 2)
        serialized_b = json.dumps(view_b.to_dict())
        self.assertNotIn("V1", serialized_b)
        self.assertNotIn("U1", serialized_b)
        self.assertNotIn("ref-V1", serialized_b)
        self.assertNotIn("Secret Card", serialized_b)

        # Eliminated viewer A immediately loses look visibility.
        state.players["A"].in_game = False
        view_a_elim = project_exile_pile_for_viewer(state, pile=pile, viewer="A")
        self.assertEqual(view_a_elim.visible_face_down_members, ())
        self.assertEqual(view_a_elim.hidden_face_down_count, 2)
        state.players["A"].in_game = True

        # Choice request public context leaks counts only.
        req = build_pile_choice_request(
            state, pile=pile, chooser="B", selection_mode="random_from_pile", count=1, require_face_down=True
        )
        ctx = req.public_context()
        self.assertEqual(ctx["face_down_count"], 2)
        self.assertEqual(ctx["face_up_count"], 1)
        ctx_json = json.dumps(ctx)
        self.assertNotIn("V1", ctx_json)
        self.assertNotIn("U1", ctx_json)
        self.assertNotIn("F1", ctx_json)

        # Pile choice validation positive and negative checks.
        p_empty = _pile_key("pile_empty")
        chosen = validate_pile_choice(
            state, available_piles=(pile, p_empty), chosen_pile=pile, chooser="B", require_face_down=True
        )
        self.assertEqual(len(chosen.face_down), 2)
        with self.assertRaises(ExilePileError):
            validate_pile_choice(
                state, available_piles=(pile, p_empty), chosen_pile=p_empty, chooser="B", require_non_empty=True
            )
        with self.assertRaises(ExilePileError):
            validate_pile_choice(
                state, available_piles=(p_empty,), chosen_pile=pile, chooser="B"
            )
        state.players["B"].in_game = False
        with self.assertRaises(ExilePileError):
            validate_pile_choice(
                state, available_piles=(pile,), chosen_pile=pile, chooser="B"
            )

    def test_random_pile_selection_seed_rng_replay_and_order_independence(self):
        cards_a = [_make_card(f"C{i}", zone_timestamp=i, face_down=True) for i in range(1, 6)]
        # Reverse dict insertion order to prove canonical object_id ordering.
        state_a = _make_state(cards_a)
        state_b = _make_state(list(reversed(cards_a)))
        pile = _pile_key("pile_rand")
        tag_exile_pile_batch(cards_a, pile=pile)

        # Ensure global RNG is untouched.
        random.seed(99999)
        global_before = random.getstate()

        pre_rng = ExilePileRngState.from_seed(40604, instruction_key="inst:1", seat="A")
        pre_rng_roundtrip = ExilePileRngState.from_dict(json.loads(json.dumps(pre_rng.to_dict())))
        self.assertEqual(pre_rng, pre_rng_roundtrip)

        receipt_1, post_1 = select_random_from_exile_pile(
            state_a, pile=pile, actor="A", count=2, seed=40604, instruction_key="inst:1"
        )
        receipt_2, post_2 = select_random_from_exile_pile(
            state_b, pile=pile, actor="A", count=2, rng_state=pre_rng_roundtrip, instruction_key="inst:1"
        )
        self.assertEqual(receipt_1, receipt_2)
        self.assertEqual(post_1, post_2)
        self.assertEqual(random.getstate(), global_before)

        # Sequential draw using explicit post_1 state excludes prior picks deterministically.
        excluded = frozenset(item.object_id for item in receipt_1.selected)
        follow_1, post_follow_1 = select_random_from_exile_pile(
            state_a,
            pile=pile,
            actor="A",
            count=2,
            rng_state=post_1,
            instruction_key="inst:2",
            exclude_object_ids=excluded,
        )
        follow_2, post_follow_2 = select_random_from_exile_pile(
            state_b,
            pile=pile,
            actor="A",
            count=2,
            rng_state=post_2,
            instruction_key="inst:2",
            exclude_object_ids=excluded,
        )
        self.assertEqual(follow_1, follow_2)
        self.assertEqual(post_follow_1, post_follow_2)
        self.assertTrue(excluded.isdisjoint(item.object_id for item in follow_1.selected))

        # Receipt JSON round-trip and verification (via explicit RNG state or seed).
        decoded = ExilePileRandomReceipt.from_dict(json.loads(json.dumps(receipt_1.to_dict())))
        self.assertTrue(
            verify_random_pile_receipt(
                state_a, decoded, pre_rng_state=pre_rng, expected_instruction_key="inst:1"
            )
        )
        self.assertTrue(verify_random_pile_receipt(state_a, decoded, seed=40604))
        self.assertTrue(
            verify_random_pile_receipt(
                state_a,
                follow_1,
                pre_rng_state=post_1,
                expected_instruction_key="inst:2",
                exclude_object_ids=excluded,
            )
        )

        # Tampered receipt / wrong RNG state / changed instruction_key fail verification.
        tampered_key = ExilePileRandomReceipt.from_dict({
            **decoded.to_dict(),
            "instruction_key": "inst:tampered",
        })
        self.assertFalse(verify_random_pile_receipt(state_a, tampered_key, seed=40604))
        self.assertFalse(
            verify_random_pile_receipt(
                state_a, tampered_key, pre_rng_state=pre_rng, expected_instruction_key="inst:1"
            )
        )
        tampered_digest = ExilePileRandomReceipt.from_dict({
            **decoded.to_dict(),
            "post_rng_state_digest": "0" * 64,
        })
        self.assertFalse(verify_random_pile_receipt(state_a, tampered_digest, pre_rng_state=pre_rng))
        self.assertFalse(verify_random_pile_receipt(state_a, decoded, pre_rng_state=post_1))
        self.assertFalse(verify_random_pile_receipt(state_a, decoded, seed=99999))
        self.assertFalse(verify_random_pile_receipt(state_a, decoded))
        self.assertFalse(verify_random_pile_receipt(state_a, decoded, pre_rng_state=pre_rng, seed=40604))

        # Public summary leaks no seed, raw state, pool, or selected card IDs.
        pub_dict = receipt_1.public_summary()
        self.assertEqual(
            set(pub_dict),
            {
                "pile_id",
                "source_object_id",
                "actor",
                "count",
                "pool_size",
                "pre_rng_state_digest",
                "post_rng_state_digest",
            },
        )
        pub_non_digest = json.dumps({
            k: v for k, v in pub_dict.items() if not k.endswith("_digest")
        })
        for c in cards_a:
            self.assertNotIn(f'"{c.object_id}"', pub_non_digest)
            self.assertNotIn(c.ref, pub_non_digest)
        self.assertNotIn("40604", pub_non_digest)

        # Negative: providing both or neither of seed/rng_state, or over-sampling pool.
        with self.assertRaises(ExilePileError):
            select_random_from_exile_pile(state_a, pile=pile, actor="A", count=1, instruction_key="x")
        with self.assertRaises(ExilePileError):
            select_random_from_exile_pile(
                state_a, pile=pile, actor="A", count=1, seed=1, rng_state=pre_rng, instruction_key="x"
            )
        with self.assertRaises(ExilePileError):
            select_random_from_exile_pile(
                state_a, pile=pile, actor="A", count=6, seed=1, instruction_key="x"
            )

    def test_post_cost_payment_reveal_marker_and_rollback(self):
        c1 = _make_card("P1", owner="A", zone_timestamp=11, face_down=True)
        state = _make_state([c1], active_seats=("A", "B"))
        mark_library_card_exiled_face_down(c1, viewer=None)
        pile = _pile_key("pile_1")
        tag_card_for_exile_pile(c1, pile=pile)

        orig_logical = c1.logical_object_id
        orig_ts = c1.zone_timestamp

        marker = mark_pending_post_payment_reveal(
            c1,
            payment_token="pay-tok-1",
            action_id="cast-1",
            viewers=("A", "B"),
            pile=pile,
        )
        self.assertEqual(PendingPostPaymentReveal.from_dict(marker.to_dict()), marker)
        self.assertEqual(pending_post_payment_reveal(c1), marker)

        # While payment is pending, card remains strictly face-down and hidden.
        self.assertTrue(c1.face_down)
        self.assertEqual(face_down_exile_viewers(state, c1), frozenset())
        self.assertEqual(project_exile_pile_for_viewer(state, pile=pile, viewer="B").hidden_face_down_count, 1)

        # Duplicate marker and premature reveal fail closed.
        with self.assertRaises(ExilePileError):
            mark_pending_post_payment_reveal(
                c1, payment_token="pay-tok-2", action_id="cast-2", viewers=("A", "B")
            )
        with self.assertRaises(ExilePileError):
            commit_post_payment_reveal(c1, payment_token="pay-tok-1", payment_completed=False)
        with self.assertRaises(ExilePileError):
            commit_post_payment_reveal(c1, payment_token="wrong-tok", payment_completed=True)
        self.assertTrue(c1.face_down)

        # Rollback via cancel leaves card face-down and clears marker.
        with self.assertRaises(ExilePileError):
            cancel_post_payment_reveal(c1, payment_token="wrong-tok")
        self.assertTrue(cancel_post_payment_reveal(c1, payment_token="pay-tok-1"))
        self.assertIsNone(pending_post_payment_reveal(c1))
        self.assertTrue(c1.face_down)
        self.assertFalse(cancel_post_payment_reveal(c1, payment_token="pay-tok-1"))

        # Re-mark and commit after full cost payment: flips face-up without new object.
        mark_pending_post_payment_reveal(
            c1, payment_token="pay-tok-3", action_id="cast-3", viewers=("A", "B"), pile=pile
        )
        self.assertTrue(commit_post_payment_reveal(c1, payment_token="pay-tok-3", payment_completed=True))
        self.assertFalse(c1.face_down)
        self.assertEqual(c1.logical_object_id, orig_logical)
        self.assertEqual(c1.zone_timestamp, orig_ts)
        self.assertEqual(set(c1.revealed_to), {"A", "B"})
        self.assertNotIn(PENDING_POST_PAYMENT_REVEAL_ANNOTATION, c1.annotations)

        # Partition now reports the card face-up.
        part = partition_cards_by_exile_face_status(state, pile=pile)
        self.assertEqual(part.face_down, ())
        self.assertEqual([m.object_id for m in part.face_up], ["P1"])

    def test_cr_406_3b_quality_constrained_face_down_cast_privacy_and_checks(self):
        card = _make_card("Q1", owner="A", zone_timestamp=20, face_down=True)
        state = _make_state([card], active_seats=("A", "B"))
        mark_library_card_exiled_face_down(card, viewer="A")

        calls = 0

        def getter(c: CardInstance) -> dict:
            nonlocal calls
            calls += 1
            return {"types": ["Instant"], "mana_value": 2}

        # Unauthorized opponent B cannot probe front-face characteristics.
        denied_b = validate_quality_constrained_face_down_cast(
            state,
            card,
            viewer="B",
            required_types_any=("instant",),
            max_mana_value=3,
            card_characteristics_getter=getter,
        )
        self.assertFalse(denied_b.allowed)
        self.assertEqual(denied_b.reason, "unauthorized_face_down_viewer")
        self.assertIsNone(denied_b.matched_qualities)
        self.assertEqual(calls, 0)

        # Authorized owner A passes matching quality constraints.
        ok = validate_quality_constrained_face_down_cast(
            state,
            card,
            viewer="A",
            required_types_any=("instant", "sorcery"),
            min_mana_value=1,
            max_mana_value=3,
            card_characteristics_getter=getter,
        )
        self.assertTrue(ok.allowed)
        self.assertEqual(ok.reason, "ok")
        self.assertEqual(ok.matched_qualities, {"types": ["instant"], "mana_value": 2})
        self.assertEqual(calls, 1)

        # Authorized owner A sees exact mismatch reasons.
        bad_type = validate_quality_constrained_face_down_cast(
            state, card, viewer="A", required_types_any=("creature",), card_characteristics_getter=getter
        )
        self.assertFalse(bad_type.allowed)
        self.assertEqual(bad_type.reason, "type_mismatch")

        bad_mv_high = validate_quality_constrained_face_down_cast(
            state, card, viewer="A", max_mana_value=1, card_characteristics_getter=getter
        )
        self.assertFalse(bad_mv_high.allowed)
        self.assertEqual(bad_mv_high.reason, "mana_value_above_maximum")

        bad_mv_low = validate_quality_constrained_face_down_cast(
            state, card, viewer="A", min_mana_value=3, card_characteristics_getter=getter
        )
        self.assertFalse(bad_mv_low.allowed)
        self.assertEqual(bad_mv_low.reason, "mana_value_below_minimum")

        # Invalid bounds fail closed.
        with self.assertRaises(ExilePileError):
            validate_quality_constrained_face_down_cast(
                state, card, viewer="A", min_mana_value=5, max_mana_value=2, card_characteristics_getter=getter
            )

        # Missing mana value when constrained fails closed.
        missing_mv = validate_quality_constrained_face_down_cast(
            state,
            card,
            viewer="A",
            max_mana_value=2,
            card_characteristics_getter=lambda _: {"types": ["instant"]},
        )
        self.assertFalse(missing_mv.allowed)
        self.assertEqual(missing_mv.reason, "missing_mana_value")

        # Eliminated viewer cannot cast or probe.
        calls_before = calls
        state.players["A"].in_game = False
        denied_elim = validate_quality_constrained_face_down_cast(
            state, card, viewer="A", required_types_any=("instant",), card_characteristics_getter=getter
        )
        self.assertFalse(denied_elim.allowed)
        self.assertEqual(denied_elim.reason, "unauthorized_face_down_viewer")
        self.assertIsNone(denied_elim.matched_qualities)
        self.assertEqual(calls, calls_before)


if __name__ == "__main__":
    unittest.main()
