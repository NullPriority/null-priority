"""Unit tests for P2 Stage B batch ``p2-sb-216`` (``p2-b5-36``).

Cards covered:
1. Requiting Hex (``eda16b31-33db-4ad2-901a-80fbe6273733``)
2. Magical Hack (``cba229fa-9035-405b-b091-3798898a37ee``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.model import (
    CardInstance,
    Event,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
    TurnHistory,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.mana_casting_requiting_magical_runtime import (
    MAGICAL_HACK_APPLY_OP,
    MAGICAL_HACK_FROM_TYPE_OP,
    MAGICAL_HACK_NAME,
    MAGICAL_HACK_OP,
    MAGICAL_HACK_ORACLE_ID,
    P2_B5_36_INTENT_TYPES,
    P2_B5_36_OPS,
    REQUITING_HEX_ADDITIONAL_COST_OP,
    REQUITING_HEX_NAME,
    REQUITING_HEX_OP,
    REQUITING_HEX_ORACLE_ID,
    MagicalHackIntent,
    RequitingHexAdditionalCostIntent,
    RequitingHexIntent,
    apply_basic_land_type_text_change,
    bind_p2_b5_36_effect,
    legal_blight_creatures,
    legal_magical_hack_targets,
    legal_requiting_hex_targets,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_36.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=0,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(*seats: str, active: str | None = None, turn_sequence: int = 1) -> GameState:
    seat_list = list(seats) if seats else ["p1", "p2"]
    active_seat = active or seat_list[0]
    players = {}
    for seat in seat_list:
        p = PlayerState(seat=seat, name=seat, in_game=True, life=40)
        p.zones = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
        }
        players[seat] = p
    return GameState(
        game_id="test_p2_sb_216",
        config=GameConfig(seed=216),
        players=players,
        cards={},
        deck_names={seat: f"{seat}-deck" for seat in seat_list},
        commander_oracle_ids={seat: [] for seat in seat_list},
        turn_order=list(seat_list),
        current_turn=None,
        last_normal_turn_player=None,
        active_player=active_seat,
        priority_player=active_seat,
        phase="main",
        step="precombat_main",
        turn_sequence=turn_sequence,
        stack=[],
        events=[],
        annotations=[],
        turn_history=TurnHistory(schema_version=1),
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Bear",
    mana_value: float = 2.0,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann = dict(annotations or {})
    ann.setdefault("type_line", type_line)
    ann.setdefault("mana_value", mana_value)
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    zone_owner = ctrl if zone == "battlefield" else owner
    state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2Sb216(unittest.TestCase):
    def test_wire_spec_and_db_oracle_ids_p2_sb_216(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(REQUITING_HEX_NAME, by_name)
        self.assertIn(MAGICAL_HACK_NAME, by_name)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertNotIn("(", node["match"]["exact_material"])
                self.assertNotIn(")", node["match"]["exact_material"])

        db = CardDatabase(resolve_pinned_card_db())
        self.assertEqual(db.lookup(REQUITING_HEX_NAME).oracle_id, REQUITING_HEX_ORACLE_ID)
        self.assertEqual(db.lookup(MAGICAL_HACK_NAME).oracle_id, MAGICAL_HACK_ORACLE_ID)

    def test_registry_and_intent_types_registered_p2_sb_216(self) -> None:
        registry = default_semantic_choice_registry()
        for op in P2_B5_36_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))
        for intent_cls in P2_B5_36_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_requiting_hex_blight_paid_destroys_and_gains_life_p2_sb_216(self) -> None:
        state = _make_state("p1", "p2")
        sink = _FakeSink(state)
        hex_card = _add_card(
            state,
            object_id="100",
            ref="obj_hex",
            oracle_id=REQUITING_HEX_ORACLE_ID,
            printed_name=REQUITING_HEX_NAME,
            owner="p1",
            zone="stack",
            type_line="Instant",
            mana_value=1.0,
        )
        own_creature = _add_card(
            state,
            object_id="101",
            ref="obj_own_bear",
            oracle_id="00000000-0000-0000-0000-000000000001",
            printed_name="Grizzly Bears",
            owner="p1",
            type_line="Creature — Bear",
            mana_value=2.0,
        )
        opp_small = _add_card(
            state,
            object_id="102",
            ref="obj_opp_bear",
            oracle_id="00000000-0000-0000-0000-000000000002",
            printed_name="Runebear",
            owner="p2",
            type_line="Creature — Bear",
            mana_value=2.0,
        )
        opp_big = _add_card(
            state,
            object_id="103",
            ref="obj_opp_giant",
            oracle_id="00000000-0000-0000-0000-000000000003",
            printed_name="Hill Giant",
            owner="p2",
            type_line="Creature — Giant",
            mana_value=4.0,
        )

        self.assertEqual(legal_blight_creatures(state, "p1"), ("obj_own_bear",))
        self.assertEqual(legal_requiting_hex_targets(state), ("obj_opp_bear", "obj_own_bear"))
        self.assertNotIn(opp_big.ref, legal_requiting_hex_targets(state))

        registry = default_semantic_choice_registry()
        cost_handler = registry.handler_for_operation(REQUITING_HEX_ADDITIONAL_COST_OP)
        cost_effect = {
            "op": REQUITING_HEX_ADDITIONAL_COST_OP,
            "p2_b5_36_version": 1,
            "_actor": "p1",
            "_source_ref": hex_card.ref,
            "amount": 1,
        }
        cost_prep = cost_handler.prepare(cost_effect, state)
        self.assertIsNotNone(cost_prep.request)
        cost_done = cost_handler.complete(cost_prep.continuation_effect, {"blight_ref": own_creature.ref}, state)
        self.assertEqual(len(cost_done.intents), 1)
        execute_creation_intent(sink, cost_done.intents[0])
        self.assertEqual(own_creature.counters.get("-1/-1"), 1)

        with self.assertRaises(SemanticChoiceError):
            cost_handler.complete(cost_prep.continuation_effect, {"blight_ref": opp_small.ref}, state)

        res_handler = registry.handler_for_operation(REQUITING_HEX_OP)
        res_effect = {
            "op": REQUITING_HEX_OP,
            "p2_b5_36_version": 1,
            "_actor": "p1",
            "_source_ref": hex_card.ref,
            "max_mana_value": 2,
            "life_gain": 2,
        }
        res_prep = res_handler.prepare(res_effect, state)
        self.assertIsNotNone(res_prep.request)
        with self.assertRaises(SemanticChoiceError):
            res_handler.complete(res_prep.continuation_effect, {"target_ref": opp_big.ref}, state)

        res_done = res_handler.complete(res_prep.continuation_effect, {"target_ref": opp_small.ref}, state)
        execute_creation_intent(sink, res_done.intents[0])
        self.assertEqual(opp_small.zone, "graveyard")
        self.assertIn(opp_small.object_id, state.players["p2"].zones["graveyard"])
        self.assertEqual(state.players["p1"].life, 42)

    def test_requiting_hex_declined_blight_no_life_gain_p2_sb_216(self) -> None:
        state = _make_state("p1", "p2")
        sink = _FakeSink(state)
        opp_small = _add_card(
            state,
            object_id="202",
            ref="obj_opp_mv1",
            oracle_id="00000000-0000-0000-0000-000000000004",
            printed_name="Savannah Lions",
            owner="p2",
            type_line="Creature — Cat",
            mana_value=1.0,
        )
        registry = default_semantic_choice_registry()
        cost_handler = registry.handler_for_operation(REQUITING_HEX_ADDITIONAL_COST_OP)
        cost_prep = cost_handler.prepare(
            {
                "op": REQUITING_HEX_ADDITIONAL_COST_OP,
                "p2_b5_36_version": 1,
                "_actor": "p1",
                "_source_ref": "obj_hex_2",
            },
            state,
        )
        self.assertIsNone(cost_prep.request)
        self.assertIsNotNone(cost_prep.auto_continue)
        execute_creation_intent(sink, cost_prep.preparation_intents[0])

        res_intent = RequitingHexIntent(
            actor="p1",
            source_ref="obj_hex_2",
            target_ref=opp_small.ref,
            additional_cost_paid=False,
            life_gain=2,
            turn_sequence=1,
        )
        execute_creation_intent(sink, res_intent)
        self.assertEqual(opp_small.zone, "graveyard")
        self.assertEqual(state.players["p1"].life, 40)

    def test_requiting_hex_indestructible_still_gains_life_p2_sb_216(self) -> None:
        state = _make_state("p1", "p2")
        sink = _FakeSink(state)
        indestructible_card = _add_card(
            state,
            object_id="203",
            ref="obj_indestructible",
            oracle_id="00000000-0000-0000-0000-000000000005",
            printed_name="Darksteel Myr",
            owner="p2",
            type_line="Artifact Creature — Myr",
            mana_value=2.0,
            annotations={"indestructible": True},
        )
        intent = RequitingHexIntent(
            actor="p1",
            source_ref="obj_hex_3",
            target_ref=indestructible_card.ref,
            additional_cost_paid=True,
            life_gain=2,
            turn_sequence=1,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["destroyed"])
        self.assertEqual(indestructible_card.zone, "battlefield")
        self.assertEqual(state.players["p1"].life, 42)

    def test_apply_basic_land_type_text_change_p2_sb_216(self) -> None:
        self.assertEqual(
            apply_basic_land_type_text_change("Swampwalk", "swamp", "plains"),
            "Plainswalk",
        )
        self.assertEqual(
            apply_basic_land_type_text_change("swampwalk and Swamps and a Swamp", "swamp", "plains"),
            "plainswalk and Plains and a Plains",
        )
        self.assertEqual(
            apply_basic_land_type_text_change("Plains and plains", "plains", "island"),
            "Island and island",
        )
        with self.assertRaises(ValueError):
            apply_basic_land_type_text_change("Desertwalk", "desert", "plains")

    def test_magical_hack_three_step_flow_permanent_and_spell_p2_sb_216(self) -> None:
        state = _make_state("p1", "p2")
        sink = _FakeSink(state)
        perm = _add_card(
            state,
            object_id="301",
            ref="obj_perm",
            oracle_id="00000000-0000-0000-0000-000000000006",
            printed_name="Bog Wraith",
            owner="p2",
            type_line="Creature — Wraith",
            mana_value=4.0,
        )
        spell_card = _add_card(
            state,
            object_id="302",
            ref="obj_spell_card",
            oracle_id="00000000-0000-0000-0000-000000000007",
            printed_name="Karma",
            owner="p1",
            zone="stack",
            type_line="Enchantment",
            mana_value=4.0,
        )
        stack_item = StackItem(
            ref="stack_karma",
            stack_id="1",
            label="Karma",
            kind="spell",
            controller="p1",
            source_object_id=spell_card.object_id,
            card_object_id=spell_card.object_id,
            context={},
        )
        state.stack.append(stack_item)

        self.assertEqual(legal_magical_hack_targets(state), ("obj_perm", "stack_karma"))

        registry = default_semantic_choice_registry()
        h_target = registry.handler_for_operation(MAGICAL_HACK_OP)
        h_from = registry.handler_for_operation(MAGICAL_HACK_FROM_TYPE_OP)
        h_apply = registry.handler_for_operation(MAGICAL_HACK_APPLY_OP)

        # Target permanent via 3-step flow
        p1 = h_target.prepare(
            {"op": MAGICAL_HACK_OP, "p2_b5_36_version": 1, "_actor": "p1", "_source_ref": "obj_mh"},
            state,
        )
        c1 = h_target.complete(p1.continuation_effect, {"target_ref": perm.ref}, state)
        self.assertEqual(len(c1.prepend_effects), 1)
        p2 = h_from.prepare(c1.prepend_effects[0], state)
        c2 = h_from.complete(p2.continuation_effect, {"from_land_type": "swamp"}, state)
        self.assertEqual(len(c2.prepend_effects), 1)
        p3 = h_apply.prepare(c2.prepend_effects[0], state)
        with self.assertRaises(SemanticChoiceError):
            h_apply.complete(p3.continuation_effect, {"to_land_type": "waste"}, state)
        c3 = h_apply.complete(p3.continuation_effect, {"to_land_type": "plains"}, state)
        self.assertEqual(len(c3.intents), 1)
        execute_creation_intent(sink, c3.intents[0])
        self.assertEqual(perm.annotations["text_changes"][0]["from_land_type"], "swamp")
        self.assertEqual(perm.annotations["text_changes"][0]["to_land_type"], "plains")
        self.assertEqual(perm.annotations["text_changes"][0]["duration"], "indefinite")

        # Target spell on the stack and verify propagation to underlying card
        spell_intent = MagicalHackIntent(
            actor="p1",
            source_ref="obj_mh_2",
            target_ref=stack_item.ref,
            from_land_type="swamp",
            to_land_type="island",
            turn_sequence=1,
        )
        _, details = execute_creation_intent(sink, spell_intent)
        self.assertTrue(details["applied"])
        self.assertEqual(details["target_kind"], "spell")
        self.assertEqual(stack_item.context["text_changes"][0]["to_land_type"], "island")
        self.assertEqual(spell_card.annotations["text_changes"][0]["to_land_type"], "island")

    def test_binder_propagates_context_p2_sb_216(self) -> None:
        state = _make_state("p1", "p2")
        hex_card = _add_card(
            state,
            object_id="401",
            ref="obj_hex_bind",
            oracle_id=REQUITING_HEX_ORACLE_ID,
            printed_name=REQUITING_HEX_NAME,
            owner="p1",
            zone="stack",
            type_line="Instant",
            mana_value=1.0,
        )
        item = StackItem(
            ref="stack_hex_bind",
            stack_id="2",
            label=REQUITING_HEX_NAME,
            kind="spell",
            controller="p1",
            source_object_id=hex_card.object_id,
            context={"target_ref": "obj_x", "additional_cost_paid": True},
        )
        bound = bind_p2_b5_36_effect(
            state,
            item,
            {"op": REQUITING_HEX_OP, "p2_b5_36_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], hex_card.ref)
        self.assertEqual(bound["target_ref"], "obj_x")
        self.assertTrue(bound["additional_cost_paid"])


if __name__ == "__main__":
    unittest.main()
