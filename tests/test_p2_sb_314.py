"""Unit tests for P2 Stage B batch ``p2-sb-314`` (``p2-b7-14``):
1. Prismari Apprentice
2. Resolute Strike
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_static_control_15_runtime import (
    PRISMARI_APPRENTICE_CAPABILITY,
    PRISMARI_APPRENTICE_EVENT,
    PRISMARI_APPRENTICE_OP,
    PRISMARI_APPRENTICE_STATS_KEY,
    RESOLUTE_STRIKE_CAPABILITY,
    RESOLUTE_STRIKE_EVENT,
    RESOLUTE_STRIKE_OP,
    RESOLUTE_STRIKE_STATS_KEY,
    PrismariApprenticeMagecraftIntent,
    ResoluteStrikeIntent,
    attach_equipment_to_creature,
    controlled_equipment_refs,
    is_cant_be_blocked_this_turn,
    prismari_apprentice_should_trigger,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

PRISMARI_APPRENTICE_OID = "0d60ffba-9904-442e-8d4a-a6b1b50a38eb"
RESOLUTE_STRIKE_OID = "563e9574-3f60-4558-88cb-aaf97caa7515"
WARRIOR_OID = "0013f005-2b49-48a4-8a74-9bbdadc88c9f"
BEAR_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
EQUIP_OID = "00573e77-8ff6-4acb-8683-8827d965288f"
SORCERY5_OID = "00078ea3-0462-4a6e-b7b1-25fea012b2b7"

SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_14.json"
)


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


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2"),
    active_player: str = "p1",
    seed: int = 42,
) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    state = GameState(
        game_id="test-p2-sb-314",
        config=GameConfig(seed=seed),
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


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str,
    effects: list[dict],
    context_extra: dict | None = None,
) -> StackItem:
    ctx: dict = {"effects": effects}
    if context_extra:
        ctx.update(context_extra)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        context=ctx,
    )


class TestP2Sb314(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_matches_db_oracle_text_p2_sb_314(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(handlers.keys()), {"Prismari Apprentice", "Resolute Strike"})

        for name, oid in (
            ("Prismari Apprentice", PRISMARI_APPRENTICE_OID),
            ("Resolute Strike", RESOLUTE_STRIKE_OID),
        ):
            rec = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            handler = handlers[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            self.assertEqual(handler["expected_node_count"], 1)
            self.assertEqual(
                handler["nodes"][0]["match"]["exact_material"],
                rec.oracle_text,
            )

    def test_registry_and_handler_metadata_p2_sb_314(self) -> None:
        registry = default_semantic_choice_registry()

        h_prismari = registry.handler_for_operation(PRISMARI_APPRENTICE_OP)
        self.assertIsNotNone(h_prismari)
        self.assertEqual(h_prismari.operation, PRISMARI_APPRENTICE_OP)
        self.assertEqual(h_prismari.capability, PRISMARI_APPRENTICE_CAPABILITY)
        self.assertEqual(h_prismari.schema_version, 1)
        self.assertTrue(h_prismari.capability_dependencies)
        self.assertTrue(h_prismari.rule_references)

        h_strike = registry.handler_for_operation(RESOLUTE_STRIKE_OP)
        self.assertIsNotNone(h_strike)
        self.assertEqual(h_strike.operation, RESOLUTE_STRIKE_OP)
        self.assertEqual(h_strike.capability, RESOLUTE_STRIKE_CAPABILITY)
        self.assertEqual(h_strike.schema_version, 1)
        self.assertTrue(h_strike.capability_dependencies)
        self.assertTrue(h_strike.rule_references)

    def test_prismari_apprentice_trigger_filter_p2_sb_314(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        _add_card(
            state,
            object_id="10",
            ref="obj_sorcery5",
            oracle_id=SORCERY5_OID,
            printed_name="Kavaron Consumed",
            zone="stack",
            owner="p1",
        )
        _add_card(
            state,
            object_id="11",
            ref="obj_bear",
            oracle_id=BEAR_OID,
            printed_name="Grizzly Bears",
            zone="stack",
            owner="p1",
        )

        self.assertTrue(
            prismari_apprentice_should_trigger(
                sink, "p1", spell_ref="obj_sorcery5", is_copy=False
            )
        )
        self.assertTrue(
            prismari_apprentice_should_trigger(
                sink, "p1", spell_controller="p1", spell_types=("instant",), is_copy=True
            )
        )
        self.assertFalse(
            prismari_apprentice_should_trigger(
                sink, "p1", spell_controller="p2", spell_types=("instant",)
            )
        )
        self.assertFalse(
            prismari_apprentice_should_trigger(
                sink, "p1", spell_ref="obj_bear"
            )
        )

    def test_prismari_apprentice_mv_under_5_unblockable_only_p2_sb_314(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        apprentice = _add_card(
            state,
            object_id="1",
            ref="obj_prismari",
            oracle_id=PRISMARI_APPRENTICE_OID,
            printed_name="Prismari Apprentice",
            zone="battlefield",
            owner="p1",
        )
        spell = _add_card(
            state,
            object_id="2",
            ref="obj_strike",
            oracle_id=RESOLUTE_STRIKE_OID,
            printed_name="Resolute Strike",
            zone="stack",
            owner="p1",
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(PRISMARI_APPRENTICE_OP)
        item = _make_stack_item(
            stack_id="1",
            ref="stk_prismari_1",
            label="Prismari Apprentice trigger",
            kind="triggered_ability",
            controller="p1",
            source_object_id=apprentice.object_id,
            effects=[{"op": PRISMARI_APPRENTICE_OP}],
            context_extra={"spell_ref": spell.ref},
        )
        effect = {
            "op": PRISMARI_APPRENTICE_OP,
            "controller": "p1",
            "source_ref": apprentice.ref,
            "spell_ref": spell.ref,
        }

        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)

        execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertTrue(is_cant_be_blocked_this_turn(apprentice, 1))
        self.assertFalse(is_cant_be_blocked_this_turn(apprentice, 2))
        self.assertEqual(apprentice.counters.get("+1/+1", 0), 0)
        self.assertEqual(state.events[-1].code, PRISMARI_APPRENTICE_EVENT)
        self.assertEqual(
            state.players["p1"].stats[PRISMARI_APPRENTICE_STATS_KEY][-1]["reason"],
            "unblockable_only",
        )

    def test_prismari_apprentice_mv_5_plus_copy_adds_counter_p2_sb_314(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        apprentice = _add_card(
            state,
            object_id="1",
            ref="obj_prismari",
            oracle_id=PRISMARI_APPRENTICE_OID,
            printed_name="Prismari Apprentice",
            zone="battlefield",
            owner="p1",
        )
        sorcery = _add_card(
            state,
            object_id="2",
            ref="obj_sorcery5",
            oracle_id=SORCERY5_OID,
            printed_name="Kavaron Consumed",
            zone="stack",
            owner="p1",
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(PRISMARI_APPRENTICE_OP)
        item = _make_stack_item(
            stack_id="2",
            ref="stk_prismari_2",
            label="Prismari Apprentice trigger",
            kind="triggered_ability",
            controller="p1",
            source_object_id=apprentice.object_id,
            effects=[{"op": PRISMARI_APPRENTICE_OP}],
            context_extra={"spell_ref": sorcery.ref, "is_copy": True},
        )
        effect = {
            "op": PRISMARI_APPRENTICE_OP,
            "controller": "p1",
            "source_ref": apprentice.ref,
            "spell_ref": sorcery.ref,
            "is_copy": True,
        }

        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        self.assertEqual(prep.preparation_intents[0].spell_mana_value, 5)
        self.assertTrue(prep.preparation_intents[0].is_copy)

        execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertTrue(is_cant_be_blocked_this_turn(apprentice, 1))
        self.assertEqual(apprentice.counters.get("+1/+1", 0), 1)
        self.assertEqual(
            state.players["p1"].stats[PRISMARI_APPRENTICE_STATS_KEY][-1]["reason"],
            "unblockable_and_counter",
        )

    def test_prismari_apprentice_left_battlefield_noop_p2_sb_314(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        apprentice = _add_card(
            state,
            object_id="1",
            ref="obj_prismari",
            oracle_id=PRISMARI_APPRENTICE_OID,
            printed_name="Prismari Apprentice",
            zone="graveyard",
            owner="p1",
        )
        intent = PrismariApprenticeMagecraftIntent(
            controller="p1",
            source_ref=apprentice.ref,
            spell_mana_value=6,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["granted_unblockable"])
        self.assertFalse(details["added_counter"])
        self.assertEqual(details["reason"], "source_not_on_battlefield")
        self.assertEqual(apprentice.counters.get("+1/+1", 0), 0)

    def test_resolute_strike_non_warrior_pumps_only_p2_sb_314(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        bear = _add_card(
            state,
            object_id="1",
            ref="obj_bear",
            oracle_id=BEAR_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
        )
        _add_card(
            state,
            object_id="2",
            ref="obj_equip",
            oracle_id=EQUIP_OID,
            printed_name="Behemoth Sledge",
            zone="battlefield",
            owner="p1",
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(RESOLUTE_STRIKE_OP)
        item = _make_stack_item(
            stack_id="1",
            ref="stk_strike_1",
            label="Resolute Strike",
            kind="spell",
            controller="p1",
            source_object_id="3",
            effects=[{"op": RESOLUTE_STRIKE_OP}],
            context_extra={"target_ref": bear.ref},
        )
        effect = {
            "op": RESOLUTE_STRIKE_OP,
            "controller": "p1",
            "source_ref": "obj_strike",
            "target_ref": bear.ref,
        }

        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "target_not_warrior")
        execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(bear.annotations["eot_modifiers"][0]["power_delta"], 2)
        self.assertEqual(bear.annotations["eot_modifiers"][0]["toughness_delta"], 2)
        self.assertEqual(state.events[-1].code, RESOLUTE_STRIKE_EVENT)

    def test_resolute_strike_warrior_no_equipment_pumps_only_p2_sb_314(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        warrior = _add_card(
            state,
            object_id="1",
            ref="obj_warrior",
            oracle_id=WARRIOR_OID,
            printed_name="Munitions Enthusiast",
            zone="battlefield",
            owner="p1",
        )
        # Opponent's equipment is not eligible.
        _add_card(
            state,
            object_id="2",
            ref="obj_opp_equip",
            oracle_id=EQUIP_OID,
            printed_name="Behemoth Sledge",
            zone="battlefield",
            owner="p2",
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(RESOLUTE_STRIKE_OP)
        item = _make_stack_item(
            stack_id="2",
            ref="stk_strike_2",
            label="Resolute Strike",
            kind="spell",
            controller="p1",
            source_object_id="3",
            effects=[{"op": RESOLUTE_STRIKE_OP}],
            context_extra={"target_ref": warrior.ref},
        )
        prep = handler.prepare(
            sink,
            item,
            {
                "op": RESOLUTE_STRIKE_OP,
                "controller": "p1",
                "source_ref": "obj_strike",
                "target_ref": warrior.ref,
            },
        )
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "no_equipment_controlled")
        execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(warrior.annotations["eot_modifiers"][0]["power_delta"], 2)

    def test_resolute_strike_warrior_attach_and_decline_and_illegal_p2_sb_314(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        warrior = _add_card(
            state,
            object_id="1",
            ref="obj_warrior",
            oracle_id=WARRIOR_OID,
            printed_name="Munitions Enthusiast",
            zone="battlefield",
            owner="p1",
        )
        prev_host = _add_card(
            state,
            object_id="2",
            ref="obj_bear",
            oracle_id=BEAR_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
        )
        equip = _add_card(
            state,
            object_id="3",
            ref="obj_equip",
            oracle_id=EQUIP_OID,
            printed_name="Behemoth Sledge",
            zone="battlefield",
            owner="p1",
        )
        attach_equipment_to_creature(state, equip, prev_host)
        self.assertEqual(equip.attached_to, prev_host.object_id)

        # Graveyard and opponent equipment must not appear as legal choices.
        _add_card(
            state,
            object_id="4",
            ref="obj_gy_equip",
            oracle_id=EQUIP_OID,
            printed_name="Behemoth Sledge",
            zone="graveyard",
            owner="p1",
        )
        _add_card(
            state,
            object_id="5",
            ref="obj_opp_equip",
            oracle_id=EQUIP_OID,
            printed_name="Behemoth Sledge",
            zone="battlefield",
            owner="p2",
        )
        self.assertEqual(controlled_equipment_refs(sink, "p1"), (equip.ref,))

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(RESOLUTE_STRIKE_OP)
        item = _make_stack_item(
            stack_id="3",
            ref="stk_strike_3",
            label="Resolute Strike",
            kind="spell",
            controller="p1",
            source_object_id="6",
            effects=[{"op": RESOLUTE_STRIKE_OP}],
            context_extra={"target_ref": warrior.ref},
        )
        effect = {
            "op": RESOLUTE_STRIKE_OP,
            "controller": "p1",
            "source_ref": "obj_strike",
            "target_ref": warrior.ref,
        }

        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.field_name, "equipment_ref")
        self.assertEqual(prep.request.choice.zones, ("battlefield",))
        self.assertEqual(prep.request.choice.legal_refs, (equip.ref,))
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)

        # Illegal choice raises SemanticChoiceError.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, "obj_opp_equip")

        # Decline option pumps without attaching.
        declined = handler.complete(sink, item, prep.continuation_effect, prep.request, [])
        self.assertIsNone(declined.intents[0].equipment_ref)

        # Accept attaches and detaches from previous host.
        accepted = handler.complete(sink, item, prep.continuation_effect, prep.request, [equip.ref])
        _, details = execute_creation_intent(sink, accepted.intents[0])
        self.assertTrue(details["pumped"])
        self.assertTrue(details["is_warrior"])
        self.assertTrue(details["attached"])
        self.assertEqual(details["previous_host_oid"], prev_host.object_id)
        self.assertEqual(equip.attached_to, warrior.object_id)
        self.assertEqual(equip.annotations["attached_to_ref"], warrior.ref)
        self.assertNotIn(equip.object_id, prev_host.attachments)
        self.assertIn(equip.object_id, warrior.attachments)
        self.assertEqual(
            state.players["p1"].stats[RESOLUTE_STRIKE_STATS_KEY][-1]["reason"],
            "pumped_warrior_attached_equipment",
        )

    def test_resolute_strike_missing_target_noop_p2_sb_314(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        intent = ResoluteStrikeIntent(
            controller="p1",
            source_ref="obj_strike",
            target_ref="obj_missing",
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["pumped"])
        self.assertFalse(details["attached"])
        self.assertEqual(details["reason"], "target_not_on_battlefield")

    def test_stack_effect_binding_p2_sb_314(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)

        item_p = _make_stack_item(
            stack_id="10",
            ref="stk_p",
            label="Prismari Apprentice",
            kind="triggered_ability",
            controller="p1",
            source_object_id="1",
            effects=[{"op": PRISMARI_APPRENTICE_OP}],
            context_extra={"spell_ref": "obj_s5", "spell_mana_value": 5, "is_copy": True},
        )
        _, bound_p = _bind_original_occurrence_result(
            sink, item_p, {"op": PRISMARI_APPRENTICE_OP}
        )
        self.assertEqual(bound_p["controller"], "p1")
        self.assertEqual(bound_p["spell_ref"], "obj_s5")
        self.assertEqual(bound_p["spell_mana_value"], 5)
        self.assertTrue(bound_p["is_copy"])

        item_r = _make_stack_item(
            stack_id="11",
            ref="stk_r",
            label="Resolute Strike",
            kind="spell",
            controller="p1",
            source_object_id="2",
            effects=[{"op": RESOLUTE_STRIKE_OP}],
            context_extra={"target_ref": "obj_warrior"},
        )
        _, bound_r = _bind_original_occurrence_result(
            sink, item_r, {"op": RESOLUTE_STRIKE_OP}
        )
        self.assertEqual(bound_r["controller"], "p1")
        self.assertEqual(bound_r["target_ref"], "obj_warrior")


if __name__ == "__main__":
    unittest.main()
