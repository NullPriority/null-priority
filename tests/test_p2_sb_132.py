"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-132`` (``p2-b4-12``).

Covers 2 cards:
1. Berserker's Frenzy (``5cd51d39-aebc-4367-9157-da70b8d9b1a3``, AFR)
2. Chaos Channeler (``ea9031de-6169-4b1c-9390-7fdaf876c7cd``, AFR)
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.p2_b4_12_runtime import (
    BERSERKERS_FRENZY_CAPABILITY,
    BERSERKERS_FRENZY_CONTROL_BLOCKS_ANNOTATION,
    BERSERKERS_FRENZY_CONTROL_BLOCKS_STAT,
    BERSERKERS_FRENZY_EVENT,
    BERSERKERS_FRENZY_MUST_BLOCK_ANNOTATION,
    BERSERKERS_FRENZY_NAME,
    BERSERKERS_FRENZY_OP,
    BERSERKERS_FRENZY_ORACLE_ID,
    BERSERKERS_FRENZY_ROLL_EVENT,
    CHAOS_CHANNELER_CAPABILITY,
    CHAOS_CHANNELER_EVENT,
    CHAOS_CHANNELER_EXILED_STAT,
    CHAOS_CHANNELER_NAME,
    CHAOS_CHANNELER_OP,
    CHAOS_CHANNELER_ORACLE_ID,
    CHAOS_CHANNELER_PLAY_PERMISSION_ANNOTATION,
    CHAOS_CHANNELER_ROLL_EVENT,
    P2_B4_12_OPS,
    BerserkersFrenzyIntent,
    ChaosChannelerAttackIntent,
    berserkers_frenzy_can_cast_now,
    berserkers_frenzy_mode,
    berserkers_frenzy_roll,
    bind_p2_b4_12_effect,
    chaos_channeler_can_play_card,
    chaos_channeler_exile_count,
    chaos_channeler_roll,
    execute_p2_b4_12_intent,
)

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_12.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_132.json"


def _cloned_registry_with_sb132_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (
        BERSERKERS_FRENZY_CAPABILITY,
        CHAOS_CHANNELER_CAPABILITY,
    ):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=[],
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _build_engine(
    db: CardDatabase,
    *,
    seats: tuple[str, ...] = ("A", "B"),
    seed: int = 13201,
) -> CommanderEngine:
    entries = (
        DeckEntry("Mountain", 40, "mainboard"),
        DeckEntry("Grizzly Bears", 10, "mainboard"),
        DeckEntry(BERSERKERS_FRENZY_NAME, 1, "mainboard"),
        DeckEntry(CHAOS_CHANNELER_NAME, 1, "mainboard"),
    )
    decks = {
        seat: DeckDefinition(f"P2 SB132 {seat}", entries, ("Mountain",))
        for seat in seats
    }
    return CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
    )


