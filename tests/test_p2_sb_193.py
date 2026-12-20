from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem, TurnHistory
from quorune.rules.casting.additional_tap_costs import TeamworkDeclaration
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, ScalarChoice, SemanticChoiceError
from quorune.semantic_choices.static_control_05_choices import (
    GoNutsChoiceHandler,
    VowToEreborChoiceHandler,
    VowToEreborEquipChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES, execute_creation_intent
from quorune.semantic_runtime.static_control_vow_go_runtime import (
    GO_NUTS_CAPABILITY,
    GO_NUTS_MODE_COUNTER,
    GO_NUTS_MODE_FIGHT,
    GO_NUTS_OP,
    GO_NUTS_ORACLE_ID,
    GO_NUTS_TEAMWORK_THRESHOLD,
    P2_B5_13_INTENT_TYPES,
    P2_B5_13_OPS,
    VOW_TO_EREBOR_CAPABILITY,
    VOW_TO_EREBOR_EQUIP_OP,
    VOW_TO_EREBOR_OP,
    VOW_TO_EREBOR_ORACLE_ID,
    GoNutsIntent,
    VowToEreborIntent,
    bind_p2_b5_13_effect,
    build_teamwork_declaration,
    execute_p2_b5_13_intent,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_card(
    object_id: str,
    ref: str,
    name: str,
    oracle_id: str,
    owner: str,
    zone: str,
    type_line: str,
    *,
    controller: str | None = None,
    tapped: bool = False,
    power: int | None = None,
    toughness: int | None = None,
    counters: dict[str, int] | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ann = dict(annotations or {})
    ann.setdefault("type_line", type_line)
    if power is not None:
        ann.setdefault("power", power)
    if toughness is not None:
        ann.setdefault("toughness", toughness)
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )
    card.tapped = tapped
    if counters:
        card.counters = dict(counters)
    return card


def _make_state(cards: list[CardInstance], *, active: str = "seat_a") -> GameState:
    players = {
        "seat_a": PlayerState(seat="seat_a", name="seat_a", in_game=True),
        "seat_b": PlayerState(seat="seat_b", name="seat_b", in_game=True),
    }
    card_map: dict[str, CardInstance] = {}
    for card in cards:
        card_map[card.object_id] = card
        zone_map = players[card.owner].zones
        zone_list = zone_map.setdefault(card.zone, [])
        if card.object_id not in zone_list:
            zone_list.append(card.object_id)
    state = GameState(
        game_id="test_p2_sb_193",
        config=GameConfig(seed=1),
        players=players,
        cards=card_map,
        deck_names={"seat_a": "Deck A", "seat_b": "Deck B"},
        commander_oracle_ids={"seat_a": [], "seat_b": []},
        turn_order=["seat_a", "seat_b"],
        current_turn=None,
        last_normal_turn_player=active,
        turn_history=TurnHistory(schema_version=1),
    )
    return state


def _make_context(state: GameState, actor: str = "seat_a") -> SimpleNamespace:
    return SimpleNamespace(state=state, actor=actor)


class TestP2Sb193(unittest.TestCase):
    def test_wire_spec_registry_and_binder_p2_sb_193(self) -> None:
        spec_path = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_13.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        for op in (VOW_TO_EREBOR_OP, VOW_TO_EREBOR_EQUIP_OP, GO_NUTS_OP):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B5_13_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        self.assertIn(VOW_TO_EREBOR_OP, P2_B5_13_OPS)
        self.assertIn(GO_NUTS_OP, P2_B5_13_OPS)

        item = StackItem(
            ref="stk_1",
            stack_id="1",
            label="Vow to Erebor",
            kind="spell",
            controller="seat_a",
            source_object_id="obj_vow",
            context={"effects": [], "target_ref": "ref_dwarf"},
        )
        bound = bind_p2_b5_13_effect(
            SimpleNamespace(state=_make_state([])),
            item,
            {"op": VOW_TO_EREBOR_OP, "p2_b5_13_version": 1},
        )
        self.assertIsNotNone(bound)
        assert bound is not None
        self.assertEqual(bound["_actor"], "seat_a")
        self.assertEqual(bound["target_ref"], "ref_dwarf")

        frag_path = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_193.json"
        if frag_path.exists():
            frag = json.loads(frag_path.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", frag)
            self.assertEqual(
                {c["oracle_id"] for c in frag["cards"]},
                {VOW_TO_EREBOR_ORACLE_ID, GO_NUTS_ORACLE_ID},
            )
            self.assertIn(VOW_TO_EREBOR_CAPABILITY, frag["capabilities"])
            self.assertIn(GO_NUTS_CAPABILITY, frag["capabilities"])

    def test_vow_to_erebor_non_dwarf_untap_pump_no_equip_p2_sb_193(self) -> None:
        bear = _make_card(
            "obj_bear",
            "ref_bear",
            "Grizzly Bears",
            "00000000-0000-0000-0000-000000000001",
            "seat_a",
            "battlefield",
            "Creature — Bear",
            tapped=True,
            power=2,
            toughness=2,
        )
        sword = _make_card(
            "obj_sword",
            "ref_sword",
            "Short Sword",
            "00000000-0000-0000-0000-000000000002",
            "seat_a",
            "battlefield",
            "Artifact — Equipment",
        )
        opp_creature = _make_card(
            "obj_opp",
            "ref_opp",
            "Goblin Piker",
            "00000000-0000-0000-0000-000000000003",
            "seat_b",
            "battlefield",
            "Creature — Goblin Warrior",
            power=2,
            toughness=1,
        )
        state = _make_state([bear, sword, opp_creature])
        ctx = _make_context(state, "seat_a")
        handler = VowToEreborChoiceHandler()

        prep = handler.prepare(
            {"op": VOW_TO_EREBOR_OP, "p2_b5_13_version": 1, "_actor": "seat_a", "_source_ref": "ref_vow"},
            ctx,
        )
        self.assertIsNotNone(prep.request)
        assert prep.request is not None
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, ("ref_bear",))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_ref": "ref_opp"}, ctx)

        completion = handler.complete(
            prep.continuation_effect,
            {"target_ref": "ref_bear", "equipment_ref": "ref_sword"},
            ctx,
        )
        self.assertEqual(len(completion.intents), 1)
        actor, details = execute_creation_intent(state, completion.intents[0])
        self.assertEqual(actor, "seat_a")
        self.assertFalse(bear.tapped)
        self.assertEqual(bear.annotations.get("power_mod"), 2)
        self.assertEqual(bear.annotations.get("toughness_mod"), 2)
        self.assertFalse(details["is_dwarf"])
        self.assertIsNone(details["equipped_ref"])
        self.assertIsNone(sword.attached_to)
        self.assertEqual(details.get("reason"), "target_not_dwarf")

    def test_vow_to_erebor_dwarf_attaches_equipment_p2_sb_193(self) -> None:
        dwarf = _make_card(
            "obj_dwarf",
            "ref_dwarf",
            "Dwarven Trader",
            "00000000-0000-0000-0000-000000000011",
            "seat_a",
            "battlefield",
            "Creature — Dwarf",
            tapped=True,
            power=1,
            toughness=1,
        )
        axe = _make_card(
            "obj_axe",
            "ref_axe",
            "Greataxe",
            "00000000-0000-0000-0000-000000000012",
            "seat_a",
            "battlefield",
            "Artifact — Equipment",
        )
        state = _make_state([dwarf, axe])
        ctx = _make_context(state, "seat_a")
        handler = VowToEreborChoiceHandler()
        equip_handler = VowToEreborEquipChoiceHandler()

        prep = handler.prepare(
            {
                "op": VOW_TO_EREBOR_OP,
                "p2_b5_13_version": 1,
                "_actor": "seat_a",
                "_source_ref": "ref_vow",
                "target_ref": "ref_dwarf",
            },
            ctx,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        assert prep.auto_continue is not None
        self.assertEqual(len(prep.auto_continue.prepend_effects), 1)
        execute_p2_b5_13_intent(state, prep.preparation_intents[0])
        self.assertFalse(dwarf.tapped)
        self.assertEqual(dwarf.annotations.get("power_mod"), 2)

        eq_prep = equip_handler.prepare(prep.auto_continue.prepend_effects[0], ctx)
        self.assertIsNotNone(eq_prep.request)
        eq_comp = equip_handler.complete(eq_prep.continuation_effect, {"equipment_ref": "ref_axe"}, ctx)
        _, eq_details = execute_p2_b5_13_intent(state, eq_comp.intents[0])
        self.assertTrue(eq_details["attached"])
        self.assertEqual(axe.attached_to, dwarf.object_id)
        self.assertIn(axe.object_id, dwarf.attachments)

    def test_vow_to_erebor_presupplied_equipment_on_dwarf_p2_sb_193(self) -> None:
        dwarf = _make_card(
            "obj_dwarf2",
            "ref_dwarf2",
            "Dwarven Miner",
            "00000000-0000-0000-0000-000000000021",
            "seat_a",
            "battlefield",
            "Creature — Dwarf",
            tapped=True,
            power=1,
            toughness=2,
        )
        shield = _make_card(
            "obj_shield",
            "ref_shield",
            "Kite Shield",
            "00000000-0000-0000-0000-000000000022",
            "seat_a",
            "battlefield",
            "Artifact — Equipment",
        )
        state = _make_state([dwarf, shield])
        intent = VowToEreborIntent(
            actor="seat_a",
            source_ref="ref_vow",
            target_ref="ref_dwarf2",
            equipment_ref="ref_shield",
            turn_sequence=1,
        )
        _, details = execute_p2_b5_13_intent(state, intent)
        self.assertTrue(details["untapped"])
        self.assertTrue(details["pumped"])
        self.assertTrue(details["is_dwarf"])
        self.assertEqual(details["equipped_ref"], "ref_shield")
        self.assertEqual(shield.attached_to, dwarf.object_id)

    def test_go_nuts_without_teamwork_single_mode_counter_p2_sb_193(self) -> None:
        squirrel = _make_card(
            "obj_sq",
            "ref_sq",
            "Squirrel",
            "00000000-0000-0000-0000-000000000031",
            "seat_a",
            "battlefield",
            "Creature — Squirrel",
            power=1,
            toughness=1,
        )
        state = _make_state([squirrel])
        ctx = _make_context(state, "seat_a")
        handler = GoNutsChoiceHandler()

        prep = handler.prepare(
            {
                "op": GO_NUTS_OP,
                "p2_b5_13_version": 1,
                "_actor": "seat_a",
                "_source_ref": "ref_gn",
                "counter_target_ref": "ref_sq",
            },
            ctx,
        )
        self.assertIsNotNone(prep.request)
        assert prep.request is not None
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(prep.request.choice.legal_values, (GO_NUTS_MODE_COUNTER, GO_NUTS_MODE_FIGHT))

        comp = handler.complete(prep.continuation_effect, {"mode": "counter"}, ctx)
        _, details = execute_p2_b5_13_intent(state, comp.intents[0])
        self.assertFalse(details["teamwork_declared"])
        self.assertEqual(details["modes"], ["counter"])
        self.assertTrue(details["counter_applied"])
        self.assertFalse(details["fought"])
        self.assertEqual(squirrel.counters.get("+1/+1"), 1)

    def test_go_nuts_without_teamwork_single_mode_fight_p2_sb_193(self) -> None:
        own = _make_card(
            "obj_own",
            "ref_own",
            "Bear",
            "00000000-0000-0000-0000-000000000041",
            "seat_a",
            "battlefield",
            "Creature — Bear",
            power=2,
            toughness=2,
        )
        opp = _make_card(
            "obj_opp",
            "ref_opp",
            "Hill Giant",
            "00000000-0000-0000-0000-000000000042",
            "seat_b",
            "battlefield",
            "Creature — Giant",
            power=3,
            toughness=3,
        )
        state = _make_state([own, opp])
        intent = GoNutsIntent(
            actor="seat_a",
            source_ref="ref_gn",
            teamwork_declared=False,
            teamwork_tap_refs=(),
            modes=(GO_NUTS_MODE_FIGHT,),
            counter_target_ref=None,
            fight_source_ref="ref_own",
            fight_target_ref="ref_opp",
            turn_sequence=1,
        )
        _, details = execute_p2_b5_13_intent(state, intent)
        self.assertTrue(details["fought"])
        self.assertFalse(details["counter_applied"])
        self.assertEqual(opp.marked_damage, 2)
        self.assertEqual(own.marked_damage, 3)

    def test_go_nuts_with_teamwork_chooses_both_in_order_and_validates_power_p2_sb_193(self) -> None:
        sq1 = _make_card(
            "obj_sq1",
            "ref_sq1",
            "Squirrel Alpha",
            "00000000-0000-0000-0000-000000000051",
            "seat_a",
            "battlefield",
            "Creature — Squirrel",
            power=2,
            toughness=2,
        )
        sq2 = _make_card(
            "obj_sq2",
            "ref_sq2",
            "Squirrel Scout",
            "00000000-0000-0000-0000-000000000052",
            "seat_a",
            "battlefield",
            "Creature — Squirrel",
            power=1,
            toughness=1,
        )
        opp = _make_card(
            "obj_opp",
            "ref_opp",
            "Ogre",
            "00000000-0000-0000-0000-000000000053",
            "seat_b",
            "battlefield",
            "Creature — Ogre",
            power=2,
            toughness=4,
        )
        state = _make_state([sq1, sq2, opp])

        decl = build_teamwork_declaration(state, True, ("ref_sq1", "ref_sq2"))
        self.assertIsInstance(decl, TeamworkDeclaration)
        self.assertEqual(decl.threshold, GO_NUTS_TEAMWORK_THRESHOLD)
        self.assertTrue(decl.declared)
        self.assertEqual(len(decl.identities), 2)

        # Insufficient power (< 3) must raise ValueError.
        bad_intent = GoNutsIntent(
            actor="seat_a",
            source_ref="ref_gn",
            teamwork_declared=True,
            teamwork_tap_refs=("ref_sq1",),
            modes=(GO_NUTS_MODE_COUNTER, GO_NUTS_MODE_FIGHT),
            counter_target_ref="ref_sq1",
            fight_source_ref="ref_sq1",
            fight_target_ref="ref_opp",
            turn_sequence=1,
        )
        with self.assertRaises(ValueError):
            execute_p2_b5_13_intent(state, bad_intent)

        # Total power 2 + 1 = 3 satisfies teamwork 3.
        # Mode 1 (+1/+1 counter on sq1) runs BEFORE Mode 2 (fight), so sq1 deals 3 damage.
        ctx = _make_context(state, "seat_a")
        handler = GoNutsChoiceHandler()
        prep = handler.prepare(
            {
                "op": GO_NUTS_OP,
                "p2_b5_13_version": 1,
                "_actor": "seat_a",
                "_source_ref": "ref_gn",
                "teamwork_declared": True,
                "teamwork_tap_refs": ("ref_sq1", "ref_sq2"),
                "counter_target_ref": "ref_sq1",
                "fight_source_ref": "ref_sq1",
                "fight_target_ref": "ref_opp",
            },
            ctx,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        assert prep.auto_continue is not None
        self.assertEqual(prep.auto_continue.reason, "teamwork_choose_both")

        _, details = execute_p2_b5_13_intent(state, prep.preparation_intents[0])
        self.assertTrue(details["teamwork_declared"])
        self.assertTrue(sq1.tapped)
        self.assertTrue(sq2.tapped)
        self.assertTrue(details["counter_applied"])
        self.assertTrue(details["fought"])
        self.assertEqual(sq1.counters.get("+1/+1"), 1)
        # sq1 was 2/2, got +1/+1 -> 3/3 before fighting opp (2/4).
        self.assertEqual(opp.marked_damage, 3)
        self.assertEqual(sq1.marked_damage, 2)


if __name__ == "__main__":
    unittest.main()
