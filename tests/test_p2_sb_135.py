"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-135`` (``p2-b4-15``).

Covers 2 cards:
1. Hurl Through Hell (``4254c048-7207-4ca0-bd20-ebb418d9ed1a``, AFC)
   - ``Exile target creature. Until the end of your next turn, you may cast
     that card and you may spend mana as though it were mana of any color to
     cast that spell.``
2. Netherese Puzzle-Ward (``561e8ecc-1f2b-4fd4-8f92-a0acea449816``, AFC)
   - ``Focus Beam — At the beginning of your upkeep, roll a d4. Scry X, where
     X is the result.``
   - ``Perfect Illumination — Whenever you roll a die's highest natural result,
     draw a card.``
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
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig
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
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES
from quorune.semantic_runtime.p2_b4_15_runtime import (
    HURL_THROUGH_HELL_CAPABILITY,
    HURL_THROUGH_HELL_EVENT,
    HURL_THROUGH_HELL_NAME,
    HURL_THROUGH_HELL_OP,
    HURL_THROUGH_HELL_ORACLE_ID,
    HURL_THROUGH_HELL_STATS_KEY,
    NETHERESE_DIE_ROLLED_EVENT,
    NETHERESE_FOCUS_BEAM_CAPABILITY,
    NETHERESE_FOCUS_BEAM_OP,
    NETHERESE_PERFECT_ILLUMINATION_CAPABILITY,
    NETHERESE_PERFECT_ILLUMINATION_EVENT,
    NETHERESE_PERFECT_ILLUMINATION_OP,
    NETHERESE_PUZZLE_WARD_NAME,
    NETHERESE_PUZZLE_WARD_ORACLE_ID,
    NETHERESE_SCRY_EVENT,
    P2_B4_15_INTENT_TYPES,
    P2_B4_15_OPS,
    HurlThroughHellIntent,
    NethereseFocusBeamIntent,
    NetheresePerfectIlluminationIntent,
    bind_p2_b4_15_effect,
    execute_p2_b4_15_intent,
    hurl_through_hell_can_cast,
    hurl_through_hell_permissions,
    hurl_through_hell_spend_any_color,
    is_hurl_through_hell_permission_expired,
    roll_netherese_d4,
    top_n_library_cards,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_15.json"
_TARGET_ORACLE_IDS = (HURL_THROUGH_HELL_ORACLE_ID, NETHERESE_PUZZLE_WARD_ORACLE_ID)


def _cloned_registry_with_sb135_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (
        HURL_THROUGH_HELL_CAPABILITY,
        NETHERESE_FOCUS_BEAM_CAPABILITY,
        NETHERESE_PERFECT_ILLUMINATION_CAPABILITY,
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


def _make_engine(seed: int = 135) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    decks = [
        DeckDefinition(
            name="P1",
            entries=(
                DeckEntry("Swamp", 10, "mainboard"),
                DeckEntry("Mountain", 10, "mainboard"),
                DeckEntry("Island", 10, "mainboard"),
                DeckEntry(HURL_THROUGH_HELL_NAME, 1, "mainboard"),
                DeckEntry(NETHERESE_PUZZLE_WARD_NAME, 1, "mainboard"),
            ),
            commanders=("Isamaru, Hound of Konda",),
        ),
        DeckDefinition(
            name="P2",
            entries=(
                DeckEntry("Plains", 20, "mainboard"),
                DeckEntry("Grizzly Bears", 1, "mainboard"),
            ),
            commanders=("Krenko, Mob Boss",),
        ),
    ]
    return CommanderEngine.create(db, decks, first_player="P1", config=GameConfig(seed=seed))


def _place_creature_on_battlefield(
    engine: CommanderEngine,
    seat: str,
    oid: str,
    ref: str,
    name: str = "Grizzly Bears",
) -> CardInstance:
    db = engine.db
    rec = db.lookup(name)
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        annotations={"type_line": rec.type_line},
    )
    engine.state.cards[oid] = card
    engine.state.players[seat].zones["battlefield"].append(oid)
    return card


class TestP2Sb135WireAndRuntime(unittest.TestCase):
    def test_wire_spec_schema_and_loader_p2_sb_135(self) -> None:
        doc = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc["schema_version"], 1)
        handlers = doc["handlers"]
        self.assertEqual(len(handlers), 2)
        for handler in handlers:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        loaded = load_p2_wire_spec_handlers()
        loaded_ids = {h.handler_id for h in loaded}
        self.assertIn("p2-b4-15-hurl-through-hell", loaded_ids)
        self.assertIn("p2-b4-15-netherese-puzzle-ward", loaded_ids)

    def test_registrations_and_binder_p2_sb_135(self) -> None:
        choice_registry = default_semantic_choice_registry()
        for op in P2_B4_15_OPS:
            handler = choice_registry.handler_for_operation(op)
            self.assertIsNotNone(handler)

        for intent_type in P2_B4_15_INTENT_TYPES:
            self.assertIn(intent_type, CREATION_INTENT_TYPES)

        engine = _make_engine()
        item = SimpleNamespace(controller="P1", card_object_id=None, source_ref="src-1", ref="stk-1")
        bound = bind_p2_b4_15_effect(
            engine,
            item,
            {"op": HURL_THROUGH_HELL_OP, "p2_b4_15_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "P1")
        self.assertEqual(bound["_source_ref"], "src-1")

    def test_program_generation_against_pinned_db_p2_sb_135(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        cap_reg = _cloned_registry_with_sb135_trusted()
        sem_reg = SemanticRegistry()
        for oid in _TARGET_ORACLE_IDS:
            cap_id_ok = register_generated_programs(
                sem_reg,
                db,
                oracle_ids=(oid,),
                capability_registry=cap_reg,
            )
            self.assertIsNotNone(cap_id_ok)

    def test_hurl_through_hell_exile_cast_permission_and_expiry_p2_sb_135(self) -> None:
        engine = _make_engine()
        choice_registry = default_semantic_choice_registry()
        handler = choice_registry.handler_for_operation(HURL_THROUGH_HELL_OP)

        # No creatures on battlefield -> auto-continue
        prep_empty = handler.prepare(
            {"op": HURL_THROUGH_HELL_OP, "p2_b4_15_version": 1, "_actor": "P1", "_source_ref": "hth-1"},
            engine,
        )
        self.assertIsNone(prep_empty.request)
        self.assertIsInstance(prep_empty.auto_continue, AutoContinue)

        # Place creature on P2's battlefield
        bears = _place_creature_on_battlefield(engine, "P2", "bears-1", "bears-ref-1")
        prep = handler.prepare(
            {"op": HURL_THROUGH_HELL_OP, "p2_b4_15_version": 1, "_actor": "P1", "_source_ref": "hth-1"},
            engine,
        )
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertIn(bears.ref, prep.request.choice.legal_refs)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                {"op": HURL_THROUGH_HELL_OP, "p2_b4_15_version": 1, "_actor": "P1", "_source_ref": "hth-1"},
                engine,
                {"target_ref": "illegal-ref"},
            )

        completion = handler.complete(
            {"op": HURL_THROUGH_HELL_OP, "p2_b4_15_version": 1, "_actor": "P1", "_source_ref": "hth-1"},
            engine,
            {"target_ref": bears.ref},
        )
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, HurlThroughHellIntent)

        actor, details = execute_p2_b4_15_intent(engine, intent)
        self.assertEqual(actor, "P1")
        self.assertEqual(details["outcome"], "exiled_with_cast_permission")
        self.assertTrue(details["spend_mana_as_any_color"])
        self.assertEqual(details["duration"], "until_end_of_next_turn")

        exiled_ref = details["exiled_card_ref"]
        self.assertEqual(engine.state.cards[details["exiled_object_id"]].zone, "exile")
        self.assertTrue(hurl_through_hell_can_cast(engine.state, "P1", exiled_ref))
        self.assertTrue(hurl_through_hell_spend_any_color(engine.state, "P1", exiled_ref))
        self.assertFalse(hurl_through_hell_can_cast(engine.state, "P2", exiled_ref))

        perms = hurl_through_hell_permissions(engine.state, "P1")
        self.assertEqual(len(perms), 1)
        self.assertIn(HURL_THROUGH_HELL_STATS_KEY, engine.state.players["P1"].stats)
        self.assertTrue(any(ev.code == HURL_THROUGH_HELL_EVENT for ev in engine.state.events))

        # Active through expires_after_turn_sequence, expired after it
        expires_after = perms[0]["expires_after_turn_sequence"]
        engine.state.turn_sequence = expires_after
        self.assertFalse(is_hurl_through_hell_permission_expired(engine.state, perms[0]))
        self.assertTrue(hurl_through_hell_can_cast(engine.state, "P1", exiled_ref))

        engine.state.turn_sequence = expires_after + 1
        self.assertTrue(is_hurl_through_hell_permission_expired(engine.state, perms[0]))
        self.assertFalse(hurl_through_hell_can_cast(engine.state, "P1", exiled_ref))
        self.assertFalse(hurl_through_hell_spend_any_color(engine.state, "P1", exiled_ref))

    def test_hurl_through_hell_fizzles_when_target_gone_p2_sb_135(self) -> None:
        engine = _make_engine()
        actor, details = execute_p2_b4_15_intent(
            engine,
            HurlThroughHellIntent(actor="P1", source_ref="hth-2", target_ref="missing-ref"),
        )
        self.assertEqual(actor, "P1")
        self.assertEqual(details["outcome"], "fizzled")
        self.assertEqual(details["reason"], "target_missing")

    def test_netherese_focus_beam_roll_and_scry_p2_sb_135(self) -> None:
        engine = _make_engine(seed=42)
        choice_registry = default_semantic_choice_registry()
        handler = choice_registry.handler_for_operation(NETHERESE_FOCUS_BEAM_OP)

        # Deterministic d4 roll
        roll_a = roll_netherese_d4(engine, seat="P1", source_ref="npw-1")
        roll_b = roll_netherese_d4(engine, seat="P1", source_ref="npw-1")
        self.assertEqual(roll_a, roll_b)
        self.assertTrue(1 <= roll_a <= 4)

        effect = {
            "op": NETHERESE_FOCUS_BEAM_OP,
            "p2_b4_15_version": 1,
            "_actor": "P1",
            "_source_ref": "npw-1",
            "_roll_result": 3,
        }
        top_before = [c.ref for c in top_n_library_cards(engine, "P1", 3)]
        self.assertEqual(len(top_before), 3)

        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, tuple(top_before))

        # Put first card on bottom, keep second and third on top in order
        bottom_pick = (top_before[0],)
        expected_top = (top_before[1], top_before[2])

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, engine, {"bottom_refs": ["bad-ref"]})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep.continuation_effect,
                engine,
                {"bottom_refs": [top_before[0], top_before[0]]},
            )

        completion = handler.complete(
            prep.continuation_effect,
            engine,
            {"bottom_refs": list(bottom_pick)},
        )
        intent = completion.intents[0]
        self.assertIsInstance(intent, NethereseFocusBeamIntent)
        self.assertEqual(intent.bottom_refs, bottom_pick)
        self.assertEqual(intent.top_refs, expected_top)

        _actor, details = execute_p2_b4_15_intent(engine, intent)
        self.assertEqual(details["outcome"], "scried")
        self.assertEqual(details["natural_result"], 3)
        self.assertFalse(details["is_highest_natural"])
        top_after = [c.ref for c in top_n_library_cards(engine, "P1", 2)]
        self.assertEqual(tuple(top_after), expected_top)
        bottom_oid = engine.state.players["P1"].zones["library"][0]
        self.assertEqual(engine.state.cards[bottom_oid].ref, bottom_pick[0])
        self.assertTrue(any(ev.code == NETHERESE_DIE_ROLLED_EVENT for ev in engine.state.events))
        self.assertTrue(any(ev.code == NETHERESE_SCRY_EVENT for ev in engine.state.events))

    def test_netherese_focus_beam_empty_library_auto_continues_p2_sb_135(self) -> None:
        engine = _make_engine(seed=7)
        engine.state.players["P1"].zones["library"].clear()
        handler = default_semantic_choice_registry().handler_for_operation(NETHERESE_FOCUS_BEAM_OP)

        prep = handler.prepare(
            {
                "op": NETHERESE_FOCUS_BEAM_OP,
                "p2_b4_15_version": 1,
                "_actor": "P1",
                "_source_ref": "npw-empty",
                "_roll_result": 4,
            },
            engine,
        )
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        _actor, details = execute_p2_b4_15_intent(engine, prep.preparation_intents[0])
        self.assertTrue(details["is_highest_natural"])

    def test_netherese_perfect_illumination_draws_on_highest_natural_p2_sb_135(self) -> None:
        engine = _make_engine(seed=9)
        handler = default_semantic_choice_registry().handler_for_operation(
            NETHERESE_PERFECT_ILLUMINATION_OP
        )

        hand_before = len(engine.state.players["P1"].zones["hand"])

        # Non-highest roll (3 on d4) -> skipped
        _actor, skipped = execute_p2_b4_15_intent(
            engine,
            NetheresePerfectIlluminationIntent(
                actor="P1", source_ref="npw-1", sides=4, natural_result=3
            ),
        )
        self.assertEqual(skipped["outcome"], "skipped")
        self.assertEqual(len(engine.state.players["P1"].zones["hand"]), hand_before)

        # Highest roll (4 on d4) via handler.prepare -> auto-continue & draw
        prep = handler.prepare(
            {
                "op": NETHERESE_PERFECT_ILLUMINATION_OP,
                "p2_b4_15_version": 1,
                "_actor": "P1",
                "_source_ref": "npw-1",
                "sides": 4,
                "natural_result": 4,
            },
            engine,
        )
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)

        _actor, drew = execute_p2_b4_15_intent(engine, prep.preparation_intents[0])
        self.assertEqual(drew["outcome"], "drew_card")
        self.assertEqual(len(engine.state.players["P1"].zones["hand"]), hand_before + 1)
        self.assertTrue(
            any(ev.code == NETHERESE_PERFECT_ILLUMINATION_EVENT for ev in engine.state.events)
        )

        # Highest roll on a different die size (20 on d20) -> draws again
        _actor, drew_d20 = execute_p2_b4_15_intent(
            engine,
            NetheresePerfectIlluminationIntent(
                actor="P1", source_ref="npw-1", sides=20, natural_result=20
            ),
        )
        self.assertEqual(drew_d20["outcome"], "drew_card")
        self.assertEqual(len(engine.state.players["P1"].zones["hand"]), hand_before + 2)
