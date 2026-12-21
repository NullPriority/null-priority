"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b3-12`` (``p2-sb-72``).

Covers 2 single-card bundles:
1. Butterbur, Bree Innkeeper (``ec136f6f-015b-4200-97b6-a2c1bf39e135``, ``{2}{G}{W}``)
   - At the beginning of your end step, if you don't control a Food, create a Food token.
   - Intervening-if (CR 603.4): skipped if controller already controls a Food on resolution.
2. Call for Aid (``6d650eef-1156-4e3b-8fa8-90a6ee04d9a8``, ``{4}{R}``)
   - Gain control of all creatures target opponent controls until end of turn.
   - Untap those creatures and grant them haste until end of turn.
   - You can't attack that player this turn.
   - You can't sacrifice those creatures this turn.
   - Leaves third opponent's creatures untouched in a 3-player Commander game.
   - All temporary effects expire at end-of-turn cleanup.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.control_effects import synchronize_control_effects
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.fixed_token_production import FOOD_TOKEN_CHARACTERISTICS
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.rules.next_turn_attack_restrictions import attack_declaration_targets
from quorune.sacrifice_prohibition_model import sacrifice_is_prohibited
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.combat_triggers_16_runtime import (
    BUTTERBUR_NAME,
    BUTTERBUR_OP,
    BUTTERBUR_ORACLE_ID,
    CALL_FOR_AID_NAME,
    CALL_FOR_AID_OP,
    CALL_FOR_AID_ORACLE_ID,
    ButterburEndStepFoodIntent,
    CallForAidIntent,
    P2_B3_12_INTENT_TYPES,
    P2_B3_12_OPS,
    bind_p2_b3_12_effect,
    controller_controls_food,
    execute_p2_b3_12_intent,
)
from quorune.token_creation import create_tokens

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_12.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_72.json"


def _make_deck(name: str, commander_name: str, fill_name: str) -> DeckDefinition:
    return DeckDefinition(
        name,
        [DeckEntry(commander_name, 1, "commander"), DeckEntry(fill_name, 40)],
        [commander_name],
    )


def _make_3p_engine(card_db: CardDatabase) -> CommanderEngine:
    decks = {
        "A": _make_deck("A", BUTTERBUR_NAME, "Plains"),
        "B": _make_deck("B", "Isamaru, Hound of Konda", "Forest"),
        "C": _make_deck("C", "Isamaru, Hound of Konda", "Mountain"),
    }
    config = GameConfig(seed=72)
    return CommanderEngine.create(card_db, decks, first_player="A", config=config)


def _put_permanent(
    engine: CommanderEngine,
    owner: str,
    name: str,
    *,
    tapped: bool = False,
) -> CardInstance:
    rec = engine.card_db.lookup(name)
    ref = engine._next_ref("C")
    oid = engine._stable_runtime_id("card", ref)
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=owner,
        zone="battlefield",
        tapped=tapped,
        known_to=list(engine.seats),
        revealed_to=[],
    )
    engine.state.cards[oid] = card
    engine.state.players[owner].zones["battlefield"].append(oid)
    return card


def _make_stack_item(
    engine: CommanderEngine,
    controller: str,
    label: str,
    *,
    kind: str,
    targets: tuple[str, ...] = (),
    source_object_id: str | None = None,
    card_object_id: str | None = None,
) -> StackItem:
    ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind=kind,
        controller=controller,
        label=label,
        visibility=list(engine.seats),
        targets=list(targets),
        source_object_id=source_object_id,
        card_object_id=card_object_id,
        context={"currently_resolving": True},
    )
    engine.state.stack.append(item)
    return item


class P2Sb72WireSpecTests(unittest.TestCase):
    def test_wire_spec_discovery_and_compilation_p2_sb_72(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        sources = [h.source for h in discover_p2_face_handlers()]
        self.assertTrue(any("p2-b3-12-butterbur-bree-innkeeper" in s for s in sources))
        self.assertTrue(any("p2-b3-12-call-for-aid" in s for s in sources))

        for intent_cls in P2_B3_12_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        butterbur_rec = db.lookup(BUTTERBUR_NAME)
        self.assertEqual(butterbur_rec.oracle_id, BUTTERBUR_ORACLE_ID)
        butterbur_ir = compile_oracle_card(butterbur_rec)
        self.assertEqual(len(butterbur_ir.faces), 1)
        b_node = butterbur_ir.faces[0].nodes[0]
        self.assertEqual(b_node.kind, "triggered_ability")
        self.assertEqual(b_node.event, "step.begin")
        self.assertEqual(b_node.active_zone, "battlefield")
        self.assertTrue(b_node.lowerable)

        cfa_rec = db.lookup(CALL_FOR_AID_NAME)
        self.assertEqual(cfa_rec.oracle_id, CALL_FOR_AID_ORACLE_ID)
        cfa_ir = compile_oracle_card(cfa_rec)
        self.assertEqual(len(cfa_ir.faces), 1)
        c_node = cfa_ir.faces[0].nodes[0]
        self.assertEqual(c_node.kind, "spell_ability")
        self.assertEqual(c_node.event, "resolve")
        self.assertEqual(c_node.active_zone, "stack")
        self.assertFalse(c_node.lowerable)
        self.assertIn("requires_effect_lowering", c_node.runtime_coverage)

        raw = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)


