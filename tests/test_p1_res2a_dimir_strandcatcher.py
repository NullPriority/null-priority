from __future__ import annotations

"""Focused unit, fail-closed, and replay tests for Dimir Strandcatcher line 3 (p1_res2 row 6)."""

from dataclasses import replace
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.public_history_query_model import (
    NONBATTLEFIELD_GRAVEYARD_ARRIVAL_QUERY_VERSION,
    PUBLIC_HISTORY_QUERY_CAPABILITY,
    PublicHistoryQuerySpec,
    public_history_query_value,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.turn_history_model import TurnHistory, TurnHistoryEvent
from scripts.build_test_database import build_fixture_database

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class DimirStrandcatcherCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)
        cls.record = cls.db.lookup("Dimir Strandcatcher", fuzzy=False)

    def test_line3_exact_and_strict_in_default_registry_while_line2_fails_closed(self) -> None:
        ir = compile_oracle_card(
            self.record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("partial", ir.status)
        n1, n2, n3 = ir.faces[0].nodes
        self.assertTrue(n1.exact)
        self.assertFalse(n2.exact)
        self.assertTrue(n3.exact)
        self.assertEqual("fixed-typed-effect-step-trigger-v1", n3.template_id)
        self.assertIn(PUBLIC_HISTORY_QUERY_CAPABILITY, n3.capability_dependencies)
        self.assertEqual(1, len(ir.material_residuals))
        self.assertIn("opponents being attacked", ir.material_residuals[0].text)

    def test_query_spec_v15_roundtrip_and_negative_mutations(self) -> None:
        spec = PublicHistoryQuerySpec(
            "card_arrived_graveyard",
            "controller",
            schema_version=NONBATTLEFIELD_GRAVEYARD_ARRIVAL_QUERY_VERSION,
            excluded_origin="battlefield",
        )
        self.assertEqual(spec, PublicHistoryQuerySpec.from_dict(spec.to_dict()))
        self.assertEqual((PUBLIC_HISTORY_QUERY_CAPABILITY,), spec.capability_dependencies)
        for bad in (
            {"excluded_origin": "library"},
            {"origin": "library"},
            {"event": "permanent_died"},
            {"types_all": ["creature"]},
            {"schema_version": 1},
            {"schema_version": 2},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                PublicHistoryQuerySpec.from_dict({**spec.to_dict(), **bad})

    def test_query_evaluator_excludes_battlefield_and_fails_closed_on_missing_origin(self) -> None:
        spec = PublicHistoryQuerySpec(
            "card_arrived_graveyard",
            "controller",
            schema_version=NONBATTLEFIELD_GRAVEYARD_ARRIVAL_QUERY_VERSION,
            excluded_origin="battlefield",
        )

        def make_state(events: list[TurnHistoryEvent], *, arrival_version: int | None = 1):
            history = TurnHistory(
                turn_sequence=1,
                events=list(events),
                arrival_history_version=arrival_version,
            )
            return SimpleNamespace(
                turn_sequence=1,
                turn_history=history,
                players={"A": SimpleNamespace(in_game=True), "B": SimpleNamespace(in_game=True)},
            )

        events = [
            TurnHistoryEvent(kind="card_arrived_graveyard", actor="A", object_incarnation="c1@1", origin="library"),
            TurnHistoryEvent(kind="card_arrived_graveyard", actor="A", object_incarnation="c2@1", origin="hand"),
            TurnHistoryEvent(kind="card_arrived_graveyard", actor="A", object_incarnation="c3@1", origin="battlefield"),
            TurnHistoryEvent(kind="card_arrived_graveyard", actor="A", object_incarnation="c4@1", origin="battlefield"),
            TurnHistoryEvent(kind="card_arrived_graveyard", actor="B", object_incarnation="c5@1", origin="library"),
        ]
        self.assertEqual(2, public_history_query_value(make_state(events), "A", spec))
        with_stack = events + [
            TurnHistoryEvent(kind="card_arrived_graveyard", actor="A", object_incarnation="c6@1", origin="stack"),
        ]
        self.assertEqual(3, public_history_query_value(make_state(with_stack), "A", spec))
        # Missing arrival_history_version fails closed to None (never fabricated 0).
        self.assertIsNone(public_history_query_value(make_state(events, arrival_version=None), "A", spec))

    def test_adjacent_threshold_without_or_more_remains_unsupported(self) -> None:
        mut = replace(
            self.record,
            oracle_text=(
                "At the beginning of each end step, if three cards were put into your graveyard "
                "from anywhere other than the battlefield this turn, draw a card."
            ),
        )
        self.assertNotEqual(
            "exact",
            compile_oracle_card(
                mut, capability_registry=self.registry, capability_profile="commander_review",
            ).status,
        )


class DimirStrandcatcherLine3ReplayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        database = Path(cls.temporary.name) / "p1-res2a-strandcatcher.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/p1-res2a-cards.json",
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Strandcatcher Replay",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 20),
            ],
            ["Generic Bound Commander"],
        )

    def test_end_step_draws_only_when_three_non_battlefield_cards_arrived_and_replays(self) -> None:
        session = self.session(2026_1219_03)
        watcher = self.add(session.engine, "Strandcatcher Watcher Fixture", seat="A")
        self.assert_closed(session, watcher)
        programs = generated_programs(
            self.db,
            self.db.lookup("Strandcatcher Watcher Fixture", fuzzy=False),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(1, len(programs))
        bound = bind_semantic_program_runtime(
            programs[0], capability_registry=self.registry, profile="commander_review",
        )
        self.assertTrue(bound["strict"], bound)

        # Advance past the draw step before recording turn history so draw-step card draw isn't mixed in.
        self.until(session, lambda game: game.state.phase == "precombat_main")
        # Record 2 non-battlefield + 2 battlefield arrivals -> must NOT trigger at end step.
        session.engine._record_turn_history(
            "card_arrived_graveyard", actor="A", object_incarnation="nb1@1", origin="library",
        )
        session.engine._record_turn_history(
            "card_arrived_graveyard", actor="A", object_incarnation="nb2@1", origin="hand",
        )
        session.engine._record_turn_history(
            "card_arrived_graveyard", actor="A", object_incarnation="bf1@1", origin="battlefield",
        )
        session.engine._record_turn_history(
            "card_arrived_graveyard", actor="A", object_incarnation="bf2@1", origin="battlefield",
        )
        hand_before = len(session.state.players["A"].zones["hand"])
        self.checkpoint(session)
        self.until(session, lambda game: game.state.phase == "ending" and game.state.step == "end_step")
        self.assertEqual([], session.state.stack)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(hand_before, len(session.state.players["A"].zones["hand"]))
        self.replay(session)

        # Fresh session: 3rd non-battlefield arrival -> must trigger and draw a card on end step.
        session2 = self.session(2026_1219_04)
        watcher2 = self.add(session2.engine, "Strandcatcher Watcher Fixture", seat="A")
        self.assert_closed(session2, watcher2)
        self.until(session2, lambda game: game.state.phase == "precombat_main")
        session2.engine._record_turn_history(
            "card_arrived_graveyard", actor="A", object_incarnation="nb1@1", origin="library",
        )
        session2.engine._record_turn_history(
            "card_arrived_graveyard", actor="A", object_incarnation="nb2@1", origin="hand",
        )
        session2.engine._record_turn_history(
            "card_arrived_graveyard", actor="A", object_incarnation="bf1@1", origin="battlefield",
        )
        session2.engine._record_turn_history(
            "card_arrived_graveyard", actor="A", object_incarnation="nb3@1", origin="stack",
        )
        hand_before2 = len(session2.state.players["A"].zones["hand"])
        self.checkpoint(session2)
        self.until(session2, lambda game: game.state.phase == "ending" and game.state.step == "end_step")
        self.assertTrue(session2.state.stack)
        session2 = self.replay(session2, load=True)
        self.assertIsNone(self.resolve(session2))
        self.assertEqual(hand_before2 + 1, len(session2.state.players["A"].zones["hand"]))
        self.replay(session2)
