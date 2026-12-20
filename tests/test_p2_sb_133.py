"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-133`` (``p2-b4-13``).

Covers 2 cards:
1. Danse Macabre (``a9c58cfe-9630-48fa-84ad-50268eb725ed``, {3}{B}{B}, Sorcery)
   - ``Each player sacrifices a nontoken creature of their choice. Roll a d20
     and add the toughness of the creature you sacrificed this way.
     1—14 | Return a creature card put into a graveyard this way to the
     battlefield under your control.
     15+ | Return up to two creature cards put into graveyards this way to the
     battlefield under your control.``
2. Diviner's Portent (``119585c7-ddfa-47ed-b2f8-488ebc156222``, {X}{U}{U}{U}, Instant)
   - ``Roll a d20 and add the number of cards in your hand.
     1—14 | Draw X cards.
     15+ | Scry X, then draw X cards.``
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
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.draw_library_danse_diviner_runtime import (
    DANSE_MACABRE_CAPABILITY,
    DANSE_MACABRE_EVENT,
    DANSE_MACABRE_NAME,
    DANSE_MACABRE_OP,
    DANSE_MACABRE_ORACLE_ID,
    DANSE_MACABRE_SAC_EVENT,
    DIVINERS_PORTENT_CAPABILITY,
    DIVINERS_PORTENT_EVENT,
    DIVINERS_PORTENT_NAME,
    DIVINERS_PORTENT_OP,
    DIVINERS_PORTENT_ORACLE_ID,
    P2_B4_13_INTENT_TYPES,
    P2_B4_13_OPS,
    DanseMacabreReturnIntent,
    DanseMacabreSacrificeIntent,
    DivinersPortentIntent,
    bind_p2_b4_13_effect,
    danse_macabre_receipt_for_stack,
    execute_p2_b4_13_intent,
    legal_nontoken_creatures,
)

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_13.json"


