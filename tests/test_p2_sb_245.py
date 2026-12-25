"""Tests for P2 Stage B batch ``p2-sb-245`` (bundle ``p2-b6-05``).

Cards:
1. Play with Fire (``5ffc1e77-152b-4a82-8ea8-2c79cc31d5ef``)
2. Stolen Vitality (``bd7454f3-57bc-44f4-bd58-54e883c699fd``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.draw_library_play_stolen_runtime import (
    PLAY_WITH_FIRE_NAME,
    PLAY_WITH_FIRE_OP,
    PLAY_WITH_FIRE_ORACLE_ID,
    PLAY_WITH_FIRE_SCRY_OP,
    SCRY_BOTTOM,
    SCRY_TOP,
    STOLEN_VITALITY_NAME,
    STOLEN_VITALITY_OP,
    STOLEN_VITALITY_ORACLE_ID,
    STOLEN_VITALITY_PUMP_ANNOTATION,
    STOLEN_VITALITY_STATS_KEY,
    PlayWithFireIntent,
    PlayWithFireScryIntent,
    StolenVitalityIntent,
    bind_p2_b6_05_effect,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_05.json"


class _FakeTurn:
    def __init__(self, active_player: str) -> None:
        self.active_player = active_player


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        from quorune.model import Event

        events = self.state.events
        events.append(
            Event(
                event_id=len(events) + 1,
                revision=0,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.current_turn.active_player if self.state.current_turn else "",
                phase="main",
                step="precombat_main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(
    card_db: CardDatabase,
    *,
    active_player: str = "p1",
    turn_sequence: int = 1,
    p1_library: tuple[str, ...] = (),
    battlefield: tuple[tuple[str, str, str, str], ...] = (),
) -> _FakeSink:
    """Create a minimal GameState wrapped in ``_FakeSink``.

    ``battlefield`` entries are ``(object_id, name, controller, type_line)``.
    """
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    p1.life = 40
    p2.life = 40
    p1.zones.setdefault("library", [])
    p2.zones.setdefault("library", [])
    p1.zones.setdefault("battlefield", [])
    p2.zones.setdefault("battlefield", [])

    cards: dict[str, CardInstance] = {}
    for oid in p1_library:
        cards[oid] = CardInstance(
            object_id=oid,
            ref=f"ref_{oid}",
            oracle_id=PLAY_WITH_FIRE_ORACLE_ID,
            printed_name=PLAY_WITH_FIRE_NAME,
            marked_damage=0,
            annotations={"type_line": "Instant"},
            zone="library",
            owner="p1",
            controller="p1",
        )
        p1.zones["library"].append(oid)

    for oid, name, controller, type_line in battlefield:
        cards[oid] = CardInstance(
            object_id=oid,
            ref=f"ref_{oid}",
            oracle_id=STOLEN_VITALITY_ORACLE_ID,
            printed_name=name,
            marked_damage=0,
            annotations={"type_line": type_line},
            zone="battlefield",
            owner=controller,
            controller=controller,
        )
        target_player = p1 if controller == "p1" else p2
        target_player.zones["battlefield"].append(oid)

    state = GameState(
        game_id="test_p2_sb_245",
        config=GameConfig(seed=245),
        players={"p1": p1, "p2": p2},
        turn_order=("p1", "p2"),
        cards=cards,
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=_FakeTurn(active_player),
        last_normal_turn_player=active_player,
    )
    state.turn_sequence = turn_sequence
    return _FakeSink(state, card_db)


def _make_stack_item(op: str, controller: str = "p1", ref: str = "stack_ref_1") -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id="1",
        label=op,
        controller=controller,
        source_object_id=None,
        op=op,
        effect_fields={"controller": controller, "source_ref": ref},
    )


class TestP2Sb245(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_db_match_p2_sb_245(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(handlers.keys()), {PLAY_WITH_FIRE_NAME, STOLEN_VITALITY_NAME})

        for name, expected_oid in (
            (PLAY_WITH_FIRE_NAME, PLAY_WITH_FIRE_ORACLE_ID),
            (STOLEN_VITALITY_NAME, STOLEN_VITALITY_ORACLE_ID),
        ):
            h = handlers[name]
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)
            rec = self.card_db.lookup(name)
            self.assertEqual(rec.oracle_id, expected_oid)
            exact = h["nodes"][0]["match"]["exact_material"]
            self.assertTrue(rec.oracle_text.startswith(exact))
            self.assertNotIn("(", exact)

    def test_registry_and_binding_p2_sb_245(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (PLAY_WITH_FIRE_OP, PLAY_WITH_FIRE_SCRY_OP, STOLEN_VITALITY_OP):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        item = _make_stack_item(PLAY_WITH_FIRE_OP)
        bound = bind_p2_b6_05_effect(None, item, {"op": PLAY_WITH_FIRE_OP})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_ref"], "stack_ref_1")
        self.assertIsNone(bind_p2_b6_05_effect(None, item, {"op": "unrelated_op"}))

    def test_play_with_fire_player_damage_and_scry_bottom_p2_sb_245(self) -> None:
        sink = _make_state(self.card_db, p1_library=("lib_a", "lib_b", "lib_c"))
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(PLAY_WITH_FIRE_OP)
        scry_handler = registry.handler_for_operation(PLAY_WITH_FIRE_SCRY_OP)

        item = _make_stack_item(PLAY_WITH_FIRE_OP)
        effect = {"op": PLAY_WITH_FIRE_OP, "controller": "p1", "source_ref": "pwf_1"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertIn("player:p2", prep.request.choice.legal_values)

        comp = handler.complete(sink, item, effect, prep.request, "player:p2")
        self.assertEqual(len(comp.intents), 1)
        self.assertEqual(len(comp.prepend_effects), 1)
        self.assertEqual(comp.prepend_effects[0]["op"], PLAY_WITH_FIRE_SCRY_OP)

        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["damage_dealt"], 2)
        self.assertTrue(details["scry_triggered"])
        self.assertEqual(sink.state.players["p2"].life, 38)

        scry_effect = dict(comp.prepend_effects[0])
        scry_item = _make_stack_item(PLAY_WITH_FIRE_SCRY_OP, ref="pwf_1")
        scry_prep = scry_handler.prepare(sink, scry_item, scry_effect)
        self.assertEqual(scry_prep.request.choice.legal_values, (SCRY_TOP, SCRY_BOTTOM))

        scry_comp = scry_handler.complete(sink, scry_item, scry_effect, scry_prep.request, SCRY_BOTTOM)
        execute_creation_intent(sink, scry_comp.intents[0])
        self.assertEqual(sink.state.players["p1"].zones["library"], ["lib_c", "lib_a", "lib_b"])

    def test_play_with_fire_scry_top_keeps_order_p2_sb_245(self) -> None:
        sink = _make_state(self.card_db, p1_library=("lib_a", "lib_b"))
        intent = PlayWithFireScryIntent(
            controller="p1",
            source_ref="pwf_2",
            card_ref="ref_lib_b",
            position=SCRY_TOP,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["moved"])
        self.assertEqual(sink.state.players["p1"].zones["library"], ["lib_a", "lib_b"])

    def test_play_with_fire_creature_no_scry_p2_sb_245(self) -> None:
        sink = _make_state(
            self.card_db,
            p1_library=("lib_a",),
            battlefield=(("cr_1", "Goblin", "p2", "Creature — Goblin"),),
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(PLAY_WITH_FIRE_OP)
        item = _make_stack_item(PLAY_WITH_FIRE_OP)
        effect = {"op": PLAY_WITH_FIRE_OP, "controller": "p1", "source_ref": "pwf_3"}
        prep = handler.prepare(sink, item, effect)
        comp = handler.complete(sink, item, effect, prep.request, "ref_cr_1")
        self.assertEqual(comp.prepend_effects, ())

        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(details["damage_dealt"], 2)
        self.assertFalse(details["scry_triggered"])
        self.assertEqual(sink.state.cards["cr_1"].marked_damage, 2)
        self.assertEqual(sink.state.players["p2"].life, 40)

    def test_play_with_fire_empty_library_skips_scry_p2_sb_245(self) -> None:
        sink = _make_state(self.card_db, p1_library=())
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(PLAY_WITH_FIRE_OP)
        item = _make_stack_item(PLAY_WITH_FIRE_OP)
        effect = {"op": PLAY_WITH_FIRE_OP, "controller": "p1", "source_ref": "pwf_4"}
        prep = handler.prepare(sink, item, effect)
        comp = handler.complete(sink, item, effect, prep.request, "player:p2")
        self.assertEqual(comp.prepend_effects, ())
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(sink.state.players["p2"].life, 38)

    def test_play_with_fire_illegal_target_and_fizzle_p2_sb_245(self) -> None:
        sink = _make_state(self.card_db)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(PLAY_WITH_FIRE_OP)
        item = _make_stack_item(PLAY_WITH_FIRE_OP)
        effect = {"op": PLAY_WITH_FIRE_OP, "controller": "p1", "source_ref": "pwf_5"}
        prep = handler.prepare(sink, item, effect)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, effect, prep.request, "nonexistent_ref")

        fizzle_intent = PlayWithFireIntent(
            controller="p1",
            source_ref="pwf_5",
            target_kind="permanent",
            target_id="gone_ref",
        )
        _, details = execute_creation_intent(sink, fizzle_intent)
        self.assertTrue(details["fizzled"])
        self.assertEqual(details["damage_dealt"], 0)

    def test_stolen_vitality_own_turn_grants_trample_p2_sb_245(self) -> None:
        sink = _make_state(
            self.card_db,
            active_player="p1",
            turn_sequence=3,
            battlefield=(("cr_1", "Goblin", "p1", "Creature — Goblin"),),
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(STOLEN_VITALITY_OP)
        item = _make_stack_item(STOLEN_VITALITY_OP, controller="p1", ref="sv_1")
        effect = {"op": STOLEN_VITALITY_OP, "controller": "p1", "source_ref": "sv_1"}

        prep = handler.prepare(sink, item, effect)
        self.assertEqual(prep.request.choice.legal_refs, ("ref_cr_1",))
        comp = handler.complete(sink, item, effect, prep.request, "ref_cr_1")
        _, details = execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(details["power_delta"], 3)
        self.assertEqual(details["toughness_delta"], 1)
        self.assertEqual(details["granted_keyword"], "trample")
        self.assertTrue(details["is_controllers_turn"])

        card = sink.state.cards["cr_1"]
        self.assertIn("trample", card.annotations["granted_keywords"])
        self.assertNotIn("first strike", card.annotations["granted_keywords"])
        self.assertEqual(card.annotations[STOLEN_VITALITY_PUMP_ANNOTATION][0]["power_delta"], 3)
        self.assertEqual(card.annotations[STOLEN_VITALITY_PUMP_ANNOTATION][0]["toughness_delta"], 1)
        self.assertEqual(sink.state.players["p1"].stats[STOLEN_VITALITY_STATS_KEY][0]["granted_keyword"], "trample")

    def test_stolen_vitality_opponent_turn_grants_first_strike_p2_sb_245(self) -> None:
        sink = _make_state(
            self.card_db,
            active_player="p2",
            turn_sequence=4,
            battlefield=(("cr_1", "Goblin", "p1", "Creature — Goblin"),),
        )
        intent = StolenVitalityIntent(
            controller="p1",
            source_ref="sv_2",
            target_ref="ref_cr_1",
        )
        _, details = execute_creation_intent(sink, intent)

        self.assertEqual(details["granted_keyword"], "first strike")
        self.assertFalse(details["is_controllers_turn"])
        card = sink.state.cards["cr_1"]
        self.assertIn("first strike", card.annotations["granted_keywords"])
        self.assertNotIn("trample", card.annotations["granted_keywords"])

    def test_stolen_vitality_no_creatures_and_fizzle_p2_sb_245(self) -> None:
        sink = _make_state(self.card_db, active_player="p1")
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(STOLEN_VITALITY_OP)
        item = _make_stack_item(STOLEN_VITALITY_OP, controller="p1", ref="sv_3")
        prep = handler.prepare(sink, item, {"op": STOLEN_VITALITY_OP, "controller": "p1", "source_ref": "sv_3"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        fizzle = StolenVitalityIntent(controller="p1", source_ref="sv_3", target_ref="missing_ref")
        _, details = execute_creation_intent(sink, fizzle)
        self.assertTrue(details["fizzled"])


if __name__ == "__main__":
    unittest.main()
