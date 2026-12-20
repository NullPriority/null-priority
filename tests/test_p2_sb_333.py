"""Unit tests for P2 Stage B batch ``p2-sb-333`` (``p2-b7-33``):
1. Blood for Bones
2. Combine Guildmage
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_tokens_counters_15_runtime import (
    BLOOD_FOR_BONES_COST_EVENT,
    BLOOD_FOR_BONES_COST_OP,
    BLOOD_FOR_BONES_OP,
    BLOOD_FOR_BONES_PHASE_RAISE_DEAD,
    BLOOD_FOR_BONES_RAISE_DEAD_EVENT,
    BLOOD_FOR_BONES_REANIMATE_EVENT,
    COMBINE_GUILDMAGE_ETB_EVENT,
    COMBINE_GUILDMAGE_ETB_OP,
    COMBINE_GUILDMAGE_MOVE_EVENT,
    COMBINE_GUILDMAGE_MOVE_OP,
    BloodForBonesRaiseDeadIntent,
    BloodForBonesReanimateIntent,
    BloodForBonesSacrificeCostIntent,
    CombineGuildmageEtbCounterIntent,
    CombineGuildmageMoveCounterIntent,
    combine_guildmage_etb_counter_bonus,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

BLOOD_FOR_BONES_OID = "fc7439ec-32e3-47db-9ff4-6eb84cb33d89"
COMBINE_GUILDMAGE_OID = "90abb55d-5c05-453f-b4a6-c0741dc36694"

SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_33.json"
)


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
                active_player=str(getattr(self.state, "active_player", actor) or actor),
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2"),
    active_player: str = "p1",
    seed: int = 333,
) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    state = GameState(
        game_id="test-p2-sb-333",
        config=GameConfig(seed=seed),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = active_player
    state.turn_sequence = 1
    return state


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
    annotations: dict | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ctrl = owner if controller is None else controller
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations) if annotations is not None else {},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    if counters:
        card.counters = dict(counters)
    state.cards[object_id] = card
    zone_owner = ctrl if zone == "battlefield" else owner
    state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
    context_extra: dict | None = None,
) -> StackItem:
    ctx: dict = {"effects": [{"op": op}]}
    if context_extra:
        ctx.update(context_extra)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=source_object_id,
        context=ctx,
    )


class TestP2Sb333(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def _add_guildmage(
        self,
        state: GameState,
        object_id: str,
        ref: str,
        zone: str,
        owner: str,
        *,
        controller: str | None = None,
        counters: dict[str, int] | None = None,
    ) -> CardInstance:
        return _add_card(
            state,
            object_id=object_id,
            ref=ref,
            oracle_id=COMBINE_GUILDMAGE_OID,
            printed_name="Combine Guildmage",
            zone=zone,
            owner=owner,
            controller=controller,
            counters=counters,
        )

    def test_wire_spec_matches_db_p2_sb_333(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(by_name), {"Blood for Bones", "Combine Guildmage"})

        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        bfb_rec = self.card_db.by_oracle_id(BLOOD_FOR_BONES_OID)
        self.assertIsNotNone(bfb_rec)
        bfb_lines = [line.strip() for line in bfb_rec.oracle_text.splitlines() if line.strip()]
        bfb_exact = [n["match"]["exact_material"] for n in by_name["Blood for Bones"]["nodes"]]
        self.assertEqual(bfb_exact, bfb_lines)

        cg_rec = self.card_db.by_oracle_id(COMBINE_GUILDMAGE_OID)
        self.assertIsNotNone(cg_rec)
        cg_lines = [line.strip() for line in cg_rec.oracle_text.splitlines() if line.strip()]
        cg_exact = [n["match"]["exact_material"] for n in by_name["Combine Guildmage"]["nodes"]]
        self.assertEqual(cg_exact, cg_lines)

    def test_registry_handlers_registered_p2_sb_333(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (
            BLOOD_FOR_BONES_COST_OP,
            BLOOD_FOR_BONES_OP,
            COMBINE_GUILDMAGE_ETB_OP,
            COMBINE_GUILDMAGE_MOVE_OP,
        ):
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing handler for {op}")
            self.assertEqual(handler.operation, op)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability)
            self.assertTrue(handler.capability_dependencies)
            self.assertTrue(handler.rule_references)

    def test_blood_for_bones_cost_choice_and_sacrifice_p2_sb_333(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        sac = self._add_guildmage(state, "1", "obj-sac", "battlefield", "p1")
        self._add_guildmage(state, "2", "obj-opp", "battlefield", "p2")
        item = _make_stack_item(
            stack_id="10",
            ref="stk-bfb",
            label="Blood for Bones",
            controller="p1",
            source_object_id="99",
            op=BLOOD_FOR_BONES_COST_OP,
        )
        handler = default_semantic_choice_registry().handler_for_operation(BLOOD_FOR_BONES_COST_OP)
        prep = handler.prepare(sink, item, {"op": BLOOD_FOR_BONES_COST_OP, "controller": "p1", "source_ref": "stk-bfb"})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.zones, ("battlefield",))
        self.assertEqual(prep.request.choice.legal_refs, ("obj-sac",))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, "obj-opp")

        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, "obj-sac")
        self.assertEqual(len(comp.intents), 1)
        intent = comp.intents[0]
        self.assertIsInstance(intent, BloodForBonesSacrificeCostIntent)
        execute_creation_intent(sink, intent)
        self.assertEqual(sac.zone, "graveyard")
        self.assertIn(sac.object_id, state.players["p1"].zones["graveyard"])
        self.assertTrue(any(e.code == BLOOD_FOR_BONES_COST_EVENT for e in state.events))

    def test_blood_for_bones_cost_empty_and_prebound_p2_sb_333(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item(
            stack_id="11",
            ref="stk-bfb",
            label="Blood for Bones",
            controller="p1",
            source_object_id="99",
            op=BLOOD_FOR_BONES_COST_OP,
        )
        handler = default_semantic_choice_registry().handler_for_operation(BLOOD_FOR_BONES_COST_OP)
        prep_empty = handler.prepare(sink, item, {"op": BLOOD_FOR_BONES_COST_OP, "controller": "p1", "source_ref": "stk-bfb"})
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)
        self.assertEqual(prep_empty.preparation_intents, ())

        sac = self._add_guildmage(state, "1", "obj-sac", "battlefield", "p1")
        prep_prebound = handler.prepare(
            sink,
            item,
            {
                "op": BLOOD_FOR_BONES_COST_OP,
                "controller": "p1",
                "source_ref": "stk-bfb",
                "sacrifice_ref": "obj-sac",
            },
        )
        self.assertIsNone(prep_prebound.request)
        self.assertEqual(len(prep_prebound.preparation_intents), 1)
        execute_creation_intent(sink, prep_prebound.preparation_intents[0])
        self.assertEqual(sac.zone, "graveyard")

    def test_blood_for_bones_two_step_reanimate_and_raise_dead_p2_sb_333(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        c1 = self._add_guildmage(state, "1", "gy-1", "graveyard", "p1")
        c2 = self._add_guildmage(state, "2", "gy-2", "graveyard", "p1")
        item = _make_stack_item(
            stack_id="12",
            ref="stk-bfb",
            label="Blood for Bones",
            controller="p1",
            source_object_id="99",
            op=BLOOD_FOR_BONES_OP,
        )
        handler = default_semantic_choice_registry().handler_for_operation(BLOOD_FOR_BONES_OP)
        prep1 = handler.prepare(sink, item, {"op": BLOOD_FOR_BONES_OP, "controller": "p1", "source_ref": "stk-bfb"})
        self.assertIsNotNone(prep1.request)
        self.assertEqual(set(prep1.request.choice.legal_refs), {"gy-1", "gy-2"})

        comp1 = handler.complete(sink, item, prep1.continuation_effect, prep1.request, "gy-1")
        self.assertEqual(len(comp1.intents), 1)
        self.assertIsInstance(comp1.intents[0], BloodForBonesReanimateIntent)
        self.assertEqual(len(comp1.prepend_effects), 1)
        next_effect = comp1.prepend_effects[0]
        self.assertEqual(next_effect["phase"], BLOOD_FOR_BONES_PHASE_RAISE_DEAD)
        self.assertEqual(next_effect["excluded_ref"], "gy-1")

        execute_creation_intent(sink, comp1.intents[0])
        self.assertEqual(c1.zone, "battlefield")
        self.assertEqual(c1.controller, "p1")
        self.assertTrue(any(e.code == BLOOD_FOR_BONES_REANIMATE_EVENT for e in state.events))

        prep2 = handler.prepare(sink, item, next_effect)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.legal_refs, ("gy-2",))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep2.continuation_effect, prep2.request, "gy-1")

        comp2 = handler.complete(sink, item, prep2.continuation_effect, prep2.request, "gy-2")
        self.assertEqual(len(comp2.intents), 1)
        self.assertIsInstance(comp2.intents[0], BloodForBonesRaiseDeadIntent)
        execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(c2.zone, "hand")
        self.assertTrue(any(e.code == BLOOD_FOR_BONES_RAISE_DEAD_EVENT for e in state.events))

    def test_blood_for_bones_single_and_empty_graveyard_p2_sb_333(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item(
            stack_id="13",
            ref="stk-bfb",
            label="Blood for Bones",
            controller="p1",
            source_object_id="99",
            op=BLOOD_FOR_BONES_OP,
        )
        handler = default_semantic_choice_registry().handler_for_operation(BLOOD_FOR_BONES_OP)
        prep_empty = handler.prepare(sink, item, {"op": BLOOD_FOR_BONES_OP, "controller": "p1", "source_ref": "stk-bfb"})
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)

        only = self._add_guildmage(state, "1", "gy-only", "graveyard", "p1")
        prep_one = handler.prepare(sink, item, {"op": BLOOD_FOR_BONES_OP, "controller": "p1", "source_ref": "stk-bfb"})
        self.assertIsNotNone(prep_one.request)
        comp_one = handler.complete(sink, item, prep_one.continuation_effect, prep_one.request, "gy-only")
        self.assertEqual(comp_one.prepend_effects, ())
        execute_creation_intent(sink, comp_one.intents[0])
        self.assertEqual(only.zone, "battlefield")

    def test_blood_for_bones_raise_dead_rejects_excluded_ref_p2_sb_333(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        card = self._add_guildmage(state, "1", "gy-1", "graveyard", "p1")
        _, details = execute_creation_intent(
            sink,
            BloodForBonesRaiseDeadIntent(
                controller="p1",
                source_ref="stk-bfb",
                raise_ref="gy-1",
                excluded_ref="gy-1",
            ),
        )
        self.assertFalse(details["moved"])
        self.assertEqual(details["reason"], "must_be_another_creature_card")
        self.assertEqual(card.zone, "graveyard")

    def test_combine_guildmage_etb_stacks_and_expires_p2_sb_333(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item(
            stack_id="14",
            ref="stk-cg-etb",
            label="Combine Guildmage",
            controller="p1",
            source_object_id="1",
            op=COMBINE_GUILDMAGE_ETB_OP,
        )
        handler = default_semantic_choice_registry().handler_for_operation(COMBINE_GUILDMAGE_ETB_OP)
        for expected in (1, 2):
            prep = handler.prepare(sink, item, {"op": COMBINE_GUILDMAGE_ETB_OP, "controller": "p1", "source_ref": "stk-cg-etb"})
            self.assertIsNone(prep.request)
            self.assertEqual(len(prep.preparation_intents), 1)
            self.assertIsInstance(prep.preparation_intents[0], CombineGuildmageEtbCounterIntent)
            execute_creation_intent(sink, prep.preparation_intents[0])
            self.assertEqual(combine_guildmage_etb_counter_bonus(sink, "p1"), expected)

        self.assertTrue(any(e.code == COMBINE_GUILDMAGE_ETB_EVENT for e in state.events))
        # Reanimating a creature via Blood for Bones applies the stacked ETB bonus.
        gy = self._add_guildmage(state, "5", "gy-reanim", "graveyard", "p1")
        execute_creation_intent(
            sink,
            BloodForBonesReanimateIntent(controller="p1", source_ref="stk-bfb", reanimate_ref="gy-reanim"),
        )
        self.assertEqual(gy.zone, "battlefield")
        self.assertEqual(getattr(gy, "counters", {}).get("+1/+1"), 2)

        # Expires next turn.
        state.turn_sequence = 2
        self.assertEqual(combine_guildmage_etb_counter_bonus(sink, "p1"), 0)

    def test_combine_guildmage_move_counter_p2_sb_333(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        src = self._add_guildmage(state, "1", "cr-src", "battlefield", "p1", counters={"+1/+1": 1})
        dst = self._add_guildmage(state, "2", "cr-dst", "battlefield", "p1")
        opp = self._add_guildmage(state, "3", "cr-opp", "battlefield", "p2")

        item = _make_stack_item(
            stack_id="15",
            ref="stk-cg-move",
            label="Combine Guildmage",
            controller="p1",
            source_object_id="1",
            op=COMBINE_GUILDMAGE_MOVE_OP,
        )
        handler = default_semantic_choice_registry().handler_for_operation(COMBINE_GUILDMAGE_MOVE_OP)
        prep = handler.prepare(
            sink,
            item,
            {
                "op": COMBINE_GUILDMAGE_MOVE_OP,
                "controller": "p1",
                "source_ref": "stk-cg-move",
                "from_ref": "cr-src",
                "to_ref": "cr-dst",
            },
        )
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], CombineGuildmageMoveCounterIntent)
        _, moved_details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertTrue(moved_details["moved"])
        self.assertNotIn("+1/+1", src.counters)
        self.assertEqual(dst.counters.get("+1/+1"), 1)
        self.assertTrue(any(e.code == COMBINE_GUILDMAGE_MOVE_EVENT for e in state.events))

        # No counters left on source.
        _, empty_details = execute_creation_intent(
            sink,
            CombineGuildmageMoveCounterIntent(controller="p1", source_ref="stk-cg-move", from_ref="cr-src", to_ref="cr-dst"),
        )
        self.assertFalse(empty_details["moved"])
        self.assertEqual(empty_details["reason"], "source_has_no_plus_one_counter")

        # Same creature rejected.
        _, same_details = execute_creation_intent(
            sink,
            CombineGuildmageMoveCounterIntent(controller="p1", source_ref="stk-cg-move", from_ref="cr-dst", to_ref="cr-dst"),
        )
        self.assertFalse(same_details["moved"])
        self.assertEqual(same_details["reason"], "destination_must_be_another_creature")

        # Opponent creature rejected.
        _, opp_details = execute_creation_intent(
            sink,
            CombineGuildmageMoveCounterIntent(controller="p1", source_ref="stk-cg-move", from_ref="cr-dst", to_ref=opp.ref),
        )
        self.assertFalse(opp_details["moved"])
        self.assertEqual(opp_details["reason"], "illegal_or_missing_destination_creature")

    def test_stack_effect_binding_p2_sb_333(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)

        move_item = _make_stack_item(
            stack_id="20",
            ref="stk-move",
            label="Combine Guildmage",
            controller="p1",
            source_object_id="1",
            op=COMBINE_GUILDMAGE_MOVE_OP,
            context_extra={"targets": ["cr-a", "cr-b"]},
        )
        _, bound_move = _bind_original_occurrence_result(
            sink,
            move_item,
            {"op": COMBINE_GUILDMAGE_MOVE_OP},
        )
        self.assertEqual(bound_move["controller"], "p1")
        self.assertEqual(bound_move["from_ref"], "cr-a")
        self.assertEqual(bound_move["to_ref"], "cr-b")

        bfb_item = _make_stack_item(
            stack_id="21",
            ref="stk-bfb",
            label="Blood for Bones",
            controller="p1",
            source_object_id="2",
            op=BLOOD_FOR_BONES_OP,
            context_extra={"phase": BLOOD_FOR_BONES_PHASE_RAISE_DEAD, "excluded_ref": "gy-1"},
        )
        _, bound_bfb = _bind_original_occurrence_result(
            sink,
            bfb_item,
            {"op": BLOOD_FOR_BONES_OP},
        )
        self.assertEqual(bound_bfb["phase"], BLOOD_FOR_BONES_PHASE_RAISE_DEAD)
        self.assertEqual(bound_bfb["excluded_ref"], "gy-1")

        bad_item = _make_stack_item(
            stack_id="22",
            ref="stk-bad",
            label="Combine Guildmage",
            controller="",
            source_object_id="3",
            op=COMBINE_GUILDMAGE_ETB_OP,
        )
        with self.assertRaises(SemanticNodeError):
            _bind_original_occurrence_result(sink, bad_item, {"op": COMBINE_GUILDMAGE_ETB_OP})


if __name__ == "__main__":
    unittest.main()
