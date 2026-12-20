"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-110`` (``p2-b3-50``).

Covers 2 cards:
1. Protection Racket (``4b51edb1-37cc-4993-a8a5-2eb5f79fa191``, NCC)
   - ``At the beginning of your upkeep, repeat the following process for each
     opponent in turn order. Reveal the top card of your library. That player
     may pay life equal to that card's mana value. If they do, exile that card.
     Otherwise, put it into your hand.``
2. Sizzling Soloist (``f8975d81-d373-49b1-be00-9513b92877d9``, SNC)
   - ``Alliance — Whenever another creature you control enters, target
     creature an opponent controls can't block this turn. If this is the second
     time this ability has resolved this turn, that creature attacks during its
     controller's next combat phase if able.``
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
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.combat_triggers_protection_sizzling_runtime import (
    P2_B3_50_OPS,
    PROTECTION_RACKET_CAPABILITY,
    PROTECTION_RACKET_EVENT,
    PROTECTION_RACKET_NAME,
    PROTECTION_RACKET_OP,
    PROTECTION_RACKET_ORACLE_ID,
    SIZZLING_SOLOIST_CAPABILITY,
    SIZZLING_SOLOIST_EVENT,
    SIZZLING_SOLOIST_MUST_ATTACK_ANNOTATION,
    SIZZLING_SOLOIST_NAME,
    SIZZLING_SOLOIST_OP,
    SIZZLING_SOLOIST_ORACLE_ID,
    ProtectionRacketIntent,
    SizzlingSoloistIntent,
    bind_p2_b3_50_effect,
    execute_p2_b3_50_intent,
    protection_racket_opponents_in_turn_order,
    sizzling_soloist_resolution_count_this_turn,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_50.json"
_TARGET_ORACLE_IDS = (PROTECTION_RACKET_ORACLE_ID, SIZZLING_SOLOIST_ORACLE_ID)


def _cloned_registry_with_sb110_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (
        PROTECTION_RACKET_CAPABILITY,
        SIZZLING_SOLOIST_CAPABILITY,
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
    seats: tuple[str, ...] = ("A", "B", "C"),
    seed: int = 11001,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB110 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ("Isamaru, Hound of Konda",),
    )
    decks = {seat: deck for seat in seats}
    trusted_reg = _cloned_registry_with_sb110_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=trusted_reg,
        capability_profile="commander_review",
    )
    return CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
        semantics=sem,
    )


def _put_card_on_top_of_library(
    engine: CommanderEngine,
    *,
    db: CardDatabase,
    ref: str,
    card_name: str,
    owner: str,
) -> CardInstance:
    rec = db.lookup(card_name)
    card = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=owner,
        zone="library",
        annotations={
            "type_line": rec.type_line,
            "mana_value": int(rec.mana_value or 0),
        },
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[owner].zones["library"].append(card.object_id)
    return card


def _add_permanent(
    engine: CommanderEngine,
    *,
    db: CardDatabase,
    ref: str,
    card_name: str,
    owner: str,
    controller: str | None = None,
) -> CardInstance:
    ctrl = controller or owner
    rec = db.lookup(card_name)
    card = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=ctrl,
        zone="battlefield",
        annotations={
            "type_line": rec.type_line,
            "mana_value": int(rec.mana_value or 0),
        },
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[ctrl].zones.setdefault("battlefield", []).append(card.object_id)
    return card


