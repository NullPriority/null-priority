from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Focused unit, fail-closed, and replay tests for Dimir Strandcatcher (p1_res2 row 6)."""

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attack_history_quantity import BEING_ATTACKED_CAPABILITY, OpponentsBeingAttacked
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
from quorune.query_effect_amount_model import (
    DECLARED_AMOUNT_CAPABILITY,
    PUBLIC_QUERY_AMOUNT_CAPABILITY,
    PublicQueryAmountError,
    PublicQueryAmountSpec,
    public_query_amount_runtime_dependencies,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.opponents_attacked import opponents_being_attacked
from quorune.turn_history_model import TurnHistory, TurnHistoryEvent
from scripts.build_test_database import build_fixture_database

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


def _extended_registry(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    tmpl = next(
        row for row in raw["capabilities"] if row["id"] == "quantity_expression.opponents_attacked_this_turn"
    )
    raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] != BEING_ATTACKED_CAPABILITY]
    raw["capabilities"].append({
        **tmpl,
        "id": BEING_ATTACKED_CAPABILITY,
        "dependencies": [PUBLIC_QUERY_AMOUNT_CAPABILITY],
        "status": "trusted",
        "blockers": [],
    })
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class DimirStrandcatcherCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.extended = _extended_registry(cls.registry)
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)
        cls.record = cls.db.lookup("Dimir Strandcatcher", fuzzy=False)

    def test_default_registry_trusts_line3_and_fails_closed_on_line2_capability(self) -> None:
        default_ir = compile_oracle_card(
            self.record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] != BEING_ATTACKED_CAPABILITY]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir = compile_oracle_card(
            self.record, capability_registry=stripped, capability_profile="commander_review",
        )
        self.assertEqual("partial", ir.status)
        n1, n2, n3 = ir.faces[0].nodes
        self.assertTrue(n1.exact)
        self.assertFalse(n2.exact)
        self.assertEqual("fixed-typed-effect-public-attack-trigger-v1", n2.template_id)
        self.assertIn(BEING_ATTACKED_CAPABILITY, n2.capability_dependencies)
        self.assertTrue(n3.exact)
        self.assertEqual("fixed-typed-effect-step-trigger-v1", n3.template_id)
        self.assertIn(PUBLIC_HISTORY_QUERY_CAPABILITY, n3.capability_dependencies)
        self.assertEqual(
            [r.blockers for r in ir.material_residuals],
            [(f"capability:missing:{BEING_ATTACKED_CAPABILITY}",)],
        )

    def test_strandcatcher_extended_registry_compiles_and_binds_all_three_abilities(self) -> None:
        ir = compile_oracle_card(
            self.record, capability_registry=self.extended, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        programs = generated_programs(
            self.db, self.record, capability_registry=self.extended, capability_profile="commander_review",
        )
        self.assertEqual(3, len(programs))
        for prog in programs:
            bound = bind_semantic_program_runtime(
                prog, capability_registry=self.extended, profile="commander_review",
            )
            self.assertTrue(bound["strict"], bound)
            self.assertEqual([], bound["blockers"])
        self.assertIn(BEING_ATTACKED_CAPABILITY, programs[1].capability_dependencies)

    def test_being_attacked_quantity_codec_and_live_matrix(self) -> None:
        spec = PublicQueryAmountSpec(
            quantity=OpponentsBeingAttacked(), schema_version=2, binding_id="surveil-x",
        )
        self.assertEqual(spec, PublicQueryAmountSpec.from_dict(spec.to_dict()))
        self.assertEqual(
            (PUBLIC_QUERY_AMOUNT_CAPABILITY, DECLARED_AMOUNT_CAPABILITY, BEING_ATTACKED_CAPABILITY),
            public_query_amount_runtime_dependencies(spec.to_dict()),
        )
        with self.assertRaises(PublicQueryAmountError):
            PublicQueryAmountSpec(quantity=OpponentsBeingAttacked(), schema_version=1)
        with self.assertRaises(ValueError):
            OpponentsBeingAttacked.from_dict({"kind": "opponents_being_attacked", "schema_version": 2})

        def make_host(attackers: dict[str, str], target_to_defender: dict[str, str], in_game: dict[str, bool]):
            return SimpleNamespace(
                state=SimpleNamespace(
                    combat=SimpleNamespace(attackers=attackers),
                    players={seat: SimpleNamespace(in_game=alive) for seat, alive in in_game.items()},
                ),
                _defending_player_for_attacker=lambda _aid, tgt: target_to_defender.get(tgt),
            )

        # Two attackers at B (one direct, one at B's planeswalker) + one at C -> 2 distinct opponents.
        host = make_host(
            {"a1": "B", "a2": "pw_b", "a3": "C"},
            {"B": "B", "pw_b": "B", "C": "C"},
            {"A": True, "B": True, "C": True, "D": True},
        )
        self.assertEqual(2, opponents_being_attacked(host, "A"))
        # If player B leaves the game before resolution, B is excluded (2024-02-02 ruling).
        host.state.players["B"].in_game = False
        self.assertEqual(1, opponents_being_attacked(host, "A"))
        # Empty combat -> 0 (never leaks prior-combat history).
        self.assertEqual(0, opponents_being_attacked(make_host({}, {}, {"A": True, "B": True}), "A"))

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

    def test_strandcatcher_adjacent_wordings_remain_unsupported(self) -> None:
        for old, new in (
            (
                "if three or more cards were put into your graveyard",
                "if three cards were put into your graveyard",
            ),
            (
                "number of opponents being attacked.",
                "number of opponents you attacked this turn.",
            ),
        ):
            with self.subTest(new=new):
                mut = replace(self.record, oracle_text=self.record.oracle_text.replace(old, new))
                self.assertNotEqual(
                    "exact",
                    compile_oracle_card(
                        mut, capability_registry=self.extended, capability_profile="commander_review",
                    ).status,
                )


class DimirStrandcatcherReplayTests(InheritedNativeFixture, unittest.TestCase):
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
        cls.base_registry = load_default_capability_registry()
        cls.registry = _extended_registry(cls.base_registry)
        cls.deck = DeckDefinition(
            "Strandcatcher Replay",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 20),
            ],
            ["Generic Bound Commander"],
        )

    def test_attack_two_opponents_surveils_two_privately_and_replays(self) -> None:
        session = self.session(2026_1219_05)
        catcher = self.add(session.engine, "Dimir Strandcatcher", seat="A", ref="strandcatcher")
        bear = self.add(session.engine, "Grizzly Bear Fixture", seat="A", ref="attacker-bear")
        top1 = self.add(session.engine, "Hill Giant Fixture", seat="A", zone="library", ref="top-one")
        top2 = self.add(session.engine, "Tide Elemental Fixture", seat="A", zone="library", ref="top-two")
        self.assert_closed(session, catcher)
        self.prepare(session)
        # Record a prior-combat attack on D so turn-wide history has 3 opponents while live combat has 2.
        session.engine._record_turn_history(
            "creature_attacked", actor="A", target_kind="player", target="D",
        )
        self.checkpoint(session)
        self.attack(session, [(catcher, "B"), (bear, "C")])
        self.until(
            session,
            lambda game: any(item.source_object_id == catcher.object_id for item in game.state.stack),
        )
        pending = self.resolve(session)
        self.assertEqual("semantic.choice", pending.kind)
        schema = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        self.assertEqual("ordered_partition", schema["shape"])
        self.assertEqual(2, len(schema["legal_refs"]))
        # Top cards stay private to controller A.
        opp_packet = json.dumps(session.packet("pilot:B", full=True))
        self.assertNotIn(top1.ref, opp_packet)
        self.assertNotIn(top2.ref, opp_packet)

        session = self.replay(session, load=True)
        chosen = list(schema["legal_refs"])
        res = session.act("pilot:A", {"action_id": "choose", "cards": {"top": [chosen[0]], "graveyard": [chosen[1]]}})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual("library", next(c for c in session.state.cards.values() if c.ref == chosen[0]).zone)
        self.assertEqual("graveyard", next(c for c in session.state.cards.values() if c.ref == chosen[1]).zone)
        self.replay(session)

    def test_end_step_draws_only_when_three_non_battlefield_cards_arrived_and_replays(self) -> None:
        session = self.session(2026_1219_03)
        watcher = self.add(session.engine, "Strandcatcher Watcher Fixture", seat="A")
        self.assert_closed(session, watcher)
        programs = generated_programs(
            self.db,
            self.db.lookup("Strandcatcher Watcher Fixture", fuzzy=False),
            capability_registry=self.base_registry,
            capability_profile="commander_review",
        )
        self.assertEqual(1, len(programs))
        bound = bind_semantic_program_runtime(
            programs[0], capability_registry=self.base_registry, profile="commander_review",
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