def _cloned_registry_with_sb133_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (
        DANSE_MACABRE_CAPABILITY,
        DIVINERS_PORTENT_CAPABILITY,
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


def _make_engine(seed: int = 13301) -> tuple[CardDatabase, CommanderEngine]:
    db = CardDatabase(resolve_pinned_card_db())
    decks = {
        seat: DeckDefinition(
            f"Deck {seat}",
            tuple(
                [
                    DeckEntry("Swamp", 30, "mainboard"),
                    DeckEntry("Island", 30, "mainboard"),
                    DeckEntry("Forest", 38, "mainboard"),
                    DeckEntry("Sol Ring", 1, "mainboard"),
                    DeckEntry("Grizzly Bears", 1, "commander"),
                ]
            ),
            ("Grizzly Bears",),
        )
        for seat in ("P1", "P2", "P3")
    }
    engine = CommanderEngine.create(db, decks, first_player="P1", config=GameConfig(seed=seed))
    return db, engine


def _spawn_creature(
    engine: CommanderEngine,
    owner: str,
    *,
    object_id: str,
    name: str,
    oracle_id: str,
    type_line: str = "Creature — Bear",
    power: int = 2,
    toughness: int = 2,
    is_token: bool = False,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=f"ref-{object_id}",
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=owner,
        zone="battlefield",
        is_token=is_token,
        annotations={
            "type_line": type_line,
            "power": str(power),
            "toughness": str(toughness),
            "is_token": is_token,
        },
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[owner].zones.setdefault("battlefield", []).append(card.object_id)
    return card


def _make_stack_item(
    *,
    controller: str,
    ref: str,
    label: str,
    x_value: int | None = None,
    d20_override: int | None = None,
) -> StackItem:
    ctx: dict[str, object] = {}
    if d20_override is not None:
        ctx["d20_roll_override"] = d20_override
    return StackItem(
        ref=ref,
        stack_id=f"sid-{ref}",
        label=label,
        kind="spell",
        controller=controller,
        x_value=x_value,
        context=ctx,
    )


class TestP2Sb133WireAndRegistration(unittest.TestCase):
    def test_wire_spec_schema_and_no_forbidden_keys_p2_sb_133(self) -> None:
        spec = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertEqual(node["kind"], "spell_ability")
                self.assertEqual(node["active_zone"], "stack")
                self.assertEqual(node["event"], "resolve")
                self.assertTrue(node["lowerable"])

        loaded = load_p2_wire_spec_handlers()
        face_names = set()
        for h in loaded:
            face_names.update(h.face_names)
        self.assertIn(DANSE_MACABRE_NAME, face_names)
        self.assertIn(DIVINERS_PORTENT_NAME, face_names)

    def test_registry_and_creation_execution_registration_p2_sb_133(self) -> None:
        cap_reg = _cloned_registry_with_sb133_trusted()
        self.assertEqual(cap_reg.capability(DANSE_MACABRE_CAPABILITY)["status"], "trusted")
        self.assertEqual(cap_reg.capability(DIVINERS_PORTENT_CAPABILITY)["status"], "trusted")

        choice_reg = default_semantic_choice_registry()
        for op in P2_B4_13_OPS:
            handler = choice_reg.handler_for_operation(op)
            self.assertIsNotNone(handler)

        for intent_cls in P2_B4_13_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)


class TestDanseMacabreP2Sb133(unittest.TestCase):
    def test_apnap_choice_skips_token_only_player_and_band_1_14_p2_sb_133(self) -> None:
        _db, engine = _make_engine(seed=13310)
        p1_bear = _spawn_creature(
            engine,
            "P1",
            object_id="dm1-p1",
            name="Giant Spider",
            oracle_id="e740ce2f-2134-473c-afa1-1b6d2d1e38ef",
            type_line="Creature — Spider",
            power=2,
            toughness=4,
        )
        _p2_tok = _spawn_creature(
            engine,
            "P2",
            object_id="dm1-p2-tok",
            name="Grizzly Bears",
            oracle_id="14c8f55d-d177-4c25-a931-ebeb9e6062a0",
            power=2,
            toughness=2,
            is_token=True,
        )
        p3_bear = _spawn_creature(
            engine,
            "P3",
            object_id="dm1-p3",
            name="Hill Giant",
            oracle_id="342199e0-15b6-4824-83da-25caef2592b3",
            type_line="Creature — Giant",
            power=3,
            toughness=3,
        )

        self.assertEqual(legal_nontoken_creatures(engine, "P1"), (p1_bear.ref,))
        self.assertEqual(legal_nontoken_creatures(engine, "P2"), ())
        self.assertEqual(legal_nontoken_creatures(engine, "P3"), (p3_bear.ref,))

        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(DANSE_MACABRE_OP)
        item = _make_stack_item(
            controller="P1",
            ref="stk-dm-1",
            label=DANSE_MACABRE_NAME,
            d20_override=10,  # 10 + 4 = 14 -> 1-14 band (mandatory 1 return)
        )
        bound = bind_p2_b4_13_effect(
            engine,
            item,
            {"op": DANSE_MACABRE_OP, "p2_b4_13_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        ctx = SimpleNamespace(
            state=engine.state,
            actor="P1",
            _effective_card_data=engine._effective_card_data,
        )

        # Step 1: P1 chooses its nontoken creature
        prep1 = handler.prepare(bound, ctx)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.public_context["choosing_player"], "P1")
        self.assertIsInstance(prep1.request.choice, ObjectChoice)
        comp1 = handler.complete(prep1.continuation_effect, {"sacrifice": [p1_bear.ref]}, ctx)
        self.assertEqual(comp1.intents, ())
        self.assertEqual(len(comp1.prepend_effects), 1)

        # Step 2: P2 has only a token -> skipped automatically; P3 chooses!
        prep2 = handler.prepare(comp1.prepend_effects[0], ctx)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.public_context["choosing_player"], "P3")
        self.assertEqual(prep2.request.choice.legal_refs, (p3_bear.ref,))

        comp2 = handler.complete(prep2.continuation_effect, {"sacrifice": [p3_bear.ref]}, ctx)
        self.assertEqual(len(comp2.intents), 1)
        self.assertIsInstance(comp2.intents[0], DanseMacabreSacrificeIntent)
        actor, details = execute_creation_intent(engine, comp2.intents[0])
        self.assertEqual(actor, "P1")
        self.assertEqual(details["d20_roll"], 10)
        self.assertEqual(details["toughness_modifier"], 4)
        self.assertEqual(details["total"], 14)
        self.assertEqual(details["outcome_band"], "1-14")
        self.assertEqual(p1_bear.zone, "graveyard")
        self.assertEqual(p3_bear.zone, "graveyard")

        event_codes = [ev.code for ev in engine.state.events]
        self.assertIn("die.roll", event_codes)
        self.assertIn(DANSE_MACABRE_SAC_EVENT, event_codes)

        # Step 3: Return phase (band 1-14 -> mandatory 1 creature card)
        prep3 = handler.prepare(comp2.prepend_effects[0], ctx)
        self.assertIsNotNone(prep3.request)
        self.assertEqual(prep3.request.public_context["controller"], "P1")
        self.assertEqual(prep3.request.choice.minimum, 1)
        self.assertEqual(prep3.request.choice.maximum, 1)
        self.assertFalse(prep3.request.choice.optional)

        # Reject empty selection on mandatory 1-14 band
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep3.continuation_effect, {"return": []}, ctx)

        # Return P3's creature under P1's control
        comp3 = handler.complete(prep3.continuation_effect, {"return": [p3_bear.ref]}, ctx)
        self.assertEqual(len(comp3.intents), 1)
        self.assertIsInstance(comp3.intents[0], DanseMacabreReturnIntent)
        execute_p2_b4_13_intent(engine, comp3.intents[0])
        self.assertEqual(p3_bear.zone, "battlefield")
        self.assertEqual(p3_bear.controller, "P1")
        self.assertEqual(p1_bear.zone, "graveyard")
        self.assertIn(DANSE_MACABRE_EVENT, [ev.code for ev in engine.state.events])

    def test_band_15_plus_returns_up_to_two_p2_sb_133(self) -> None:
        _db, engine = _make_engine(seed=13311)
        p1_bear = _spawn_creature(
            engine,
            "P1",
            object_id="dm2-p1",
            name="Mahamoti Djinn",
            oracle_id="c39ea5f9-6ec0-4697-897b-779e326754a7",
            type_line="Creature — Djinn",
            power=5,
            toughness=6,
        )
        p2_bear = _spawn_creature(
            engine,
            "P2",
            object_id="dm2-p2",
            name="Grizzly Bears",
            oracle_id="14c8f55d-d177-4c25-a931-ebeb9e6062a0",
            power=2,
            toughness=2,
        )

        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(DANSE_MACABRE_OP)
        item = _make_stack_item(
            controller="P1",
            ref="stk-dm-2",
            label=DANSE_MACABRE_NAME,
            d20_override=9,  # 9 + 6 = 15 -> 15+ band (up to 2)
        )
        bound = bind_p2_b4_13_effect(
            engine,
            item,
            {"op": DANSE_MACABRE_OP, "p2_b4_13_version": 1, "player": "$controller"},
        )
        sac_intent = DanseMacabreSacrificeIntent(
            actor="P1",
            source_ref=bound["_source_ref"],
            stack_ref=bound["_stack_ref"],
            chosen_sacs=(("P1", p1_bear.ref), ("P2", p2_bear.ref)),
            d20_roll_override=9,
        )
        execute_p2_b4_13_intent(engine, sac_intent)
        receipt = danse_macabre_receipt_for_stack(engine.state, "stk-dm-2")
        self.assertIsNotNone(receipt)
        self.assertEqual(receipt["total"], 15)
        self.assertEqual(receipt["outcome_band"], "15+")

        ctx = SimpleNamespace(
            state=engine.state,
            actor="P1",
            _effective_card_data=engine._effective_card_data,
        )
        prep = handler.prepare(
            {
                "op": DANSE_MACABRE_OP,
                "p2_b4_13_version": 1,
                "_phase": "return",
                "_actor": "P1",
                "_source_ref": bound["_source_ref"],
                "_stack_ref": bound["_stack_ref"],
            },
            ctx,
        )
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 2)
        self.assertTrue(prep.request.choice.optional)

        comp = handler.complete(
            prep.continuation_effect,
            {"return": [p1_bear.ref, p2_bear.ref]},
            ctx,
        )
        execute_p2_b4_13_intent(engine, comp.intents[0])
        self.assertEqual(p1_bear.zone, "battlefield")
        self.assertEqual(p1_bear.controller, "P1")
        self.assertEqual(p2_bear.zone, "battlefield")
        self.assertEqual(p2_bear.controller, "P1")

    def test_no_nontoken_creatures_auto_continues_p2_sb_133(self) -> None:
        _db, engine = _make_engine(seed=13312)
        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(DANSE_MACABRE_OP)
        item = _make_stack_item(
            controller="P1",
            ref="stk-dm-3",
            label=DANSE_MACABRE_NAME,
            d20_override=12,
        )
        bound = bind_p2_b4_13_effect(
            engine,
            item,
            {"op": DANSE_MACABRE_OP, "p2_b4_13_version": 1, "player": "$controller"},
        )
        ctx = SimpleNamespace(
            state=engine.state,
            actor="P1",
            _effective_card_data=engine._effective_card_data,
        )
        prep = handler.prepare(bound, ctx)
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        _actor, details = execute_p2_b4_13_intent(engine, prep.preparation_intents[0])
        self.assertEqual(details["toughness_modifier"], 0)
        self.assertEqual(details["sacrificed_refs"], [])
        self.assertEqual(details["total"], 12)


