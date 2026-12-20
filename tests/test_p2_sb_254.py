"""Tests for P2 Stage B batch ``p2-sb-254`` (bundle ``p2-b6-14``).

Covers:
1. Tenacious Underdog (``598e3ed2-659f-4400-b41d-3aee8068fba6``)
2. Brazen Blademaster (``43c92618-0aae-41f8-aa39-393e5d6b5ff7``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.mana_casting_tenacious_brazen_runtime import (
    BRAZEN_BLADEMASTER_CHOICE_RESOLVE,
    BRAZEN_BLADEMASTER_EVENT,
    BRAZEN_BLADEMASTER_OP,
    TENACIOUS_UNDERDOG_BLITZ_CAST_EVENT,
    TENACIOUS_UNDERDOG_BLITZ_DIE_EVENT,
    TENACIOUS_UNDERDOG_BLITZ_DIE_OP,
    TENACIOUS_UNDERDOG_BLITZ_OP,
    TENACIOUS_UNDERDOG_BLITZ_SAC_EVENT,
    TENACIOUS_UNDERDOG_BLITZ_SAC_OP,
    TENACIOUS_UNDERDOG_CHOICE_CAST,
    TENACIOUS_UNDERDOG_CHOICE_DECLINE,
    TENACIOUS_UNDERDOG_GY_BLITZ_OP,
    TENACIOUS_UNDERDOG_STATS_KEY,
    BrazenBlademasterAttackIntent,
    TenaciousUnderdogBlitzCastIntent,
    TenaciousUnderdogBlitzDieIntent,
    TenaciousUnderdogBlitzSacIntent,
    _effective_int_stat,
    brazen_blademaster_condition_met,
    count_controlled_artifacts,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result

TENACIOUS_UNDERDOG_ORACLE_ID = "598e3ed2-659f-4400-b41d-3aee8068fba6"
BRAZEN_BLADEMASTER_ORACLE_ID = "43c92618-0aae-41f8-aa39-393e5d6b5ff7"
ARTIFACT_ORACLE_ID = "00000000-0000-0000-0000-000000000201"
LAND_ORACLE_ID = "00000000-0000-0000-0000-000000000202"
FILLER_ORACLE_ID = "00000000-0000-0000-0000-000000000203"


class _FakeSink:
    def __init__(self, state: GameState) -> None:
        self.state = state

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        event_id = len(self.state.events) + 1
        self.state.events.append(
            Event(
                event_id=event_id,
                revision=event_id,
                turn_sequence=self.state.turn_sequence,
                active_player="p1",
                phase="main1",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(cards: list[CardInstance], *, turn_sequence: int = 3) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    card_map: dict[str, CardInstance] = {}
    for c in cards:
        card_map[c.object_id] = c
        players[c.owner].zones.setdefault(
            c.zone, []
        ).append(c.object_id) if c.zone in ("hand", "graveyard", "library", "exile") else players[
            c.controller
        ].zones.setdefault(c.zone, []).append(c.object_id)
    return GameState(
        game_id="test_p2_sb_254",
        config=GameConfig(seed=254),
        players=players,
        turn_order=["p1", "p2"],
        cards=card_map,
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
        turn_sequence=turn_sequence,
    )


def _make_card(
    oid: str,
    ref: str,
    name: str,
    oracle_id: str,
    controller: str,
    *,
    owner: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Human Warrior",
    power: int | None = None,
    toughness: int | None = None,
) -> CardInstance:
    ann: dict = {"type_line": type_line}
    if power is not None:
        ann["power"] = power
    if toughness is not None:
        ann["toughness"] = toughness
    return CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner or controller,
        controller=controller,
    )


def _make_stack_item(
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    source_oid: str,
    effect: dict,
    *,
    kind: str = "ability",
) -> StackItem:
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_oid,
        context={"effects": [effect]},
    )


class TestP2Sb254WireAndRegistry(unittest.TestCase):
    def test_wire_spec_schema_and_no_oracle_ids_p2_sb_254(self) -> None:
        spec_path = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_14.json"
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["handlers"]), 2)
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertTrue(node["lowerable"])
                self.assertTrue(node["capability_deps"])

    def test_registry_and_stack_binding_p2_sb_254(self) -> None:
        reg = default_semantic_choice_registry()
        for op in (
            TENACIOUS_UNDERDOG_BLITZ_OP,
            TENACIOUS_UNDERDOG_GY_BLITZ_OP,
            TENACIOUS_UNDERDOG_BLITZ_DIE_OP,
            TENACIOUS_UNDERDOG_BLITZ_SAC_OP,
            BRAZEN_BLADEMASTER_OP,
        ):
            self.assertIn(op, reg.operations)
            self.assertIsNotNone(reg.handler_for_operation(op))

        state = _make_state([])
        sink = _FakeSink(state)
        item = _make_stack_item(
            "1",
            "stk_1",
            "Tenacious Underdog",
            "p1",
            "u1",
            {"op": TENACIOUS_UNDERDOG_GY_BLITZ_OP},
        )
        _, bound = _bind_original_occurrence_result(sink, item, {"op": TENACIOUS_UNDERDOG_GY_BLITZ_OP})
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_ref"], "u1")
        self.assertTrue(bound["from_graveyard"])


class TestTenaciousUnderdogP2Sb254(unittest.TestCase):
    def test_blitz_cast_from_hand_pays_life_and_mana_p2_sb_254(self) -> None:
        dog = _make_card(
            "u1",
            "dog_1",
            "Tenacious Underdog",
            TENACIOUS_UNDERDOG_ORACLE_ID,
            "p1",
            zone="hand",
            power=3,
            toughness=2,
        )
        state = _make_state([dog], turn_sequence=4)
        state.players["p1"].life = 20
        state.players["p1"].mana_pool = {"B": 2, "C": 2}
        sink = _FakeSink(state)

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(TENACIOUS_UNDERDOG_BLITZ_OP)
        effect = {"op": TENACIOUS_UNDERDOG_BLITZ_OP, "controller": "p1", "source_ref": "dog_1", "pay_mana": True}
        item = _make_stack_item("1", "stk_1", "Tenacious Underdog", "p1", "u1", effect)
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, {"decision": TENACIOUS_UNDERDOG_CHOICE_CAST})
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["blitzed"])
        self.assertTrue(details["haste_granted"])
        self.assertTrue(details["mana_paid"])
        self.assertEqual(state.players["p1"].life, 18)
        self.assertEqual(state.players["p1"].mana_pool["B"], 0)
        self.assertEqual(state.players["p1"].mana_pool["C"], 0)
        self.assertEqual(dog.zone, "battlefield")
        self.assertEqual(dog.entered_battlefield_turn_sequence, 4)
        self.assertIn("haste", dog.annotations.get("keywords", []))
        self.assertEqual(len(state.players["p1"].stats[TENACIOUS_UNDERDOG_STATS_KEY]), 1)
        self.assertEqual(state.events[-1].code, TENACIOUS_UNDERDOG_BLITZ_CAST_EVENT)

    def test_blitz_cast_from_graveyard_and_decline_p2_sb_254(self) -> None:
        dog = _make_card(
            "u1",
            "dog_1",
            "Tenacious Underdog",
            TENACIOUS_UNDERDOG_ORACLE_ID,
            "p1",
            zone="graveyard",
            power=3,
            toughness=2,
        )
        state = _make_state([dog], turn_sequence=5)
        state.players["p1"].life = 10
        sink = _FakeSink(state)

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(TENACIOUS_UNDERDOG_GY_BLITZ_OP)
        effect = {"op": TENACIOUS_UNDERDOG_GY_BLITZ_OP, "controller": "p1", "source_ref": "dog_1"}
        item = _make_stack_item("2", "stk_2", "Tenacious Underdog", "p1", "u1", effect)
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)

        # Decline emits no intents
        declined = handler.complete(sink, item, prep.continuation_effect, prep.request, {"decision": TENACIOUS_UNDERDOG_CHOICE_DECLINE})
        self.assertEqual(declined.intents, ())

        # Cast moves from graveyard to battlefield and pays 2 life
        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, {"decision": TENACIOUS_UNDERDOG_CHOICE_CAST})
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["blitzed"])
        self.assertTrue(details["from_graveyard"])
        self.assertEqual(state.players["p1"].life, 8)
        self.assertEqual(dog.zone, "battlefield")

    def test_blitz_death_draw_and_empty_library_p2_sb_254(self) -> None:
        dog = _make_card("u1", "dog_1", "Tenacious Underdog", TENACIOUS_UNDERDOG_ORACLE_ID, "p1", zone="graveyard")
        drawn = _make_card("c1", "draw_1", "Drawn Card", FILLER_ORACLE_ID, "p1", zone="library")
        state = _make_state([dog, drawn], turn_sequence=6)
        state.players["p1"].life = 20
        sink = _FakeSink(state)

        execute_creation_intent(
            sink,
            TenaciousUnderdogBlitzCastIntent(controller="p1", source_ref="dog_1", from_graveyard=True),
        )
        # Death trigger draws 1 card
        _, die_details = execute_creation_intent(
            sink,
            TenaciousUnderdogBlitzDieIntent(controller="p1", source_ref="dog_1", blitz_turn_sequence=6),
        )
        self.assertTrue(die_details["drew_card"])
        self.assertEqual(drawn.zone, "hand")
        self.assertEqual(state.events[-1].code, TENACIOUS_UNDERDOG_BLITZ_DIE_EVENT)

        # Second death trigger for same incarnation does not draw again
        _, repeat_details = execute_creation_intent(
            sink,
            TenaciousUnderdogBlitzDieIntent(controller="p1", source_ref="dog_1", blitz_turn_sequence=6),
        )
        self.assertFalse(repeat_details["drew_card"])

    def test_blitz_end_step_sacrifice_and_incarnation_guard_p2_sb_254(self) -> None:
        dog = _make_card("u1", "dog_1", "Tenacious Underdog", TENACIOUS_UNDERDOG_ORACLE_ID, "p1", zone="hand")
        state = _make_state([dog], turn_sequence=7)
        state.players["p1"].life = 20
        sink = _FakeSink(state)

        execute_creation_intent(sink, TenaciousUnderdogBlitzCastIntent(controller="p1", source_ref="dog_1"))
        # Mismatched turn sequence skips sacrifice (CR 400.7)
        _, skip = execute_creation_intent(
            sink,
            TenaciousUnderdogBlitzSacIntent(controller="p1", source_ref="dog_1", blitz_turn_sequence=6),
        )
        self.assertFalse(skip["sacrificed"])
        self.assertEqual(dog.zone, "battlefield")

        # Matching incarnation sacrifices to graveyard
        _, sac = execute_creation_intent(
            sink,
            TenaciousUnderdogBlitzSacIntent(controller="p1", source_ref="dog_1", blitz_turn_sequence=7),
        )
        self.assertTrue(sac["sacrificed"])
        self.assertEqual(dog.zone, "graveyard")
        self.assertEqual(state.events[-1].code, TENACIOUS_UNDERDOG_BLITZ_SAC_EVENT)

    def test_blitz_insufficient_life_auto_continues_p2_sb_254(self) -> None:
        dog = _make_card("u1", "dog_1", "Tenacious Underdog", TENACIOUS_UNDERDOG_ORACLE_ID, "p1", zone="hand")
        state = _make_state([dog], turn_sequence=2)
        state.players["p1"].life = 1
        sink = _FakeSink(state)

        handler = default_semantic_choice_registry().handler_for_operation(TENACIOUS_UNDERDOG_BLITZ_OP)
        effect = {"op": TENACIOUS_UNDERDOG_BLITZ_OP, "controller": "p1", "source_ref": "dog_1"}
        item = _make_stack_item("3", "stk_3", "Tenacious Underdog", "p1", "u1", effect)
        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)


class TestBrazenBlademasterP2Sb254(unittest.TestCase):
    def test_intervening_if_blocks_when_fewer_than_two_artifacts_p2_sb_254(self) -> None:
        blade = _make_card(
            "b1",
            "blade_1",
            "Brazen Blademaster",
            BRAZEN_BLADEMASTER_ORACLE_ID,
            "p1",
            type_line="Creature — Orc Pirate",
            power=2,
            toughness=3,
        )
        art1 = _make_card("a1", "art_1", "Sol Ring", ARTIFACT_ORACLE_ID, "p1", type_line="Artifact")
        land = _make_card("l1", "land_1", "Mountain", LAND_ORACLE_ID, "p1", type_line="Basic Land — Mountain")
        opp_art = _make_card("a2", "art_2", "Mind Stone", ARTIFACT_ORACLE_ID, "p2", type_line="Artifact")
        state = _make_state([blade, art1, land, opp_art], turn_sequence=3)
        sink = _FakeSink(state)

        self.assertEqual(count_controlled_artifacts(sink, "p1"), 1)
        self.assertFalse(brazen_blademaster_condition_met(sink, "p1"))
        handler = default_semantic_choice_registry().handler_for_operation(BRAZEN_BLADEMASTER_OP)
        effect = {"op": BRAZEN_BLADEMASTER_OP, "controller": "p1", "source_ref": "blade_1"}
        item = _make_stack_item("4", "stk_4", "Brazen Blademaster", "p1", "b1", effect)
        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

    def test_attack_trigger_pumps_with_two_artifacts_and_expires_p2_sb_254(self) -> None:
        blade = _make_card(
            "b1",
            "blade_1",
            "Brazen Blademaster",
            BRAZEN_BLADEMASTER_ORACLE_ID,
            "p1",
            type_line="Creature — Orc Pirate",
            power=2,
            toughness=3,
        )
        art1 = _make_card("a1", "art_1", "Artifact A", ARTIFACT_ORACLE_ID, "p1", type_line="Artifact")
        art2 = _make_card("a2", "art_2", "Artifact Creature", ARTIFACT_ORACLE_ID, "p1", type_line="Artifact Creature — Golem")
        state = _make_state([blade, art1, art2], turn_sequence=3)
        sink = _FakeSink(state)

        self.assertEqual(count_controlled_artifacts(sink, "p1"), 2)
        handler = default_semantic_choice_registry().handler_for_operation(BRAZEN_BLADEMASTER_OP)
        effect = {"op": BRAZEN_BLADEMASTER_OP, "controller": "p1", "source_ref": "blade_1"}
        item = _make_stack_item("5", "stk_5", "Brazen Blademaster", "p1", "b1", effect)
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, {"decision": BRAZEN_BLADEMASTER_CHOICE_RESOLVE})
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["pumped"])
        self.assertEqual(_effective_int_stat(sink, blade, "power"), 4)
        self.assertEqual(_effective_int_stat(sink, blade, "toughness"), 4)
        self.assertEqual(state.events[-1].code, BRAZEN_BLADEMASTER_EVENT)

        # Expires next turn
        state.turn_sequence = 4
        self.assertEqual(_effective_int_stat(sink, blade, "power"), 2)
        self.assertEqual(_effective_int_stat(sink, blade, "toughness"), 3)

    def test_attack_trigger_fizzles_when_artifacts_lost_before_resolution_p2_sb_254(self) -> None:
        blade = _make_card(
            "b1",
            "blade_1",
            "Brazen Blademaster",
            BRAZEN_BLADEMASTER_ORACLE_ID,
            "p1",
            type_line="Creature — Orc Pirate",
            power=2,
            toughness=3,
        )
        art1 = _make_card("a1", "art_1", "Artifact A", ARTIFACT_ORACLE_ID, "p1", type_line="Artifact")
        art2 = _make_card("a2", "art_2", "Artifact B", ARTIFACT_ORACLE_ID, "p1", type_line="Artifact", zone="graveyard")
        state = _make_state([blade, art1, art2], turn_sequence=3)
        sink = _FakeSink(state)

        _, details = execute_creation_intent(
            sink,
            BrazenBlademasterAttackIntent(controller="p1", source_ref="blade_1"),
        )
        self.assertFalse(details["pumped"])
        self.assertEqual(details["reason"], "condition_not_met_on_resolution")
        self.assertEqual(_effective_int_stat(sink, blade, "power"), 2)
        self.assertEqual(_effective_int_stat(sink, blade, "toughness"), 3)

    def test_illegal_scalar_decision_raises_p2_sb_254(self) -> None:
        blade = _make_card(
            "b1",
            "blade_1",
            "Brazen Blademaster",
            BRAZEN_BLADEMASTER_ORACLE_ID,
            "p1",
            type_line="Creature — Orc Pirate",
            power=2,
            toughness=3,
        )
        art1 = _make_card("a1", "art_1", "Artifact A", ARTIFACT_ORACLE_ID, "p1", type_line="Artifact")
        art2 = _make_card("a2", "art_2", "Artifact B", ARTIFACT_ORACLE_ID, "p1", type_line="Artifact")
        state = _make_state([blade, art1, art2], turn_sequence=3)
        sink = _FakeSink(state)
        handler = default_semantic_choice_registry().handler_for_operation(BRAZEN_BLADEMASTER_OP)
        effect = {"op": BRAZEN_BLADEMASTER_OP, "controller": "p1", "source_ref": "blade_1"}
        item = _make_stack_item("6", "stk_6", "Brazen Blademaster", "p1", "b1", effect)
        prep = handler.prepare(sink, item, effect)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, {"decision": "invalid"})


if __name__ == "__main__":
    unittest.main()
