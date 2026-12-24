"""Live CommanderEngine conformance tests for CR 406.4, CR 406.5, and turn-control delegation."""

from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
import random
import unittest

from common import keep_all, load_assets, make_session
from quorune.engine import CommanderEngine
from quorune.permissions import PermissionDenied
from quorune.record import authoritative_state_hash
from quorune.model import GameState
from quorune.rules.exile_piles import (
    EXILE_PILE_TAG_ANNOTATION,
    PENDING_POST_PAYMENT_REVEAL_ANNOTATION,
    ExilePileError,
    ExilePileKey,
    ExilePileRandomReceipt,
    ExileProvenanceKind,
    card_exile_pile_memberships,
    partition_cross_source_provenance,
    partition_exile_piles,
    pending_post_payment_reveal,
    untag_card_from_exile_pile,
)
from native_database_fixture import native_database_teardown


class RulesCore4ExileConformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _make_session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        return session, engine

    def _roundtrip_engine(self, engine: CommanderEngine) -> CommanderEngine:
        payload = json.loads(json.dumps(engine.state.to_dict()))
        restored_state = GameState.from_dict(payload)
        restored = CommanderEngine(self.db, restored_state, engine.semantics)
        restored.permissions.reissue_pending()
        return restored

    def test_406_4_pile_choice_persisted_rng_and_post_payment_reveal_lifecycle(self) -> None:
        session, engine = self._make_session(4064001, players=4)
        hand_a = list(engine.state.players["A"].zones["hand"])
        self.assertGreaterEqual(len(hand_a), 5)
        source_card = engine.state.cards[hand_a[0]]
        pile1_ids = hand_a[1:3]
        pile2_ids = hand_a[3:5]
        all_hidden_cards = [engine.state.cards[oid] for oid in (*pile1_ids, *pile2_ids)]

        p1_key, _ = engine.exile_cards_with_provenance(
            pile1_ids,
            source_object_id=source_card.object_id,
            pile_id="pile_1",
            provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
            owner="A",
            instruction_id="inst:4064:1",
            face_down=True,
            viewers=("A",),
            reason="CR 406.4 face-down pile 1",
            log=False,
        )
        p2_key, _ = engine.exile_cards_with_provenance(
            pile2_ids,
            source_object_id=source_card.object_id,
            pile_id="pile_2",
            provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
            owner="A",
            instruction_id="inst:4064:1",
            face_down=True,
            viewers=("A",),
            reason="CR 406.4 face-down pile 2",
            log=False,
        )

        # Opponents & spectators see pile counts only in live projection.
        for principal in ("pilot:B", "spectator"):
            pkt = session.packet(principal, full=True)
            piles_json = json.dumps(pkt["state"]["players"]["A"]["exile_piles"])
            rows = {row["pile_id"]: row for row in pkt["state"]["players"]["A"]["exile_piles"]}
            self.assertEqual({"pile_1", "pile_2"}, set(rows))
            for pid in ("pile_1", "pile_2"):
                self.assertEqual(2, rows[pid]["face_down_count"])
                self.assertEqual(2, rows[pid]["hidden_face_down_count"])
                self.assertEqual([], rows[pid]["visible_face_down_cards"])
            for card in all_hidden_cards:
                self.assertNotIn(card.ref, piles_json)
                self.assertNotIn(card.object_id, piles_json)
                self.assertNotIn(card.logical_object_id, piles_json)

        # Offer a random-from-pile choice to opponent B with deferred post-payment reveal.
        global_rng_before = random.getstate()
        decision = engine.begin_exile_pile_choice(
            piles=(p1_key, p2_key),
            chooser="B",
            selection_mode="random_from_pile",
            count=1,
            require_face_down=True,
            instruction_key="inst:4064:choose",
            rng_stream="hn_stream",
            reveal_payment_token="pay-4064-1",
            reveal_action_id="act-4064-1",
            reveal_viewers=("A", "B", "C", "D"),
        )
        self.assertEqual("exile.pile_choice", decision.kind)
        decision_json = json.dumps(decision.payload_by_actor["B"])
        for card in all_hidden_cards:
            self.assertNotIn(card.ref, decision_json)
            self.assertNotIn(card.object_id, decision_json)
            self.assertNotIn(card.logical_object_id, decision_json)

        # Checkpoint mid-decision and replay identically on a restored engine.
        replay_engine = self._roundtrip_engine(engine)
        cap_b = engine.permissions.capability_for("pilot:B")
        cap_a = engine.permissions.capability_for("pilot:A")
        self.assertIsNotNone(cap_b)
        self.assertIsNone(cap_a)

        # Wrong pile option rolls back without consuming the decision or mutating RNG.
        bad = scenario.rejected_action_without_message(self, engine.try_submit,
            token=cap_b.token,
            principal="pilot:B",
            action="choose",
            payload={"pile_id": "pile_nonexistent"},
        )
        self.assertIsNotNone(engine.state.pending_decision)
        self.assertIsNone(engine.exile_pile_rng_state(stream_key="hn_stream"))

        # Valid choice on BOTH engines selects the exact same card and keeps it face down.
        ok = scenario.accepted_action_without_message(self, engine.submit,
            token=cap_b.token,
            principal="pilot:B",
            action="choose",
            payload={"pile_id": "pile_2"},
        )
        self.assertEqual(global_rng_before, random.getstate())

        replay_cap_b = replay_engine.permissions.capability_for("pilot:B")
        replay_ok = scenario.accepted_action_without_message(self, replay_engine.submit,
            token=replay_cap_b.token,
            principal="pilot:B",
            action="choose",
            payload={"pile_id": "pile_2"},
        )

        # Receipt persisted in state.annotations verifies cleanly before reveal.
        receipt_entries = [
            entry for entry in engine.state.annotations if entry.get("kind") == "exile.pile_random_receipt"
        ]
        self.assertEqual(1, len(receipt_entries))
        receipt = ExilePileRandomReceipt.from_dict(receipt_entries[0]["receipt"])
        self.assertTrue(engine.verify_random_pile_receipt(receipt, expected_instruction_key="inst:4064:choose"))
        self.assertTrue(replay_engine.verify_random_pile_receipt(receipt, expected_instruction_key="inst:4064:choose"))

        # Tampered receipt fails verification.
        tampered = ExilePileRandomReceipt.from_dict(
            {**receipt.to_dict(), "pre_rng_state_digest": "0" * 64}
        )
        self.assertFalse(engine.verify_random_pile_receipt(tampered))

        # Event logs never leak hidden card refs or seed/RNG internals.
        exile_events = [e.to_dict() for e in engine.state.events if e.code.startswith("exile.")]
        self.assertGreaterEqual(len(exile_events), 3)
        event_text = json.dumps(exile_events)
        for card in all_hidden_cards:
            self.assertNotIn(card.ref, event_text)
            self.assertNotIn(card.object_id, event_text)
        self.assertNotIn("gauss_next", event_text)

        # Selected card stays strictly face down until payment completes.
        selected_id = receipt.selected[0].object_id
        selected_card = engine.state.cards[selected_id]
        self.assertTrue(selected_card.face_down)
        self.assertIsNotNone(pending_post_payment_reveal(selected_card))
        with self.assertRaises(ExilePileError):
            engine.commit_exile_post_payment_reveal(
                [selected_id], payment_token="pay-4064-1", payment_completed=False
            )
        with self.assertRaises(ExilePileError):
            engine.commit_exile_post_payment_reveal(
                [selected_id], payment_token="wrong-token", payment_completed=True
            )
        self.assertTrue(selected_card.face_down)

        # Completing payment reveals ONLY the chosen card; the other pile-2 card stays hidden.
        revealed = engine.commit_exile_post_payment_reveal(
            [selected_id], payment_token="pay-4064-1", payment_completed=True
        )
        self.assertEqual([True], revealed)
        self.assertFalse(selected_card.face_down)
        self.assertIsNone(pending_post_payment_reveal(selected_card))
        other_id = next(oid for oid in pile2_ids if oid != selected_id)
        self.assertTrue(engine.state.cards[other_id].face_down)

        # Replay engine commits identically and hashes match.
        replay_engine.commit_exile_post_payment_reveal(
            [selected_id], payment_token="pay-4064-1", payment_completed=True
        )
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(replay_engine.state),
        )

    def test_406_4_cancel_reveal_and_batch_atomicity_and_inactive_guards(self) -> None:
        _, engine = self._make_session(4064002, players=4)
        hand_a = list(engine.state.players["A"].zones["hand"])
        source_card = engine.state.cards[hand_a[0]]
        card_ids = hand_a[1:3]
        pile_key, _ = engine.exile_cards_with_provenance(
            card_ids,
            source_object_id=source_card.object_id,
            pile_id="pile_cancel",
            provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
            owner="A",
            face_down=True,
            viewers=("A",),
            log=False,
        )

        # Incomplete deferred reveal bundle fails before issuing a decision.
        with self.assertRaises(ExilePileError):
            engine.begin_exile_pile_choice(
                piles=(pile_key,),
                chooser="B",
                instruction_key="inst:bad-bundle",
                reveal_payment_token="tok-only",
            )
        self.assertIsNone(engine.state.pending_decision)

        # Eliminated chooser fails closed.
        engine.state.players["D"].in_game = False
        with self.assertRaises(ExilePileError):
            engine.begin_exile_pile_choice(
                piles=(pile_key,),
                chooser="D",
                instruction_key="inst:dead-chooser",
            )
        with self.assertRaises(ExilePileError):
            engine.select_random_from_exile_pile(
                pile=pile_key,
                actor="D",
                count=1,
                instruction_key="inst:dead-rng",
            )

        # Attach reveal markers to batch, verify partial-failure commit reveals NOTHING.
        engine.begin_exile_post_payment_reveal(
            [card_ids[0]],
            payment_token="tok-1",
            action_id="act-1",
            viewers=("A", "B"),
            pile=pile_key,
        )
        engine.begin_exile_post_payment_reveal(
            [card_ids[1]],
            payment_token="tok-2",
            action_id="act-2",
            viewers=("A", "B"),
            pile=pile_key,
        )
        with self.assertRaises(ExilePileError):
            engine.commit_exile_post_payment_reveal(
                card_ids, payment_token="tok-1", payment_completed=True
            )
        self.assertTrue(engine.state.cards[card_ids[0]].face_down)
        self.assertTrue(engine.state.cards[card_ids[1]].face_down)

        # Cancel rolls back marker without revealing.
        with self.assertRaises(ExilePileError):
            engine.cancel_exile_post_payment_reveal([card_ids[0]], payment_token="wrong")
        self.assertIsNotNone(pending_post_payment_reveal(engine.state.cards[card_ids[0]]))
        self.assertEqual([True], engine.cancel_exile_post_payment_reveal([card_ids[0]], payment_token="tok-1"))
        self.assertTrue(engine.state.cards[card_ids[0]].face_down)
        self.assertNotIn(PENDING_POST_PAYMENT_REVEAL_ANNOTATION, engine.state.cards[card_ids[0]].annotations)

    def test_406_4_sequential_rng_advances_and_disambiguates_duplicate_pile_ids(self) -> None:
        session, engine = self._make_session(4064003, players=3)
        hand_a = list(engine.state.players["A"].zones["hand"])
        src1 = engine.state.cards[hand_a[0]]
        src2 = engine.state.cards[hand_a[1]]
        k1, _ = engine.exile_cards_with_provenance(
            hand_a[2:4],
            source_object_id=src1.object_id,
            pile_id="shared",
            provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
            owner="A",
            face_down=True,
            viewers=("A",),
            log=False,
        )
        k2, _ = engine.exile_cards_with_provenance(
            hand_a[4:6],
            source_object_id=src2.object_id,
            pile_id="shared",
            provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
            owner="A",
            face_down=True,
            viewers=("A",),
            log=False,
        )

        # Two sequential random selections advance persisted RNG stream deterministically.
        r1, s1 = engine.select_random_from_exile_pile(
            pile=k1, actor="A", count=1, instruction_key="seq:1", rng_stream="seq"
        )
        r2, s2 = engine.select_random_from_exile_pile(
            pile=k2, actor="A", count=1, instruction_key="seq:2", rng_stream="seq"
        )
        self.assertNotEqual(r1.pre_rng_state_digest, r2.pre_rng_state_digest)
        self.assertEqual(r1.post_rng_state_digest, r2.pre_rng_state_digest)
        self.assertEqual(s1.digest(), r1.post_rng_state_digest)
        self.assertEqual(s2.digest(), engine.exile_pile_rng_state(stream_key="seq").digest())
        self.assertTrue(engine.verify_random_pile_receipt(r1))
        self.assertTrue(engine.verify_random_pile_receipt(r2))

        # Two piles sharing pile_id="shared" receive distinct unambiguous option_ids.
        decision = engine.begin_exile_pile_choice(
            piles=(k1, k2),
            chooser="B",
            selection_mode="pile",
            count=1,
            require_face_down=True,
            instruction_key="disambig:1",
        )
        options = list(decision.payload_by_actor["B"]["choice_schema"]["options"])
        self.assertEqual(2, len(set(options)))
        projected = session.packet("pilot:B", full=True)["decision"]
        self.assertEqual(["pile-option-1", "pile-option-2"], projected["ctx"]["choice_schema"]["options"])
        self.assertNotIn("source_object_id", str(projected))
        self.assertFalse(any(option in str(projected) for option in options))
        self.assertEqual(options, decision.payload_by_actor["B"]["choice_schema"]["options"])
        cap_b = engine.permissions.capability_for("pilot:B")
        res = scenario.accepted_action_without_message(self, engine.submit,
            token=cap_b.token,
            principal="pilot:B",
            action="choose",
            payload={"pile_id": options[1]},
        )
        choice_results = [a for a in engine.state.annotations if a.get("kind") == "exile.pile_choice_result"]
        self.assertEqual(src2.object_id, choice_results[-1]["source_object_id"])

    def test_406_5_return_instruction_and_own_ability_provenance_and_reexile_cleanup(self) -> None:
        _, engine = self._make_session(4065001, players=4)
        hand_a = list(engine.state.players["A"].zones["hand"])
        src_return = engine.state.cards[hand_a[0]]
        src_own = engine.state.cards[hand_a[1]]
        target_a = engine.state.cards[hand_a[2]]
        target_b = engine.state.cards[hand_a[3]]
        target_c = engine.state.cards[hand_a[4]]

        # Negative guards: move_card rejects exile_pile for non-exile destination / bad type.
        bad_key = ExilePileKey(
            source_object_id=src_return.object_id,
            source_logical_object_id=src_return.logical_object_id,
            pile_id="ret",
            provenance_kind=ExileProvenanceKind.RETURN_INSTRUCTION,
            owner="A",
            instruction_id="ret:1",
        )
        with self.assertRaises(ExilePileError):
            engine.move_card(target_a.object_id, "graveyard", exile_pile=bad_key, log=False)
        with self.assertRaises(ExilePileError):
            engine.move_card(target_a.object_id, "exile", exile_pile="not-a-key", log=False)

        # Path 1: move_card(..., "exile", exile_pile=RETURN_INSTRUCTION)
        engine.move_card(target_a.object_id, "exile", exile_pile=bad_key, reason="CR 406.5 return", log=False)

        # Path 2: tag_exile_provenance attaches OWN_ABILITY on the SAME exiled card cleanly.
        own_key, _ = engine.tag_exile_provenance(
            [target_a.object_id],
            source_object_id=src_own.object_id,
            pile_id="suspend_like",
            provenance_kind=ExileProvenanceKind.OWN_ABILITY,
            owner="A",
            instruction_id="own:1",
        )

        # Path 3: exile_cards_with_provenance attaches OWN_ABILITY on target_b.
        engine.exile_cards_with_provenance(
            [target_b.object_id],
            source_object_id=src_own.object_id,
            pile_id="suspend_like",
            provenance_kind=ExileProvenanceKind.OWN_ABILITY,
            owner="A",
            instruction_id="own:1",
            reason="CR 406.5 own ability",
            log=False,
        )

        # Path 4: apply_effect({"op": "exile", ..., "exile_pile": ...}) tags RETURN_INSTRUCTION on target_c.
        ret_key_2 = ExilePileKey(
            source_object_id=src_return.object_id,
            source_logical_object_id=src_return.logical_object_id,
            pile_id="ret_2",
            provenance_kind=ExileProvenanceKind.RETURN_INSTRUCTION,
            owner="A",
            instruction_id="ret:2",
        )
        with self.assertRaises(ExilePileError):
            engine.apply_effect(
                {"op": "draw", "player": "A", "count": 1, "exile_pile": ret_key_2.to_dict()},
                actor="A",
            )
        engine.apply_effect(
            {
                "op": "exile",
                "card": target_c.ref,
                "reason": "CR 406.5 effect exile",
                "exile_pile": ret_key_2.to_dict(),
            },
            actor="A",
        )

        # Cross-source provenance coexistence and isolated partitions.
        cross = partition_cross_source_provenance(target_a)
        self.assertEqual((bad_key,), cross[ExileProvenanceKind.RETURN_INSTRUCTION])
        self.assertEqual((own_key,), cross[ExileProvenanceKind.OWN_ABILITY])

        ret_parts = partition_exile_piles(engine.state, provenance_kind=ExileProvenanceKind.RETURN_INSTRUCTION)
        own_parts = partition_exile_piles(engine.state, provenance_kind=ExileProvenanceKind.OWN_ABILITY)
        self.assertEqual({bad_key, ret_key_2}, set(ret_parts))
        self.assertEqual({own_key}, set(own_parts))
        self.assertEqual(2, own_parts[own_key].total_count)

        # Checkpoint/replay round-trip preserves exact tags and hash.
        restored = self._roundtrip_engine(engine)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(restored.state),
        )
        restored_own = partition_exile_piles(restored.state, provenance_kind=ExileProvenanceKind.OWN_ABILITY)
        self.assertEqual(2, restored_own[own_key].total_count)

        # Untagging one provenance key leaves the other intact.
        self.assertTrue(untag_card_from_exile_pile(target_a, pile=bad_key))
        self.assertEqual([own_key], [m.pile for m in card_exile_pile_memberships(target_a)])

        # CR 406.7 interaction: re-exiling eagerly prunes stale exile pile tags.
        self.assertIn(EXILE_PILE_TAG_ANNOTATION, target_b.annotations)
        engine.move_card(target_b.object_id, "exile", reason="CR 406.7 re-exile", log=False)
        self.assertEqual((), card_exile_pile_memberships(target_b))
        self.assertNotIn(EXILE_PILE_TAG_ANNOTATION, target_b.annotations)
        own_after = partition_exile_piles(engine.state, provenance_kind=ExileProvenanceKind.OWN_ABILITY)
        self.assertEqual(1, own_after[own_key].total_count)

    def test_delegated_turn_control_allows_graveyard_order_and_exile_pile_choice(self) -> None:
        _, engine = self._make_session(4065002, players=3)
        # Turn control: B controls A's turn.
        engine.state.players["A"].stats["turn_controlled_by"] = "B"

        # 1. graveyard.order is delegated with ("order",)
        engine.permissions.issue(
            kind="graveyard.order",
            role="pilot",
            actors=["A"],
            allowed_actions=["order"],
            payload_by_actor={"A": {"options": ["c1", "c2"]}},
        )
        self.assertIsNone(engine.permissions.capability_for("pilot:A"))
        delegated_gy = engine.permissions.capability_for("pilot:B", actor="A")
        self.assertIsNotNone(delegated_gy)
        self.assertEqual(["order"], delegated_gy.allowed_actions)
        with self.assertRaises(PermissionDenied):
            engine.permissions.authorize(
                token=delegated_gy.token,
                principal="pilot:B",
                action="choose",
                payload={},
            )
        engine.permissions.invalidate_current()

        # 2. exile.pile_choice is delegated with ("choose",)
        hand_a = list(engine.state.players["A"].zones["hand"])
        src = engine.state.cards[hand_a[0]]
        pile_key, _ = engine.exile_cards_with_provenance(
            hand_a[1:3],
            source_object_id=src.object_id,
            pile_id="pile_del",
            provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
            owner="A",
            face_down=True,
            viewers=("A",),
            log=False,
        )
        engine.begin_exile_pile_choice(
            piles=(pile_key,),
            chooser="A",
            selection_mode="pile",
            count=1,
            instruction_key="inst:delegated",
        )
        self.assertIsNone(engine.permissions.capability_for("pilot:A"))
        delegated_ex = engine.permissions.capability_for("pilot:B", actor="A")
        self.assertIsNotNone(delegated_ex)
        self.assertEqual(["choose"], delegated_ex.allowed_actions)
        res = scenario.accepted_action_without_message(self, engine.submit,
            token=delegated_ex.token,
            principal="pilot:B",
            action="choose",
            payload={"pile_id": "pile_del"},
        )


if __name__ == "__main__":
    unittest.main()
