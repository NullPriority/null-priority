"""Tests for P2 Stage B batch ``p2-sb-243`` (bundle ``p2-b6-03``).

Covers:
1. Fire Prophecy (``b5e51171-2e36-4b09-b43d-e5d437a19305``)
2. Necrotic Wound (``a30159ae-f6a6-4e29-bca2-769d3657d310``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_fire_necrotic_runtime import (
    FIRE_PROPHECY_DAMAGE_AMOUNT,
    FIRE_PROPHECY_DAMAGE_EVENT,
    FIRE_PROPHECY_NAME,
    FIRE_PROPHECY_OP,
    FIRE_PROPHECY_OPTION_DECLINE,
    FIRE_PROPHECY_ORACLE_ID,
    FIRE_PROPHECY_RUMMAGE_EVENT,
    FIRE_PROPHECY_RUMMAGE_OP,
    NECROTIC_WOUND_EVENT,
    NECROTIC_WOUND_EXILE_EVENT,
    NECROTIC_WOUND_EXILE_STATS_KEY,
    NECROTIC_WOUND_NAME,
    NECROTIC_WOUND_OP,
    NECROTIC_WOUND_ORACLE_ID,
    NECROTIC_WOUND_STATS_KEY,
    P2_B6_03_OPS,
    FireProphecyDamageIntent,
    FireProphecyRummageIntent,
    NecroticWoundIntent,
    apply_necrotic_wound_death_replacement,
    bind_p2_b6_03_effect,
    count_creature_cards_in_graveyard,
    should_exile_instead_of_dying_necrotic_wound,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_03.json"


class _FakeHost:
    def __init__(self, card_db: CardDatabase, state: GameState) -> None:
        self.card_db = card_db
        self.state = state

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=len(self.state.events) + 1,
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


def _make_state() -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    return GameState(
        game_id="test_p2_sb_243",
        config=GameConfig(seed=243),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
    marked_damage: int = 0,
    position: str = "top",
) -> CardInstance:
    ctrl = controller or owner
    ann: dict[str, Any] = {}
    if type_line:
        ann["type_line"] = type_line
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=marked_damage,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    zone_list = state.players[ctrl if zone == "battlefield" else owner].zones.setdefault(zone, [])
    if zone == "library" and position == "bottom":
        zone_list.insert(0, object_id)
    else:
        zone_list.append(object_id)
    return card


def _make_stack_item(ref: str, controller: str, op: str) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=f"stack_{ref}",
        label=op,
        controller=controller,
        source_object_id=None,
        op=op,
        effect_fields={"player": controller},
    )


class TestP2SB243(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_p2_sb_243(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(FIRE_PROPHECY_NAME, handlers)
        self.assertIn(NECROTIC_WOUND_NAME, handlers)

        for name, oid in (
            (FIRE_PROPHECY_NAME, FIRE_PROPHECY_ORACLE_ID),
            (NECROTIC_WOUND_NAME, NECROTIC_WOUND_ORACLE_ID),
        ):
            rec = self.card_db.lookup(name)
            self.assertEqual(rec.oracle_id, oid)
            node = handlers[name]["nodes"][0]
            self.assertEqual(node["match"]["exact_material"], rec.oracle_text)

        for op in P2_B6_03_OPS:
            self.assertIn(op, self.registry.operations)
            self.assertIsNotNone(self.registry.handler_for_operation(op))

    def test_fire_prophecy_damage_bottom_and_draw_p2_sb_243(self) -> None:
        state = _make_state()
        host = _FakeHost(self.card_db, state)
        target = _add_card(
            state,
            object_id="101",
            ref="obj_bear",
            oracle_id="00000000-0000-0000-0000-000000000101",
            name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
        )
        hand_card = _add_card(
            state,
            object_id="102",
            ref="obj_hand_land",
            oracle_id="00000000-0000-0000-0000-000000000102",
            name="Mountain",
            zone="hand",
            owner="p1",
            type_line="Basic Land — Mountain",
        )
        _add_card(
            state,
            object_id="103",
            ref="obj_lib_bottom",
            oracle_id="00000000-0000-0000-0000-000000000103",
            name="Forest",
            zone="library",
            owner="p1",
            type_line="Basic Land — Forest",
        )
        top_card = _add_card(
            state,
            object_id="104",
            ref="obj_lib_top",
            oracle_id="00000000-0000-0000-0000-000000000104",
            name="Lightning Bolt",
            zone="library",
            owner="p1",
            type_line="Instant",
        )

        item = _make_stack_item("fp_1", "p1", FIRE_PROPHECY_OP)
        bound = bind_p2_b6_03_effect(host, item, {"op": FIRE_PROPHECY_OP})
        self.assertIsNotNone(bound)

        fp_handler = self.registry.handler_for_operation(FIRE_PROPHECY_OP)
        prep = fp_handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertIn(target.ref, prep.request.choice.legal_refs)

        comp = fp_handler.complete(host, item, bound, prep.request, target.ref)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], FireProphecyDamageIntent)
        self.assertEqual(len(comp.prepend_effects), 1)
        self.assertEqual(comp.prepend_effects[0]["op"], FIRE_PROPHECY_RUMMAGE_OP)

        _, dmg_details = execute_creation_intent(host, comp.intents[0])
        self.assertEqual(dmg_details["damage_dealt"], FIRE_PROPHECY_DAMAGE_AMOUNT)
        self.assertEqual(target.marked_damage, 3)
        self.assertFalse(dmg_details["fizzled"])
        self.assertEqual(state.events[-1].code, FIRE_PROPHECY_DAMAGE_EVENT)

        rum_handler = self.registry.handler_for_operation(FIRE_PROPHECY_RUMMAGE_OP)
        rum_prep = rum_handler.prepare(host, item, comp.prepend_effects[0])
        self.assertIsNotNone(rum_prep.request)
        self.assertIn(FIRE_PROPHECY_OPTION_DECLINE, rum_prep.request.choice.legal_values)
        self.assertIn(hand_card.ref, rum_prep.request.choice.legal_values)

        rum_comp = rum_handler.complete(host, item, comp.prepend_effects[0], rum_prep.request, hand_card.ref)
        self.assertIsInstance(rum_comp.intents[0], FireProphecyRummageIntent)
        _, rum_details = execute_creation_intent(host, rum_comp.intents[0])
        self.assertTrue(rum_details["put_on_bottom"])
        self.assertTrue(rum_details["drew"])
        self.assertEqual(state.events[-1].code, FIRE_PROPHECY_RUMMAGE_EVENT)

        self.assertEqual(hand_card.zone, "library")
        self.assertEqual(state.players["p1"].zones["library"][0], hand_card.object_id)
        self.assertEqual(top_card.zone, "hand")
        self.assertIn(top_card.object_id, state.players["p1"].zones["hand"])

    def test_fire_prophecy_decline_rummage_does_not_draw_p2_sb_243(self) -> None:
        state = _make_state()
        host = _FakeHost(self.card_db, state)
        hand_card = _add_card(
            state,
            object_id="201",
            ref="obj_hand",
            oracle_id="00000000-0000-0000-0000-000000000201",
            name="Mountain",
            zone="hand",
            owner="p1",
            type_line="Basic Land — Mountain",
        )
        top_card = _add_card(
            state,
            object_id="202",
            ref="obj_top",
            oracle_id="00000000-0000-0000-0000-000000000202",
            name="Shock",
            zone="library",
            owner="p1",
            type_line="Instant",
        )
        item = _make_stack_item("fp_2", "p1", FIRE_PROPHECY_RUMMAGE_OP)
        effect = {"op": FIRE_PROPHECY_RUMMAGE_OP, "controller": "p1", "source_ref": "fp_2"}
        rum_handler = self.registry.handler_for_operation(FIRE_PROPHECY_RUMMAGE_OP)
        prep = rum_handler.prepare(host, item, effect)
        comp = rum_handler.complete(host, item, effect, prep.request, FIRE_PROPHECY_OPTION_DECLINE)
        _, details = execute_creation_intent(host, comp.intents[0])
        self.assertTrue(details["declined"])
        self.assertFalse(details["put_on_bottom"])
        self.assertFalse(details["drew"])
        self.assertEqual(hand_card.zone, "hand")
        self.assertEqual(top_card.zone, "library")

    def test_fire_prophecy_illegal_target_raises_and_empty_hand_autocontinues_p2_sb_243(self) -> None:
        state = _make_state()
        host = _FakeHost(self.card_db, state)
        item = _make_stack_item("fp_3", "p1", FIRE_PROPHECY_OP)
        fp_handler = self.registry.handler_for_operation(FIRE_PROPHECY_OP)
        # No creatures -> auto_continue
        prep = fp_handler.prepare(host, item, {"op": FIRE_PROPHECY_OP, "controller": "p1"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        _add_card(
            state,
            object_id="301",
            ref="obj_c1",
            oracle_id="00000000-0000-0000-0000-000000000301",
            name="Elf",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Elf",
        )
        prep2 = fp_handler.prepare(host, item, {"op": FIRE_PROPHECY_OP, "controller": "p1"})
        with self.assertRaises(SemanticChoiceError):
            fp_handler.complete(host, item, {"op": FIRE_PROPHECY_OP, "controller": "p1"}, prep2.request, "bogus_ref")

        rum_handler = self.registry.handler_for_operation(FIRE_PROPHECY_RUMMAGE_OP)
        rum_prep = rum_handler.prepare(host, item, {"op": FIRE_PROPHECY_RUMMAGE_OP, "controller": "p1"})
        self.assertIsNone(rum_prep.request)
        self.assertEqual(rum_prep.auto_continue.reason, "empty_hand")

    def test_necrotic_wound_undergrowth_counts_only_creatures_and_exiles_on_death_p2_sb_243(self) -> None:
        state = _make_state()
        host = _FakeHost(self.card_db, state)
        target = _add_card(
            state,
            object_id="401",
            ref="obj_target",
            oracle_id="00000000-0000-0000-0000-000000000401",
            name="Hill Giant",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Giant",
        )
        # 2 creature cards + 1 instant + 1 artifact creature in p1's graveyard => X = 3
        _add_card(state, object_id="402", ref="gy_c1", oracle_id="00000000-0000-0000-0000-000000000402", name="Bear", zone="graveyard", owner="p1", type_line="Creature — Bear")
        _add_card(state, object_id="403", ref="gy_c2", oracle_id="00000000-0000-0000-0000-000000000403", name="Goblin", zone="graveyard", owner="p1", type_line="Creature — Goblin")
        _add_card(state, object_id="404", ref="gy_ac", oracle_id="00000000-0000-0000-0000-000000000404", name="Myr", zone="graveyard", owner="p1", type_line="Artifact Creature — Myr")
        _add_card(state, object_id="405", ref="gy_inst", oracle_id="00000000-0000-0000-0000-000000000405", name="Bolt", zone="graveyard", owner="p1", type_line="Instant")
        # Opponent graveyard creature should NOT count
        _add_card(state, object_id="406", ref="gy_p2", oracle_id="00000000-0000-0000-0000-000000000406", name="Wolf", zone="graveyard", owner="p2", type_line="Creature — Wolf")

        self.assertEqual(count_creature_cards_in_graveyard(host, "p1"), 3)

        item = _make_stack_item("nw_1", "p1", NECROTIC_WOUND_OP)
        bound = bind_p2_b6_03_effect(host, item, {"op": NECROTIC_WOUND_OP})
        handler = self.registry.handler_for_operation(NECROTIC_WOUND_OP)
        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(host, item, bound, prep.request, target.ref)
        self.assertIsInstance(comp.intents[0], NecroticWoundIntent)

        _, details = execute_creation_intent(host, comp.intents[0])
        self.assertEqual(details["x_value"], 3)
        self.assertEqual(details["power_delta"], -3)
        self.assertEqual(details["toughness_delta"], -3)
        self.assertTrue(details["pump_applied"])
        self.assertTrue(details["exile_replacement_registered"])
        self.assertEqual(state.events[-1].code, NECROTIC_WOUND_EVENT)

        # CR 400.7 riders stored on PlayerState.stats
        self.assertEqual(len(state.players["p1"].stats[NECROTIC_WOUND_STATS_KEY]), 1)
        self.assertEqual(len(state.players["p1"].stats[NECROTIC_WOUND_EXILE_STATS_KEY]), 1)

        # Death replacement active this turn, inactive next turn
        self.assertTrue(should_exile_instead_of_dying_necrotic_wound(host, target, turn_sequence=state.turn_sequence))
        self.assertFalse(should_exile_instead_of_dying_necrotic_wound(host, target, turn_sequence=state.turn_sequence + 1))

        replaced = apply_necrotic_wound_death_replacement(host, target, exiling_controller="p1")
        self.assertTrue(replaced)
        self.assertEqual(target.zone, "exile")
        self.assertIn(target.object_id, state.players["p2"].zones["exile"])
        self.assertEqual(state.events[-1].code, NECROTIC_WOUND_EXILE_EVENT)

    def test_necrotic_wound_zero_creatures_still_registers_exile_rider_p2_sb_243(self) -> None:
        state = _make_state()
        host = _FakeHost(self.card_db, state)
        target = _add_card(
            state,
            object_id="501",
            ref="obj_zero_target",
            oracle_id="00000000-0000-0000-0000-000000000501",
            name="Elf",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Elf",
        )
        intent = NecroticWoundIntent(
            controller="p1",
            source_ref="nw_zero",
            target_ref=target.ref,
            turn_sequence=state.turn_sequence,
        )
        _, details = execute_creation_intent(host, intent)
        self.assertEqual(details["x_value"], 0)
        self.assertEqual(details["power_delta"], 0)
        self.assertEqual(details["toughness_delta"], 0)
        self.assertTrue(details["exile_replacement_registered"])
        self.assertTrue(should_exile_instead_of_dying_necrotic_wound(host, target))


if __name__ == "__main__":
    unittest.main()
