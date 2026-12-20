"""Unit tests for P2 Stage B batch ``p2-sb-173`` (bundle ``p2-b4-53``).

Cards covered:
- Mystic Barrier (``0caf42f5-abff-48aa-9bbf-df6cba169ef3``)
- Order of Succession (``1b95970c-e7eb-41c4-a8d2-9889b64b3c63``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.model import CardInstance, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.static_control_mystic_order_runtime import (
    MYSTIC_BARRIER_ANNOTATION,
    MYSTIC_BARRIER_CHOOSE_OP,
    MYSTIC_BARRIER_NAME,
    MYSTIC_BARRIER_ORACLE_ID,
    MYSTIC_BARRIER_RESTRICTION_OP,
    MYSTIC_BARRIER_STATS_KEY,
    ORDER_OF_SUCCESSION_CHOOSE_OP,
    ORDER_OF_SUCCESSION_CONTROL_ANNOTATION,
    ORDER_OF_SUCCESSION_DIRECTION_OP,
    ORDER_OF_SUCCESSION_NAME,
    ORDER_OF_SUCCESSION_ORACLE_ID,
    ORDER_OF_SUCCESSION_STATS_KEY,
    MysticBarrierChooseIntent,
    OrderOfSuccessionResolveIntent,
    bind_p2_b4_53_effect,
    mystic_barrier_allowed_attack_defenders,
    mystic_barrier_can_attack,
    mystic_barrier_last_direction,
    nearest_opponent_in_direction,
    seat_order_from,
)


def _make_card(
    object_id: str,
    ref: str,
    *,
    oracle_id: str,
    name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "",
) -> CardInstance:
    anns = {"type_line": type_line} if type_line else {}
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=anns,
        zone=zone,
        owner=owner,
        controller=controller if controller is not None else owner,
    )


def _make_state(seats: tuple[str, ...] = ("p0", "p1", "p2", "p3")) -> SimpleNamespace:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    return SimpleNamespace(
        turn_order=list(seats),
        players=players,
        cards={},
        events=[],
        annotations=[],
        turn_number=1,
    )


def _make_sink(state: SimpleNamespace, actor: str = "p0") -> SimpleNamespace:
    return SimpleNamespace(state=state, actor=actor)


class TestP2Sb173(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_173(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_53.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        names = [h["card_name"] for h in spec["handlers"]]
        self.assertEqual(names, [MYSTIC_BARRIER_NAME, ORDER_OF_SUCCESSION_NAME])
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        for op in (
            MYSTIC_BARRIER_CHOOSE_OP,
            MYSTIC_BARRIER_RESTRICTION_OP,
            ORDER_OF_SUCCESSION_DIRECTION_OP,
            ORDER_OF_SUCCESSION_CHOOSE_OP,
        ):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        self.assertIn(MysticBarrierChooseIntent, CREATION_INTENT_TYPES)
        self.assertIn(OrderOfSuccessionResolveIntent, CREATION_INTENT_TYPES)

    def test_seat_direction_and_eliminated_player_p2_sb_173(self) -> None:
        state = _make_state(("p0", "p1", "p2", "p3"))
        self.assertEqual(seat_order_from(state, "p0", "left"), ("p0", "p1", "p2", "p3"))
        self.assertEqual(seat_order_from(state, "p0", "right"), ("p0", "p3", "p2", "p1"))
        self.assertEqual(nearest_opponent_in_direction(state, "p0", "left"), "p1")
        self.assertEqual(nearest_opponent_in_direction(state, "p0", "right"), "p3")

        state.players["p1"].in_game = False
        self.assertEqual(nearest_opponent_in_direction(state, "p0", "left"), "p2")
        self.assertEqual(seat_order_from(state, "p0", "left"), ("p0", "p2", "p3"))

    def test_mystic_barrier_choose_and_attack_restriction_p2_sb_173(self) -> None:
        state = _make_state(("p0", "p1", "p2", "p3"))
        barrier = _make_card(
            "100",
            "obj_barrier_1",
            oracle_id=MYSTIC_BARRIER_ORACLE_ID,
            name=MYSTIC_BARRIER_NAME,
            owner="p0",
            type_line="Enchantment",
        )
        pw_p1 = _make_card(
            "101",
            "obj_pw_p1",
            oracle_id="00000000-0000-0000-0000-000000000001",
            name="Test Planeswalker 1",
            owner="p1",
            type_line="Legendary Planeswalker",
        )
        pw_p2 = _make_card(
            "102",
            "obj_pw_p2",
            oracle_id="00000000-0000-0000-0000-000000000002",
            name="Test Planeswalker 2",
            owner="p2",
            type_line="Legendary Planeswalker",
        )
        state.cards = {c.object_id: c for c in (barrier, pw_p1, pw_p2)}
        sink = _make_sink(state, actor="p0")

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MYSTIC_BARRIER_CHOOSE_OP)
        effect = {
            "op": MYSTIC_BARRIER_CHOOSE_OP,
            "p2_b4_53_version": 1,
            "player": "p0",
            "_source_object_id": "100",
            "_source_ref": "obj_barrier_1",
        }
        prep = handler.prepare(effect, sink)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, ("left", "right"))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"direction": "up"}, sink)

        comp = handler.complete(prep.continuation_effect, {"direction": "left"}, sink)
        self.assertEqual(len(comp.intents), 1)
        res = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(res["status"], "chosen")
        self.assertEqual(mystic_barrier_last_direction(state, "100"), "left")
        self.assertEqual(
            state.players["p0"].stats[MYSTIC_BARRIER_STATS_KEY][-1]["direction"],
            "left",
        )

        # Attack restriction: p0 may only attack p1 and planeswalkers p1 controls.
        self.assertEqual(mystic_barrier_allowed_attack_defenders(state, "p0"), ("p1",))
        self.assertTrue(mystic_barrier_can_attack(state, "p0", "p1"))
        self.assertFalse(mystic_barrier_can_attack(state, "p0", "p2"))
        self.assertFalse(mystic_barrier_can_attack(state, "p0", "p3"))
        self.assertTrue(mystic_barrier_can_attack(state, "p0", "obj_pw_p1"))
        self.assertFalse(mystic_barrier_can_attack(state, "p0", "obj_pw_p2"))

        # Upkeep change to right flips legal target to p3.
        upkeep_effect = dict(effect, direction="right")
        upkeep_prep = handler.prepare(upkeep_effect, sink)
        self.assertIsNone(upkeep_prep.request)
        execute_creation_intent(sink, upkeep_prep.preparation_intents[0])
        self.assertEqual(mystic_barrier_allowed_attack_defenders(state, "p0"), ("p3",))
        self.assertTrue(mystic_barrier_can_attack(state, "p0", "p3"))
        self.assertFalse(mystic_barrier_can_attack(state, "p0", "p1"))

        # CR 400.7: leaving battlefield / changing object_id clears enforcement.
        barrier.object_id = "200"
        state.cards["200"] = state.cards.pop("100")
        self.assertIsNone(mystic_barrier_last_direction(state, "200"))
        self.assertIsNone(mystic_barrier_allowed_attack_defenders(state, "p0"))

    def test_mystic_barrier_dual_opposite_blocks_attacks_p2_sb_173(self) -> None:
        state = _make_state(("p0", "p1", "p2", "p3"))
        b1 = _make_card(
            "100",
            "obj_b1",
            oracle_id=MYSTIC_BARRIER_ORACLE_ID,
            name=MYSTIC_BARRIER_NAME,
            owner="p0",
            type_line="Enchantment",
        )
        b2 = _make_card(
            "101",
            "obj_b2",
            oracle_id=MYSTIC_BARRIER_ORACLE_ID,
            name=MYSTIC_BARRIER_NAME,
            owner="p1",
            type_line="Enchantment",
        )
        b1.annotations[MYSTIC_BARRIER_ANNOTATION] = {
            "direction": "left",
            "source_object_id": "100",
            "source_ref": "obj_b1",
        }
        b2.annotations[MYSTIC_BARRIER_ANNOTATION] = {
            "direction": "right",
            "source_object_id": "101",
            "source_ref": "obj_b2",
        }
        state.cards = {"100": b1, "101": b2}
        self.assertEqual(mystic_barrier_allowed_attack_defenders(state, "p0"), ())
        self.assertFalse(mystic_barrier_can_attack(state, "p0", "p1"))
        self.assertFalse(mystic_barrier_can_attack(state, "p0", "p3"))

        # In a 2-player game, both left and right point to the sole opponent.
        state.players["p2"].in_game = False
        state.players["p3"].in_game = False
        self.assertEqual(mystic_barrier_allowed_attack_defenders(state, "p0"), ("p1",))
        self.assertTrue(mystic_barrier_can_attack(state, "p0", "p1"))

    def test_order_of_succession_sequential_and_simultaneous_p2_sb_173(self) -> None:
        state = _make_state(("p0", "p1", "p2", "p3"))
        c0 = _make_card("10", "cr_p0", oracle_id="00000000-0000-0000-0000-000000000010", name="Bear 0", owner="p0", type_line="Creature — Bear")
        c1 = _make_card("11", "cr_p1", oracle_id="00000000-0000-0000-0000-000000000011", name="Bear 1", owner="p1", type_line="Creature — Bear")
        c3 = _make_card("13", "cr_p3", oracle_id="00000000-0000-0000-0000-000000000013", name="Bear 3", owner="p3", type_line="Creature — Bear")
        # p2 intentionally controls NO creatures!
        state.cards = {c.object_id: c for c in (c0, c1, c3)}

        registry = default_semantic_choice_registry()
        dir_handler = registry.handler_for_operation(ORDER_OF_SUCCESSION_DIRECTION_OP)
        choose_handler = registry.handler_for_operation(ORDER_OF_SUCCESSION_CHOOSE_OP)

        # Caster is p0; direction chosen is "left" -> order p0, p1, p2, p3.
        dir_effect = {
            "op": ORDER_OF_SUCCESSION_DIRECTION_OP,
            "p2_b4_53_version": 1,
            "player": "p0",
            "_source_object_id": "999",
            "_source_ref": "obj_oos",
        }
        prep = dir_handler.prepare(dir_effect, _make_sink(state, actor="p0"))
        self.assertIsNotNone(prep.request)
        comp = dir_handler.complete(prep.continuation_effect, "left", _make_sink(state, actor="p0"))
        self.assertEqual(len(comp.prepend_effects), 1)

        # Step 0: p0 chooses from p1 -> cr_p1.
        eff0 = comp.prepend_effects[0]
        self.assertEqual(eff0["_actor"], "p0")
        p0_prep = choose_handler.prepare(eff0, _make_sink(state, actor="p0"))
        self.assertEqual(p0_prep.request.choice.legal_refs, ("cr_p1",))
        p0_comp = choose_handler.complete(p0_prep.continuation_effect, {"chosen_ref": "cr_p1"}, _make_sink(state, actor="p0"))
        self.assertEqual(len(p0_comp.prepend_effects), 1)

        # Step 1: p1 has no creatures to choose from p2 -> auto-continues!
        eff1 = p0_comp.prepend_effects[0]
        self.assertEqual(eff1["_actor"], "p1")
        p1_prep = choose_handler.prepare(eff1, _make_sink(state, actor="p1"))
        self.assertIsNone(p1_prep.request)
        self.assertEqual(p1_prep.auto_continue.reason, "next_player_controls_no_creatures")
        self.assertEqual(len(p1_prep.auto_continue.prepend_effects), 1)

        # Step 2: p2 chooses from p3 -> cr_p3.
        eff2 = p1_prep.auto_continue.prepend_effects[0]
        self.assertEqual(eff2["_actor"], "p2")
        p2_prep = choose_handler.prepare(eff2, _make_sink(state, actor="p2"))
        self.assertEqual(p2_prep.request.choice.legal_refs, ("cr_p3",))
        p2_comp = choose_handler.complete(p2_prep.continuation_effect, {"chosen_ref": "cr_p3"}, _make_sink(state, actor="p2"))

        # Step 3: p3 chooses from p0 -> cr_p0, emitting final resolve intent!
        eff3 = p2_comp.prepend_effects[0]
        self.assertEqual(eff3["_actor"], "p3")
        p3_prep = choose_handler.prepare(eff3, _make_sink(state, actor="p3"))
        self.assertEqual(p3_prep.request.choice.legal_refs, ("cr_p0",))
        p3_comp = choose_handler.complete(p3_prep.continuation_effect, {"chosen_ref": "cr_p0"}, _make_sink(state, actor="p3"))
        self.assertEqual(len(p3_comp.intents), 1)
        self.assertEqual(p3_comp.prepend_effects, ())

        res = execute_creation_intent(_make_sink(state, actor="p0"), p3_comp.intents[0])
        self.assertEqual(res["status"], "resolved")
        self.assertEqual(c1.controller, "p0")
        self.assertEqual(c3.controller, "p2")
        self.assertEqual(c0.controller, "p3")
        self.assertEqual(c1.zone, "battlefield")
        self.assertEqual(c3.zone, "battlefield")
        self.assertEqual(c0.zone, "battlefield")
        self.assertEqual(
            c1.annotations[ORDER_OF_SUCCESSION_CONTROL_ANNOTATION]["duration"],
            "indefinite",
        )
        self.assertEqual(len(state.players["p0"].stats[ORDER_OF_SUCCESSION_STATS_KEY]), 1)

    def test_bind_p2_b4_53_effect_p2_sb_173(self) -> None:
        state = _make_state(("p0", "p1"))
        barrier = _make_card(
            "100",
            "obj_barrier_bind",
            oracle_id=MYSTIC_BARRIER_ORACLE_ID,
            name=MYSTIC_BARRIER_NAME,
            owner="p0",
            type_line="Enchantment",
        )
        state.cards["100"] = barrier
        item = StackItem(
            ref="stk_1",
            stack_id="1",
            label="Mystic Barrier",
            kind="trigger",
            controller="p0",
            source_object_id="100",
            card_object_id=None,
            context={"direction": "right"},
        )
        bound = bind_p2_b4_53_effect(
            _make_sink(state, actor="p0"),
            item,
            {"op": MYSTIC_BARRIER_CHOOSE_OP, "p2_b4_53_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["player"], "p0")
        self.assertEqual(bound["_source_object_id"], "100")
        self.assertEqual(bound["_source_ref"], "obj_barrier_bind")
        self.assertEqual(bound["direction"], "right")


if __name__ == "__main__":
    unittest.main()
