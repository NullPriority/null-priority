"""Unit tests for P2 Stage B batch ``p2-sb-339`` (bundle ``p2-b7-39``).

Cards covered:
1. Vigor Mortis (Sorcery, {2}{B}{B})
2. Agrus Kos, Wojek Veteran (Legendary Creature — Human Soldier, {3}{R}{W})
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.combat_triggers_vigor_agrus_runtime import (
    AGRUS_KOS_CAPABILITY,
    AGRUS_KOS_OP,
    AGRUS_KOS_STATS_KEY,
    AGRUS_KOS_TEMPLATE_ID,
    VIGOR_MORTIS_CAPABILITY,
    VIGOR_MORTIS_OP,
    VIGOR_MORTIS_STATS_KEY,
    bind_p2_b7_39_effect,
)
from tests.common import resolve_pinned_card_db

VIGOR_MORTIS_OID = "6de27cba-5500-4448-abef-68e69fe519dc"
AGRUS_KOS_OID = "e758aecd-6ce1-42f6-9716-32871e3bfa41"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logged: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logged.append((actor, code, summary, dict(details)))


def _make_state() -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("exile", [])
        p.zones.setdefault("stack", [])
    return GameState(
        game_id="test-p2-sb-339",
        config=GameConfig(),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    oracle_id: str,
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "Creature — Human",
    colors: tuple[str, ...] = (),
    attacking: str | None = None,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=f"ref-{object_id}",
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={
            "type_line": type_line,
            "colors": list(colors),
        },
        zone=zone,
        owner=owner,
        controller=ctrl,
        attacking=attacking,
    )
    state.cards[object_id] = card
    state.players[ctrl if zone == "battlefield" else owner].zones.setdefault(zone, []).append(
        object_id
    )
    return card


class TestP2Sb339(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_p2_sb_339(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b7_39.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["handlers"]), 2)

        vm_entry = self.card_db.by_oracle_id(VIGOR_MORTIS_OID)
        ak_entry = self.card_db.by_oracle_id(AGRUS_KOS_OID)
        self.assertIsNotNone(vm_entry)
        self.assertIsNotNone(ak_entry)
        self.assertEqual(
            data["handlers"][0]["nodes"][0]["match"]["exact_material"],
            vm_entry.oracle_text,
        )
        self.assertEqual(
            data["handlers"][1]["nodes"][0]["match"]["exact_material"],
            ak_entry.oracle_text,
        )

        vm_handler = self.registry.handler_for_operation(VIGOR_MORTIS_OP)
        ak_handler = self.registry.handler_for_operation(AGRUS_KOS_OP)
        self.assertEqual(vm_handler.capability, VIGOR_MORTIS_CAPABILITY)
        self.assertEqual(ak_handler.capability, AGRUS_KOS_CAPABILITY)

    def test_vigor_mortis_without_green_p2_sb_339(self) -> None:
        state = _make_state()
        target = _add_card(
            state,
            object_id="101",
            oracle_id=AGRUS_KOS_OID,
            name="Agrus Kos, Wojek Veteran",
            zone="graveyard",
            owner="p1",
            type_line="Legendary Creature — Human Soldier",
            colors=("R", "W"),
        )
        sink = _FakeSink(state, self.card_db)
        item = StackItem(
            ref="stk-vm-1",
            stack_id="1",
            label="Vigor Mortis",
            kind="spell",
            controller="p1",
            source_object_id="201",
            card_object_id="201",
            mana_colors_spent=("B",),
            context={"targets": [target.ref]},
        )
        raw_effect = {"op": VIGOR_MORTIS_OP, "controller": "p1"}
        bound = bind_p2_b7_39_effect(sink, item, raw_effect)
        self.assertIsNotNone(bound)
        self.assertFalse(bound["green_spent"])

        handler = self.registry.handler_for_operation(VIGOR_MORTIS_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        comp = handler.complete(sink, item, prep.continuation_effect, None)
        self.assertEqual(len(comp.intents), 1)
        _actor, details = execute_creation_intent(sink, comp.intents[0])

        self.assertFalse(details["fizzled"])
        self.assertFalse(details["green_spent"])
        self.assertEqual(details["plus_one_counters_added"], 0)
        self.assertEqual(target.zone, "battlefield")
        self.assertEqual(target.controller, "p1")
        self.assertEqual(target.counters.get("+1/+1", 0), 0)
        self.assertNotIn("101", state.players["p1"].zones["graveyard"])
        self.assertIn("101", state.players["p1"].zones["battlefield"])
        self.assertEqual(len(state.players["p1"].stats[VIGOR_MORTIS_STATS_KEY]), 1)

    def test_vigor_mortis_with_green_adds_counter_p2_sb_339(self) -> None:
        state = _make_state()
        target = _add_card(
            state,
            object_id="102",
            oracle_id=AGRUS_KOS_OID,
            name="Agrus Kos, Wojek Veteran",
            zone="graveyard",
            owner="p1",
            type_line="Legendary Creature — Human Soldier",
            colors=("R", "W"),
        )
        sink = _FakeSink(state, self.card_db)
        item = StackItem(
            ref="stk-vm-2",
            stack_id="2",
            label="Vigor Mortis",
            kind="spell",
            controller="p1",
            source_object_id="202",
            card_object_id="202",
            mana_colors_spent=("B", "G"),
            context={"targets": [target.ref]},
        )
        bound = bind_p2_b7_39_effect(sink, item, {"op": VIGOR_MORTIS_OP, "controller": "p1"})
        self.assertTrue(bound["green_spent"])

        handler = self.registry.handler_for_operation(VIGOR_MORTIS_OP)
        prep = handler.prepare(sink, item, bound)
        comp = handler.complete(sink, item, prep.continuation_effect, None)
        _actor, details = execute_creation_intent(sink, comp.intents[0])

        self.assertFalse(details["fizzled"])
        self.assertTrue(details["green_spent"])
        self.assertEqual(details["plus_one_counters_added"], 1)
        self.assertEqual(target.zone, "battlefield")
        self.assertEqual(target.counters.get("+1/+1"), 1)

    def test_vigor_mortis_fizzles_when_target_not_in_graveyard_p2_sb_339(self) -> None:
        state = _make_state()
        target = _add_card(
            state,
            object_id="103",
            oracle_id=AGRUS_KOS_OID,
            name="Agrus Kos, Wojek Veteran",
            zone="exile",
            owner="p1",
            type_line="Legendary Creature — Human Soldier",
            colors=("R", "W"),
        )
        sink = _FakeSink(state, self.card_db)
        item = StackItem(
            ref="stk-vm-3",
            stack_id="3",
            label="Vigor Mortis",
            kind="spell",
            controller="p1",
            source_object_id="203",
            card_object_id="203",
            mana_colors_spent=("B", "G"),
            context={"targets": [target.ref]},
        )
        bound = bind_p2_b7_39_effect(sink, item, {"op": VIGOR_MORTIS_OP, "controller": "p1"})
        handler = self.registry.handler_for_operation(VIGOR_MORTIS_OP)
        prep = handler.prepare(sink, item, bound)
        comp = handler.complete(sink, item, prep.continuation_effect, None)
        _actor, details = execute_creation_intent(sink, comp.intents[0])

        self.assertTrue(details["fizzled"])
        self.assertEqual(target.zone, "exile")
        self.assertEqual(target.counters.get("+1/+1", 0), 0)

    def test_agrus_kos_pumps_attacking_red_white_creatures_p2_sb_339(self) -> None:
        state = _make_state()
        agrus = _add_card(
            state,
            object_id="301",
            oracle_id=AGRUS_KOS_OID,
            name="Agrus Kos, Wojek Veteran",
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature — Human Soldier",
            colors=("R", "W"),
            attacking="p2",
        )
        red_atk = _add_card(
            state,
            object_id="302",
            oracle_id=AGRUS_KOS_OID,
            name="Red Attacker",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Goblin",
            colors=("R",),
            attacking="p2",
        )
        white_atk = _add_card(
            state,
            object_id="303",
            oracle_id=AGRUS_KOS_OID,
            name="White Attacker",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Soldier",
            colors=("W",),
            attacking="p2",
        )
        green_atk = _add_card(
            state,
            object_id="304",
            oracle_id=AGRUS_KOS_OID,
            name="Green Attacker",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Elf",
            colors=("G",),
            attacking="p2",
        )
        red_stay = _add_card(
            state,
            object_id="305",
            oracle_id=AGRUS_KOS_OID,
            name="Red Blocker",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Goblin",
            colors=("R",),
            attacking=None,
        )
        sink = _FakeSink(state, self.card_db)
        item = StackItem(
            ref="stk-ak-1",
            stack_id="10",
            label="Agrus Kos trigger",
            kind="triggered_ability",
            controller="p1",
            source_object_id=agrus.object_id,
            card_object_id=None,
            context={},
        )
        bound = bind_p2_b7_39_effect(sink, item, {"op": AGRUS_KOS_OP, "controller": "p1"})
        handler = self.registry.handler_for_operation(AGRUS_KOS_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        comp = handler.complete(sink, item, prep.continuation_effect, None)
        _actor, details = execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(details["affected_count"], 3)
        # Agrus Kos (R/W) gets +2/+2
        self.assertEqual(agrus.annotations["power_mod"], 2)
        self.assertEqual(agrus.annotations["toughness_mod"], 2)
        self.assertEqual(agrus.annotations["temporary_modifiers"][0]["source_tag"], AGRUS_KOS_TEMPLATE_ID)
        self.assertEqual(agrus.annotations["temporary_modifiers"][0]["duration"], "until_end_of_turn")
        # Red attacker gets +2/+0
        self.assertEqual(red_atk.annotations["power_mod"], 2)
        self.assertEqual(red_atk.annotations.get("toughness_mod", 0), 0)
        # White attacker gets +0/+2
        self.assertEqual(white_atk.annotations.get("power_mod", 0), 0)
        self.assertEqual(white_atk.annotations["toughness_mod"], 2)
        # Green attacker untouched
        self.assertEqual(green_atk.annotations.get("power_mod", 0), 0)
        self.assertEqual(green_atk.annotations.get("toughness_mod", 0), 0)
        # Non-attacking red creature untouched
        self.assertEqual(red_stay.annotations.get("power_mod", 0), 0)
        self.assertEqual(red_stay.annotations.get("toughness_mod", 0), 0)
        self.assertEqual(len(state.players["p1"].stats[AGRUS_KOS_STATS_KEY]), 1)


if __name__ == "__main__":
    unittest.main()
