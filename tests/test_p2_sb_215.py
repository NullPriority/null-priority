"""Stage B tests for P2 Batch 5 ``p2-sb-215`` (``p2-b5-35``).

Cards covered:
1. Wisecrack (``e9c9a445-4386-4616-ad00-f08064d73dcd``)
2. X-23, Deadly Weapon (``2b4dd121-b477-42ff-9dd1-5d0f957a509d``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.combat_triggers_wisecrack_x_choices import (
    WisecrackChoiceHandler,
    X23DeadlyWeaponChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.combat_triggers_02_runtime import (
    WISECRACK_ATTACKING_DAMAGE,
    WISECRACK_EVENT,
    WISECRACK_NAME,
    WISECRACK_OP,
    WISECRACK_ORACLE_ID,
    X23_DEADLY_WEAPON_EVENT,
    X23_DEADLY_WEAPON_NAME,
    X23_DEADLY_WEAPON_OP,
    X23_DEADLY_WEAPON_ORACLE_ID,
    WisecrackIntent,
    X23DeadlyWeaponIntent,
    bind_p2_b5_35_effect,
    collect_x23_deadly_weapon_triggers,
    is_other_mutant_entered_for_x23,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_35.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_215.json"

MUTANT_ORACLE_ID = "2b4dd121-b477-42ff-9dd1-5d0f957a509d"
GENERIC_ORACLE_ID = "e9c9a445-4386-4616-ad00-f08064d73dcd"


def _make_player(seat: str, life: int = 40) -> PlayerState:
    player = PlayerState(seat=seat, name=seat, in_game=True)
    player.life = life
    player.zones.setdefault("battlefield", [])
    player.zones.setdefault("hand", [])
    player.zones.setdefault("graveyard", [])
    player.zones.setdefault("library", [])
    return player


def _make_state(seats: tuple[str, ...] = ("p1", "p2")) -> GameState:
    _TEST_CARD_META.clear()
    players = {seat: _make_player(seat) for seat in seats}
    state = GameState(
        game_id="test-p2-sb-215",
        config=GameConfig(seed=42),
        players=players,
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: () for seat in seats},
        turn_order=list(seats),
        current_turn=None,
        last_normal_turn_player=None,
    )
    return state


_TEST_CARD_META: dict[str, dict[str, Any]] = {}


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
    type_line: str = "Creature — Human",
    power: str = "2",
    toughness: str = "2",
    counters: dict[str, int] | None = None,
    marked_damage: int = 0,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=str(object_id),
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=marked_damage,
        annotations={},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    card.counters = dict(counters or {})
    # Store lightweight metadata used by _effective_card_data in _FakeSink
    _TEST_CARD_META[str(object_id)] = {
        "name": printed_name,
        "type_line": type_line,
        "power": power,
        "toughness": toughness,
        "keywords": [],
        "colors": [],
    }
    state.cards[str(object_id)] = card
    state.players[ctrl].zones.setdefault(zone, []).append(str(object_id))
    return card


class _FakeSink:
    def __init__(self, state: GameState) -> None:
        self.state = state
        self.card_db = None
        self._event_seq = 0

    def _effective_card_data(self, card: Any) -> dict[str, Any]:
        meta = _TEST_CARD_META.get(str(getattr(card, "object_id", "")))
        if isinstance(meta, dict):
            return dict(meta)
        return {
            "name": getattr(card, "printed_name", ""),
            "type_line": "",
            "power": None,
            "toughness": None,
            "keywords": [],
            "colors": [],
        }

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self._event_seq += 1
        self.state.events.append(
            Event(
                event_id=self._event_seq,
                revision=self._event_seq,
                turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
                active_player=str(getattr(self.state, "active_player", actor) or actor),
                phase="main",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


class TestP2Sb215(unittest.TestCase):
    def test_wire_spec_and_fragment_schema_p2_sb_215(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = spec["handlers"]
        self.assertEqual(len(handlers), 2)
        names = {h["card_name"] for h in handlers}
        self.assertEqual(names, {WISECRACK_NAME, X23_DEADLY_WEAPON_NAME})
        for handler in handlers:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            self.assertTrue(handler["require_all_specs_matched"])
            for node in handler["nodes"]:
                self.assertTrue(node["lowerable"])
                self.assertTrue(node["capability_deps"])

        if FRAGMENT_PATH.exists():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", frag)
            self.assertEqual(frag["batch_id"], "p2-sb-215")
            oracle_map = {c["name"]: c["oracle_id"] for c in frag["cards"]}
            self.assertEqual(oracle_map[WISECRACK_NAME], WISECRACK_ORACLE_ID)
            self.assertEqual(oracle_map[X23_DEADLY_WEAPON_NAME], X23_DEADLY_WEAPON_ORACLE_ID)

    def test_default_registry_registers_handlers_p2_sb_215(self) -> None:
        registry = default_semantic_choice_registry()
        self.assertIn(WISECRACK_OP, registry.operations)
        self.assertIn(X23_DEADLY_WEAPON_OP, registry.operations)
        self.assertIsInstance(registry.handler_for_operation(WISECRACK_OP), WisecrackChoiceHandler)
        self.assertIsInstance(
            registry.handler_for_operation(X23_DEADLY_WEAPON_OP),
            X23DeadlyWeaponChoiceHandler,
        )

    def test_wisecrack_non_attacking_creature_p2_sb_215(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        spell = _add_card(
            state,
            object_id="1",
            ref="obj_wisecrack_1",
            oracle_id=WISECRACK_ORACLE_ID,
            printed_name=WISECRACK_NAME,
            owner="p1",
            zone="stack",
            type_line="Instant",
            power="",
            toughness="",
        )
        creature = _add_card(
            state,
            object_id="2",
            ref="obj_brute_1",
            oracle_id=GENERIC_ORACLE_ID,
            printed_name="Test Brute",
            owner="p2",
            type_line="Creature — Ogre",
            power="4",
            toughness="5",
            counters={"+1/+1": 1},
        )
        item = StackItem(
            ref="stk_1",
            stack_id="1",
            label=WISECRACK_NAME,
            kind="spell",
            controller="p1",
            source_object_id=spell.object_id,
            context={"effects": [{"op": WISECRACK_OP, "p2_b5_35_version": 1, "player": "$controller"}]},
        )
        bound = bind_p2_b5_35_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        assert bound is not None
        self.assertEqual(bound["legal_creature_refs"], ["obj_brute_1"])

        handler = WisecrackChoiceHandler()
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        self.assertIsNone(prep.auto_continue)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(bound, "obj_illegal", sink)

        comp = handler.complete(bound, {"target_ref": "obj_brute_1"}, sink)
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertFalse(details["was_attacking"])
        # Power 4 + one +1/+1 counter = 5 self-damage
        self.assertEqual(details["self_damage"], 5)
        self.assertEqual(creature.marked_damage, 5)
        self.assertEqual(details["controller_damage"], 0)
        self.assertEqual(state.players["p2"].life, 40)
        self.assertEqual(state.events[-1].code, WISECRACK_EVENT)

    def test_wisecrack_attacking_creature_deals_2_to_controller_p2_sb_215(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        attacker = _add_card(
            state,
            object_id="10",
            ref="obj_attacker_1",
            oracle_id=GENERIC_ORACLE_ID,
            printed_name="Attacking Raider",
            owner="p2",
            type_line="Creature — Human Warrior",
            power="3",
            toughness="4",
        )
        state.combat = SimpleNamespace(attackers={attacker.object_id: "p1"})
        intent = WisecrackIntent(
            source_ref="obj_wisecrack_1",
            controller="p1",
            target_ref=attacker.ref,
            turn_sequence=2,
        )
        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertTrue(details["was_attacking"])
        self.assertEqual(details["self_damage"], 3)
        self.assertEqual(attacker.marked_damage, 3)
        self.assertEqual(details["controller_damage"], WISECRACK_ATTACKING_DAMAGE)
        self.assertEqual(state.players["p2"].life, 38)

    def test_wisecrack_zero_power_attacking_and_fizzle_p2_sb_215(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        wall = _add_card(
            state,
            object_id="20",
            ref="obj_zero_1",
            oracle_id=GENERIC_ORACLE_ID,
            printed_name="Zero Striker",
            owner="p2",
            type_line="Creature — Wall",
            power="0",
            toughness="4",
        )
        state.combat = SimpleNamespace(attackers={wall.object_id})
        intent = WisecrackIntent(
            source_ref="obj_wisecrack_1",
            controller="p1",
            target_ref=wall.ref,
            turn_sequence=3,
        )
        _actor, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["fizzled"])
        self.assertTrue(details["was_attacking"])
        self.assertEqual(details["self_damage"], 0)
        self.assertEqual(wall.marked_damage, 0)
        self.assertEqual(details["controller_damage"], 2)
        self.assertEqual(state.players["p2"].life, 38)

        # Move creature off battlefield -> fizzles cleanly
        state.players["p2"].zones["battlefield"].remove(wall.object_id)
        state.players["p2"].zones["graveyard"].append(wall.object_id)
        wall.zone = "graveyard"
        _actor, fizzle_details = execute_creation_intent(sink, intent)
        self.assertTrue(fizzle_details["fizzled"])
        self.assertEqual(fizzle_details["controller_damage"], 0)
        self.assertEqual(state.players["p2"].life, 38)

    def test_wisecrack_prepare_no_targets_auto_continues_p2_sb_215(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        handler = WisecrackChoiceHandler()
        effect = {
            "op": WISECRACK_OP,
            "p2_b5_35_version": 1,
            "_actor": "p1",
            "_source_ref": "obj_wisecrack_1",
            "turn_sequence": 1,
        }
        prep = handler.prepare(effect, sink)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        _actor, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertTrue(details["fizzled"])

    def test_x23_triggers_only_on_other_mutant_you_control_p2_sb_215(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        x23 = _add_card(
            state,
            object_id="100",
            ref="obj_x23_1",
            oracle_id=X23_DEADLY_WEAPON_ORACLE_ID,
            printed_name=X23_DEADLY_WEAPON_NAME,
            owner="p1",
            type_line="Legendary Creature — Mutant Berserker Hero",
            power="3",
            toughness="3",
        )
        other_mutant = _add_card(
            state,
            object_id="101",
            ref="obj_mutant_1",
            oracle_id=MUTANT_ORACLE_ID,
            printed_name="Wolverine Ally",
            owner="p1",
            type_line="Creature — Mutant Warrior",
            power="2",
            toughness="2",
        )
        non_mutant = _add_card(
            state,
            object_id="102",
            ref="obj_human_1",
            oracle_id=GENERIC_ORACLE_ID,
            printed_name="Plain Human",
            owner="p1",
            type_line="Creature — Human",
            power="2",
            toughness="2",
        )
        opp_mutant = _add_card(
            state,
            object_id="103",
            ref="obj_opp_mutant_1",
            oracle_id=MUTANT_ORACLE_ID,
            printed_name="Enemy Mutant",
            owner="p2",
            type_line="Creature — Mutant",
            power="2",
            toughness="2",
        )

        self.assertFalse(is_other_mutant_entered_for_x23(sink, x23, x23))
        self.assertFalse(is_other_mutant_entered_for_x23(sink, x23, non_mutant))
        self.assertFalse(is_other_mutant_entered_for_x23(sink, x23, opp_mutant))
        self.assertTrue(is_other_mutant_entered_for_x23(sink, x23, other_mutant))

        triggers = collect_x23_deadly_weapon_triggers(sink, other_mutant)
        self.assertEqual(len(triggers), 1)
        self.assertEqual(triggers[0]["op"], X23_DEADLY_WEAPON_OP)
        self.assertEqual(triggers[0]["entering_ref"], other_mutant.ref)
        self.assertEqual(collect_x23_deadly_weapon_triggers(sink, x23), [])
        self.assertEqual(collect_x23_deadly_weapon_triggers(sink, non_mutant), [])
        self.assertEqual(collect_x23_deadly_weapon_triggers(sink, opp_mutant), [])

        item = StackItem(
            ref="stk_x23",
            stack_id="2",
            label=X23_DEADLY_WEAPON_NAME,
            kind="triggered",
            controller="p1",
            source_object_id=x23.object_id,
            card_object_id=None,
            context={"effects": [triggers[0]], "entering_ref": other_mutant.ref},
        )
        bound = bind_p2_b5_35_effect(sink, item, triggers[0])
        self.assertIsNotNone(bound)
        assert bound is not None
        handler = X23DeadlyWeaponChoiceHandler()
        prep = handler.prepare(bound, sink)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)

        actor, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["applied"])
        self.assertTrue(details["entering_got_counter"])
        self.assertTrue(details["self_got_counter"])
        self.assertEqual(other_mutant.counters.get("+1/+1"), 1)
        self.assertEqual(x23.counters.get("+1/+1"), 1)
        self.assertEqual(state.events[-1].code, X23_DEADLY_WEAPON_EVENT)

    def test_x23_partial_resolution_when_one_leaves_p2_sb_215(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        x23 = _add_card(
            state,
            object_id="200",
            ref="obj_x23_2",
            oracle_id=X23_DEADLY_WEAPON_ORACLE_ID,
            printed_name=X23_DEADLY_WEAPON_NAME,
            owner="p1",
            type_line="Legendary Creature — Mutant Berserker Hero",
            power="3",
            toughness="3",
        )
        mutant = _add_card(
            state,
            object_id="201",
            ref="obj_mutant_2",
            oracle_id=MUTANT_ORACLE_ID,
            printed_name="Another Mutant",
            owner="p1",
            type_line="Creature — Mutant",
            power="2",
            toughness="2",
        )

        # Case 1: X-23 leaves before resolution -> entering Mutant still gets counter.
        x23.zone = "graveyard"
        intent = X23DeadlyWeaponIntent(
            source_ref=x23.ref,
            controller="p1",
            entering_ref=mutant.ref,
            turn_sequence=1,
        )
        _actor, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["applied"])
        self.assertTrue(details["entering_got_counter"])
        self.assertFalse(details["self_got_counter"])
        self.assertEqual(mutant.counters.get("+1/+1"), 1)
        self.assertEqual(x23.counters.get("+1/+1", 0), 0)

        # Case 2: X-23 is on battlefield, entering Mutant left -> X-23 still gets counter.
        x23.zone = "battlefield"
        mutant.zone = "graveyard"
        _actor, details2 = execute_creation_intent(sink, intent)
        self.assertTrue(details2["applied"])
        self.assertFalse(details2["entering_got_counter"])
        self.assertTrue(details2["self_got_counter"])
        self.assertEqual(x23.counters.get("+1/+1"), 1)


if __name__ == "__main__":
    unittest.main()
