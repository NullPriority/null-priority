"""Focused tests for CR 406.4/406.5 stack provenance wiring and viewer-safe exile pile projection."""

from __future__ import annotations

import json
import unittest

from common import keep_all, load_assets, make_session
from quorune.model import StackItem
from quorune.rules.exile_piles import (
    ExilePileKey,
    ExileProvenanceKind,
    partition_exile_piles,
    tag_exile_pile_batch,
)
from quorune.rules.hostile_negotiations import effect_spec as hn_effect_spec
from quorune.semantic_runtime.stack_instruction_preparation import (
    prepare_source_bound_resolution,
)
from quorune.zone_object_state import (
    _LIBRARY_EXILE_STAY,
    mark_library_card_exiled_face_down,
)
from native_database_fixture import native_database_teardown


class RulesB2w3ExilePileProjectionTests(unittest.TestCase):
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

    def _card_by_ref(self, engine, ref: str):
        return next(c for c in engine.state.cards.values() if c.ref == ref)

    def test_prepare_passes_spell_provenance_and_reveals_via_reveal_exiled_card(self) -> None:
        session, engine = self._make_session(406401)
        source_card = engine.state.cards[engine.state.players["A"].zones["hand"][0]]
        engine.move_card(source_card.object_id, "graveyard", controller="A", log=False)
        item = StackItem(
            stack_id="stk-hn-1",
            ref="S1",
            kind="spell",
            controller="A",
            label="Hostile Negotiations",
            card_object_id=source_card.object_id,
            source_object_id=source_card.object_id,
            context={},
        )

        handled, bound = prepare_source_bound_resolution(engine, item, hn_effect_spec(), 2)
        self.assertTrue(handled)
        self.assertIsNotNone(bound)
        p1 = tuple(bound["pile_1"])
        p2 = tuple(bound["pile_2"])
        self.assertEqual(3, len(p1))
        self.assertEqual(3, len(p2))

        partitions = partition_exile_piles(
            engine.state,
            owner="A",
            source_object_id=source_card.object_id,
            provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
        )
        self.assertEqual(2, len(partitions))
        by_id = {k.pile_id: (k, part) for k, part in partitions.items()}
        key1, part1 = by_id["pile_1"]
        key2, part2 = by_id["pile_2"]
        self.assertEqual(source_card.object_id, key1.source_object_id)
        self.assertEqual(source_card.logical_object_id, key1.source_logical_object_id)
        self.assertEqual("stk-hn-1:2", key1.instruction_id)
        self.assertEqual(source_card.logical_object_id, key2.source_logical_object_id)
        self.assertEqual("stk-hn-1:2", key2.instruction_id)
        self.assertEqual(p1, tuple(m.ref for m in part1.face_down))
        self.assertEqual(p2, tuple(m.ref for m in part2.face_down))

        # Attach a _LIBRARY_EXILE_STAY marker to one card in pile_1 and verify
        # turning pile_1 face up uses reveal_exiled_card (clearing the marker)
        # while leaving pile_2 strictly face down.
        marked = self._card_by_ref(engine, p1[0])
        mark_library_card_exiled_face_down(marked, viewer="A")
        self.assertIn(_LIBRARY_EXILE_STAY, marked.annotations)

        reveal_effect = {
            **bound,
            "stage": "choose_opponent",
            "face_up_pile": "pile_1",
        }
        prepare_source_bound_resolution(engine, item, reveal_effect, 2)
        self.assertFalse(marked.face_down)
        self.assertNotIn(_LIBRARY_EXILE_STAY, marked.annotations)
        for ref in p1:
            card = self._card_by_ref(engine, ref)
            self.assertFalse(card.face_down)
            self.assertEqual(sorted(engine.active_seats), sorted(card.revealed_to))
        for ref in p2:
            card = self._card_by_ref(engine, ref)
            self.assertTrue(card.face_down)
            self.assertEqual(["A"], card.known_to)

        # Calling again once pile_1 is already face up is harmless/idempotent.
        prepare_source_bound_resolution(engine, item, reveal_effect, 2)
        self.assertTrue(all(self._card_by_ref(engine, ref).face_down for ref in p2))

    def test_prepare_prefers_context_source_logical_object_id(self) -> None:
        session, engine = self._make_session(406402)
        source_card = engine.state.cards[engine.state.players["A"].zones["hand"][0]]
        captured_logical = f"{source_card.object_id}@captured-9"
        item = StackItem(
            stack_id="stk-hn-2",
            ref="S2",
            kind="triggered_ability",
            controller="A",
            label="Hostile Negotiations Trigger",
            source_object_id=source_card.object_id,
            context={"source_logical_object_id": captured_logical},
        )
        handled, bound = prepare_source_bound_resolution(engine, item, hn_effect_spec(), 0)
        self.assertTrue(handled)
        partitions = partition_exile_piles(
            engine.state,
            owner="A",
            source_object_id=source_card.object_id,
            provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
        )
        self.assertEqual(2, len(partitions))
        for key in partitions:
            self.assertEqual(captured_logical, key.source_logical_object_id)
            self.assertEqual("stk-hn-2:0", key.instruction_id)
        self.assertEqual(3, len(bound["pile_1"]))
        self.assertEqual(3, len(bound["pile_2"]))

    def test_projection_exposes_viewer_safe_exile_piles_without_leaking_hidden_refs(self) -> None:
        session, engine = self._make_session(406403)
        # No tagged piles yet => no exile_piles key on any player summary.
        baseline = session.packet("pilot:A", full=True)["state"]["players"]
        for seat in ("A", "B", "C", "D"):
            self.assertNotIn("exile_piles", baseline[seat])

        source_card = engine.state.cards[engine.state.players["A"].zones["hand"][0]]
        engine.move_card(source_card.object_id, "graveyard", controller="A", log=False)
        item = StackItem(
            stack_id="stk-hn-3",
            ref="S3",
            kind="spell",
            controller="A",
            label="Hostile Negotiations",
            card_object_id=source_card.object_id,
            source_object_id=source_card.object_id,
            context={},
        )
        _, bound = prepare_source_bound_resolution(engine, item, hn_effect_spec(), 1)
        p1 = tuple(bound["pile_1"])
        p2 = tuple(bound["pile_2"])
        hidden_cards = [self._card_by_ref(engine, ref) for ref in (*p1, *p2)]

        # Controller A sees both piles' face-down refs.
        pkt_a = session.packet("pilot:A", full=True)
        piles_a = {row["pile_id"]: row for row in pkt_a["state"]["players"]["A"]["exile_piles"]}
        self.assertEqual({"pile_1", "pile_2"}, set(piles_a))
        self.assertEqual(list(p1), piles_a["pile_1"]["visible_face_down_cards"])
        self.assertEqual(0, piles_a["pile_1"]["hidden_face_down_count"])
        self.assertEqual(list(p2), piles_a["pile_2"]["visible_face_down_cards"])
        self.assertEqual(0, piles_a["pile_2"]["hidden_face_down_count"])
        self.assertEqual(piles_a["pile_1"]["group"], piles_a["pile_2"]["group"])
        self.assertNotIn("source_object_id", piles_a["pile_1"])
        self.assertNotIn("source_logical_object_id", piles_a["pile_1"])
        self.assertEqual(source_card.ref, piles_a["pile_1"]["source_ref"])

        # Per-card ex rows never gain a "pile" key.
        for ex_row in pkt_a["state"]["players"]["A"]["ex"]:
            self.assertNotIn("pile", ex_row)

        # Opponents and spectators see counts and pile IDs only — never hidden refs or IDs.
        for principal in ("pilot:B", "spectator"):
            with self.subTest(principal=principal):
                pkt = session.packet(principal, full=True)
                piles_json = json.dumps(pkt["state"]["players"]["A"]["exile_piles"])
                piles = {row["pile_id"]: row for row in pkt["state"]["players"]["A"]["exile_piles"]}
                self.assertEqual({"pile_1", "pile_2"}, set(piles))
                for pile_id in ("pile_1", "pile_2"):
                    self.assertEqual(3, piles[pile_id]["face_down_count"])
                    self.assertEqual(3, piles[pile_id]["hidden_face_down_count"])
                    self.assertEqual(0, piles[pile_id]["face_up_count"])
                    self.assertEqual([], piles[pile_id]["face_up_cards"])
                    self.assertEqual([], piles[pile_id]["visible_face_down_cards"])
                for card in hidden_cards:
                    self.assertNotIn(card.ref, piles_json)
                    self.assertNotIn(card.object_id, piles_json)
                    self.assertNotIn(card.logical_object_id, piles_json)
                    self.assertNotIn(card.oracle_id[:8], piles_json)

        # Analyst sees full provenance and members.
        pkt_admin = session.packet("analyst", full=True)
        piles_admin = {row["pile_id"]: row for row in pkt_admin["state"]["players"]["A"]["exile_piles"]}
        self.assertEqual(source_card.object_id, piles_admin["pile_1"]["source_object_id"])
        self.assertEqual(source_card.logical_object_id, piles_admin["pile_1"]["source_logical_object_id"])
        self.assertEqual("stk-hn-3:1", piles_admin["pile_1"]["instruction_id"])
        self.assertEqual(list(p2), piles_admin["pile_2"]["visible_face_down_cards"])

        # After revealing pile_1, opponents see ONLY pile_1 face up; pile_2 stays hidden.
        prepare_source_bound_resolution(
            engine, item, {**bound, "stage": "choose_opponent", "face_up_pile": "pile_1"}, 1,
        )
        for principal in ("pilot:B", "spectator"):
            with self.subTest(after_reveal=principal):
                pkt = session.packet(principal, full=True)
                piles = {row["pile_id"]: row for row in pkt["state"]["players"]["A"]["exile_piles"]}
                self.assertEqual(0, piles["pile_1"]["face_down_count"])
                self.assertEqual(0, piles["pile_1"]["hidden_face_down_count"])
                self.assertEqual(3, piles["pile_1"]["face_up_count"])
                self.assertEqual(list(p1), piles["pile_1"]["face_up_cards"])
                self.assertEqual(3, piles["pile_2"]["face_down_count"])
                self.assertEqual(3, piles["pile_2"]["hidden_face_down_count"])
                self.assertEqual([], piles["pile_2"]["visible_face_down_cards"])
                p2_json = json.dumps(piles["pile_2"])
                for ref in p2:
                    self.assertNotIn(ref, p2_json)

    def test_projection_hides_stale_public_reveal_in_tagged_exile_pile(self) -> None:
        session, engine = self._make_session(406404, players=2)
        card = engine.state.cards[engine.state.players["A"].zones["hand"][0]]
        engine.move_card(card.object_id, "exile", controller="A", log=False)
        # Entering exile face up populates revealed_to with all seats (stale reveal).
        self.assertEqual(["A", "B"], sorted(card.revealed_to))
        card.face_down = True
        pile_key = ExilePileKey(
            source_object_id="SRC-STALE",
            source_logical_object_id="SRC-STALE@1",
            pile_id="pile_stale",
            provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
            owner="A",
        )
        tag_exile_pile_batch([card], pile=pile_key, assign_positions=True)

        for principal in ("pilot:A", "pilot:B", "spectator"):
            with self.subTest(principal=principal):
                pkt = session.packet(principal, full=True)
                piles = pkt["state"]["players"]["A"]["exile_piles"]
                self.assertEqual(1, len(piles))
                self.assertEqual(1, piles[0]["face_down_count"])
                self.assertEqual(1, piles[0]["hidden_face_down_count"])
                self.assertEqual([], piles[0]["visible_face_down_cards"])
                self.assertNotIn(card.ref, json.dumps(piles[0]))

        pkt_admin = session.packet("analyst", full=True)
        self.assertEqual([card.ref], pkt_admin["state"]["players"]["A"]["exile_piles"][0]["visible_face_down_cards"])


if __name__ == "__main__":
    unittest.main()