class P2Sb72ButterburTests(unittest.TestCase):
    def test_butterbur_creates_food_when_none_controlled_p2_sb_72(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        engine = _make_3p_engine(db)
        butterbur = _put_permanent(engine, "A", BUTTERBUR_NAME)
        self.assertFalse(controller_controls_food(engine, "A"))

        item = _make_stack_item(
            engine,
            "A",
            f"{BUTTERBUR_NAME} — End step",
            kind="triggered_ability",
            source_object_id=butterbur.object_id,
            card_object_id=None,
        )
        intent = bind_p2_b3_12_effect(
            engine,
            item,
            {"op": BUTTERBUR_OP, "p2_b3_12_version": 1},
        )
        self.assertIsInstance(intent, ButterburEndStepFoodIntent)
        result = execute_creation_intent(engine, intent)
        self.assertEqual(len(result["created"]), 1)
        self.assertTrue(controller_controls_food(engine, "A"))

        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        self.assertIn("hand_n", pkt["state"]["players"]["B"])
        self.assertIn("gy", pkt["state"]["players"]["A"])

    def test_butterbur_skips_when_food_already_controlled_p2_sb_72(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        engine = _make_3p_engine(db)
        butterbur = _put_permanent(engine, "A", BUTTERBUR_NAME)
        create_tokens(
            engine,
            "A",
            name="Food Token",
            quantity=1,
            tapped=False,
            characteristics=dict(FOOD_TOKEN_CHARACTERISTICS),
            reason="setup",
        )
        self.assertTrue(controller_controls_food(engine, "A"))

        item = _make_stack_item(
            engine,
            "A",
            f"{BUTTERBUR_NAME} — End step",
            kind="triggered_ability",
            source_object_id=butterbur.object_id,
            card_object_id=None,
        )
        intent = bind_p2_b3_12_effect(
            engine,
            item,
            {"op": BUTTERBUR_OP, "p2_b3_12_version": 1},
        )
        result = execute_p2_b3_12_intent(engine, intent)
        self.assertEqual(result["created"], ())
        self.assertEqual(result["skipped"], "controls_food")

        # Count Food tokens A controls — still exactly 1.
        foods = [
            c
            for c in engine.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.is_token
        ]
        self.assertEqual(len(foods), 1)


class P2Sb72CallForAidTests(unittest.TestCase):
    def test_call_for_aid_steals_untaps_grants_haste_and_restricts_p2_sb_72(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        engine = _make_3p_engine(db)
        engine.state.active_player = "A"
        engine.state.players["A"].turns_begun = 1

        bear_b1 = _put_permanent(engine, "B", "Grizzly Bears", tapped=True)
        bear_b2 = _put_permanent(engine, "B", "Grizzly Bears", tapped=False)
        bear_c1 = _put_permanent(engine, "C", "Grizzly Bears", tapped=True)
        cfa_card = _put_permanent(engine, "A", CALL_FOR_AID_NAME)
        cfa_card.zone = "stack"
        engine.state.players["A"].zones["battlefield"].remove(cfa_card.object_id)

        item = _make_stack_item(
            engine,
            "A",
            CALL_FOR_AID_NAME,
            kind="spell",
            targets=("B",),
            source_object_id=cfa_card.object_id,
            card_object_id=cfa_card.object_id,
        )
        intent = bind_p2_b3_12_effect(
            engine,
            item,
            {"op": CALL_FOR_AID_OP, "p2_b3_12_version": 1},
        )
        self.assertIsInstance(intent, CallForAidIntent)
        result = execute_creation_intent(engine, intent)
        self.assertCountEqual(result["stolen"], (bear_b1.ref, bear_b2.ref))
        self.assertTrue(result["attack_restricted"])

        # B's creatures are now controlled by A, untapped, have Haste, and cannot be sacrificed.
        for bear in (bear_b1, bear_b2):
            self.assertEqual(bear.controller, "A")
            self.assertFalse(bear.tapped)
            self.assertIn("haste", {k.casefold() for k in engine._combat_keywords(bear)})
            self.assertTrue(sacrifice_is_prohibited(engine.state, bear))

        # C's creature is untouched.
        self.assertEqual(bear_c1.controller, "C")
        self.assertTrue(bear_c1.tapped)
        self.assertFalse(sacrifice_is_prohibited(engine.state, bear_c1))

        # A cannot attack B this turn, but can still attack C.
        allowed_targets = attack_declaration_targets(engine, "A", (), ())
        self.assertNotIn("B", allowed_targets)
        self.assertIn("C", allowed_targets)

        # At cleanup, control reverts, Haste expires, sacrifice prohibition expires.
        expire_end_of_turn_continuous_effects(engine.state)
        synchronize_control_effects(engine, reason="temporary control effect ended")
        for bear in (bear_b1, bear_b2):
            self.assertEqual(bear.controller, "B")
            self.assertNotIn("haste", {k.casefold() for k in engine._combat_keywords(bear)})
            self.assertFalse(sacrifice_is_prohibited(engine.state, bear))

        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        self.assertIn("hand_n", pkt["state"]["players"]["B"])
        self.assertIn("hand_n", pkt["state"]["players"]["C"])
        self.assertIn("gy", pkt["state"]["players"]["A"])

    def test_call_for_aid_restricts_attack_even_with_zero_creatures_p2_sb_72(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        engine = _make_3p_engine(db)
        engine.state.active_player = "A"
        engine.state.players["A"].turns_begun = 1

        item = _make_stack_item(
            engine,
            "A",
            CALL_FOR_AID_NAME,
            kind="spell",
            targets=("B",),
        )
        intent = bind_p2_b3_12_effect(
            engine,
            item,
            {"op": CALL_FOR_AID_OP, "p2_b3_12_version": 1},
        )
        result = execute_creation_intent(engine, intent)
        self.assertEqual(result["stolen"], ())
        self.assertTrue(result["attack_restricted"])

        allowed_targets = attack_declaration_targets(engine, "A", (), ())
        self.assertNotIn("B", allowed_targets)
        self.assertIn("C", allowed_targets)


if __name__ == "__main__":
    unittest.main()
