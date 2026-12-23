"""Focused wiring tests for Hostile Negotiations exile pile ownership (CR 406.4, 406.5)."""

from __future__ import annotations

import json
import random
import unittest

from common import keep_all, load_assets, make_session
from quorune.record import authoritative_state_hash
from quorune.rules.exile_piles import (
    EXILE_PILE_TAG_ANNOTATION,
    ExilePileError,
    ExilePileRngState,
    ExileProvenanceKind,
    card_exile_pile_memberships,
    partition_exile_piles,
    project_exile_pile_for_viewer,
    select_random_from_exile_pile,
    verify_random_pile_receipt,
)
from quorune.rules.hostile_negotiations import (
    OPERATION,
    hostile_negotiations_rng_state,
    resolve_hostile_negotiations_exile,
)
from quorune.zone_object_state import reveal_exiled_card
from native_database_fixture import native_database_teardown


class RulesB5w6HostileNegotiationsExileWireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _make_session(self, seed: int = 40640, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine.state.priority_player = None
        session.engine.state.priority_passes = []
        return session

    def _card_by_ref(self, engine, ref: str):
        return next(c for c in engine.state.cards.values() if c.ref == ref)

    def test_tags_and_partitions_dual_face_down_piles_in_top_down_order(self):
        session = self._make_session(40641)
        engine = session.engine
        lib = engine.state.players["A"].zones["library"]
        expected_p1_refs = tuple(engine.state.cards[oid].ref for oid in reversed(lib[-3:]))
        expected_p2_refs = tuple(engine.state.cards[oid].ref for oid in reversed(lib[-6:-3]))

        p1, p2 = resolve_hostile_negotiations_exile(
            engine,
            controller="A",
            pile_size=3,
            source_object_id="HN-SRC-1",
            source_logical_object_id="HN-SRC-1@7",
            instruction_id="inst-1",
        )
        self.assertEqual(expected_p1_refs, p1)
        self.assertEqual(expected_p2_refs, p2)

        partitions = partition_exile_piles(
            engine.state,
            owner="A",
            source_object_id="HN-SRC-1",
            provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
        )
        self.assertEqual(2, len(partitions))
        by_pile_id = {key.pile_id: (key, part) for key, part in partitions.items()}
        self.assertEqual({"pile_1", "pile_2"}, set(by_pile_id))

        key1, part1 = by_pile_id["pile_1"]
        key2, part2 = by_pile_id["pile_2"]
        self.assertEqual("HN-SRC-1@7", key1.source_logical_object_id)
        self.assertEqual("inst-1", key1.instruction_id)
        self.assertEqual("A", key1.owner)
        self.assertEqual(p1, tuple(item.ref for item in part1.face_down))
        self.assertEqual((), part1.face_up)
        self.assertEqual(p2, tuple(item.ref for item in part2.face_down))
        self.assertEqual((), part2.face_up)

        # Verify exact pile_position tagging on every exiled card.
        for refs in (p1, p2):
            for expected_pos, ref in enumerate(refs):
                card = self._card_by_ref(engine, ref)
                self.assertIn(EXILE_PILE_TAG_ANNOTATION, card.annotations)
                memberships = card_exile_pile_memberships(card)
                self.assertEqual(1, len(memberships))
                self.assertEqual(expected_pos, memberships[0].pile_position)
                self.assertEqual(card.zone_timestamp, memberships[0].zone_timestamp)

        # Viewer-scoped projection leaks nothing to opponents before reveal.
        view_a = project_exile_pile_for_viewer(engine.state, pile=key2, viewer="A")
        view_b = project_exile_pile_for_viewer(engine.state, pile=key2, viewer="B")
        self.assertEqual(3, view_a.face_down_count)
        self.assertEqual(0, view_a.hidden_face_down_count)
        self.assertEqual(p2, tuple(m.ref for m in view_a.visible_face_down_members))
        self.assertEqual(3, view_b.face_down_count)
        self.assertEqual(3, view_b.hidden_face_down_count)
        self.assertEqual((), view_b.visible_face_down_members)
        for hidden_ref in p2:
            self.assertNotIn(hidden_ref, json.dumps(view_b.to_dict()))

        # Revealing pile_1 moves ONLY pile_1 to face_up; pile_2 remains hidden.
        for ref in p1:
            reveal_exiled_card(self._card_by_ref(engine, ref), viewers=engine.seats)
        after = partition_exile_piles(
            engine.state,
            owner="A",
            source_object_id="HN-SRC-1",
            provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
        )
        self.assertEqual((), after[key1].face_down)
        self.assertEqual(p1, tuple(m.ref for m in after[key1].face_up))
        self.assertEqual(p2, tuple(m.ref for m in after[key2].face_down))
        self.assertEqual((), after[key2].face_up)

    def test_back_compat_default_calls_do_not_collide_across_resolutions(self):
        session = self._make_session(40642)
        engine = session.engine

        p1a, p2a = resolve_hostile_negotiations_exile(engine, controller="A", pile_size=3)
        p1b, p2b = resolve_hostile_negotiations_exile(engine, controller="A", pile_size=3)

        self.assertEqual(3, len(p1a))
        self.assertEqual(3, len(p2a))
        self.assertEqual(3, len(p1b))
        self.assertEqual(3, len(p2b))

        partitions = partition_exile_piles(
            engine.state,
            owner="A",
            source_object_id=f"{OPERATION}:A",
            provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
        )
        self.assertEqual(4, len(partitions))
        found_sets = {tuple(m.ref for m in part.face_down) for part in partitions.values()}
        self.assertEqual({p1a, p2a, p1b, p2b}, found_sets)

    def test_partial_and_empty_library_edge_cases(self):
        session = self._make_session(40643)
        engine = session.engine
        lib = engine.state.players["A"].zones["library"]
        del lib[:-4]

        p1, p2 = resolve_hostile_negotiations_exile(
            engine,
            controller="A",
            pile_size=3,
            source_object_id="HN-PARTIAL",
        )
        self.assertEqual(3, len(p1))
        self.assertEqual(1, len(p2))
        self.assertEqual([], engine.state.players["A"].zones["library"])

        p1_empty, p2_empty = resolve_hostile_negotiations_exile(
            engine,
            controller="A",
            pile_size=3,
            source_object_id="HN-EMPTY",
        )
        self.assertEqual(((), ()), (p1_empty, p2_empty))

    def test_rng_state_validation_and_replayable_random_selection(self):
        session = self._make_session(40644)
        engine = session.engine
        lib_before = list(engine.state.players["A"].zones["library"])

        pre_rng = hostile_negotiations_rng_state(
            controller="A",
            source_object_id="HN-RNG",
            instruction_id="inst-rng",
            seed=99,
        )
        self.assertIsInstance(pre_rng, ExilePileRngState)

        # Invalid combinations fail closed before mutating library.
        with self.assertRaises(ExilePileError):
            resolve_hostile_negotiations_exile(
                engine,
                controller="A",
                pile_size=3,
                source_object_id="HN-RNG",
                instruction_id="inst-rng",
                rng_state=pre_rng,
                seed=99,
            )
        with self.assertRaises(ExilePileError):
            resolve_hostile_negotiations_exile(
                engine,
                controller="A",
                pile_size=3,
                source_object_id="HN-RNG",
                rng_state="not-an-rng-state",  # type: ignore[arg-type]
            )
        self.assertEqual(lib_before, engine.state.players["A"].zones["library"])

        # Empty library still validates bad RNG args.
        with self.assertRaises(ExilePileError):
            hostile_negotiations_rng_state(controller="A", source_object_id="HN-RNG")

        # Valid call with explicit seed does not disturb global random state.
        global_before = random.getstate()
        p1, p2 = resolve_hostile_negotiations_exile(
            engine,
            controller="A",
            pile_size=3,
            source_object_id="HN-RNG",
            instruction_id="inst-rng",
            seed=99,
        )
        self.assertEqual(global_before, random.getstate())
        self.assertEqual(3, len(p1))
        self.assertEqual(3, len(p2))

        partitions = partition_exile_piles(
            engine.state,
            owner="A",
            source_object_id="HN-RNG",
            provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
        )
        pile_2_key = next(k for k in partitions if k.pile_id == "pile_2")
        inst_key = f"{OPERATION}:HN-RNG:inst-rng"
        receipt, post_rng = select_random_from_exile_pile(
            engine.state,
            pile=pile_2_key,
            actor="A",
            count=1,
            rng_state=pre_rng,
            instruction_key=inst_key,
        )
        self.assertNotEqual(pre_rng.digest(), post_rng.digest())
        self.assertTrue(
            verify_random_pile_receipt(
                engine.state,
                receipt,
                pre_rng_state=pre_rng,
                expected_instruction_key=inst_key,
            )
        )
        self.assertTrue(
            verify_random_pile_receipt(
                engine.state,
                receipt,
                seed=99,
                expected_instruction_key=inst_key,
            )
        )
        self.assertIn(receipt.selected[0].ref, p2)

    def test_reexile_invalidates_stale_pile_tag_and_state_hash_is_deterministic(self):
        session = self._make_session(40645)
        engine = session.engine

        p1, _ = resolve_hostile_negotiations_exile(
            engine,
            controller="A",
            pile_size=3,
            source_object_id="HN-HASH",
        )
        h1 = authoritative_state_hash(engine.state)
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)

        first = self._card_by_ref(engine, p1[0])
        engine.move_card(first.object_id, "exile", reason="CR 406.7 re-exile", log=False)
        self.assertEqual((), card_exile_pile_memberships(first))
        after = partition_exile_piles(
            engine.state,
            owner="A",
            source_object_id="HN-HASH",
            provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
        )
        pile_1_part = next(part for key, part in after.items() if key.pile_id == "pile_1")
        self.assertEqual(p1[1:], tuple(m.ref for m in pile_1_part.face_down))


if __name__ == "__main__":
    unittest.main()
