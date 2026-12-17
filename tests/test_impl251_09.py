"""November CR 505.4. Exercise the shared lore owner through the engine boundary."""

from dataclasses import replace
import unittest
from unittest.mock import patch

import test_saga_counter_progression as fixtures
from quorune.ability_fragment_primitives import INTRINSIC_ABILITIES_REMOVED
from quorune.engine import TURN_STEPS
from quorune.model import CardInstance
from quorune.record import authoritative_state_hash
from quorune.saga_progression import (
    SagaProgressionError,
    capture_saga_lore_turn_action,
    commit_saga_lore_turn_action,
    saga_step_batch,
)


class MainLoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = fixtures.SagaCounterProgressionTests()
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def board(self):
        session = self.fixture.session(5054009, players=4)
        engine = session.engine
        first = self.fixture.card(engine, "A", "Urza's Saga")
        engine.move_card(first.object_id, "battlefield", controller="A",
                         log=False, semantic_events=False)
        state = engine.state
        state.saga_intrinsic_ability_version = 2
        state.active_player = "A"
        state.pending_trigger_batches.clear()
        state.stack.clear()
        return engine, first

    @staticmethod
    def add(engine, first, ref, seat="A"):
        card = CardInstance(
            object_id=f"fixture:{ref}", ref=ref, oracle_id=first.oracle_id,
            printed_name=first.printed_name, owner=seat, controller=seat,
            zone="battlefield", known_to=list(engine.seats),
            revealed_to=list(engine.seats), counters={"lore": 1},
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones["battlefield"].append(card.object_id)
        return card

    def rejected(self, engine, action):
        before = authoritative_state_hash(engine.state)
        held = []
        with self.assertRaises(SagaProgressionError):
            commit_saga_lore_turn_action(engine, action, trigger_batch=held)
        self.assertEqual([], held)
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_joining_saga_invalidates_empty_and_nonempty_snapshots(self):
        for empty in (True, False):
            with self.subTest(empty=empty):
                engine, first = self.board()
                first.phased_out = empty
                action = capture_saga_lore_turn_action(engine, "A")
                self.assertEqual(int(not empty), len(action.subjects))
                self.add(engine, first, "late")
                self.rejected(engine, action)

    def test_cross_wired_rows_or_forged_prior_lore_fail_before_writes(self):
        engine, first = self.board()
        self.add(engine, first, "second")
        action = capture_saga_lore_turn_action(engine, "A")
        a, b = action.subjects
        self.rejected(engine, replace(action, subjects=(replace(a, before=0), b)))
        plan = action.counter_plan
        swapped = replace(plan, rows=plan.rows[::-1])
        self.rejected(engine, replace(action, counter_plan=swapped))

    def test_noncanonical_lore_and_duplicate_membership_fail_at_capture(self):
        for invalid in (True, "1", 1.0, None):
            with self.subTest(invalid=invalid):
                engine, first = self.board()
                first.counters["lore"] = invalid
                with self.assertRaises(SagaProgressionError):
                    capture_saga_lore_turn_action(engine, "A")
        engine, first = self.board()
        engine.state.players["A"].zones["battlefield"].append(first.object_id)
        with self.assertRaisesRegex(SagaProgressionError, "Duplicate Saga"):
            capture_saga_lore_turn_action(engine, "A")

    def test_wrong_actor_does_not_progress_opponents_saga(self):
        engine, first = self.board()
        self.add(engine, first, "opponent", seat="B")
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(SagaProgressionError, "active player"):
            saga_step_batch(engine, "B", "precombat_main", "main", ())
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_four_seat_main_filters_before_simultaneous_chapter_discovery(self):
        engine, first = self.board()
        second = self.add(engine, first, "second")
        blank = self.add(engine, first, "lost-chapters")
        other = self.add(engine, first, "opponent", seat="C")
        cards = (first, second, blank, other)
        effective = engine._effective_card_data
        dispatch = engine._dispatch_semantic_event
        seen = []

        def read(card, **kwargs):
            data = effective(card, **kwargs)
            if getattr(card, "object_id", card) == blank.object_id:
                return {**data, INTRINSIC_ABILITIES_REMOVED: True, "ability_fragments": ()}
            return data

        def observe(event, *args, **kwargs):
            if event == "saga.chapter.2":
                seen.append((kwargs["sources"][0].ref, tuple(c.counters["lore"] for c in cards)))
            return dispatch(event, *args, **kwargs)

        with patch.object(engine, "_effective_card_data", side_effect=read), patch.object(
            engine, "_dispatch_semantic_event", side_effect=observe,
        ):
            engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
            engine._enter_step()
            self.assertEqual([(c.ref, (2, 2, 1, 1)) for c in (first, second)], seen)
            self.assertEqual([], saga_step_batch(engine, "A", "postcombat_main", "main", ()))
            self.assertEqual((2, 2, 1, 1), tuple(c.counters["lore"] for c in cards))
            self.assertEqual(2, len(seen))