class TestDivinersPortentP2Sb133(unittest.TestCase):
    def test_band_1_14_draws_x_without_scry_p2_sb_133(self) -> None:
        _db, engine = _make_engine(seed=13320)
        hand_before = len(engine.state.players["P1"].zones["hand"])
        lib_before = len(engine.state.players["P1"].zones["library"])

        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(DIVINERS_PORTENT_OP)
        item = _make_stack_item(
            controller="P1",
            ref="stk-dp-1",
            label=DIVINERS_PORTENT_NAME,
            x_value=2,
            d20_override=max(1, 14 - hand_before),
        )
        bound = bind_p2_b4_13_effect(
            engine,
            item,
            {"op": DIVINERS_PORTENT_OP, "p2_b4_13_version": 1, "player": "$controller"},
        )
        self.assertLessEqual(bound["_total"], 14)

        ctx = SimpleNamespace(
            state=engine.state,
            actor="P1",
            _effective_card_data=engine._effective_card_data,
        )
        prep = handler.prepare(bound, ctx)
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.prepend_effects, ())
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], DivinersPortentIntent)

        _actor, details = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(details["drawn_count"], 2)
        self.assertFalse(details["scried"])
        self.assertEqual(len(engine.state.players["P1"].zones["hand"]), hand_before + 2)
        self.assertEqual(len(engine.state.players["P1"].zones["library"]), lib_before - 2)
        event_codes = [ev.code for ev in engine.state.events]
        self.assertIn("die.roll", event_codes)
        self.assertIn(DIVINERS_PORTENT_EVENT, event_codes)

    def test_band_15_plus_scries_then_draws_x_p2_sb_133(self) -> None:
        _db, engine = _make_engine(seed=13321)
        hand_before = len(engine.state.players["P1"].zones["hand"])
        lib_before = len(engine.state.players["P1"].zones["library"])

        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(DIVINERS_PORTENT_OP)
        item = _make_stack_item(
            controller="P1",
            ref="stk-dp-2",
            label=DIVINERS_PORTENT_NAME,
            x_value=3,
            d20_override=12,  # 12 + opening hand (7) = 19 >= 15
        )
        bound = bind_p2_b4_13_effect(
            engine,
            item,
            {"op": DIVINERS_PORTENT_OP, "p2_b4_13_version": 1, "player": "$controller"},
        )
        self.assertEqual(bound["_hand_count"], hand_before)
        self.assertGreaterEqual(bound["_total"], 15)

        ctx = SimpleNamespace(
            state=engine.state,
            actor="P1",
            _effective_card_data=engine._effective_card_data,
        )
        prep = handler.prepare(bound, ctx)
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.auto_continue.prepend_effects), 2)
        # First scry X via built-in ScryChoiceHandler, then draw X phase.
        self.assertEqual(
            prep.auto_continue.prepend_effects[0],
            {"op": "scry", "player": "P1", "count": 3},
        )
        self.assertEqual(prep.auto_continue.prepend_effects[1]["_phase"], "draw")

        # Execute the roll-logging intent
        execute_p2_b4_13_intent(engine, prep.preparation_intents[0])
        self.assertIn("die.roll", [ev.code for ev in engine.state.events])

        # Execute the follow-up draw phase
        draw_prep = handler.prepare(prep.auto_continue.prepend_effects[1], ctx)
        self.assertEqual(len(draw_prep.preparation_intents), 1)
        _actor, details = execute_p2_b4_13_intent(engine, draw_prep.preparation_intents[0])
        self.assertTrue(details["scried"])
        self.assertEqual(details["drawn_count"], 3)
        self.assertEqual(len(engine.state.players["P1"].zones["hand"]), hand_before + 3)
        self.assertEqual(len(engine.state.players["P1"].zones["library"]), lib_before - 3)

    def test_x_zero_skips_scry_and_draw_p2_sb_133(self) -> None:
        _db, engine = _make_engine(seed=13322)
        hand_before = len(engine.state.players["P1"].zones["hand"])

        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(DIVINERS_PORTENT_OP)
        item = _make_stack_item(
            controller="P1",
            ref="stk-dp-3",
            label=DIVINERS_PORTENT_NAME,
            x_value=0,
            d20_override=20,
        )
        bound = bind_p2_b4_13_effect(
            engine,
            item,
            {"op": DIVINERS_PORTENT_OP, "p2_b4_13_version": 1, "player": "$controller"},
        )
        ctx = SimpleNamespace(
            state=engine.state,
            actor="P1",
            _effective_card_data=engine._effective_card_data,
        )
        prep = handler.prepare(bound, ctx)
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.prepend_effects, ())
        _actor, details = execute_p2_b4_13_intent(engine, prep.preparation_intents[0])
        self.assertEqual(details["drawn_count"], 0)
        self.assertFalse(details["scried"])
        self.assertEqual(len(engine.state.players["P1"].zones["hand"]), hand_before)


if __name__ == "__main__":
    unittest.main()
