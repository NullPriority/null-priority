"""Focused tests for P2 Stage B batch ``p2-sb-293`` (``p2-b6-53``).

Cards:
1. Spark of Creativity
2. Tragic Lesson
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, ScalarChoice, SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.bounce_exile_04_runtime import (
    SPARK_CAPABILITY,
    SPARK_DECISION_OP,
    SPARK_MODE_DEAL_DAMAGE,
    SPARK_MODE_PLAY_UNTIL_EOT,
    SPARK_OP,
    SPARK_PLAY_PERMISSIONS_KEY,
    TRAGIC_ACTION_DISCARD,
    TRAGIC_ACTION_RETURN_LAND,
    TRAGIC_CAPABILITY,
    TRAGIC_CHOOSE_OP,
    TRAGIC_DISCARD_OP,
    TRAGIC_DRAW_OP,
    TRAGIC_RETURN_LAND_OP,
    P2_B6_53_OPS,
    SparkOfCreativityExileIntent,
    spark_play_permissions_for,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_53.json"

_SPARK_OID = "22504fd0-0353-4ef0-baf4-4b7be28d1a66"
_TRAGIC_OID = "516d1ac4-e831-44b6-8266-131dde7fe802"


def _make_state(card_db: CardDatabase) -> tuple[SimpleNamespace, GameState]:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    players = {"p1": p1, "p2": p2}
    state = GameState(
        game_id="test_p2_sb_293",
        config=GameConfig(seed=42),
        players=players,
        turn_order=("p1", "p2"),
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )
    host = SimpleNamespace(state=state, card_db=card_db)
    return host, state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str,
    annotations: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=controller,
    )
    state.cards[object_id] = card
    zone_owner = controller if zone == "battlefield" else owner
    state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    source_object_id: str,
    effects: list[dict],
) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=stack_id,
        label=label,
        controller=controller,
        source_object_id=source_object_id,
        effects=effects,
    )


class TestP2Sb293(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registrations_p2_sb_293(self) -> None:
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(
            set(by_name.keys()),
            {"Spark of Creativity", "Tragic Lesson"},
        )
        for name, oid in (
            ("Spark of Creativity", _SPARK_OID),
            ("Tragic Lesson", _TRAGIC_OID),
        ):
            handler = by_name[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            rec = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            self.assertEqual(
                handler["nodes"][0]["match"]["exact_material"],
                rec.oracle_text,
            )

        registry = default_semantic_choice_registry()
        for op in P2_B6_53_OPS:
            self.assertIn(op, registry.operations)
            ch = registry.handler_for_operation(op)
            self.assertEqual(ch.schema_version, 1)
            self.assertTrue(ch.capability)
            self.assertTrue(ch.capability_dependencies)
            self.assertTrue(ch.rule_references)

        host, _ = _make_state(self.card_db)
        item = _make_stack_item(
            stack_id="s1",
            ref="stack_1",
            label="Spark of Creativity",
            controller="p1",
            source_object_id="obj_spark",
            effects=[],
        )
        for op in P2_B6_53_OPS:
            bound_item, bound = _bind_original_occurrence_result(
                host,
                item,
                {"op": op, "p2_b6_53_version": 1, "player": "$controller"},
            )
            self.assertIs(bound_item, item)
            self.assertEqual(bound["controller"], "p1")
            self.assertEqual(bound["source_ref"], "stack_1")

    def test_spark_of_creativity_deal_damage_p2_sb_293(self) -> None:
        host, state = _make_state(self.card_db)
        target = _add_card(
            state,
            object_id="c1",
            ref="creature_1",
            oracle_id=_SPARK_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Creature — Bear"},
        )
        top_card = _add_card(
            state,
            object_id="lib1",
            ref="lib_top_1",
            oracle_id=_TRAGIC_OID,
            printed_name="Tragic Lesson",
            zone="library",
            owner="p1",
            controller="p1",
            annotations={"mana_value": 3, "type_line": "Instant"},
        )
        registry = default_semantic_choice_registry()
        item = _make_stack_item(
            stack_id="s_spark_dmg",
            ref="stack_spark_dmg",
            label="Spark of Creativity",
            controller="p1",
            source_object_id="obj_spark_dmg",
            effects=[],
        )
        h1 = registry.handler_for_operation(SPARK_OP)
        effect1 = {"op": SPARK_OP, "controller": "p1", "source_ref": "stack_spark_dmg"}
        prep1 = h1.prepare(host, item, effect1)
        self.assertIsNotNone(prep1.request)
        self.assertIsInstance(prep1.request.choice, ObjectChoice)
        comp1 = h1.complete(host, item, prep1.continuation_effect, prep1.request, "creature_1")
        self.assertEqual(len(comp1.intents), 1)
        self.assertEqual(len(comp1.prepend_effects), 1)
        self.assertEqual(comp1.prepend_effects[0]["op"], SPARK_DECISION_OP)

        _, exile_details = execute_creation_intent(host, comp1.intents[0])
        self.assertFalse(exile_details["fizzled"])
        self.assertEqual(exile_details["exiled_ref"], "lib_top_1")
        self.assertEqual(exile_details["mana_value"], 3)
        self.assertEqual(top_card.zone, "exile")

        h2 = registry.handler_for_operation(SPARK_DECISION_OP)
        prep2 = h2.prepare(host, item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        self.assertIsInstance(prep2.request.choice, ScalarChoice)
        comp2 = h2.complete(
            host,
            item,
            prep2.continuation_effect,
            prep2.request,
            SPARK_MODE_DEAL_DAMAGE,
        )
        _, resolve_details = execute_creation_intent(host, comp2.intents[0])
        self.assertEqual(resolve_details["damage_dealt"], 3)
        self.assertFalse(resolve_details["play_permission_granted"])
        self.assertEqual(target.marked_damage, 3)
        self.assertEqual(spark_play_permissions_for(host, "p1"), ())

    def test_spark_of_creativity_play_until_eot_p2_sb_293(self) -> None:
        host, state = _make_state(self.card_db)
        target = _add_card(
            state,
            object_id="c2",
            ref="creature_2",
            oracle_id=_SPARK_OID,
            printed_name="Hill Giant",
            zone="battlefield",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Creature — Giant"},
        )
        top_card = _add_card(
            state,
            object_id="lib2",
            ref="lib_top_2",
            oracle_id=_TRAGIC_OID,
            printed_name="Tragic Lesson",
            zone="library",
            owner="p1",
            controller="p1",
            annotations={"mana_value": 3, "type_line": "Instant"},
        )
        registry = default_semantic_choice_registry()
        item = _make_stack_item(
            stack_id="s_spark_play",
            ref="stack_spark_play",
            label="Spark of Creativity",
            controller="p1",
            source_object_id="obj_spark_play",
            effects=[],
        )
        h1 = registry.handler_for_operation(SPARK_OP)
        prep1 = h1.prepare(
            host, item, {"op": SPARK_OP, "controller": "p1", "source_ref": "stack_spark_play"}
        )
        comp1 = h1.complete(host, item, prep1.continuation_effect, prep1.request, "creature_2")
        execute_creation_intent(host, comp1.intents[0])

        h2 = registry.handler_for_operation(SPARK_DECISION_OP)
        prep2 = h2.prepare(host, item, comp1.prepend_effects[0])
        comp2 = h2.complete(
            host,
            item,
            prep2.continuation_effect,
            prep2.request,
            SPARK_MODE_PLAY_UNTIL_EOT,
        )
        _, resolve_details = execute_creation_intent(host, comp2.intents[0])
        self.assertEqual(resolve_details["damage_dealt"], 0)
        self.assertTrue(resolve_details["play_permission_granted"])
        self.assertEqual(target.marked_damage, 0)
        self.assertTrue(top_card.annotations.get("playable_until_eot"))
        self.assertIn("p1", top_card.annotations.get("playable_by", []))
        perms = spark_play_permissions_for(host, "p1")
        self.assertEqual(len(perms), 1)
        self.assertEqual(perms[0]["ref"], "lib_top_2")
        self.assertEqual(len(state.players["p1"].stats[SPARK_PLAY_PERMISSIONS_KEY]), 1)

    def test_spark_of_creativity_edge_cases_p2_sb_293(self) -> None:
        host, state = _make_state(self.card_db)
        registry = default_semantic_choice_registry()
        item = _make_stack_item(
            stack_id="s_spark_edge",
            ref="stack_spark_edge",
            label="Spark of Creativity",
            controller="p1",
            source_object_id="obj_spark_edge",
            effects=[],
        )
        h1 = registry.handler_for_operation(SPARK_OP)
        # No creatures on battlefield -> AutoContinue
        prep_empty = h1.prepare(
            host, item, {"op": SPARK_OP, "controller": "p1", "source_ref": "stack_spark_edge"}
        )
        self.assertIsNone(prep_empty.request)
        self.assertEqual(prep_empty.auto_continue.reason, "no_legal_creatures")

        # Target leaves battlefield before exile -> fizzles without exiling top card
        top_card = _add_card(
            state,
            object_id="lib_keep",
            ref="lib_keep_ref",
            oracle_id=_TRAGIC_OID,
            printed_name="Tragic Lesson",
            zone="library",
            owner="p1",
            controller="p1",
            annotations={"mana_value": 3, "type_line": "Instant"},
        )
        _, fizzle_details = execute_creation_intent(
            host,
            SparkOfCreativityExileIntent(
                controller="p1",
                source_ref="stack_spark_edge",
                target_ref="missing_creature",
            ),
        )
        self.assertTrue(fizzle_details["fizzled"])
        self.assertEqual(top_card.zone, "library")

        h2 = registry.handler_for_operation(SPARK_DECISION_OP)
        prep_fizzle = h2.prepare(
            host,
            item,
            {
                "op": SPARK_DECISION_OP,
                "controller": "p1",
                "source_ref": "stack_spark_edge",
                "target_ref": "missing_creature",
            },
        )
        self.assertIsNone(prep_fizzle.request)
        self.assertEqual(prep_fizzle.auto_continue.reason, "no_exiled_card")

        # Reject illegal choice value
        _add_card(
            state,
            object_id="c3",
            ref="creature_3",
            oracle_id=_SPARK_OID,
            printed_name="Goblin",
            zone="battlefield",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Creature — Goblin"},
        )
        prep_valid = h1.prepare(
            host, item, {"op": SPARK_OP, "controller": "p1", "source_ref": "stack_spark_edge"}
        )
        with self.assertRaises(SemanticChoiceError):
            h1.complete(host, item, prep_valid.continuation_effect, prep_valid.request, "illegal_ref")

    def test_tragic_lesson_draw_and_return_stolen_land_to_owner_p2_sb_293(self) -> None:
        host, state = _make_state(self.card_db)
        _add_card(
            state,
            object_id="l1",
            ref="lib_card_1",
            oracle_id=_SPARK_OID,
            printed_name="Spark of Creativity",
            zone="library",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Sorcery"},
        )
        _add_card(
            state,
            object_id="l2",
            ref="lib_card_2",
            oracle_id=_TRAGIC_OID,
            printed_name="Tragic Lesson",
            zone="library",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Instant"},
        )
        # Land owned by p2, controlled by p1 (CR 400.3: returns to p2's hand!)
        stolen_land = _add_card(
            state,
            object_id="land_p2",
            ref="stolen_island",
            oracle_id=_TRAGIC_OID,
            printed_name="Island",
            zone="battlefield",
            owner="p2",
            controller="p1",
            annotations={"type_line": "Basic Land — Island"},
        )
        registry = default_semantic_choice_registry()
        item = _make_stack_item(
            stack_id="s_tragic_ret",
            ref="stack_tragic_ret",
            label="Tragic Lesson",
            controller="p1",
            source_object_id="obj_tragic_ret",
            effects=[],
        )
        h_draw = registry.handler_for_operation(TRAGIC_DRAW_OP)
        prep_draw = h_draw.prepare(
            host, item, {"op": TRAGIC_DRAW_OP, "controller": "p1", "source_ref": "stack_tragic_ret"}
        )
        self.assertIsNone(prep_draw.request)
        self.assertEqual(len(prep_draw.preparation_intents), 1)
        _, draw_details = execute_creation_intent(host, prep_draw.preparation_intents[0])
        self.assertEqual(draw_details["drawn_count"], 2)
        self.assertEqual(len(state.players["p1"].zones["hand"]), 2)

        h_choose = registry.handler_for_operation(TRAGIC_CHOOSE_OP)
        prep_choose = h_choose.prepare(
            host, item, {"op": TRAGIC_CHOOSE_OP, "controller": "p1", "source_ref": "stack_tragic_ret"}
        )
        self.assertIsInstance(prep_choose.request.choice, ScalarChoice)
        comp_choose = h_choose.complete(
            host,
            item,
            prep_choose.continuation_effect,
            prep_choose.request,
            TRAGIC_ACTION_RETURN_LAND,
        )
        self.assertEqual(comp_choose.prepend_effects[0]["op"], TRAGIC_RETURN_LAND_OP)

        h_ret = registry.handler_for_operation(TRAGIC_RETURN_LAND_OP)
        prep_ret = h_ret.prepare(host, item, comp_choose.prepend_effects[0])
        self.assertEqual(prep_ret.request.choice.legal_refs, ("stolen_island",))
        comp_ret = h_ret.complete(
            host, item, prep_ret.continuation_effect, prep_ret.request, "stolen_island"
        )
        _, ret_details = execute_creation_intent(host, comp_ret.intents[0])
        self.assertTrue(ret_details["returned"])
        self.assertEqual(ret_details["owner"], "p2")
        self.assertEqual(stolen_land.zone, "hand")
        self.assertEqual(stolen_land.controller, "p2")
        self.assertIn("land_p2", state.players["p2"].zones["hand"])
        self.assertNotIn("land_p2", state.players["p1"].zones["hand"])
        self.assertEqual(len(state.players["p1"].zones["hand"]), 2)
        self.assertEqual(state.players["p1"].zones.get("graveyard", []), [])

    def test_tragic_lesson_discard_and_forced_discard_no_lands_p2_sb_293(self) -> None:
        host, state = _make_state(self.card_db)
        _add_card(
            state,
            object_id="h1",
            ref="hand_card_1",
            oracle_id=_SPARK_OID,
            printed_name="Spark of Creativity",
            zone="hand",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Sorcery"},
        )
        _add_card(
            state,
            object_id="h2",
            ref="hand_card_2",
            oracle_id=_TRAGIC_OID,
            printed_name="Tragic Lesson",
            zone="hand",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Instant"},
        )
        registry = default_semantic_choice_registry()
        item = _make_stack_item(
            stack_id="s_tragic_disc",
            ref="stack_tragic_disc",
            label="Tragic Lesson",
            controller="p1",
            source_object_id="obj_tragic_disc",
            effects=[],
        )
        h_choose = registry.handler_for_operation(TRAGIC_CHOOSE_OP)
        # No lands controlled -> directly prompts ObjectChoice for card to discard
        prep_forced = h_choose.prepare(
            host, item, {"op": TRAGIC_CHOOSE_OP, "controller": "p1", "source_ref": "stack_tragic_disc"}
        )
        self.assertIsInstance(prep_forced.request.choice, ObjectChoice)
        self.assertEqual(prep_forced.request.choice.legal_refs, ("hand_card_1", "hand_card_2"))
        comp_forced = h_choose.complete(
            host, item, prep_forced.continuation_effect, prep_forced.request, "hand_card_1"
        )
        _, disc_details = execute_creation_intent(host, comp_forced.intents[0])
        self.assertTrue(disc_details["discarded"])
        self.assertEqual(state.cards["h1"].zone, "graveyard")
        self.assertIn("h1", state.players["p1"].zones["graveyard"])

        # With a land controlled, choosing "discard" prepends TRAGIC_DISCARD_OP
        _add_card(
            state,
            object_id="own_land",
            ref="own_island",
            oracle_id=_TRAGIC_OID,
            printed_name="Island",
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Basic Land — Island"},
        )
        prep_choice = h_choose.prepare(
            host, item, {"op": TRAGIC_CHOOSE_OP, "controller": "p1", "source_ref": "stack_tragic_disc"}
        )
        self.assertIsInstance(prep_choice.request.choice, ScalarChoice)
        comp_choice = h_choose.complete(
            host,
            item,
            prep_choice.continuation_effect,
            prep_choice.request,
            TRAGIC_ACTION_DISCARD,
        )
        self.assertEqual(comp_choice.prepend_effects[0]["op"], TRAGIC_DISCARD_OP)
        h_disc = registry.handler_for_operation(TRAGIC_DISCARD_OP)
        prep_disc = h_disc.prepare(host, item, comp_choice.prepend_effects[0])
        comp_disc = h_disc.complete(
            host, item, prep_disc.continuation_effect, prep_disc.request, "hand_card_2"
        )
        _, disc2 = execute_creation_intent(host, comp_disc.intents[0])
        self.assertTrue(disc2["discarded"])
        self.assertEqual(state.cards["h2"].zone, "graveyard")
        self.assertEqual(state.players["p1"].zones["hand"], [])


if __name__ == "__main__":
    unittest.main()
