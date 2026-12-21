"""Unit and compiler-wiring tests for two-mode Escalate stat-modifier spells:
1. Borrowed Grace (e858d26f-db45-4c56-b40a-bbaeedbf5549)
2. Borrowed Malevolence (ee6e0279-9606-4877-a3a0-5d9dd557ff15)
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement.immutable import FrozenMap
from quorune.rules.capabilities import CapabilityRegistry
from quorune.semantic_choices.context import SemanticChoiceContext
from quorune.semantic_choices.escalate_stat_modifiers import (
    BorrowedGraceChoiceHandler,
    BorrowedMalevolenceChoiceHandler,
)
from quorune.semantic_choices.model import (
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoiceFrame,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.escalate_stat_modifiers import (
    BORROWED_GRACE_CAPABILITY,
    BORROWED_GRACE_EVENT,
    BORROWED_GRACE_OP,
    BORROWED_GRACE_ORACLE_ID,
    BORROWED_GRACE_SPEC,
    BORROWED_MALEVOLENCE_CAPABILITY,
    BORROWED_MALEVOLENCE_EVENT,
    BORROWED_MALEVOLENCE_FIZZLE_EVENT,
    BORROWED_MALEVOLENCE_OP,
    BORROWED_MALEVOLENCE_ORACLE_ID,
    BORROWED_MALEVOLENCE_SPEC,
    MODE_1,
    MODE_2,
    BorrowedGraceResolveIntent,
    BorrowedMalevolenceResolveIntent,
    canonical_escalate_modes,
    cleanup_escalate_stat_modifiers,
    compute_escalate_total_cost,
    execute_borrowed_grace_intent,
    execute_borrowed_malevolence_intent,
    spell_mana_value,
    temporary_pt_delta,
)
import atexit
from tempfile import TemporaryDirectory
from scripts.build_test_database import build_fixture_database

_RECOVERY_FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "functional01-recovery-cards.json"
_RECOVERY_TMPDIR: TemporaryDirectory[str] | None = None
_RECOVERY_DB_PATH: Path | None = None
_RECOVERY_DB_CACHE: CardDatabase | None = None


def _open_recovery_db() -> CardDatabase:
    global _RECOVERY_TMPDIR, _RECOVERY_DB_PATH, _RECOVERY_DB_CACHE
    if _RECOVERY_DB_PATH is None:
        _RECOVERY_TMPDIR = TemporaryDirectory(ignore_cleanup_errors=True)
        atexit.register(_RECOVERY_TMPDIR.cleanup)
        _RECOVERY_DB_PATH = Path(_RECOVERY_TMPDIR.name) / "functional01-recovery.sqlite3"
        build_fixture_database([_RECOVERY_FIXTURE_PATH], _RECOVERY_DB_PATH)
    if _RECOVERY_DB_CACHE is None:
        _RECOVERY_DB_CACHE = CardDatabase(_RECOVERY_DB_PATH)
        atexit.register(_RECOVERY_DB_CACHE.close)
    return _RECOVERY_DB_CACHE

ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "quorune" / "compiler" / "p2_wire_specs" / "escalate_stat_modifiers.json"
FRAGMENT_PATH = ROOT / "local" / "cap-fragments" / "escalate_stat_modifiers.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
                active_player=str(getattr(self.state, "active_player", actor) or actor),
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(seats: tuple[str, ...] = ("p1", "p2"), active_player: str = "p1") -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    state = GameState(
        game_id="test-escalate-stat-modifiers",
        config=GameConfig(seed=42),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = active_player
    state.turn_sequence = 1
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    if zone in state.players[owner].zones:
        state.players[owner].zones[zone].append(object_id)
    return card


def _make_frame(controller: str = "p1", stack_object: str = "stack:1") -> SemanticChoiceFrame:
    return SemanticChoiceFrame(
        semantic_program_id="prog-escalate",
        semantic_program_version=1,
        stack_object=stack_object,
        instruction_pointer=0,
        controller=controller,
    )


def _make_context(query: _FakeSink, controller: str = "p1", stack_ref: str = "stack:1") -> SemanticChoiceContext:
    return SemanticChoiceContext(
        actor=controller,
        stack_ref=stack_ref,
        stack_controller=controller,
        stack_label="Escalate spell",
        source_ref=stack_ref,
        card_ref=None,
        semantic_program_id="prog-escalate",
        semantic_program_version=1,
        query=query,
    )


def _make_continuation(handler_id: str, effect: dict, controller: str = "p1") -> SemanticChoiceContinuation:
    return SemanticChoiceContinuation(
        handler_id=handler_id,
        handler_version=1,
        stack_ref="stack:1",
        effect=FrozenMap(effect),
        remaining=(),
        destination="graveyard",
        note="escalate test",
        semantic_frame=_make_frame(controller=controller),
    )


def _cloned_registry_with_fragment() -> CapabilityRegistry:
    rules_dir = ROOT / "quorune" / "rules"
    reg_meta = json.loads((rules_dir / "capability-registry.json").read_text(encoding="utf-8"))
    all_caps: list[dict] = []
    for sh in reg_meta["shards"]:
        all_caps.extend(json.loads((rules_dir / sh["path"]).read_text(encoding="utf-8"))["capabilities"])
    template = next(c for c in all_caps if c["id"] == "casting.escalate.fixed_mana")
    existing_ids = {c["id"] for c in all_caps}
    fragment = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    for raw in fragment["capabilities"]:
        if raw["id"] in existing_ids:
            continue
        entry = json.loads(json.dumps(template))
        entry["id"] = raw["id"]
        entry["status"] = "trusted"
        entry["official_rules"] = list(raw["official_rule_ids"])
        entry["dependencies"] = list(raw["dependencies"])
        entry["implementation_components"] = list(raw["implementation_components"])
        entry["positive_tests"] = list(raw["evidence_tests"])
        entry["supported_profiles"] = list(raw["supported_profiles"])
        entry["blockers"] = []
        all_caps.append(entry)
    return CapabilityRegistry(
        {
            "schema_version": reg_meta["schema_version"],
            "registry_version": reg_meta["registry_version"],
            "effective_date": reg_meta["effective_date"],
            "source_sha256": reg_meta["source_sha256"],
            "profiles": reg_meta["profiles"],
            "aggregates": reg_meta["aggregates"],
            "capabilities": all_caps,
        }
    )


class TestEscalateStatModifiers(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = _open_recovery_db()
        cls.choice_registry = SemanticChoiceRegistry(
            [BorrowedGraceChoiceHandler(), BorrowedMalevolenceChoiceHandler()]
        )

    def test_wire_spec_and_oracle_compilation(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = load_p2_wire_spec_handlers()
        covered_faces = {face for h in handlers for face in h.face_names}
        self.assertIn("Borrowed Grace", covered_faces)
        self.assertIn("Borrowed Malevolence", covered_faces)

        if not FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {FRAGMENT_PATH}")
        cloned_reg = _cloned_registry_with_fragment()
        for oid in (BORROWED_GRACE_ORACLE_ID, BORROWED_MALEVOLENCE_ORACLE_ID):
            rec = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            program = compile_oracle_card(rec, capability_registry=cloned_reg)
            self.assertEqual(len(program.faces), 1)
            face = program.faces[0]
            self.assertEqual(len(face.nodes), 4)
            self.assertTrue(all(node.lowerable for node in face.nodes))
            for residual in face.residuals:
                self.assertEqual(
                    residual.kind,
                    "dependency_contract",
                    f"Unexpected non-dependency residual on {rec.name}: {residual}",
                )
                self.assertTrue(
                    set(residual.blockers).issubset({"capability:evidence_index:unverified"}),
                    f"Unexpected blocker on {rec.name}: {residual}",
                )

    def test_escalate_cost_reduction_free_cast_and_mana_value(self) -> None:
        # Borrowed Grace: {2}{W}, Escalate {1}{W}, MV 3
        self.assertEqual(spell_mana_value(BORROWED_GRACE_SPEC), 3)
        single = compute_escalate_total_cost(BORROWED_GRACE_SPEC, (MODE_1,))
        self.assertEqual((single["generic"], single["W"]), (2, 1))
        both = compute_escalate_total_cost(BORROWED_GRACE_SPEC, (MODE_1, MODE_2))
        self.assertEqual((both["generic"], both["W"]), (3, 2))

        # Ruling: cost reduction reduces total cost including escalate costs
        reduced_both = compute_escalate_total_cost(
            BORROWED_GRACE_SPEC,
            (MODE_1, MODE_2),
            cost_reduction={"generic": 2, "W": 1},
        )
        self.assertEqual((reduced_both["generic"], reduced_both["W"]), (1, 1))

        # Ruling: cast without paying mana cost still pays escalate for modes beyond the first
        free_single = compute_escalate_total_cost(
            BORROWED_GRACE_SPEC, (MODE_2,), without_paying_mana_cost=True
        )
        self.assertEqual((free_single["generic"], free_single["W"]), (0, 0))
        free_both = compute_escalate_total_cost(
            BORROWED_GRACE_SPEC, (MODE_1, MODE_2), without_paying_mana_cost=True
        )
        self.assertEqual((free_both["generic"], free_both["W"]), (1, 1))

        # Borrowed Malevolence: {B}, Escalate {2}, MV 1
        self.assertEqual(spell_mana_value(BORROWED_MALEVOLENCE_SPEC), 1)
        bm_both = compute_escalate_total_cost(BORROWED_MALEVOLENCE_SPEC, (MODE_1, MODE_2))
        self.assertEqual((bm_both["generic"], bm_both["B"]), (2, 1))
        bm_reduced = compute_escalate_total_cost(
            BORROWED_MALEVOLENCE_SPEC,
            (MODE_1, MODE_2),
            cost_reduction={"generic": 1},
        )
        self.assertEqual((bm_reduced["generic"], bm_reduced["B"]), (1, 1))
        bm_free_both = compute_escalate_total_cost(
            BORROWED_MALEVOLENCE_SPEC, (MODE_1, MODE_2), without_paying_mana_cost=True
        )
        self.assertEqual((bm_free_both["generic"], bm_free_both["B"]), (2, 0))

        # Ruling: cannot choose any one mode multiple times or zero modes
        with self.assertRaises(ValueError):
            canonical_escalate_modes((MODE_1, MODE_1))
        with self.assertRaises(ValueError):
            canonical_escalate_modes(())
        with self.assertRaises(ValueError):
            canonical_escalate_modes(("mode_3",))

    def test_borrowed_grace_modes_and_cleanup(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        c1 = _add_card(
            state,
            object_id="1",
            ref="obj:1",
            oracle_id=BORROWED_GRACE_ORACLE_ID,
            printed_name="Ally Bear",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Bear"},
        )
        c_opp = _add_card(
            state,
            object_id="2",
            ref="obj:2",
            oracle_id=BORROWED_GRACE_ORACLE_ID,
            printed_name="Enemy Bear",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Bear"},
        )

        # Both modes chosen at once: +2/+0 and +0/+2 = +2/+2 on p1's creatures only
        rec = execute_borrowed_grace_intent(
            sink,
            BorrowedGraceResolveIntent(
                controller="p1",
                source_ref="stack:1",
                selected_modes=(MODE_1, MODE_2),
            ),
        )
        self.assertEqual(rec["affected_refs"], ["obj:1"])
        self.assertEqual(temporary_pt_delta(c1, turn_sequence=1), (2, 2))
        self.assertEqual(temporary_pt_delta(c_opp, turn_sequence=1), (0, 0))
        self.assertEqual(state.events[-1].code, BORROWED_GRACE_EVENT)

        # New creature entering later does not retroactively get the bonus (CR 611.2c)
        c_late = _add_card(
            state,
            object_id="3",
            ref="obj:3",
            oracle_id=BORROWED_GRACE_ORACLE_ID,
            printed_name="Late Bear",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Bear"},
        )
        self.assertEqual(temporary_pt_delta(c_late, turn_sequence=1), (0, 0))

        # Cleanup removes until-end-of-turn modifiers
        removed = cleanup_escalate_stat_modifiers(state, turn_sequence=1)
        self.assertEqual(removed, 2)
        self.assertEqual(temporary_pt_delta(c1, turn_sequence=1), (0, 0))

    def test_borrowed_grace_choice_handler_prepare_and_complete(self) -> None:
        handler = self.choice_registry.handler_for_operation(BORROWED_GRACE_OP)
        self.assertIsNotNone(handler)
        state = _make_state()
        ctx = _make_context(_FakeSink(state, self.card_db), controller="p1")
        prep = handler.prepare({"controller": "$controller", "source_ref": "stack:1"}, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)

        # Auto-continue when modes are already bound at cast time
        auto_prep = handler.prepare(
            {"controller": "p1", "source_ref": "stack:1", "selected_modes": [MODE_1, MODE_2]},
            ctx,
        )
        self.assertIsNone(auto_prep.request)
        self.assertIsNotNone(auto_prep.auto_continue)

        # Complete rejects duplicate modes
        cont = _make_continuation(handler.handler_id, {"controller": "p1", "source_ref": "stack:1"})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"modes": [MODE_1, MODE_1]}, _FakeSink(state, self.card_db))

        comp = handler.complete(cont, {"modes": "mode_1,mode_2"}, _FakeSink(state, self.card_db))
        self.assertEqual(len(comp.intents), 1)
        self.assertEqual(comp.intents[0].selected_modes, (MODE_1, MODE_2))

    def test_borrowed_malevolence_same_and_different_targets(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        only_creature = _add_card(
            state,
            object_id="1",
            ref="obj:1",
            oracle_id=BORROWED_MALEVOLENCE_ORACLE_ID,
            printed_name="Solo Elf",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Elf"},
        )

        # Ruling: same creature may be chosen for both modes (+1/+1 and -1/-1, net +0/+0)
        rec = execute_borrowed_malevolence_intent(
            sink,
            BorrowedMalevolenceResolveIntent(
                controller="p1",
                source_ref="stack:2",
                selected_modes=(MODE_1, MODE_2),
                mode_targets=FrozenMap({MODE_1: "obj:1", MODE_2: "obj:1"}),
            ),
        )
        self.assertFalse(rec["fizzled"])
        self.assertEqual(rec["applied_modes"], [MODE_1, MODE_2])
        self.assertEqual(temporary_pt_delta(only_creature, turn_sequence=1), (0, 0))
        self.assertEqual(len(only_creature.annotations["temporary_pt_modifiers"]), 2)
        self.assertEqual(state.events[-1].code, BORROWED_MALEVOLENCE_EVENT)

        # Different creatures: one gets +1/+1, the other gets -1/-1
        other = _add_card(
            state,
            object_id="2",
            ref="obj:2",
            oracle_id=BORROWED_MALEVOLENCE_ORACLE_ID,
            printed_name="Enemy Goblin",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Goblin"},
        )
        rec2 = execute_borrowed_malevolence_intent(
            sink,
            BorrowedMalevolenceResolveIntent(
                controller="p1",
                source_ref="stack:3",
                selected_modes=(MODE_1, MODE_2),
                mode_targets=FrozenMap({MODE_1: "obj:1", MODE_2: "obj:2"}),
            ),
        )
        self.assertFalse(rec2["fizzled"])
        self.assertEqual(temporary_pt_delta(only_creature, turn_sequence=1), (1, 1))
        self.assertEqual(temporary_pt_delta(other, turn_sequence=1), (-1, -1))

    def test_borrowed_malevolence_partial_and_total_fizzle(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        c1 = _add_card(
            state,
            object_id="1",
            ref="obj:1",
            oracle_id=BORROWED_MALEVOLENCE_ORACLE_ID,
            printed_name="Live Creature",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Soldier"},
        )
        _add_card(
            state,
            object_id="2",
            ref="obj:2",
            oracle_id=BORROWED_MALEVOLENCE_ORACLE_ID,
            printed_name="Gone Creature",
            zone="graveyard",
            owner="p2",
            annotations={"type_line": "Creature — Zombie"},
        )

        # One illegal target: surviving mode still resolves!
        partial = execute_borrowed_malevolence_intent(
            sink,
            BorrowedMalevolenceResolveIntent(
                controller="p1",
                source_ref="stack:4",
                selected_modes=(MODE_1, MODE_2),
                mode_targets=FrozenMap({MODE_1: "obj:1", MODE_2: "obj:2"}),
            ),
        )
        self.assertFalse(partial["fizzled"])
        self.assertEqual(partial["applied_modes"], [MODE_1])
        self.assertEqual(partial["skipped_modes"], [MODE_2])
        self.assertEqual(temporary_pt_delta(c1, turn_sequence=1), (1, 1))

        # All targets illegal (hexproof on opponent creature): spell fizzles!
        _add_card(
            state,
            object_id="3",
            ref="obj:3",
            oracle_id=BORROWED_MALEVOLENCE_ORACLE_ID,
            printed_name="Hexproof Creature",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Spirit", "keywords": ["Hexproof"]},
        )
        fizzled = execute_borrowed_malevolence_intent(
            sink,
            BorrowedMalevolenceResolveIntent(
                controller="p1",
                source_ref="stack:5",
                selected_modes=(MODE_1, MODE_2),
                mode_targets=FrozenMap({MODE_1: "obj:2", MODE_2: "obj:3"}),
            ),
        )
        self.assertTrue(fizzled["fizzled"])
        self.assertEqual(fizzled["applied_modes"], [])
        self.assertEqual(state.events[-1].code, BORROWED_MALEVOLENCE_FIZZLE_EVENT)

    def test_borrowed_malevolence_choice_handler_same_target_and_validation(self) -> None:
        handler = self.choice_registry.handler_for_operation(BORROWED_MALEVOLENCE_OP)
        self.assertIsNotNone(handler)
        state = _make_state()
        _add_card(
            state,
            object_id="1",
            ref="obj:1",
            oracle_id=BORROWED_MALEVOLENCE_ORACLE_ID,
            printed_name="Solo Creature",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Human"},
        )
        sink = _FakeSink(state, self.card_db)
        ctx = _make_context(sink, controller="p1")

        # With modes bound and only one creature on battlefield, ObjectChoice allows same target (distinct=False)
        target_prep = handler.prepare(
            {"controller": "p1", "source_ref": "stack:1", "selected_modes": [MODE_1, MODE_2]},
            ctx,
        )
        self.assertIsNotNone(target_prep.request)
        self.assertIsInstance(target_prep.request.choice, ObjectChoice)
        self.assertEqual(target_prep.request.choice.legal_refs, ("obj:1",))
        self.assertFalse(target_prep.request.choice.distinct)

        cont = _make_continuation(
            handler.handler_id,
            {"controller": "p1", "source_ref": "stack:1", "selected_modes": [MODE_1, MODE_2]},
        )
        comp = handler.complete(cont, {"targets": ["obj:1", "obj:1"]}, sink)
        self.assertEqual(len(comp.intents), 1)
        self.assertEqual(comp.intents[0].mode_targets[MODE_1], "obj:1")
        self.assertEqual(comp.intents[0].mode_targets[MODE_2], "obj:1")

        # Duplicate modes rejected
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"modes": [MODE_2, MODE_2], "targets": ["obj:1", "obj:1"]}, sink)


if __name__ == "__main__":
    unittest.main()
