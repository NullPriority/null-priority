"""Stage B unit and integration tests for P2 Batch 6 ``p2-sb-278``
(``p2-b6-38``): Tiller of Flesh and Angelic Intervention.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.p2_tokens_counters_13_choices import (
    AngelicInterventionChoiceHandler,
    AngelicInterventionQualityChoiceHandler,
    TillerOfFleshChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_tokens_counters_18_runtime import (
    ANGELIC_INTERVENTION_CAPABILITY,
    ANGELIC_INTERVENTION_EVENT,
    ANGELIC_INTERVENTION_FIZZLE_EVENT,
    ANGELIC_INTERVENTION_NAME,
    ANGELIC_INTERVENTION_OP,
    ANGELIC_INTERVENTION_QUALITY_OP,
    ANGELIC_PROTECTION_QUALITIES,
    TILLER_OF_FLESH_CAPABILITY,
    TILLER_OF_FLESH_EVENT,
    TILLER_OF_FLESH_NAME,
    TILLER_OF_FLESH_OP,
    TILLER_OF_FLESH_STATS_KEY,
    AngelicInterventionApplyIntent,
    TillerOfFleshIncubateIntent,
    has_protection_from_quality,
    legal_angelic_intervention_targets,
    should_trigger_tiller_of_flesh,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

TILLER_OID = "b6d2f392-5637-49ec-b6cb-603edd89e788"
ANGELIC_OID = "3d036f68-5f3a-4182-88f0-cdd685817dd0"
BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
JACE_OID = "cc2b6e58-2d6f-495e-95f3-9496105c4cba"
SOL_RING_OID = "6ad8011d-3471-4369-9d68-b264cc027487"
PLAINS_OID = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"
GIDEON_OID = "813c19f5-3580-488d-9eee-c7a563def532"

WIRE_SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_38.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        ev = Event(
            event_id=len(self.state.events) + 1,
            revision=len(self.state.events) + 1,
            turn_sequence=self.state.turn_sequence,
            active_player=self.state.active_player,
            phase=self.state.phase,
            step=self.state.step,
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self.state.events.append(ev)


def _make_state(turn_sequence: int = 1) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    state = GameState(
        game_id="test_p2_sb_278_game",
        config=GameConfig(seed=278),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    state.active_player = "p1"
    state.phase = "main1"
    state.step = "main"
    return state


def _add_card(
    state: GameState,
    oid: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    *,
    owner: str = "p1",
    controller: str = "p1",
    zone: str = "battlefield",
    annotations: dict[str, Any] | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        counters=dict(counters or {}),
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=controller,
    )
    state.cards[oid] = card
    if zone in state.players[controller].zones:
        state.players[controller].zones[zone].append(oid)
    return card


def _make_stack_item(
    stack_id: str,
    ref: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str,
    effects: list[dict[str, Any]] | None = None,
    context_extra: dict[str, Any] | None = None,
) -> StackItem:
    ctx: dict[str, Any] = {"effects": list(effects or [])}
    if context_extra:
        ctx.update(context_extra)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=None if kind == "trigger" else source_object_id,
        context=ctx,
    )


class TestP2Sb278(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_db_exact_material_p2_sb_278(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(handlers), {TILLER_OF_FLESH_NAME, ANGELIC_INTERVENTION_NAME})

        for name, handler in handlers.items():
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertNotIn("oracle_id", node)
                self.assertNotIn("oracle_text_hash", node)
                self.assertNotIn("(", node["match"]["exact_material"])
                self.assertNotIn(")", node["match"]["exact_material"])

        tiller_rec = self.db.by_oracle_id(TILLER_OID)
        self.assertIsNotNone(tiller_rec)
        tiller_exact = handlers[TILLER_OF_FLESH_NAME]["nodes"][0]["match"]["exact_material"]
        self.assertTrue(tiller_rec.oracle_text.startswith(tiller_exact))

        angelic_rec = self.db.by_oracle_id(ANGELIC_OID)
        self.assertIsNotNone(angelic_rec)
        angelic_exact = handlers[ANGELIC_INTERVENTION_NAME]["nodes"][0]["match"]["exact_material"]
        self.assertTrue(angelic_rec.oracle_text.startswith(angelic_exact))

    def test_registry_and_intent_dispatch_registered_p2_sb_278(self) -> None:
        reg = default_semantic_choice_registry()
        for op in (TILLER_OF_FLESH_OP, ANGELIC_INTERVENTION_OP, ANGELIC_INTERVENTION_QUALITY_OP):
            self.assertIn(op, reg.operations)
            handler = reg.handler_for_operation(op)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability_dependencies)

        self.assertIn(TillerOfFleshIncubateIntent, CREATION_INTENT_TYPES)
        self.assertIn(AngelicInterventionApplyIntent, CREATION_INTENT_TYPES)

    def test_tiller_of_flesh_trigger_filtering_p2_sb_278(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        tiller = _add_card(state, "1", "ref-tiller", TILLER_OID, TILLER_OF_FLESH_NAME, controller="p1")
        bear1 = _add_card(state, "2", "ref-bear-1", BEARS_OID, "Grizzly Bears", controller="p1")
        bear2 = _add_card(state, "3", "ref-bear-2", BEARS_OID, "Grizzly Bears", controller="p2", owner="p2")
        gy_card = _add_card(state, "4", "ref-gy", BEARS_OID, "Grizzly Bears", controller="p1", zone="graveyard")

        # Targets one battlefield permanent, cast by controller -> triggers
        spell_one = _make_stack_item("10", "ref-s1", "Angelic Intervention", "spell", "p1", "10", context_extra={"targets": [bear1.ref]})
        self.assertTrue(should_trigger_tiller_of_flesh(sink, tiller, "p1", spell_one))

        # Targets multiple permanents -> still True (single trigger)
        spell_multi = _make_stack_item("11", "ref-s2", "Multi Target", "spell", "p1", "11", context_extra={"targets": [bear1.ref, bear2.ref]})
        self.assertTrue(should_trigger_tiller_of_flesh(sink, tiller, "p1", spell_multi))

        # Cast by opponent -> does NOT trigger
        self.assertFalse(should_trigger_tiller_of_flesh(sink, tiller, "p2", spell_one))

        # Targets only a player -> does NOT trigger
        spell_player = _make_stack_item("12", "ref-s3", "Burn", "spell", "p1", "12", context_extra={"targets": ["player:p2"]})
        self.assertFalse(should_trigger_tiller_of_flesh(sink, tiller, "p1", spell_player))

        # Targets only a graveyard card -> does NOT trigger
        spell_gy = _make_stack_item("13", "ref-s4", "Raise", "spell", "p1", "13", context_extra={"targets": [gy_card.ref]})
        self.assertFalse(should_trigger_tiller_of_flesh(sink, tiller, "p1", spell_gy))

        # Untargeted spell -> does NOT trigger
        spell_none = _make_stack_item("14", "ref-s5", "Creature", "spell", "p1", "14")
        self.assertFalse(should_trigger_tiller_of_flesh(sink, tiller, "p1", spell_none))

        # Tiller not on battlefield -> does NOT trigger
        tiller_gy = _add_card(state, "5", "ref-tiller-gy", TILLER_OID, TILLER_OF_FLESH_NAME, controller="p1", zone="graveyard")
        self.assertFalse(should_trigger_tiller_of_flesh(sink, tiller_gy, "p1", spell_one))

    def test_tiller_of_flesh_prepare_and_execute_incubate_2_p2_sb_278(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_card(state, "1", "ref-tiller", TILLER_OID, TILLER_OF_FLESH_NAME, controller="p1")
        item = _make_stack_item(
            "20",
            "ref-tiller-trig",
            TILLER_OF_FLESH_NAME,
            "trigger",
            "p1",
            "1",
            effects=[{"op": TILLER_OF_FLESH_OP, "player": "$controller", "amount": 2}],
        )
        _, bound = _bind_original_occurrence_result(sink, item, item.context["effects"][0])
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["amount"], 2)

        handler = TillerOfFleshChoiceHandler()
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)

        intent = prep.preparation_intents[0]
        self.assertIsInstance(intent, TillerOfFleshIncubateIntent)
        actor, created_refs = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(len(created_refs), 1)

        token_card = next(c for c in state.cards.values() if c.ref == created_refs[0])
        self.assertTrue(token_card.is_token)
        self.assertEqual(token_card.zone, "battlefield")
        self.assertEqual(token_card.controller, "p1")
        self.assertEqual(token_card.counters.get("+1/+1"), 2)
        self.assertTrue(token_card.annotations.get("is_incubator"))
        self.assertEqual(token_card.annotations.get("transform_cost"), "{2}")

        self.assertEqual(len(state.players["p1"].stats[TILLER_OF_FLESH_STATS_KEY]), 1)
        self.assertTrue(any(ev.code == TILLER_OF_FLESH_EVENT for ev in state.events))

    def test_angelic_intervention_target_filtering_and_creature_counter_p2_sb_278(self) -> None:
        state = _make_state(turn_sequence=3)
        sink = _FakeSink(state, self.db)
        bear = _add_card(state, "1", "ref-bear", BEARS_OID, "Grizzly Bears", controller="p1")
        jace = _add_card(state, "2", "ref-jace", JACE_OID, "Jace Beleren", controller="p1")
        _add_card(state, "3", "ref-opp-bear", BEARS_OID, "Grizzly Bears", controller="p2", owner="p2")
        _add_card(state, "4", "ref-ring", SOL_RING_OID, "Sol Ring", controller="p1")
        _add_card(state, "5", "ref-plains", PLAINS_OID, "Plains", controller="p1")
        _add_card(state, "6", "ref-gy-bear", BEARS_OID, "Grizzly Bears", controller="p1", zone="graveyard")

        legal = legal_angelic_intervention_targets(sink, "p1")
        self.assertEqual(legal, (bear.ref, jace.ref))

        item = _make_stack_item(
            "30",
            "ref-angelic",
            ANGELIC_INTERVENTION_NAME,
            "spell",
            "p1",
            "30",
            effects=[{"op": ANGELIC_INTERVENTION_OP, "player": "$controller"}],
        )
        _, bound = _bind_original_occurrence_result(sink, item, item.context["effects"][0])
        target_handler = AngelicInterventionChoiceHandler()
        prep1 = target_handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.legal_refs, (bear.ref, jace.ref))

        # Choose creature target -> advances to quality choice
        comp1 = target_handler.complete(sink, item, bound, prep1.request, {"target_ref": bear.ref})
        self.assertEqual(len(comp1.prepend_effects), 1)
        q_effect = comp1.prepend_effects[0]
        self.assertEqual(q_effect["op"], ANGELIC_INTERVENTION_QUALITY_OP)
        self.assertEqual(q_effect["target_ref"], bear.ref)

        q_handler = AngelicInterventionQualityChoiceHandler()
        prep2 = q_handler.prepare(sink, item, q_effect)
        self.assertEqual(prep2.request.choice.legal_values, ANGELIC_PROTECTION_QUALITIES)

        # Illegal quality rejected
        with self.assertRaises(SemanticChoiceError):
            q_handler.complete(sink, item, q_effect, prep2.request, {"protection_quality": "purple"})

        # Choose red -> grants protection from red until EOT + adds +1/+1 counter
        comp2 = q_handler.complete(sink, item, q_effect, prep2.request, {"protection_quality": "red"})
        actor, result = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(result["fizzled"])
        self.assertTrue(result["counter_added"])
        self.assertEqual(bear.counters.get("+1/+1"), 1)
        self.assertTrue(has_protection_from_quality(sink, bear, "red"))
        self.assertFalse(has_protection_from_quality(sink, bear, "blue"))
        self.assertTrue(any(ev.code == ANGELIC_INTERVENTION_EVENT for ev in state.events))

        # Next turn -> protection expires at end of turn
        state.turn_sequence = 4
        self.assertFalse(has_protection_from_quality(sink, bear, "red"))

    def test_angelic_intervention_planeswalker_colorless_and_fizzle_p2_sb_278(self) -> None:
        state = _make_state(turn_sequence=2)
        sink = _FakeSink(state, self.db)
        jace = _add_card(state, "1", "ref-jace", JACE_OID, "Jace Beleren", controller="p1")
        gideon = _add_card(
            state,
            "2",
            "ref-gideon",
            GIDEON_OID,
            "Gideon Blackblade",
            controller="p1",
            annotations={"type_line": "Legendary Planeswalker Creature — Gideon"},
        )

        # Planeswalker (not a creature): gains protection from colorless, NO +1/+1 counter
        intent_pw = AngelicInterventionApplyIntent(
            controller="p1",
            source_ref="ref-angelic-1",
            target_ref=jace.ref,
            protection_quality="colorless",
        )
        _, res_pw = execute_creation_intent(sink, intent_pw)
        self.assertFalse(res_pw["fizzled"])
        self.assertFalse(res_pw["counter_added"])
        self.assertEqual(jace.counters.get("+1/+1", 0), 0)
        self.assertTrue(has_protection_from_quality(sink, jace, "colorless"))

        # Animated planeswalker creature: gains protection AND gets +1/+1 counter
        intent_cpw = AngelicInterventionApplyIntent(
            controller="p1",
            source_ref="ref-angelic-2",
            target_ref=gideon.ref,
            protection_quality="black",
        )
        _, res_cpw = execute_creation_intent(sink, intent_cpw)
        self.assertTrue(res_cpw["counter_added"])
        self.assertEqual(gideon.counters.get("+1/+1"), 1)
        self.assertTrue(has_protection_from_quality(sink, gideon, "black"))

        # Fizzle when target leaves the battlefield before resolution
        jace.zone = "graveyard"
        intent_fizzle = AngelicInterventionApplyIntent(
            controller="p1",
            source_ref="ref-angelic-3",
            target_ref=jace.ref,
            protection_quality="white",
        )
        _, res_fizzle = execute_creation_intent(sink, intent_fizzle)
        self.assertTrue(res_fizzle["fizzled"])
        self.assertFalse(res_fizzle["counter_added"])
        self.assertTrue(any(ev.code == ANGELIC_INTERVENTION_FIZZLE_EVENT for ev in state.events))


if __name__ == "__main__":
    unittest.main()