def _put_card_on_battlefield(
    engine: CommanderEngine,
    db: CardDatabase,
    seat: str,
    name: str,
    *,
    object_id: str,
) -> CardInstance:
    rec = db.lookup(name)
    assert rec is not None, f"Card not found in DB: {name}"
    card = CardInstance(
        object_id=object_id,
        ref=f"ref:{object_id}",
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        annotations={"type_line": rec.type_line},
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[seat].zones["battlefield"].append(card.object_id)
    return card


def _find_seed_for_frenzy_mode(
    target_mode: str,
    *,
    actor: str = "A",
    source_ref: str = "ref:frenzy",
    stack_ref: str = "stack:frenzy",
    turn_seq: int = 1,
) -> int:
    for seed in range(1, 500):
        fake = SimpleNamespace(
            state=SimpleNamespace(
                config=SimpleNamespace(seed=seed),
                turn_sequence=turn_seq,
            )
        )
        roll = berserkers_frenzy_roll(
            fake,
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
        )
        if berserkers_frenzy_mode(roll.single_result) == target_mode:
            return seed
    raise AssertionError(f"Could not find seed producing mode={target_mode!r}")


class TestP2SB132(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_loads_and_matches_cards_p2_sb_132(self) -> None:
        raw_spec = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw_spec["schema_version"], 1)
        self.assertEqual(len(raw_spec["handlers"]), 2)
        for handler in raw_spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        loaded = load_p2_wire_spec_handlers()
        face_names = set().union(*(h.face_names for h in loaded))
        self.assertIn(BERSERKERS_FRENZY_NAME, face_names)
        self.assertIn(CHAOS_CHANNELER_NAME, face_names)

        registry = _cloned_registry_with_sb132_trusted()
        self.assertIsNotNone(registry.capability(BERSERKERS_FRENZY_CAPABILITY))
        self.assertIsNotNone(registry.capability(CHAOS_CHANNELER_CAPABILITY))

        if _FRAGMENT_PATH.exists():
            frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", frag)
            by_name = {c["name"]: c["oracle_id"] for c in frag["cards"]}
            self.assertEqual(by_name[BERSERKERS_FRENZY_NAME], BERSERKERS_FRENZY_ORACLE_ID)
            self.assertEqual(by_name[CHAOS_CHANNELER_NAME], CHAOS_CHANNELER_ORACLE_ID)

    def test_registry_and_stack_binding_p2_sb_132(self) -> None:
        choice_registry = default_semantic_choice_registry()
        for op in P2_B4_12_OPS:
            handler = choice_registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing choice handler for op={op}")

        item = StackItem(
            ref="stack:1",
            stack_id="s1",
            label="Test",
            kind="spell",
            controller="A",
            card_object_id="obj:1",
        )
        bound = bind_p2_b4_12_effect(
            SimpleNamespace(),
            item,
            {"op": BERSERKERS_FRENZY_OP, "p2_b4_12_version": 1, "player": "$controller"},
        )
        assert bound is not None
        self.assertEqual(bound["_actor"], "A")
        self.assertEqual(bound["_source_ref"], "stack:1")
        self.assertEqual(bound["_stack_ref"], "stack:1")

        with self.assertRaises(Exception):
            bind_p2_b4_12_effect(
                SimpleNamespace(),
                item,
                {"op": CHAOS_CHANNELER_OP, "p2_b4_12_version": 99},
            )

    def test_berserkers_frenzy_cast_timing_p2_sb_132(self) -> None:
        for allowed in ("precombat_main", "beginning_of_combat", "declare_attackers"):
            st = SimpleNamespace(phase="combat" if "combat" in allowed or "attack" in allowed else "main1", step=allowed)
            self.assertTrue(berserkers_frenzy_can_cast_now(st), allowed)
        for denied in ("declare_blockers", "combat_damage", "end_of_combat", "postcombat_main", "end_step", "cleanup"):
            st = SimpleNamespace(phase="combat", step=denied)
            self.assertFalse(berserkers_frenzy_can_cast_now(st), denied)

    def test_berserkers_frenzy_low_roll_must_block_p2_sb_132(self) -> None:
        seed = _find_seed_for_frenzy_mode("must_block")
        engine = _build_engine(self.db, seed=seed)
        engine.state.turn_sequence = 1
        bear_a = _put_card_on_battlefield(engine, self.db, "A", "Grizzly Bears", object_id="bear_a")
        bear_b = _put_card_on_battlefield(engine, self.db, "B", "Grizzly Bears", object_id="bear_b")

        handler = default_semantic_choice_registry().handler_for_operation(BERSERKERS_FRENZY_OP)
        effect = {
            "op": BERSERKERS_FRENZY_OP,
            "p2_b4_12_version": 1,
            "_actor": "A",
            "_source_ref": "ref:frenzy",
            "_stack_ref": "stack:frenzy",
        }
        prep = handler.prepare(effect, engine)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.min_count, 0)
        self.assertIn(bear_a.ref, prep.request.choice.candidate_refs)
        self.assertIn(bear_b.ref, prep.request.choice.candidate_refs)

        continuation = SimpleNamespace(effect=prep.continuation_effect)
        completion = handler.complete(continuation, {"selected_refs": [bear_b.ref]}, engine)
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, BerserkersFrenzyIntent)
        self.assertEqual(intent.mode, "must_block")
        self.assertLessEqual(intent.result, 14)

        actor, details = execute_p2_b4_12_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertEqual(details["mode"], "must_block")
        self.assertEqual(details["selected_refs"], [bear_b.ref])

        must_block_notes = [
            n for n in engine.state.annotations
            if isinstance(n, dict) and n.get("kind") == BERSERKERS_FRENZY_MUST_BLOCK_ANNOTATION
        ]
        self.assertEqual(len(must_block_notes), 1)
        self.assertEqual(must_block_notes[0]["card_ref"], bear_b.ref)
        event_codes = {e.code for e in engine.state.events}
        self.assertIn(BERSERKERS_FRENZY_ROLL_EVENT, event_codes)
        self.assertIn(BERSERKERS_FRENZY_EVENT, event_codes)

    def test_berserkers_frenzy_high_roll_controls_blocks_p2_sb_132(self) -> None:
        seed = _find_seed_for_frenzy_mode("controller_chooses_blocks")
        engine = _build_engine(self.db, seed=seed)
        engine.state.turn_sequence = 1
        _put_card_on_battlefield(engine, self.db, "B", "Grizzly Bears", object_id="bear_b")

        handler = default_semantic_choice_registry().handler_for_operation(BERSERKERS_FRENZY_OP)
        effect = {
            "op": BERSERKERS_FRENZY_OP,
            "p2_b4_12_version": 1,
            "_actor": "A",
            "_source_ref": "ref:frenzy",
            "_stack_ref": "stack:frenzy",
        }
        prep = handler.prepare(effect, engine)
        self.assertIsInstance(prep.request.choice, AutoContinue)

        continuation = SimpleNamespace(effect=prep.continuation_effect)
        completion = handler.complete(continuation, {}, engine)
        intent = completion.intents[0]
        self.assertIsInstance(intent, BerserkersFrenzyIntent)
        self.assertEqual(intent.mode, "controller_chooses_blocks")
        self.assertGreaterEqual(intent.result, 15)

        actor, details = execute_p2_b4_12_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertEqual(details["mode"], "controller_chooses_blocks")
        self.assertEqual(
            engine.state.players["A"].stats.get(BERSERKERS_FRENZY_CONTROL_BLOCKS_STAT),
            engine.state.turn_sequence,
        )
        ctrl_notes = [
            n for n in engine.state.annotations
            if isinstance(n, dict) and n.get("kind") == BERSERKERS_FRENZY_CONTROL_BLOCKS_ANNOTATION
        ]
        self.assertEqual(len(ctrl_notes), 1)
        self.assertEqual(ctrl_notes[0]["chooser"], "A")

    def test_berserkers_frenzy_rejects_illegal_selection_p2_sb_132(self) -> None:
        seed = _find_seed_for_frenzy_mode("must_block")
        engine = _build_engine(self.db, seed=seed)
        engine.state.turn_sequence = 1
        _put_card_on_battlefield(engine, self.db, "B", "Grizzly Bears", object_id="bear_b")

        handler = default_semantic_choice_registry().handler_for_operation(BERSERKERS_FRENZY_OP)
        effect = {
            "op": BERSERKERS_FRENZY_OP,
            "p2_b4_12_version": 1,
            "_actor": "A",
            "_source_ref": "ref:frenzy",
            "_stack_ref": "stack:frenzy",
        }
        prep = handler.prepare(effect, engine)
        continuation = SimpleNamespace(effect=prep.continuation_effect)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {"selected_refs": ["ref:not_a_candidate"]}, engine)

    def test_chaos_channeler_exile_table_and_execution_p2_sb_132(self) -> None:
        for r in range(1, 10):
            self.assertEqual(chaos_channeler_exile_count(r), 1)
        for r in range(10, 20):
            self.assertEqual(chaos_channeler_exile_count(r), 2)
        self.assertEqual(chaos_channeler_exile_count(20), 3)

        engine = _build_engine(self.db, seed=13209)
        engine.state.turn_sequence = 2
        channeler = _put_card_on_battlefield(
            engine,
            self.db,
            "A",
            CHAOS_CHANNELER_NAME,
            object_id="chaos_a",
        )
        lib_before = list(engine.state.players["A"].zones["library"])
        handler = default_semantic_choice_registry().handler_for_operation(CHAOS_CHANNELER_OP)
        effect = {
            "op": CHAOS_CHANNELER_OP,
            "p2_b4_12_version": 1,
            "_actor": "A",
            "_source_ref": channeler.ref,
            "_stack_ref": "stack:chaos",
        }
        prep = handler.prepare(effect, engine)
        self.assertIsInstance(prep.request.choice, AutoContinue)
        expected_roll = chaos_channeler_roll(
            engine,
            actor="A",
            source_ref=channeler.ref,
            stack_ref="stack:chaos",
        )
        expected_count = chaos_channeler_exile_count(expected_roll.single_result)

        completion = handler.complete(SimpleNamespace(effect=prep.continuation_effect), {}, engine)
        intent = completion.intents[0]
        self.assertIsInstance(intent, ChaosChannelerAttackIntent)
        self.assertEqual(intent.exile_count, expected_count)

        actor, details = execute_p2_b4_12_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertEqual(len(details["exiled_refs"]), expected_count)
        lib_after = list(engine.state.players["A"].zones["library"])
        self.assertEqual(len(lib_after), len(lib_before) - expected_count)
        for ref in details["exiled_refs"]:
            self.assertTrue(chaos_channeler_can_play_card(engine, "A", ref))
        # Next turn permission expires.
        engine.state.turn_sequence = 3
        for ref in details["exiled_refs"]:
            self.assertFalse(chaos_channeler_can_play_card(engine, "A", ref))

        riders = engine.state.players["A"].stats.get(CHAOS_CHANNELER_EXILED_STAT, [])
        self.assertEqual(len(riders), expected_count)
        event_codes = {e.code for e in engine.state.events}
        self.assertIn(CHAOS_CHANNELER_ROLL_EVENT, event_codes)
        self.assertIn(CHAOS_CHANNELER_EVENT, event_codes)
        perm_notes = [
            n for n in engine.state.annotations
            if isinstance(n, dict) and n.get("kind") == CHAOS_CHANNELER_PLAY_PERMISSION_ANNOTATION
        ]
        self.assertEqual(len(perm_notes), expected_count)

    def test_chaos_channeler_empty_library_safe_p2_sb_132(self) -> None:
        engine = _build_engine(self.db, seed=13220)
        engine.state.turn_sequence = 1
        channeler = _put_card_on_battlefield(
            engine,
            self.db,
            "A",
            CHAOS_CHANNELER_NAME,
            object_id="chaos_a",
        )
        # Keep only 1 card in library.
        lib = engine.state.players["A"].zones["library"]
        del lib[:-1]
        intent = ChaosChannelerAttackIntent(
            actor="A",
            source_ref=channeler.ref,
            result=20,
            exile_count=3,
            stack_ref="stack:chaos20",
        )
        actor, details = execute_p2_b4_12_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertEqual(len(details["exiled_refs"]), 1)
        self.assertEqual(len(engine.state.players["A"].zones["library"]), 0)


if __name__ == "__main__":
    unittest.main()