class TestP2Sb110WireSpecsAndRegistration(unittest.TestCase):
    def test_wire_spec_loads_and_registers_handlers(self) -> None:
        raw = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        names = {h["card_name"] for h in raw["handlers"]}
        self.assertEqual(names, {PROTECTION_RACKET_NAME, SIZZLING_SOLOIST_NAME})
        for h in raw["handlers"]:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        handlers = load_p2_wire_spec_handlers()
        matched = {n for h in handlers for n in h.face_names if n in names}
        self.assertEqual(matched, names)

        registry = default_semantic_choice_registry()
        for op in P2_B3_50_OPS:
            self.assertIsNotNone(registry.handler_for_operation(op))

    def test_bind_p2_b3_50_effect(self) -> None:
        item = SimpleNamespace(ref="S1", source_ref="O1", controller="A")
        bound = bind_p2_b3_50_effect(
            None,
            item,
            {"op": PROTECTION_RACKET_OP, "p2_b3_50_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        assert bound is not None
        self.assertEqual(bound["_actor"], "A")
        self.assertEqual(bound["_source_ref"], "O1")
        self.assertEqual(bound["_stack_ref"], "S1")


class TestProtectionRacket(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_opponents_in_turn_order(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B", "C"))
        self.assertEqual(protection_racket_opponents_in_turn_order(engine, "A"), ("B", "C"))
        self.assertEqual(protection_racket_opponents_in_turn_order(engine, "B"), ("C", "A"))

    def test_pay_life_exiles_and_decline_puts_in_hand_in_turn_order(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B", "C"))
        src = _add_permanent(engine, db=self.db, ref="PR1", card_name=PROTECTION_RACKET_NAME, owner="A")
        # Push cards so Sizzling Soloist (MV 4) is on top for B, and Protection Racket (MV 3) is next for C.
        c2 = _put_card_on_top_of_library(engine, db=self.db, ref="LIB_C2", card_name=PROTECTION_RACKET_NAME, owner="A")
        c1 = _put_card_on_top_of_library(engine, db=self.db, ref="LIB_C1", card_name=SIZZLING_SOLOIST_NAME, owner="A")

        handler = default_semantic_choice_registry().handler_for_operation(PROTECTION_RACKET_OP)
        effect = {
            "op": PROTECTION_RACKET_OP,
            "p2_b3_50_version": 1,
            "_actor": "A",
            "_source_ref": src.ref,
        }

        # Step 1: opponent B sees c1 (MV 4) and chooses to pay 4 life -> exile c1, chain opponent C.
        prep1 = handler.prepare(effect, SimpleNamespace(state=engine.state, db=self.db, actor="A"))
        self.assertIsInstance(prep1.request.choice, ScalarChoice)
        self.assertEqual(prep1.request.public_context["opponent"], "B")
        self.assertEqual(prep1.request.public_context["revealed_card_ref"], c1.ref)
        self.assertEqual(prep1.request.public_context["mana_value"], 4)

        comp1 = handler.complete(prep1.continuation_effect, {"pay_life": "pay"}, SimpleNamespace(state=engine.state, db=self.db))
        self.assertEqual(len(comp1.intents), 1)
        self.assertEqual(len(comp1.prepend_effects), 1)

        b_life_before = engine.state.players["B"].life
        _, res1 = execute_p2_b3_50_intent(engine, comp1.intents[0])
        self.assertEqual(res1["outcome"], "exiled")
        self.assertEqual(engine.state.players["B"].life, b_life_before - 4)
        self.assertEqual(engine.state.cards[c1.object_id].zone, "exile")

        # Step 2: opponent C sees c2 (MV 3) and declines -> put into A's hand, no more chained effects.
        prep2 = handler.prepare(dict(comp1.prepend_effects[0]), SimpleNamespace(state=engine.state, db=self.db, actor="A"))
        self.assertEqual(prep2.request.public_context["opponent"], "C")
        self.assertEqual(prep2.request.public_context["revealed_card_ref"], c2.ref)
        self.assertEqual(prep2.request.public_context["mana_value"], 3)

        comp2 = handler.complete(prep2.continuation_effect, {"pay_life": "decline"}, SimpleNamespace(state=engine.state, db=self.db))
        self.assertEqual(len(comp2.intents), 1)
        self.assertEqual(len(comp2.prepend_effects), 0)

        c_life_before = engine.state.players["C"].life
        _, res2 = execute_p2_b3_50_intent(engine, comp2.intents[0])
        self.assertEqual(res2["outcome"], "hand")
        self.assertEqual(engine.state.players["C"].life, c_life_before)
        self.assertEqual(engine.state.cards[c2.object_id].zone, "hand")
        self.assertIn(c2.object_id, engine.state.players["A"].zones["hand"])
        self.assertTrue(any(e.code == PROTECTION_RACKET_EVENT for e in engine.state.events))

    def test_cannot_afford_life_restricts_choice_to_decline(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"))
        src = _add_permanent(engine, db=self.db, ref="PR2", card_name=PROTECTION_RACKET_NAME, owner="A")
        c1 = _put_card_on_top_of_library(engine, db=self.db, ref="LIB_LOW", card_name=SIZZLING_SOLOIST_NAME, owner="A")
        engine.state.players["B"].life = 2  # Less than MV 4

        handler = default_semantic_choice_registry().handler_for_operation(PROTECTION_RACKET_OP)
        effect = {
            "op": PROTECTION_RACKET_OP,
            "p2_b3_50_version": 1,
            "_actor": "A",
            "_source_ref": src.ref,
        }
        prep = handler.prepare(effect, SimpleNamespace(state=engine.state, db=self.db, actor="A"))
        self.assertEqual(prep.request.choice.legal_values, ("decline",))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"pay_life": "pay"}, SimpleNamespace(state=engine.state, db=self.db))

        comp = handler.complete(prep.continuation_effect, {"pay_life": "decline"}, SimpleNamespace(state=engine.state, db=self.db))
        _, res = execute_p2_b3_50_intent(engine, comp.intents[0])
        self.assertEqual(res["outcome"], "hand")
        self.assertEqual(engine.state.cards[c1.object_id].zone, "hand")
        self.assertEqual(engine.state.players["B"].life, 2)

    def test_empty_library_auto_continues_p2_sb_110(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"))
        src = _add_permanent(engine, db=self.db, ref="PR3", card_name=PROTECTION_RACKET_NAME, owner="A")
        engine.state.players["A"].zones["library"].clear()
        handler = default_semantic_choice_registry().handler_for_operation(PROTECTION_RACKET_OP)
        prep = handler.prepare(
            {"op": PROTECTION_RACKET_OP, "p2_b3_50_version": 1, "_actor": "A", "_source_ref": src.ref},
            SimpleNamespace(state=engine.state, db=self.db, actor="A"),
        )
        self.assertIsInstance(prep, AutoContinue)


class TestSizzlingSoloist(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_first_second_third_resolution_this_turn(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"))
        soloist = _add_permanent(engine, db=self.db, ref="SS1", card_name=SIZZLING_SOLOIST_NAME, owner="A")
        own_creature = _add_permanent(engine, db=self.db, ref="OWN1", card_name="Isamaru, Hound of Konda", owner="A")
        opp_creature = _add_permanent(engine, db=self.db, ref="OPP1", card_name="Isamaru, Hound of Konda", owner="B")

        handler = default_semantic_choice_registry().handler_for_operation(SIZZLING_SOLOIST_OP)
        effect = {
            "op": SIZZLING_SOLOIST_OP,
            "p2_b3_50_version": 1,
            "_actor": "A",
            "_source_ref": soloist.ref,
        }

        prep = handler.prepare(effect, SimpleNamespace(state=engine.state, db=self.db, actor="A"))
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, (opp_creature.ref,))
        self.assertNotIn(own_creature.ref, prep.request.choice.legal_refs)

        comp = handler.complete(
            prep.continuation_effect,
            {"target_creature": opp_creature.ref},
            SimpleNamespace(state=engine.state, db=self.db),
        )
        self.assertIsInstance(comp.intents[0], SizzlingSoloistIntent)

        # Resolution 1: can't block this turn, NOT must attack.
        _, res1 = execute_p2_b3_50_intent(engine, comp.intents[0])
        self.assertEqual(res1["outcome"], "applied")
        self.assertEqual(res1["resolution_count"], 1)
        self.assertFalse(res1["must_attack_next_combat"])
        self.assertIsNotNone(res1["cant_block_effect_id"])
        self.assertIsNone(res1["must_attack_effect_id"])

        # Resolution 2: can't block this turn AND must attack next combat if able!
        _, res2 = execute_p2_b3_50_intent(engine, comp.intents[0])
        self.assertEqual(res2["outcome"], "applied")
        self.assertEqual(res2["resolution_count"], 2)
        self.assertTrue(res2["must_attack_next_combat"])
        self.assertIsNotNone(res2["must_attack_effect_id"])
        self.assertTrue(
            any(
                isinstance(a, dict)
                and a.get("kind") == SIZZLING_SOLOIST_MUST_ATTACK_ANNOTATION
                and a.get("target_ref") == opp_creature.ref
                for a in engine.state.annotations
            )
        )

        # Resolution 3: still can't block, but NOT a second resolution.
        _, res3 = execute_p2_b3_50_intent(engine, comp.intents[0])
        self.assertEqual(res3["outcome"], "applied")
        self.assertEqual(res3["resolution_count"], 3)
        self.assertFalse(res3["must_attack_next_combat"])

        self.assertEqual(
            sizzling_soloist_resolution_count_this_turn(
                engine.state, soloist.ref, int(engine.state.turn_sequence)
            ),
            3,
        )
        self.assertTrue(any(e.code == SIZZLING_SOLOIST_EVENT for e in engine.state.events))

    def test_no_opponent_creatures_auto_continues(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"))
        soloist = _add_permanent(engine, db=self.db, ref="SS2", card_name=SIZZLING_SOLOIST_NAME, owner="A")
        handler = default_semantic_choice_registry().handler_for_operation(SIZZLING_SOLOIST_OP)
        prep = handler.prepare(
            {"op": SIZZLING_SOLOIST_OP, "p2_b3_50_version": 1, "_actor": "A", "_source_ref": soloist.ref},
            SimpleNamespace(state=engine.state, db=self.db, actor="A"),
        )
        self.assertIsInstance(prep, AutoContinue)

    def test_illegal_target_rejected(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"))
        soloist = _add_permanent(engine, db=self.db, ref="SS3", card_name=SIZZLING_SOLOIST_NAME, owner="A")
        own_creature = _add_permanent(engine, db=self.db, ref="OWN2", card_name="Isamaru, Hound of Konda", owner="A")
        _add_permanent(engine, db=self.db, ref="OPP2", card_name="Isamaru, Hound of Konda", owner="B")
        handler = default_semantic_choice_registry().handler_for_operation(SIZZLING_SOLOIST_OP)
        prep = handler.prepare(
            {"op": SIZZLING_SOLOIST_OP, "p2_b3_50_version": 1, "_actor": "A", "_source_ref": soloist.ref},
            SimpleNamespace(state=engine.state, db=self.db, actor="A"),
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep.continuation_effect,
                {"target_creature": own_creature.ref},
                SimpleNamespace(state=engine.state, db=self.db),
            )


if __name__ == "__main__":
    unittest.main()
