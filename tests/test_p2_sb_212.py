"""Tests for P2 Stage B batch ``p2-sb-212`` (bundle ``p2-b5-32``).

Cards:
- Robot Domination (4f69d2f9-c16a-4752-9026-794a29d73af8)
- Strategic Intervention (b8d019fa-3893-453e-a46d-aa53fc3f2f0e)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem, TurnHistory
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_tokens_counters_09_runtime import (
    PLAN_COUNTER_KEY,
    ROBOT_DOMINATION_GRAVEYARD_EVENT,
    ROBOT_DOMINATION_GRAVEYARD_OP,
    ROBOT_DOMINATION_NAME,
    ROBOT_DOMINATION_ORACLE_ID,
    ROBOT_DOMINATION_STATS_KEY,
    ROBOT_DOMINATION_THIRD_PLAN_EVENT,
    ROBOT_DOMINATION_THIRD_PLAN_OP,
    ROBOT_TOKEN_TYPE_LINE,
    STRATEGIC_INTERVENTION_EVENT,
    STRATEGIC_INTERVENTION_NAME,
    STRATEGIC_INTERVENTION_OP,
    STRATEGIC_INTERVENTION_ORACLE_ID,
    STRATEGIC_INTERVENTION_PUMP_ANNOTATION,
    STRATEGIC_INTERVENTION_STATS_KEY,
    RobotDominationGraveyardIntent,
    RobotDominationThirdPlanIntent,
    StrategicInterventionIntent,
    bind_p2_b5_32_effect,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result


def _make_state() -> GameState:
    players = {}
    for seat in ("P1", "P2"):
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
    state = GameState(
        game_id="test-p2-sb-212",
        config=GameConfig(seed=212),
        players=players,
        cards={},
        deck_names={"P1": "P1-deck", "P2": "P2-deck"},
        commander_oracle_ids={"P1": [], "P2": []},
        turn_order=["P1", "P2"],
        current_turn=None,
        last_normal_turn_player=None,
        active_player="P1",
        priority_player="P1",
        phase="main",
        step="precombat_main",
        turn_sequence=1,
        stack=[],
        events=[],
        annotations=[],
        turn_history=TurnHistory(schema_version=1),
    )
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    name: str,
    oracle_id: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "",
    is_creature: bool = False,
) -> CardInstance:
    anns: dict = {}
    if type_line:
        anns["type_line"] = type_line
    if is_creature:
        anns["is_creature"] = True
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=anns,
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )
    card.tapped = False
    state.cards[object_id] = card
    state.players[card.controller if zone == "battlefield" else owner].zones[zone].append(
        object_id
    )
    return card


class _FakeSink:
    def __init__(self, state: GameState) -> None:
        self.state = state

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        from quorune.model import Event

        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
                active_player=self.state.active_player,
                phase=str(self.state.phase or ""),
                step=str(self.state.step or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


class TestP2Sb212(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_212(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b5_32.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        reg = default_semantic_choice_registry()
        for op in (
            ROBOT_DOMINATION_GRAVEYARD_OP,
            ROBOT_DOMINATION_THIRD_PLAN_OP,
            STRATEGIC_INTERVENTION_OP,
        ):
            self.assertIn(op, reg.operations)
            self.assertIsNotNone(reg.handler_for_operation(op))

    def test_robot_domination_graveyard_and_third_plan_p2_sb_212(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        rd = _add_card(
            state,
            object_id="rd_1",
            ref="card:rd_1",
            name=ROBOT_DOMINATION_NAME,
            oracle_id=ROBOT_DOMINATION_ORACLE_ID,
            owner="P1",
            zone="battlefield",
            type_line="Enchantment — Plan",
        )
        for idx in range(1, 5):
            _add_card(
                state,
                object_id=f"lib_{idx}",
                ref=f"card:lib_{idx}",
                name=f"Library Card {idx}",
                oracle_id=f"lib-oid-{idx}",
                owner="P1",
                zone="library",
            )

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(ROBOT_DOMINATION_GRAVEYARD_OP)
        effect = {
            "op": ROBOT_DOMINATION_GRAVEYARD_OP,
            "p2_b5_32_version": 1,
            "_actor": "P1",
            "_source_ref": rd.ref,
            "_source_object_id": rd.object_id,
        }

        for expected_plan in (1, 2, 3):
            prep = handler.prepare(effect, sink)
            self.assertIsNone(prep.request)
            self.assertIsNotNone(prep.auto_continue)
            self.assertEqual(len(prep.preparation_intents), 1)
            intent = prep.preparation_intents[0]
            self.assertIsInstance(intent, RobotDominationGraveyardIntent)
            actor, details = execute_creation_intent(sink, intent)
            self.assertEqual(actor, "P1")
            self.assertTrue(details["drew_card"])
            self.assertEqual(details["plan_counters_after"], expected_plan)
            self.assertEqual(details["third_plan_triggered"], expected_plan == 3)

        self.assertEqual(state.players["P1"].life, 37)
        self.assertEqual(len(state.players["P1"].zones["hand"]), 3)
        self.assertEqual(rd.counters[PLAN_COUNTER_KEY], 3)

        third_handler = reg.handler_for_operation(ROBOT_DOMINATION_THIRD_PLAN_OP)
        third_effect = {
            "op": ROBOT_DOMINATION_THIRD_PLAN_OP,
            "p2_b5_32_version": 1,
            "_actor": "P1",
            "_source_ref": rd.ref,
            "_source_object_id": rd.object_id,
        }
        prep3 = third_handler.prepare(third_effect, sink)
        self.assertIsNone(prep3.request)
        self.assertIsInstance(prep3.preparation_intents[0], RobotDominationThirdPlanIntent)
        actor3, details3 = execute_creation_intent(sink, prep3.preparation_intents[0])
        self.assertEqual(actor3, "P1")
        self.assertTrue(details3["sacrificed"])
        self.assertEqual(details3["tokens_created"], 3)
        self.assertEqual(rd.zone, "graveyard")

        tokens = [
            state.cards[oid]
            for oid in details3["token_object_ids"]
        ]
        self.assertEqual(len(tokens), 3)
        for tok in tokens:
            self.assertTrue(tok.annotations["is_token"])
            self.assertEqual(tok.annotations["type_line"], ROBOT_TOKEN_TYPE_LINE)
            self.assertEqual(tok.annotations["power"], "2")
            self.assertEqual(tok.annotations["toughness"], "2")
            self.assertEqual(tok.annotations["colors"], [])
            self.assertEqual(tok.controller, "P1")
            self.assertEqual(tok.zone, "battlefield")

        self.assertEqual(len(state.players["P1"].stats[ROBOT_DOMINATION_STATS_KEY]), 1)
        codes = [e.code for e in state.events]
        self.assertIn(ROBOT_DOMINATION_GRAVEYARD_EVENT, codes)
        self.assertIn(ROBOT_DOMINATION_THIRD_PLAN_EVENT, codes)

    def test_robot_domination_empty_library_and_already_gone_p2_sb_212(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        rd = _add_card(
            state,
            object_id="rd_gone",
            ref="card:rd_gone",
            name=ROBOT_DOMINATION_NAME,
            oracle_id=ROBOT_DOMINATION_ORACLE_ID,
            owner="P1",
            zone="graveyard",
            type_line="Enchantment — Plan",
        )
        _, grav_details = execute_creation_intent(
            sink,
            RobotDominationGraveyardIntent(
                actor="P1",
                source_ref=rd.ref,
                source_object_id=rd.object_id,
                turn_sequence=1,
            ),
        )
        self.assertFalse(grav_details["drew_card"])
        self.assertTrue(grav_details["empty_library"])
        self.assertEqual(state.players["P1"].life, 39)
        self.assertIsNone(grav_details["plan_counters_after"])

        # "sacrifice it and create three ... tokens" still creates tokens even if already gone.
        _, third_details = execute_creation_intent(
            sink,
            RobotDominationThirdPlanIntent(
                actor="P1",
                source_ref=rd.ref,
                source_object_id=rd.object_id,
                turn_sequence=1,
            ),
        )
        self.assertFalse(third_details["sacrificed"])
        self.assertEqual(third_details["tokens_created"], 3)

    def test_strategic_intervention_pump_and_tap_p2_sb_212(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        si = _add_card(
            state,
            object_id="si_1",
            ref="card:si_1",
            name=STRATEGIC_INTERVENTION_NAME,
            oracle_id=STRATEGIC_INTERVENTION_ORACLE_ID,
            owner="P1",
            zone="battlefield",
            type_line="Enchantment",
        )
        attacker = _add_card(
            state,
            object_id="atk_1",
            ref="card:atk_1",
            name="Lone Knight",
            oracle_id="atk-oid-1",
            owner="P1",
            zone="battlefield",
            type_line="Creature — Human Knight",
            is_creature=True,
        )
        defender = _add_card(
            state,
            object_id="def_1",
            ref="card:def_1",
            name="Blocker Bear",
            oracle_id="def-oid-1",
            owner="P2",
            zone="battlefield",
            type_line="Creature — Bear",
            is_creature=True,
        )

        raw_effect = {
            "op": STRATEGIC_INTERVENTION_OP,
            "p2_b5_32_version": 1,
        }
        item = StackItem(
            ref="stack:si_1",
            stack_id="1",
            label=STRATEGIC_INTERVENTION_NAME,
            kind="triggered_ability",
            controller="P1",
            source_object_id=si.object_id,
            card_object_id=None,
            context={
                "effects": [raw_effect],
                "attacker_ref": attacker.ref,
                "defending_player": "P2",
            },
        )
        _, bound = _bind_original_occurrence_result(sink, item, raw_effect)
        self.assertEqual(bound["attacker_ref"], attacker.ref)
        self.assertEqual(bound["defending_player"], "P2")
        self.assertEqual(bound["_source_ref"], si.ref)

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(STRATEGIC_INTERVENTION_OP)
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)
        self.assertEqual(prep.request.choice.legal_refs, (defender.ref,))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, attacker.ref, sink)

        comp = handler.complete(prep.continuation_effect, {"target_ref": defender.ref}, sink)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], StrategicInterventionIntent)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "P1")
        self.assertTrue(details["pumped"])
        self.assertTrue(details["tapped"])
        self.assertTrue(defender.tapped)

        pump_anns = [
            a
            for a in state.annotations
            if a.get("kind") == STRATEGIC_INTERVENTION_PUMP_ANNOTATION
        ]
        self.assertEqual(len(pump_anns), 1)
        self.assertEqual(pump_anns[0]["target_ref"], attacker.ref)
        self.assertEqual(pump_anns[0]["power_delta"], 1)
        self.assertEqual(pump_anns[0]["toughness_delta"], 1)
        self.assertEqual(pump_anns[0]["expires"], "end_of_turn")
        self.assertEqual(len(state.players["P1"].stats[STRATEGIC_INTERVENTION_STATS_KEY]), 1)
        self.assertIn(STRATEGIC_INTERVENTION_EVENT, [e.code for e in state.events])

    def test_strategic_intervention_zero_target_choice_p2_sb_212(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        si = _add_card(
            state,
            object_id="si_2",
            ref="card:si_2",
            name=STRATEGIC_INTERVENTION_NAME,
            oracle_id=STRATEGIC_INTERVENTION_ORACLE_ID,
            owner="P1",
            zone="battlefield",
            type_line="Enchantment",
        )
        attacker = _add_card(
            state,
            object_id="atk_2",
            ref="card:atk_2",
            name="Solo Scout",
            oracle_id="atk-oid-2",
            owner="P1",
            zone="battlefield",
            type_line="Creature — Scout",
            is_creature=True,
        )
        _add_card(
            state,
            object_id="def_2",
            ref="card:def_2",
            name="Untapped Wall",
            oracle_id="def-oid-2",
            owner="P2",
            zone="battlefield",
            type_line="Creature — Wall",
            is_creature=True,
        )

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(STRATEGIC_INTERVENTION_OP)
        effect = {
            "op": STRATEGIC_INTERVENTION_OP,
            "p2_b5_32_version": 1,
            "_actor": "P1",
            "_source_ref": si.ref,
            "_source_object_id": si.object_id,
            "attacker_ref": attacker.ref,
            "defending_player": "P2",
        }
        prep = handler.prepare(effect, sink)
        comp = handler.complete(prep.continuation_effect, [], sink)
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["pumped"])
        self.assertFalse(details["tapped"])
        self.assertFalse(state.cards["def_2"].tapped)

    def test_binder_direct_p2_sb_212(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        item = StackItem(
            ref="stack:other",
            stack_id="2",
            label="Other",
            kind="triggered_ability",
            controller="P1",
            source_object_id="missing",
            card_object_id=None,
            context={},
        )
        self.assertIsNone(bind_p2_b5_32_effect(sink, item, {"op": "unrelated_op"}))


if __name__ == "__main__":
    unittest.main()
