"""Unit tests for P2 Stage B batch ``p2-sb-340`` (``p2-b7-40``).

Covers:
1. Invoke the Firemind ({X}{U}{U}{R}, Sorcery)
2. Savra, Queen of the Golgari ({2}{B}{G}, Legendary Creature — Elf Shaman)
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_invoke_savra_runtime import (
    INVOKE_THE_FIREMIND_EVENT,
    INVOKE_THE_FIREMIND_MODE_DAMAGE,
    INVOKE_THE_FIREMIND_MODE_DRAW,
    INVOKE_THE_FIREMIND_OP,
    INVOKE_THE_FIREMIND_STATS_KEY,
    SAVRA_BLACK_EVENT,
    SAVRA_BLACK_OP,
    SAVRA_BLACK_STATS_KEY,
    SAVRA_GREEN_EVENT,
    SAVRA_GREEN_OP,
    SAVRA_GREEN_STATS_KEY,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

INVOKE_OID = "2037659f-2efe-4321-afaf-961bbec35e9e"
SAVRA_OID = "641db975-cf94-44c6-a391-f540a952e0d8"

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_40.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logs: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logs.append((actor, code, summary, dict(details)))


def _make_state(seats: tuple[str, ...] = ("p1", "p2", "p3")) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True)
        for seat in seats
    }
    for p in players.values():
        p.zones = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
            "stack": [],
        }
    return GameState(
        game_id="test-p2-sb-340",
        config=GameConfig(),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations) if annotations is not None else {},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    zone_seat = ctrl if zone == "battlefield" else owner
    state.players[zone_seat].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    ref: str,
    controller: str,
    source_object_id: str,
    op: str,
    label: str,
    kind: str = "spell",
    extra_effect: dict | None = None,
) -> StackItem:
    effect: dict = {"op": op, "player": "$controller"}
    if extra_effect:
        effect.update(extra_effect)
    return StackItem(
        ref=ref,
        stack_id=ref,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        context={"effects": [effect]},
    )


class TestP2SB340(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_matches_db_and_registry_p2_sb_340(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler_spec in spec["handlers"]:
            self.assertNotIn("oracle_id", handler_spec)
            self.assertNotIn("oracle_text_hash", handler_spec)
        invoke_row = self.card_db.by_oracle_id(INVOKE_OID)
        savra_row = self.card_db.by_oracle_id(SAVRA_OID)
        self.assertIsNotNone(invoke_row)
        self.assertIsNotNone(savra_row)

        invoke_node = spec["handlers"][0]["nodes"][0]
        self.assertEqual(invoke_node["match"]["exact_material"], invoke_row.oracle_text)

        savra_lines = savra_row.oracle_text.splitlines()
        savra_nodes = spec["handlers"][1]["nodes"]
        self.assertEqual(savra_nodes[0]["match"]["exact_material"], savra_lines[0])
        self.assertEqual(savra_nodes[1]["match"]["exact_material"], savra_lines[1])

        for op in (INVOKE_THE_FIREMIND_OP, SAVRA_BLACK_OP, SAVRA_GREEN_OP):
            handler = self.registry.handler_for_operation(op)
            self.assertIsNotNone(handler)
            self.assertEqual(handler.operation, op)
            self.assertTrue(handler.capability)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability_dependencies)
            self.assertTrue(handler.rule_references)

    def test_stack_binding_p2_sb_340(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)

        item_invoke = _make_stack_item(
            ref="stk-inv-1",
            controller="p1",
            source_object_id="obj-inv-1",
            op=INVOKE_THE_FIREMIND_OP,
            label="Invoke the Firemind",
            extra_effect={"x_value": 3, "mode": INVOKE_THE_FIREMIND_MODE_DRAW},
        )
        _bound_item, bound_eff = _bind_original_occurrence_result(
            sink, item_invoke, item_invoke.context["effects"][0]
        )
        self.assertEqual(bound_eff["controller"], "p1")
        self.assertEqual(bound_eff["source_ref"], "stk-inv-1")
        self.assertEqual(bound_eff["x_value"], 3)
        self.assertEqual(bound_eff["mode"], INVOKE_THE_FIREMIND_MODE_DRAW)

        item_savra = _make_stack_item(
            ref="stk-sav-1",
            controller="p1",
            source_object_id="obj-sav-1",
            op=SAVRA_BLACK_OP,
            label="Savra black trigger",
            kind="triggered_ability",
            extra_effect={"sacrificed_ref": "obj-sac-1", "sacrificed_colors": ["B", "G"]},
        )
        _bound_item2, bound_eff2 = _bind_original_occurrence_result(
            sink, item_savra, item_savra.context["effects"][0]
        )
        self.assertEqual(bound_eff2["sacrificed_ref"], "obj-sac-1")
        self.assertEqual(tuple(bound_eff2["sacrificed_colors"]), ("B", "G"))

    def test_invoke_the_firemind_draw_x_and_empty_library_p2_sb_340(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)
        _add_card(state, object_id="lib-1", oracle_id=INVOKE_OID, printed_name="Invoke the Firemind", zone="library", owner="p1")
        _add_card(state, object_id="lib-2", oracle_id=SAVRA_OID, printed_name="Savra, Queen of the Golgari", zone="library", owner="p1")

        handler = self.registry.handler_for_operation(INVOKE_THE_FIREMIND_OP)
        item = _make_stack_item(
            ref="stk-draw",
            controller="p1",
            source_object_id="obj-inv",
            op=INVOKE_THE_FIREMIND_OP,
            label="Invoke the Firemind",
            extra_effect={"x_value": 3, "mode": INVOKE_THE_FIREMIND_MODE_DRAW},
        )
        prep = handler.prepare(sink, item, item.context["effects"][0])
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        completion = handler.complete(sink, item, prep.continuation_effect, None)
        self.assertEqual(len(completion.intents), 1)
        _actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(details["drawn_count"], 2)
        self.assertEqual(details["empty_draw_attempts"], 1)
        self.assertEqual(len(state.players["p1"].zones["hand"]), 2)
        self.assertEqual(state.players["p1"].zones["library"], [])
        self.assertEqual(len(state.players["p1"].stats[INVOKE_THE_FIREMIND_STATS_KEY]), 1)
        self.assertTrue(any(code == INVOKE_THE_FIREMIND_EVENT for _, code, _, _ in sink.logs))

    def test_invoke_the_firemind_modal_prompt_to_damage_player_p2_sb_340(self) -> None:
        state = _make_state(("p1", "p2"))
        state.players["p2"].life = 20
        sink = _FakeSink(state, self.card_db)
        handler = self.registry.handler_for_operation(INVOKE_THE_FIREMIND_OP)
        item = _make_stack_item(
            ref="stk-modal",
            controller="p1",
            source_object_id="obj-inv",
            op=INVOKE_THE_FIREMIND_OP,
            label="Invoke the Firemind",
            extra_effect={"x_value": 4},
        )
        prep1 = handler.prepare(sink, item, item.context["effects"][0])
        self.assertIsNotNone(prep1.request)
        comp1 = handler.complete(sink, item, prep1.continuation_effect, {"mode": INVOKE_THE_FIREMIND_MODE_DAMAGE})
        self.assertEqual(len(comp1.prepend_effects), 1)

        prep2 = handler.prepare(sink, item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        self.assertIn("p2", prep2.request.choice.legal_values)

        comp2 = handler.complete(sink, item, prep2.continuation_effect, {"target_ref": "p2"})
        self.assertEqual(len(comp2.intents), 1)
        _actor, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(details["damage_dealt"], 4)
        self.assertEqual(details["target_kind"], "player")
        self.assertFalse(details["fizzled"])
        self.assertEqual(state.players["p2"].life, 16)

    def test_invoke_the_firemind_damage_creature_planeswalker_and_fizzle_p2_sb_340(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)
        creature = _add_card(
            state,
            object_id="cr-1",
            oracle_id=SAVRA_OID,
            printed_name="Savra, Queen of the Golgari",
            zone="battlefield",
            owner="p2",
        )
        pw = _add_card(
            state,
            object_id="pw-1",
            oracle_id=SAVRA_OID,
            printed_name="Test Planeswalker",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Legendary Planeswalker — Test", "loyalty": 5},
        )
        handler = self.registry.handler_for_operation(INVOKE_THE_FIREMIND_OP)

        # Creature damage
        item_c = _make_stack_item(
            ref="stk-c",
            controller="p1",
            source_object_id="obj-inv",
            op=INVOKE_THE_FIREMIND_OP,
            label="Invoke the Firemind",
            extra_effect={"x_value": 2, "mode": INVOKE_THE_FIREMIND_MODE_DAMAGE, "target_ref": "cr-1"},
        )
        prep_c = handler.prepare(sink, item_c, item_c.context["effects"][0])
        comp_c = handler.complete(sink, item_c, prep_c.continuation_effect, None)
        execute_creation_intent(sink, comp_c.intents[0])
        self.assertEqual(creature.marked_damage, 2)

        # Planeswalker damage
        item_pw = _make_stack_item(
            ref="stk-pw",
            controller="p1",
            source_object_id="obj-inv",
            op=INVOKE_THE_FIREMIND_OP,
            label="Invoke the Firemind",
            extra_effect={"x_value": 3, "mode": INVOKE_THE_FIREMIND_MODE_DAMAGE, "target_ref": "pw-1"},
        )
        prep_pw = handler.prepare(sink, item_pw, item_pw.context["effects"][0])
        comp_pw = handler.complete(sink, item_pw, prep_pw.continuation_effect, None)
        execute_creation_intent(sink, comp_pw.intents[0])
        self.assertEqual(pw.annotations["loyalty"], 2)

        # Fizzle when target is no longer on battlefield
        creature.zone = "graveyard"
        item_f = _make_stack_item(
            ref="stk-f",
            controller="p1",
            source_object_id="obj-inv",
            op=INVOKE_THE_FIREMIND_OP,
            label="Invoke the Firemind",
            extra_effect={"x_value": 2, "mode": INVOKE_THE_FIREMIND_MODE_DAMAGE, "target_ref": "cr-1"},
        )
        prep_f = handler.prepare(sink, item_f, item_f.context["effects"][0])
        comp_f = handler.complete(sink, item_f, prep_f.continuation_effect, None)
        _actor, details_f = execute_creation_intent(sink, comp_f.intents[0])
        self.assertTrue(details_f["fizzled"])
        self.assertEqual(details_f["damage_dealt"], 0)

    def test_savra_black_sacrifice_pay_and_decline_p2_sb_340(self) -> None:
        state = _make_state(("p1", "p2", "p3"))
        state.players["p1"].life = 10
        sink = _FakeSink(state, self.card_db)

        sac = _add_card(
            state,
            object_id="savra-sac",
            oracle_id=SAVRA_OID,
            printed_name="Savra, Queen of the Golgari",
            zone="graveyard",
            owner="p1",
        )
        p2_c1 = _add_card(state, object_id="p2-c1", oracle_id=SAVRA_OID, printed_name="Bear A", zone="battlefield", owner="p2")
        p2_c2 = _add_card(state, object_id="p2-c2", oracle_id=SAVRA_OID, printed_name="Bear B", zone="battlefield", owner="p2")
        # p3 controls no creatures

        handler = self.registry.handler_for_operation(SAVRA_BLACK_OP)
        item = _make_stack_item(
            ref="stk-sav-b",
            controller="p1",
            source_object_id="savra-obj",
            op=SAVRA_BLACK_OP,
            label="Savra black trigger",
            kind="triggered_ability",
            extra_effect={"sacrificed_ref": sac.object_id},
        )

        # Decline first
        prep_d = handler.prepare(sink, item, item.context["effects"][0])
        self.assertIsNotNone(prep_d.request)
        comp_d = handler.complete(sink, item, prep_d.continuation_effect, {"pay_life": "decline"})
        _a, det_d = execute_creation_intent(sink, comp_d.intents[0])
        self.assertFalse(det_d["paid_life"])
        self.assertEqual(state.players["p1"].life, 10)
        self.assertEqual(p2_c1.zone, "battlefield")
        self.assertEqual(p2_c2.zone, "battlefield")

        # Pay 2 life, p2 chooses p2-c2
        prep_p = handler.prepare(sink, item, item.context["effects"][0])
        comp_p = handler.complete(
            sink,
            item,
            prep_p.continuation_effect,
            {"pay_life": "pay", "opponent_choices": {"p2": "p2-c2"}},
        )
        _a2, det_p = execute_creation_intent(sink, comp_p.intents[0])
        self.assertTrue(det_p["paid_life"])
        self.assertEqual(det_p["life_paid"], 2)
        self.assertEqual(state.players["p1"].life, 8)
        self.assertEqual(det_p["sacrificed_by_player"], {"p2": "p2-c2"})
        self.assertEqual(p2_c2.zone, "graveyard")
        self.assertEqual(p2_c1.zone, "battlefield")
        self.assertEqual(len(state.players["p1"].stats[SAVRA_BLACK_STATS_KEY]), 2)
        self.assertTrue(any(code == SAVRA_BLACK_EVENT for _, code, _, _ in sink.logs))

    def test_savra_black_insufficient_life_and_color_gate_p2_sb_340(self) -> None:
        state = _make_state(("p1", "p2"))
        state.players["p1"].life = 1
        sink = _FakeSink(state, self.card_db)

        _add_card(state, object_id="b-sac", oracle_id=SAVRA_OID, printed_name="Savra, Queen of the Golgari", zone="graveyard", owner="p1")
        _add_card(state, object_id="r-sac", oracle_id=SAVRA_OID, printed_name="Red Creature", zone="graveyard", owner="p1", annotations={"colors": ["R"]})
        opp_cr = _add_card(state, object_id="opp-c", oracle_id=SAVRA_OID, printed_name="Opp Creature", zone="battlefield", owner="p2")

        handler = self.registry.handler_for_operation(SAVRA_BLACK_OP)

        # Insufficient life (< 2)
        item_low = _make_stack_item(
            ref="stk-low",
            controller="p1",
            source_object_id="savra-obj",
            op=SAVRA_BLACK_OP,
            label="Savra black trigger",
            kind="triggered_ability",
            extra_effect={"sacrificed_ref": "b-sac"},
        )
        prep_low = handler.prepare(sink, item_low, item_low.context["effects"][0])
        self.assertIsNone(prep_low.request)
        self.assertEqual(prep_low.auto_continue.reason, "insufficient_life_to_pay")
        comp_low = handler.complete(sink, item_low, prep_low.continuation_effect, None)
        _a, det_low = execute_creation_intent(sink, comp_low.intents[0])
        self.assertFalse(det_low["paid_life"])
        self.assertEqual(state.players["p1"].life, 1)
        self.assertEqual(opp_cr.zone, "battlefield")

        # Non-black creature
        state.players["p1"].life = 20
        item_nb = _make_stack_item(
            ref="stk-nb",
            controller="p1",
            source_object_id="savra-obj",
            op=SAVRA_BLACK_OP,
            label="Savra black trigger",
            kind="triggered_ability",
            extra_effect={"sacrificed_ref": "r-sac"},
        )
        prep_nb = handler.prepare(sink, item_nb, item_nb.context["effects"][0])
        self.assertIsNone(prep_nb.request)
        self.assertEqual(prep_nb.auto_continue.reason, "sacrificed_creature_not_black")

    def test_savra_green_sacrifice_gain_decline_and_color_gate_p2_sb_340(self) -> None:
        state = _make_state(("p1", "p2"))
        state.players["p1"].life = 15
        sink = _FakeSink(state, self.card_db)

        _add_card(state, object_id="g-sac", oracle_id=SAVRA_OID, printed_name="Savra, Queen of the Golgari", zone="graveyard", owner="p1")
        _add_card(state, object_id="u-sac", oracle_id=SAVRA_OID, printed_name="Blue Creature", zone="graveyard", owner="p1", annotations={"colors": ["U"]})

        handler = self.registry.handler_for_operation(SAVRA_GREEN_OP)
        item_g = _make_stack_item(
            ref="stk-sav-g",
            controller="p1",
            source_object_id="savra-obj",
            op=SAVRA_GREEN_OP,
            label="Savra green trigger",
            kind="triggered_ability",
            extra_effect={"sacrificed_ref": "g-sac"},
        )

        # Gain 2 life
        prep_g = handler.prepare(sink, item_g, item_g.context["effects"][0])
        self.assertIsNotNone(prep_g.request)
        comp_g = handler.complete(sink, item_g, prep_g.continuation_effect, {"gain_life": "gain"})
        _a, det_g = execute_creation_intent(sink, comp_g.intents[0])
        self.assertTrue(det_g["gained_life"])
        self.assertEqual(det_g["life_gained"], 2)
        self.assertEqual(state.players["p1"].life, 17)

        # Decline
        comp_d = handler.complete(sink, item_g, prep_g.continuation_effect, {"gain_life": "decline"})
        _a2, det_d = execute_creation_intent(sink, comp_d.intents[0])
        self.assertFalse(det_d["gained_life"])
        self.assertEqual(state.players["p1"].life, 17)
        self.assertEqual(len(state.players["p1"].stats[SAVRA_GREEN_STATS_KEY]), 2)
        self.assertTrue(any(code == SAVRA_GREEN_EVENT for _, code, _, _ in sink.logs))

        # Non-green color gate
        item_u = _make_stack_item(
            ref="stk-sav-u",
            controller="p1",
            source_object_id="savra-obj",
            op=SAVRA_GREEN_OP,
            label="Savra green trigger",
            kind="triggered_ability",
            extra_effect={"sacrificed_ref": "u-sac"},
        )
        prep_u = handler.prepare(sink, item_u, item_u.context["effects"][0])
        self.assertIsNone(prep_u.request)
        self.assertEqual(prep_u.auto_continue.reason, "sacrificed_creature_not_green")


if __name__ == "__main__":
    unittest.main()
