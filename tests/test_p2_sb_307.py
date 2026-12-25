"""Unit tests for P2 Stage B batch ``p2-sb-307`` (``p2-b7-07``).

Covers:
1. Bruenor Battlehammer — +2/+0 per Equipment attached to each creature you
   control (including opponent-controlled Equipment, excluding Auras and
   opponent creatures, clean removal on detach/departure) and optional {0}
   alternative cost for the first equip ability activated each turn (consumed
   even if declined, resets on next turn).
2. Choose Your Weapon — modal Two-Weapon Fighting (double target creature's
   P/T until end of turn, CR 701.9b) and Archery (5 damage to target creature
   with flying, CR 608.2b re-check on resolution).
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.static_control_bruenor_choose_runtime import (
    BRUENOR_BONUS_CAPABILITY,
    BRUENOR_BONUS_OP,
    BRUENOR_BONUS_STATS_KEY,
    BRUENOR_EQUIP_CAPABILITY,
    BRUENOR_EQUIP_OP,
    BRUENOR_EQUIP_STATS_KEY,
    BRUENOR_NAME,
    BRUENOR_POWER_BONUS_ANN_KEY,
    CHOOSE_YOUR_WEAPON_CAPABILITY,
    CHOOSE_YOUR_WEAPON_MODE_ARCHERY,
    CHOOSE_YOUR_WEAPON_MODE_DOUBLE,
    CHOOSE_YOUR_WEAPON_OP,
    CHOOSE_YOUR_WEAPON_STATS_KEY,
    BruenorEquipmentBonusIntent,
    BruenorFreeEquipIntent,
    ChooseYourWeaponResolveIntent,
    _creature_current_power_toughness,
    bind_p2_b7_07_effect,
)
from stack_item_support import make_effect_stack_item

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_07.json"


class _FakeSink:
    def __init__(self, state: GameState) -> None:
        self.state = state
        self.logged: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logged.append((actor, code, summary, dict(details)))


def _make_state(turn_sequence: int = 1) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("stack", [])
    return GameState(
        game_id="test_p2_sb_307",
        config=GameConfig(seed=42),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "Deck1", "p2": "Deck2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
        turn_sequence=turn_sequence,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    printed_name: str,
    type_line: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    oracle_id: str = "00000000-0000-0000-0000-000000000000",
    power: str | None = None,
    toughness: str | None = None,
    keywords: list[str] | None = None,
    counters: dict[str, int] | None = None,
    attached_to: str | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann: dict = {"type_line": type_line}
    if power is not None:
        ann["power"] = power
    if toughness is not None:
        ann["toughness"] = toughness
    if keywords is not None:
        ann["keywords"] = list(keywords)
    if attached_to is not None:
        ann["attached_to"] = attached_to
    card = CardInstance(
        object_id=object_id,
        ref=f"ref:{object_id}",
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    if counters is not None:
        card.counters = dict(counters)
    state.cards[object_id] = card
    zone_owner = ctrl if zone == "battlefield" else owner
    state.players[zone_owner].zones[zone].append(object_id)
    return card


def _make_stack_item(op: str, controller: str, source_oid: str) -> StackItem:
    return make_effect_stack_item(
        ref=f"stack:{op}",
        stack_id=f"sid_{op}",
        label=op,
        kind="spell" if op == CHOOSE_YOUR_WEAPON_OP else "static",
        controller=controller,
        source_object_id=source_oid,
        op=op,
        effect_fields={"controller": controller},
    )


class TestP2Sb307(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_307(self) -> None:
        data = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["handlers"]), 2)
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertTrue(node["lowerable"])

        registry = default_semantic_choice_registry()
        for op, cap in (
            (BRUENOR_BONUS_OP, BRUENOR_BONUS_CAPABILITY),
            (BRUENOR_EQUIP_OP, BRUENOR_EQUIP_CAPABILITY),
            (CHOOSE_YOUR_WEAPON_OP, CHOOSE_YOUR_WEAPON_CAPABILITY),
        ):
            self.assertIn(op, registry.operations)
            h = registry.handler_for_operation(op)
            self.assertEqual(h.capability, cap)
            self.assertEqual(h.schema_version, 1)
            self.assertTrue(h.rule_references)
            self.assertTrue(h.capability_dependencies)

    def test_stack_binder_p2_sb_307(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        item = _make_stack_item(CHOOSE_YOUR_WEAPON_OP, "p1", "cyw_1")
        bound = bind_p2_b7_07_effect(sink, item, {"op": CHOOSE_YOUR_WEAPON_OP, "player": "$controller"})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_object_id"], "cyw_1")
        self.assertIsNone(bind_p2_b7_07_effect(sink, item, {"op": "other_op"}))

    def test_bruenor_equipment_bonus_and_detach_p2_sb_307(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        bruenor = _add_card(
            state,
            object_id="bruenor_1",
            printed_name=BRUENOR_NAME,
            type_line="Legendary Creature — Dwarf Warrior",
            zone="battlefield",
            owner="p1",
            power="5",
            toughness="3",
        )
        bear = _add_card(
            state,
            object_id="bear_p1",
            printed_name="Grizzly Bears",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p1",
            power="2",
            toughness="2",
        )
        opp_bear = _add_card(
            state,
            object_id="bear_p2",
            printed_name="Runeclaw Bear",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p2",
            power="2",
            toughness="2",
        )
        sword1 = _add_card(
            state,
            object_id="sword_1",
            printed_name="Short Sword",
            type_line="Artifact — Equipment",
            zone="battlefield",
            owner="p1",
            attached_to=bear.object_id,
        )
        # Opponent-controlled Equipment attached to p1's creature STILL counts.
        _add_card(
            state,
            object_id="sword_opp",
            printed_name="Bone Saw",
            type_line="Artifact — Equipment",
            zone="battlefield",
            owner="p2",
            attached_to=bear.object_id,
        )
        # Aura attached to p1's creature does NOT count.
        _add_card(
            state,
            object_id="aura_1",
            printed_name="Rancor",
            type_line="Enchantment — Aura",
            zone="battlefield",
            owner="p1",
            attached_to=bear.object_id,
        )
        # Equipment on opponent's creature does NOT get Bruenor bonus.
        _add_card(
            state,
            object_id="sword_p2",
            printed_name="Trusty Machete",
            type_line="Artifact — Equipment",
            zone="battlefield",
            owner="p2",
            attached_to=opp_bear.object_id,
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BRUENOR_BONUS_OP)
        item = _make_stack_item(BRUENOR_BONUS_OP, "p1", bruenor.object_id)
        effect = {"op": BRUENOR_BONUS_OP, "controller": "p1", "source_ref": bruenor.ref}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], BruenorEquipmentBonusIntent)
        execute_creation_intent(sink, prep.preparation_intents[0])

        self.assertEqual(bear.annotations[BRUENOR_POWER_BONUS_ANN_KEY], 4)
        self.assertEqual(_creature_current_power_toughness(sink, bear), (6, 2))
        self.assertNotIn(BRUENOR_POWER_BONUS_ANN_KEY, opp_bear.annotations)
        self.assertEqual(state.players["p1"].stats[BRUENOR_BONUS_STATS_KEY][-1]["total_bonus"], 4)

        # Detach one Equipment -> bonus drops from +4/+0 to +2/+0.
        sword1.annotations["attached_to"] = None
        execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(bear.annotations[BRUENOR_POWER_BONUS_ANN_KEY], 2)
        self.assertEqual(_creature_current_power_toughness(sink, bear), (4, 2))

        # Bruenor leaves battlefield -> bonus is removed cleanly.
        bruenor.zone = "graveyard"
        execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertNotIn(BRUENOR_POWER_BONUS_ANN_KEY, bear.annotations)
        self.assertEqual(_creature_current_power_toughness(sink, bear), (2, 2))

    def test_bruenor_first_equip_free_per_turn_p2_sb_307(self) -> None:
        state = _make_state(turn_sequence=3)
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BRUENOR_EQUIP_OP)
        item = _make_stack_item(BRUENOR_EQUIP_OP, "p1", "bruenor_1")
        effect = {"op": BRUENOR_EQUIP_OP, "controller": "p1", "source_ref": "ref:bruenor_1"}

        # First equip activation of turn 3 -> choice offered; decline (pay normal cost).
        prep1 = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep1.request)
        comp1 = handler.complete(sink, item, effect, prep1.request, {"choice": "pay_normal_cost"})
        self.assertIsInstance(comp1.intents[0], BruenorFreeEquipIntent)
        execute_creation_intent(sink, comp1.intents[0])
        rec1 = state.players["p1"].stats[BRUENOR_EQUIP_STATS_KEY][-1]
        self.assertFalse(rec1["applied_free_equip"])
        self.assertEqual(rec1["equip_activations_this_turn"], 1)

        # Second equip activation of turn 3 -> auto-continue, cannot use {0} even though declined first.
        prep2 = handler.prepare(sink, item, effect)
        self.assertIsNone(prep2.request)
        self.assertIsNotNone(prep2.auto_continue)
        execute_creation_intent(sink, prep2.preparation_intents[0])
        rec2 = state.players["p1"].stats[BRUENOR_EQUIP_STATS_KEY][-1]
        self.assertFalse(rec2["applied_free_equip"])
        self.assertTrue(rec2["already_used_this_turn"])
        self.assertEqual(rec2["equip_activations_this_turn"], 2)

        # Next turn (turn 4) -> free equip option is available again!
        state.turn_sequence = 4
        prep3 = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep3.request)
        comp3 = handler.complete(sink, item, effect, prep3.request, {"choice": "use_free_equip"})
        execute_creation_intent(sink, comp3.intents[0])
        rec3 = state.players["p1"].stats[BRUENOR_EQUIP_STATS_KEY][-1]
        self.assertTrue(rec3["applied_free_equip"])
        self.assertEqual(rec3["equip_activations_this_turn"], 1)

    def test_choose_your_weapon_double_pt_p2_sb_307(self) -> None:
        state = _make_state(turn_sequence=2)
        sink = _FakeSink(state)
        creature = _add_card(
            state,
            object_id="baloth_1",
            printed_name="Leatherback Baloth",
            type_line="Creature — Beast",
            zone="battlefield",
            owner="p1",
            power="3",
            toughness="4",
            counters={"+1/+1": 1},
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(CHOOSE_YOUR_WEAPON_OP)
        item = _make_stack_item(CHOOSE_YOUR_WEAPON_OP, "p1", "cyw_1")
        effect = {"op": CHOOSE_YOUR_WEAPON_OP, "controller": "p1", "source_ref": "ref:cyw_1"}

        # Step 1: mode selection (only Two-Weapon Fighting is legal; no flyers).
        prep_mode = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep_mode.request)
        self.assertEqual(prep_mode.request.choice.legal_values, (CHOOSE_YOUR_WEAPON_MODE_DOUBLE,))
        comp_mode = handler.complete(
            sink, item, effect, prep_mode.request, {"mode": CHOOSE_YOUR_WEAPON_MODE_DOUBLE}
        )
        self.assertEqual(len(comp_mode.prepend_effects), 1)

        # Step 2: target selection.
        step2_effect = dict(comp_mode.prepend_effects[0])
        prep_target = handler.prepare(sink, item, step2_effect)
        self.assertIsNotNone(prep_target.request)
        self.assertIn(creature.ref, prep_target.request.choice.legal_refs)
        comp_target = handler.complete(
            sink, item, step2_effect, prep_target.request, {"target_ref": creature.ref}
        )
        self.assertIsInstance(comp_target.intents[0], ChooseYourWeaponResolveIntent)
        execute_creation_intent(sink, comp_target.intents[0])

        # Was 4/5 (3/4 + 1/+1 counter) -> doubled to 8/10.
        self.assertEqual(_creature_current_power_toughness(sink, creature), (8, 10))
        rec = state.players["p1"].stats[CHOOSE_YOUR_WEAPON_STATS_KEY][-1]
        self.assertTrue(rec["resolved"])
        self.assertEqual((rec["delta_power"], rec["delta_toughness"]), (4, 5))
        self.assertEqual((rec["resulting_power"], rec["resulting_toughness"]), (8, 10))

        # Advances to next turn -> temporary EOT modifier expires.
        state.turn_sequence = 3
        self.assertEqual(_creature_current_power_toughness(sink, creature), (4, 5))

    def test_choose_your_weapon_archery_and_losing_flying_p2_sb_307(self) -> None:
        state = _make_state(turn_sequence=2)
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(CHOOSE_YOUR_WEAPON_OP)
        item = _make_stack_item(CHOOSE_YOUR_WEAPON_OP, "p1", "cyw_2")
        effect = {"op": CHOOSE_YOUR_WEAPON_OP, "controller": "p1", "source_ref": "ref:cyw_2"}

        # Empty battlefield -> auto-continue.
        prep_empty = handler.prepare(sink, item, effect)
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)

        flyer = _add_card(
            state,
            object_id="angel_p2",
            printed_name="Serra Angel",
            type_line="Creature — Angel",
            zone="battlefield",
            owner="p2",
            power="4",
            toughness="4",
            keywords=["Flying", "Vigilance"],
        )
        ground = _add_card(
            state,
            object_id="bear_p2",
            printed_name="Grizzly Bears",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p2",
            power="2",
            toughness="2",
        )

        # Direct combined response for Archery.
        prep_mode = handler.prepare(sink, item, effect)
        self.assertEqual(
            prep_mode.request.choice.legal_values,
            (CHOOSE_YOUR_WEAPON_MODE_DOUBLE, CHOOSE_YOUR_WEAPON_MODE_ARCHERY),
        )
        comp = handler.complete(
            sink,
            item,
            effect,
            prep_mode.request,
            {"mode": CHOOSE_YOUR_WEAPON_MODE_ARCHERY, "target_ref": flyer.ref},
        )
        self.assertIsInstance(comp.intents[0], ChooseYourWeaponResolveIntent)

        # Ground creature cannot be targeted by Archery.
        with self.assertRaises(ValueError):
            handler.complete(
                sink,
                item,
                effect,
                prep_mode.request,
                {"mode": CHOOSE_YOUR_WEAPON_MODE_ARCHERY, "target_ref": ground.ref},
            )

        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(flyer.marked_damage, 5)
        self.assertTrue(state.players["p1"].stats[CHOOSE_YOUR_WEAPON_STATS_KEY][-1]["resolved"])

        # If target loses flying before resolution -> fizzles (CR 608.2b).
        flyer.annotations["keywords"] = ["Vigilance"]
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(flyer.marked_damage, 5)
        self.assertFalse(state.players["p1"].stats[CHOOSE_YOUR_WEAPON_STATS_KEY][-1]["resolved"])


if __name__ == "__main__":
    unittest.main()
