"""Unit tests for P2 Stage B batch ``p2-sb-321`` (bundle ``p2-b7-21``).

Covers:
1. Pestilent Haze (b24d1540-ed8b-4df3-abfe-1b8492a58388)
2. Redcap Melee (1b78aa71-b554-45dc-a737-52cd74c3e7f1)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import (
    CardInstance,
    Event,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_pestilent_redcap_runtime import (
    PESTILENT_HAZE_CAPABILITY,
    PESTILENT_HAZE_MODE_MINUS_2,
    PESTILENT_HAZE_MODE_REMOVE_LOYALTY,
    PESTILENT_HAZE_OP,
    PESTILENT_HAZE_STATS_KEY,
    REDCAP_MELEE_CAPABILITY,
    REDCAP_MELEE_OP,
    REDCAP_MELEE_STATS_KEY,
    PestilentHazeIntent,
    RedcapMeleeIntent,
)
from quorune.semantic_runtime.stack_effect_binding import (
    _bind_original_occurrence_result,
)
from tests.common import resolve_pinned_card_db

PESTILENT_HAZE_OID = "b24d1540-ed8b-4df3-abfe-1b8492a58388"
REDCAP_MELEE_OID = "1b78aa71-b554-45dc-a737-52cd74c3e7f1"
SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_21.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any],
    ) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=self.state.revision,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player or actor,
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
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("stack", [])
    return GameState(
        game_id="test-p2-sb-321",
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
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
    colors: tuple[str, ...] | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann: dict[str, Any] = {}
    if type_line:
        ann["type_line"] = type_line
    if colors is not None:
        ann["colors"] = list(colors)
    card = CardInstance(
        object_id=object_id,
        ref=ref,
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
    state.players[ctrl].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
    extra_ctx: dict[str, Any] | None = None,
) -> StackItem:
    ctx: dict[str, Any] = {"effects": [{"op": op, "player": "$controller"}]}
    if extra_ctx:
        ctx.update(extra_ctx)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=source_object_id,
        context=ctx,
    )


class TestP2SB321(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_321(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        by_name = {h["card_name"]: h for h in spec["handlers"]}
        for h in spec["handlers"]:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        ph_rec = self.card_db.by_oracle_id(PESTILENT_HAZE_OID)
        rm_rec = self.card_db.by_oracle_id(REDCAP_MELEE_OID)
        self.assertIsNotNone(ph_rec)
        self.assertIsNotNone(rm_rec)
        self.assertEqual(
            by_name["Pestilent Haze"]["nodes"][0]["match"]["exact_material"],
            ph_rec.oracle_text,
        )
        self.assertEqual(
            by_name["Redcap Melee"]["nodes"][0]["match"]["exact_material"],
            rm_rec.oracle_text,
        )

        registry = default_semantic_choice_registry()
        for op, cap in (
            (PESTILENT_HAZE_OP, PESTILENT_HAZE_CAPABILITY),
            (REDCAP_MELEE_OP, REDCAP_MELEE_CAPABILITY),
        ):
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler)
            self.assertEqual(handler.operation, op)
            self.assertEqual(handler.capability, cap)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability_dependencies)
            self.assertTrue(handler.rule_references)

    def test_stack_effect_binding_p2_sb_321(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)

        ph_item = _make_stack_item(
            stack_id="1",
            ref="stk-ph",
            label="Pestilent Haze",
            controller="p1",
            source_object_id="100",
            op=PESTILENT_HAZE_OP,
            extra_ctx={"mode": PESTILENT_HAZE_MODE_MINUS_2},
        )
        _, bound_ph = _bind_original_occurrence_result(
            sink, ph_item, ph_item.context["effects"][0]
        )
        self.assertEqual(bound_ph["controller"], "p1")
        self.assertEqual(bound_ph["source_ref"], "stk-ph")
        self.assertEqual(bound_ph["mode"], PESTILENT_HAZE_MODE_MINUS_2)

        rm_item = _make_stack_item(
            stack_id="2",
            ref="stk-rm",
            label="Redcap Melee",
            controller="p1",
            source_object_id="101",
            op=REDCAP_MELEE_OP,
            extra_ctx={"targets": ["perm-target"]},
        )
        _, bound_rm = _bind_original_occurrence_result(
            sink, rm_item, rm_item.context["effects"][0]
        )
        self.assertEqual(bound_rm["controller"], "p1")
        self.assertEqual(bound_rm["target_ref"], "perm-target")

    def test_pestilent_haze_minus_2_mode_p2_sb_321(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        c1 = _add_card(
            state,
            object_id="10",
            ref="cre-p1",
            oracle_id=PESTILENT_HAZE_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Bear",
        )
        c2 = _add_card(
            state,
            object_id="11",
            ref="cre-p2",
            oracle_id=PESTILENT_HAZE_OID,
            printed_name="Elf Token",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Elf",
        )
        pw = _add_card(
            state,
            object_id="12",
            ref="pw-p2",
            oracle_id=PESTILENT_HAZE_OID,
            printed_name="Jace Test",
            zone="battlefield",
            owner="p2",
            type_line="Legendary Planeswalker — Jace",
            counters={"loyalty": 4},
        )
        item = _make_stack_item(
            stack_id="10",
            ref="stk-ph-1",
            label="Pestilent Haze",
            controller="p1",
            source_object_id="99",
            op=PESTILENT_HAZE_OP,
        )
        handler = default_semantic_choice_registry().handler_for_operation(PESTILENT_HAZE_OP)
        prep = handler.prepare(sink, item, {"op": PESTILENT_HAZE_OP, "controller": "p1", "source_ref": "stk-ph-1"})
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(
            prep.request.choice.legal_values,
            (PESTILENT_HAZE_MODE_MINUS_2, PESTILENT_HAZE_MODE_REMOVE_LOYALTY),
        )

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, "bogus")

        comp = handler.complete(
            sink, item, prep.continuation_effect, prep.request, PESTILENT_HAZE_MODE_MINUS_2
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], PestilentHazeIntent)
        execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(c1.annotations["temp_power_bonus"], -2)
        self.assertEqual(c1.annotations["temp_toughness_bonus"], -2)
        self.assertEqual(c2.annotations["temp_power_bonus"], -2)
        self.assertEqual(c2.annotations["temp_toughness_bonus"], -2)
        self.assertEqual(pw.counters["loyalty"], 4)
        self.assertEqual(len(state.players["p1"].stats[PESTILENT_HAZE_STATS_KEY]), 1)

    def test_pestilent_haze_remove_loyalty_mode_p2_sb_321(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        pw1 = _add_card(
            state,
            object_id="20",
            ref="pw-1",
            oracle_id=PESTILENT_HAZE_OID,
            printed_name="Liliana Test",
            zone="battlefield",
            owner="p1",
            type_line="Legendary Planeswalker — Liliana",
            counters={"loyalty": 5},
        )
        pw2 = _add_card(
            state,
            object_id="21",
            ref="pw-2",
            oracle_id=PESTILENT_HAZE_OID,
            printed_name="Chandra Test",
            zone="battlefield",
            owner="p2",
            type_line="Legendary Planeswalker — Chandra",
            counters={"loyalty": 1},
        )
        cre = _add_card(
            state,
            object_id="22",
            ref="cre-1",
            oracle_id=PESTILENT_HAZE_OID,
            printed_name="Bear Test",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
        )
        item = _make_stack_item(
            stack_id="20",
            ref="stk-ph-2",
            label="Pestilent Haze",
            controller="p1",
            source_object_id="99",
            op=PESTILENT_HAZE_OP,
        )
        handler = default_semantic_choice_registry().handler_for_operation(PESTILENT_HAZE_OP)
        prep = handler.prepare(
            sink,
            item,
            {
                "op": PESTILENT_HAZE_OP,
                "controller": "p1",
                "source_ref": "stk-ph-2",
                "mode": PESTILENT_HAZE_MODE_REMOVE_LOYALTY,
            },
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        execute_creation_intent(sink, prep.preparation_intents[0])

        self.assertEqual(pw1.counters["loyalty"], 3)
        self.assertEqual(pw2.counters["loyalty"], 0)
        self.assertNotIn("temp_power_bonus", cre.annotations)
        rec = state.players["p1"].stats[PESTILENT_HAZE_STATS_KEY][0]
        self.assertEqual(rec["loyalty_removed"], {"pw-1": 2, "pw-2": 1})

    def test_redcap_melee_red_target_no_sacrifice_p2_sb_321(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        red_cre = _add_card(
            state,
            object_id="30",
            ref="red-cre",
            oracle_id=REDCAP_MELEE_OID,
            printed_name="Red Goblin",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Goblin",
            colors=("R",),
        )
        land = _add_card(
            state,
            object_id="31",
            ref="land-p1",
            oracle_id=REDCAP_MELEE_OID,
            printed_name="Mountain",
            zone="battlefield",
            owner="p1",
            type_line="Basic Land — Mountain",
            colors=(),
        )
        item = _make_stack_item(
            stack_id="30",
            ref="stk-rm-1",
            label="Redcap Melee",
            controller="p1",
            source_object_id="99",
            op=REDCAP_MELEE_OP,
        )
        handler = default_semantic_choice_registry().handler_for_operation(REDCAP_MELEE_OP)
        prep = handler.prepare(
            sink,
            item,
            {
                "op": REDCAP_MELEE_OP,
                "controller": "p1",
                "source_ref": "stk-rm-1",
                "target_ref": "red-cre",
            },
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        execute_creation_intent(sink, prep.preparation_intents[0])

        self.assertEqual(red_cre.marked_damage, 4)
        self.assertEqual(land.zone, "battlefield")
        rec = state.players["p1"].stats[REDCAP_MELEE_STATS_KEY][0]
        self.assertFalse(rec["target_nonred"])
        self.assertIsNone(rec["sacrificed_land_ref"])

    def test_redcap_melee_nonred_target_sacrifices_land_p2_sb_321(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        blue_cre = _add_card(
            state,
            object_id="40",
            ref="blue-cre",
            oracle_id=REDCAP_MELEE_OID,
            printed_name="Blue Wizard",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Wizard",
            colors=("U",),
        )
        land1 = _add_card(
            state,
            object_id="41",
            ref="land-1",
            oracle_id=REDCAP_MELEE_OID,
            printed_name="Mountain A",
            zone="battlefield",
            owner="p1",
            type_line="Basic Land — Mountain",
            colors=(),
        )
        land2 = _add_card(
            state,
            object_id="42",
            ref="land-2",
            oracle_id=REDCAP_MELEE_OID,
            printed_name="Mountain B",
            zone="battlefield",
            owner="p1",
            type_line="Basic Land — Mountain",
            colors=(),
        )
        item = _make_stack_item(
            stack_id="40",
            ref="stk-rm-2",
            label="Redcap Melee",
            controller="p1",
            source_object_id="99",
            op=REDCAP_MELEE_OP,
        )
        handler = default_semantic_choice_registry().handler_for_operation(REDCAP_MELEE_OP)
        # Step 1: target selection
        prep1 = handler.prepare(
            sink, item, {"op": REDCAP_MELEE_OP, "controller": "p1", "source_ref": "stk-rm-2"}
        )
        self.assertIsNotNone(prep1.request)
        self.assertIsInstance(prep1.request.choice, ObjectChoice)
        self.assertEqual(prep1.request.choice.legal_refs, ("blue-cre",))

        comp1 = handler.complete(sink, item, prep1.continuation_effect, prep1.request, "blue-cre")
        self.assertEqual(len(comp1.prepend_effects), 1)

        # Step 2: sacrifice a land
        prep2 = handler.prepare(sink, item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        self.assertIsInstance(prep2.request.choice, ObjectChoice)
        self.assertEqual(prep2.request.choice.legal_refs, ("land-1", "land-2"))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep2.continuation_effect, prep2.request, "blue-cre")

        comp2 = handler.complete(sink, item, prep2.continuation_effect, prep2.request, "land-1")
        self.assertEqual(len(comp2.intents), 1)
        self.assertIsInstance(comp2.intents[0], RedcapMeleeIntent)
        execute_creation_intent(sink, comp2.intents[0])

        self.assertEqual(blue_cre.marked_damage, 4)
        self.assertEqual(land1.zone, "graveyard")
        self.assertIn("41", state.players["p1"].zones["graveyard"])
        self.assertEqual(land2.zone, "battlefield")

    def test_redcap_melee_nonred_planeswalker_no_lands_p2_sb_321(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        pw = _add_card(
            state,
            object_id="50",
            ref="pw-u",
            oracle_id=REDCAP_MELEE_OID,
            printed_name="Teferi Test",
            zone="battlefield",
            owner="p2",
            type_line="Legendary Planeswalker — Teferi",
            colors=("W", "U"),
            counters={"loyalty": 3},
        )
        item = _make_stack_item(
            stack_id="50",
            ref="stk-rm-3",
            label="Redcap Melee",
            controller="p1",
            source_object_id="99",
            op=REDCAP_MELEE_OP,
        )
        handler = default_semantic_choice_registry().handler_for_operation(REDCAP_MELEE_OP)
        prep = handler.prepare(
            sink,
            item,
            {
                "op": REDCAP_MELEE_OP,
                "controller": "p1",
                "source_ref": "stk-rm-3",
                "target_ref": "pw-u",
            },
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        execute_creation_intent(sink, prep.preparation_intents[0])

        self.assertEqual(pw.counters["loyalty"], 0)
        rec = state.players["p1"].stats[REDCAP_MELEE_STATS_KEY][0]
        self.assertTrue(rec["target_nonred"])
        self.assertIsNone(rec["sacrificed_land_ref"])
        self.assertEqual(rec["reason"], "damaged_nonred_no_land_to_sacrifice")

    def test_redcap_melee_missing_target_auto_continues_p2_sb_321(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item(
            stack_id="60",
            ref="stk-rm-4",
            label="Redcap Melee",
            controller="p1",
            source_object_id="99",
            op=REDCAP_MELEE_OP,
        )
        handler = default_semantic_choice_registry().handler_for_operation(REDCAP_MELEE_OP)
        prep = handler.prepare(
            sink,
            item,
            {
                "op": REDCAP_MELEE_OP,
                "controller": "p1",
                "source_ref": "stk-rm-4",
                "target_ref": "gone-ref",
            },
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        execute_creation_intent(sink, prep.preparation_intents[0])

        rec = state.players["p1"].stats[REDCAP_MELEE_STATS_KEY][0]
        self.assertEqual(rec["damage_dealt"], 0)
        self.assertEqual(rec["reason"], "target_missing_or_left_battlefield")


if __name__ == "__main__":
    unittest.main()
