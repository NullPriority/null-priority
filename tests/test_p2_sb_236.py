"""Stage B tests for P2 Batch 5 ``p2-sb-236`` (``p2-b5-56``).

Covers:
1. Ruinous Waterbending (``7d3a0216-871b-4c1b-adb1-de99b832f577``)
2. Tui and La, Moon and Ocean (``781c9391-0322-40ad-8050-07151e2e6fc7``)
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.mana_casting_07_runtime import (
    RUINOUS_WATERBENDING_ADDITIONAL_COST_OP,
    RUINOUS_WATERBENDING_DEBUFF_ANNOTATION,
    RUINOUS_WATERBENDING_DELAYED_TRIGGER_STATS_KEY,
    RUINOUS_WATERBENDING_NAME,
    RUINOUS_WATERBENDING_OP,
    RUINOUS_WATERBENDING_ORACLE_ID,
    RUINOUS_WATERBENDING_STATS_KEY,
    TUI_AND_LA_NAME,
    TUI_AND_LA_ORACLE_ID,
    TUI_AND_LA_TAPPED_OP,
    TUI_AND_LA_UNTAPPED_OP,
    P2_B5_56_OPS,
    RuinousWaterbendingAdditionalCostIntent,
    RuinousWaterbendingIntent,
    TuiAndLaTappedIntent,
    TuiAndLaUntappedIntent,
    bind_p2_b5_56_effect,
    legal_waterbend_tap_candidates,
    resolve_ruinous_waterbending_dies_trigger,
    ruinous_waterbending_additional_cost_was_paid,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

_WIRE_SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b5_56.json"
)

_SOL_RING_ORACLE_ID = "6ad8011d-3471-4369-9d68-b264cc027487"
_GRIZZLY_BEARS_ORACLE_ID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
_ISLAND_ORACLE_ID = "b2c6aa39-2d2a-459c-a555-fb48ba993373"


def _strip_reminder(text: str) -> str:
    return re.sub(r"\s*\([^)]*\)", "", text).strip()


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logged: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logged.append((actor, code, summary, dict(details)))


def _make_state(
    *,
    cards: dict[str, CardInstance] | None = None,
    turn_sequence: int = 1,
) -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    p1.life = 40
    p2.life = 40
    state = GameState(
        game_id="game_sb_236",
        config=GameConfig(seed=236),
        turn_order=["p1", "p2"],
        players={"p1": p1, "p2": p2},
        cards=dict(cards or {}),
        deck_names={"p1": "D1", "p2": "D2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = "p1"
    state.turn_sequence = turn_sequence
    return state


def _make_card(
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    *,
    zone: str = "battlefield",
    owner: str = "p1",
    controller: str = "p1",
    tapped: bool = False,
    annotations: dict[str, Any] | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=str(object_id),
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=controller,
    )
    card.tapped = tapped
    card.counters = {}
    return card


def _make_stack_item(ref: str, op: str, controller: str = "p1", **extra: Any) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id="1",
        label=op,
        controller=controller,
        source_object_id="src_1",
        op=op,
        effect_fields={"player": "$controller", **extra},
    )


class TestP2Sb236(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_matches_db_p2_sb_236(self) -> None:
        spec = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(
            set(handlers.keys()),
            {RUINOUS_WATERBENDING_NAME, TUI_AND_LA_NAME},
        )
        for name, oid in (
            (RUINOUS_WATERBENDING_NAME, RUINOUS_WATERBENDING_ORACLE_ID),
            (TUI_AND_LA_NAME, TUI_AND_LA_ORACLE_ID),
        ):
            handler = handlers[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            rec = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            db_lines = [
                _strip_reminder(line)
                for line in rec.oracle_text.splitlines()
                if line.strip()
            ]
            spec_lines = [n["match"]["exact_material"] for n in handler["nodes"]]
            self.assertEqual(spec_lines, db_lines)

    def test_registry_and_binder_p2_sb_236(self) -> None:
        for op in P2_B5_56_OPS:
            self.assertIn(op, self.registry.operations)
            handler = self.registry.handler_for_operation(op)
            self.assertIsNotNone(handler)

        state = _make_state(turn_sequence=3)
        sink = _FakeSink(state, self.card_db)
        for op in P2_B5_56_OPS:
            item = _make_stack_item("stk_1", op, controller="p1")
            bound = bind_p2_b5_56_effect(sink, item, {"op": op, "player": "$controller"})
            self.assertIsNotNone(bound)
            self.assertEqual(bound["controller"], "p1")
            self.assertEqual(bound["turn_sequence"], 3)

    def test_ruinous_waterbending_declined_p2_sb_236(self) -> None:
        c1 = _make_card("1", "bear_p1", _GRIZZLY_BEARS_ORACLE_ID, "Grizzly Bears", owner="p1", controller="p1")
        c2 = _make_card("2", "bear_p2", _GRIZZLY_BEARS_ORACLE_ID, "Grizzly Bears", owner="p2", controller="p2")
        art = _make_card("3", "sol_p1", _SOL_RING_ORACLE_ID, "Sol Ring", owner="p1", controller="p1")
        state = _make_state(cards={"1": c1, "2": c2, "3": art}, turn_sequence=2)
        sink = _FakeSink(state, self.card_db)

        item = _make_stack_item("rw_1", RUINOUS_WATERBENDING_ADDITIONAL_COST_OP, controller="p1", generic_cost=4)
        h_cost = self.registry.handler_for_operation(RUINOUS_WATERBENDING_ADDITIONAL_COST_OP)
        prep = h_cost.prepare(sink, item, {"op": RUINOUS_WATERBENDING_ADDITIONAL_COST_OP, "controller": "p1", "source_ref": "rw_1", "generic_cost": 4})
        self.assertIsNotNone(prep.request)
        comp = h_cost.complete(sink, item, prep.continuation_effect, "decline")
        self.assertEqual(len(comp.intents), 1)
        execute_creation_intent(sink, comp.intents[0])

        self.assertFalse(ruinous_waterbending_additional_cost_was_paid(state, "p1", "rw_1"))
        self.assertFalse(art.tapped)

        h_res = self.registry.handler_for_operation(RUINOUS_WATERBENDING_OP)
        res_prep = h_res.prepare(sink, item, {"op": RUINOUS_WATERBENDING_OP, "controller": "p1", "source_ref": "rw_1"})
        self.assertIsNone(res_prep.request)
        res_comp = h_res.complete(sink, item, res_prep.continuation_effect, None)
        _, details = execute_creation_intent(sink, res_comp.intents[0])

        self.assertEqual(set(details["affected_refs"]), {"bear_p1", "bear_p2"})
        self.assertFalse(details["delayed_trigger_registered"])
        self.assertEqual(c1.annotations[RUINOUS_WATERBENDING_DEBUFF_ANNOTATION][0]["power_delta"], -2)
        self.assertEqual(c2.annotations[RUINOUS_WATERBENDING_DEBUFF_ANNOTATION][0]["toughness_delta"], -2)
        self.assertNotIn(RUINOUS_WATERBENDING_DEBUFF_ANNOTATION, art.annotations)

        fired = resolve_ruinous_waterbending_dies_trigger(sink, dying_ref="bear_p2", dying_is_creature=True, turn_sequence=2)
        self.assertEqual(fired, [])
        self.assertEqual(state.players["p1"].life, 40)

    def test_ruinous_waterbending_paid_waterbend_and_dies_trigger_p2_sb_236(self) -> None:
        c1 = _make_card("1", "bear_p1", _GRIZZLY_BEARS_ORACLE_ID, "Grizzly Bears", owner="p1", controller="p1")
        c2 = _make_card("2", "bear_p2", _GRIZZLY_BEARS_ORACLE_ID, "Grizzly Bears", owner="p2", controller="p2")
        art = _make_card("3", "sol_p1", _SOL_RING_ORACLE_ID, "Sol Ring", owner="p1", controller="p1")
        land = _make_card("4", "island_p1", _ISLAND_ORACLE_ID, "Island", owner="p1", controller="p1")
        state = _make_state(cards={"1": c1, "2": c2, "3": art, "4": land}, turn_sequence=4)
        sink = _FakeSink(state, self.card_db)

        candidates = legal_waterbend_tap_candidates(sink, "p1")
        self.assertEqual(candidates, ("bear_p1", "sol_p1"))

        cost_intent = RuinousWaterbendingAdditionalCostIntent(
            actor="p1",
            source_ref="rw_paid",
            tap_refs=("bear_p1", "sol_p1"),
            mana_paid=2,
            generic_cost=4,
            turn_sequence=4,
        )
        execute_creation_intent(sink, cost_intent)
        self.assertTrue(ruinous_waterbending_additional_cost_was_paid(state, "p1", "rw_paid"))
        self.assertTrue(c1.tapped)
        self.assertTrue(art.tapped)
        self.assertFalse(land.tapped)

        res_intent = RuinousWaterbendingIntent(
            actor="p1",
            source_ref="rw_paid",
            power_delta=-2,
            toughness_delta=-2,
            life_gain=1,
            additional_cost_paid=False,
            turn_sequence=4,
        )
        _, details = execute_creation_intent(sink, res_intent)
        self.assertTrue(details["additional_cost_paid"])
        self.assertTrue(details["delayed_trigger_registered"])
        self.assertEqual(len(state.players["p1"].stats[RUINOUS_WATERBENDING_DELAYED_TRIGGER_STATS_KEY]), 1)

        # Noncreature dying does not trigger.
        self.assertEqual(
            resolve_ruinous_waterbending_dies_trigger(sink, dying_ref="sol_p1", dying_is_creature=False, turn_sequence=4),
            [],
        )
        self.assertEqual(state.players["p1"].life, 40)

        # Two creatures dying this turn gain 1 life each.
        fired1 = resolve_ruinous_waterbending_dies_trigger(sink, dying_ref="bear_p1", dying_is_creature=True, turn_sequence=4)
        fired2 = resolve_ruinous_waterbending_dies_trigger(sink, dying_ref="bear_p2", dying_is_creature=True, turn_sequence=4)
        self.assertEqual(len(fired1), 1)
        self.assertEqual(len(fired2), 1)
        self.assertEqual(state.players["p1"].life, 42)

        # Next turn does not trigger.
        fired_next = resolve_ruinous_waterbending_dies_trigger(sink, dying_ref="bear_p2", dying_is_creature=True, turn_sequence=5)
        self.assertEqual(fired_next, [])
        self.assertEqual(state.players["p1"].life, 42)

    def test_ruinous_waterbending_invalid_waterbend_p2_sb_236(self) -> None:
        tapped_art = _make_card("1", "sol_tapped", _SOL_RING_ORACLE_ID, "Sol Ring", owner="p1", controller="p1", tapped=True)
        state = _make_state(cards={"1": tapped_art}, turn_sequence=1)
        sink = _FakeSink(state, self.card_db)

        bad_tapped = RuinousWaterbendingAdditionalCostIntent(
            actor="p1",
            source_ref="rw_bad",
            tap_refs=("sol_tapped",),
            mana_paid=3,
            generic_cost=4,
            turn_sequence=1,
        )
        _, d1 = execute_creation_intent(sink, bad_tapped)
        self.assertFalse(d1["additional_cost_paid"])
        self.assertFalse(state.players["p1"].stats[RUINOUS_WATERBENDING_STATS_KEY]["rw_bad"])

        short_pay = RuinousWaterbendingAdditionalCostIntent(
            actor="p1",
            source_ref="rw_short",
            tap_refs=(),
            mana_paid=3,
            generic_cost=4,
            turn_sequence=1,
        )
        _, d2 = execute_creation_intent(sink, short_pay)
        self.assertFalse(d2["additional_cost_paid"])

    def test_tui_and_la_tapped_draws_card_p2_sb_236(self) -> None:
        tui = _make_card("1", "tui_1", TUI_AND_LA_ORACLE_ID, TUI_AND_LA_NAME, zone="battlefield", owner="p1", controller="p1")
        lib_card = _make_card("2", "isl_lib", _ISLAND_ORACLE_ID, "Island", zone="library", owner="p1", controller="p1")
        state = _make_state(cards={"1": tui, "2": lib_card}, turn_sequence=2)
        state.players["p1"].zones["battlefield"] = ["1"]
        state.players["p1"].zones["library"] = ["2"]
        state.players["p1"].zones["hand"] = []
        sink = _FakeSink(state, self.card_db)

        item = _make_stack_item("stk_tap", TUI_AND_LA_TAPPED_OP, controller="p1")
        h_tap = self.registry.handler_for_operation(TUI_AND_LA_TAPPED_OP)
        prep = h_tap.prepare(sink, item, {"op": TUI_AND_LA_TAPPED_OP, "controller": "p1", "source_ref": "tui_1"})
        self.assertIsNone(prep.request)
        comp = h_tap.complete(sink, item, prep.continuation_effect, None)
        _, details = execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(details["draw_count"], 1)
        self.assertFalse(details["empty_library"])
        self.assertEqual(lib_card.zone, "hand")
        self.assertIn("2", state.players["p1"].zones["hand"])

        # Empty library handled gracefully.
        _, d_empty = execute_creation_intent(
            sink,
            TuiAndLaTappedIntent(actor="p1", source_ref="tui_1", draw_count=1, turn_sequence=2),
        )
        self.assertEqual(d_empty["draw_count"], 0)
        self.assertTrue(d_empty["empty_library"])

    def test_tui_and_la_untapped_adds_counter_p2_sb_236(self) -> None:
        tui = _make_card("1", "tui_1", TUI_AND_LA_ORACLE_ID, TUI_AND_LA_NAME, zone="battlefield", owner="p1", controller="p1")
        state = _make_state(cards={"1": tui}, turn_sequence=3)
        state.players["p1"].zones["battlefield"] = ["1"]
        sink = _FakeSink(state, self.card_db)

        item = _make_stack_item("stk_untap", TUI_AND_LA_UNTAPPED_OP, controller="p1")
        h_untap = self.registry.handler_for_operation(TUI_AND_LA_UNTAPPED_OP)
        prep = h_untap.prepare(sink, item, {"op": TUI_AND_LA_UNTAPPED_OP, "controller": "p1", "source_ref": "tui_1"})
        self.assertIsNone(prep.request)
        comp = h_untap.complete(sink, item, prep.continuation_effect, None)
        _, d1 = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(d1["applied"])
        self.assertEqual(d1["new_total"], 1)
        self.assertEqual(tui.counters["+1/+1"], 1)

        # Second untap stacks counter.
        _, d2 = execute_creation_intent(
            sink,
            TuiAndLaUntappedIntent(actor="p1", source_ref="tui_1", counter_count=1, turn_sequence=4),
        )
        self.assertEqual(d2["new_total"], 2)
        self.assertEqual(tui.counters["+1/+1"], 2)

        # Left battlefield -> no-op.
        tui.zone = "graveyard"
        _, d3 = execute_creation_intent(
            sink,
            TuiAndLaUntappedIntent(actor="p1", source_ref="tui_1", counter_count=1, turn_sequence=5),
        )
        self.assertFalse(d3["applied"])


if __name__ == "__main__":
    unittest.main()
