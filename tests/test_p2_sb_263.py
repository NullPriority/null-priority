"""Unit tests for P2 Stage B batch ``p2-sb-263`` (bundle ``p2-b6-23``).

Covers:
1. Battlefield Improvisation (``c5b85aa7-6a76-4fe2-a63e-4f376b6c9af7``)
2. Misthios's Fury (``e99c088e-1326-4844-b932-fb51802656f5``)
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.static_control_battlefield_misthios_runtime import (
    BATTLEFIELD_IMPROVISATION_ATTACH_EVENT,
    BATTLEFIELD_IMPROVISATION_ATTACH_OP,
    BATTLEFIELD_IMPROVISATION_CAPABILITY,
    BATTLEFIELD_IMPROVISATION_EVENT,
    BATTLEFIELD_IMPROVISATION_NAME,
    BATTLEFIELD_IMPROVISATION_OP,
    BATTLEFIELD_IMPROVISATION_ORACLE_ID,
    BATTLEFIELD_IMPROVISATION_STATS_KEY,
    MISTHIOSS_FURY_CAPABILITY,
    MISTHIOSS_FURY_EVENT,
    MISTHIOSS_FURY_NAME,
    MISTHIOSS_FURY_OP,
    MISTHIOSS_FURY_ORACLE_ID,
    P2_B6_23_OPS,
    BattlefieldImprovisationAttachIntent,
    BattlefieldImprovisationPumpIntent,
    MisthiossFuryIntent,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_23.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=len(self.state.events) + 1,
                turn_sequence=self.state.turn_sequence,
                active_player=actor,
                phase="combat",
                step="declare_attackers",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state() -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    p1.life = 40
    p2.life = 40
    for p in (p1, p2):
        for z in ("battlefield", "hand", "graveyard", "exile", "library", "stack", "command"):
            p.zones.setdefault(z, [])
    return GameState(
        game_id="test-p2-sb-263",
        config=GameConfig(seed=263),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "D1", "p2": "D2"},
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
    name: str,
    type_line: str,
    owner: str = "p1",
    controller: str = "p1",
    zone: str = "battlefield",
    attacking: bool = False,
) -> CardInstance:
    ann: dict = {"type_line": type_line}
    if attacking:
        ann["attacking"] = True
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=controller,
    )
    state.cards[object_id] = card
    state.players[controller].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(ref: str, label: str, controller: str, op: str) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=f"stack_{ref}",
        label=label,
        controller=controller,
        source_object_id="src_1",
        op=op,
        effect_fields={"player": "$controller"},
    )


class TestP2Sb263(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_263(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(BATTLEFIELD_IMPROVISATION_NAME, by_name)
        self.assertIn(MISTHIOSS_FURY_NAME, by_name)

        bi_rec = self.db.by_oracle_id(BATTLEFIELD_IMPROVISATION_ORACLE_ID)
        mf_rec = self.db.by_oracle_id(MISTHIOSS_FURY_ORACLE_ID)
        self.assertEqual(
            by_name[BATTLEFIELD_IMPROVISATION_NAME]["nodes"][0]["match"]["exact_material"],
            bi_rec.oracle_text,
        )
        self.assertEqual(
            by_name[MISTHIOSS_FURY_NAME]["nodes"][0]["match"]["exact_material"],
            mf_rec.oracle_text,
        )

        registry = default_semantic_choice_registry()
        for op in P2_B6_23_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

    def test_battlefield_improvisation_non_attacking_pump_only_p2_sb_263(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="c1",
            ref="obj_c1",
            oracle_id=BATTLEFIELD_IMPROVISATION_ORACLE_ID,
            name="Test Knight",
            type_line="Creature — Human Knight",
            controller="p1",
            attacking=False,
        )
        _add_card(
            state,
            object_id="eq1",
            ref="obj_eq1",
            oracle_id=BATTLEFIELD_IMPROVISATION_ORACLE_ID,
            name="Test Sword",
            type_line="Artifact — Equipment",
            controller="p1",
        )
        item = _make_stack_item("stk_bi", BATTLEFIELD_IMPROVISATION_NAME, "p1", BATTLEFIELD_IMPROVISATION_OP)
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": BATTLEFIELD_IMPROVISATION_OP, "player": "$controller"}
        )
        handler = default_semantic_choice_registry().handler_for_operation(BATTLEFIELD_IMPROVISATION_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(sink, item, bound, prep.request, "obj_c1")
        self.assertEqual(comp.prepend_effects, ())
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["pump_applied"])
        self.assertFalse(details["attacking"])
        self.assertEqual(details["power_delta"], 2)
        self.assertEqual(details["toughness_delta"], 2)
        riders = state.players["p1"].stats[BATTLEFIELD_IMPROVISATION_STATS_KEY]
        self.assertEqual(len(riders), 1)
        self.assertEqual(riders[0]["target_ref"], "obj_c1")
        self.assertEqual(state.events[-1].code, BATTLEFIELD_IMPROVISATION_EVENT)

    def test_battlefield_improvisation_attacking_attaches_equipment_p2_sb_263(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        other = _add_card(
            state,
            object_id="c0",
            ref="obj_c0",
            oracle_id=BATTLEFIELD_IMPROVISATION_ORACLE_ID,
            name="Bench Soldier",
            type_line="Creature — Soldier",
            controller="p1",
            attacking=False,
        )
        attacker = _add_card(
            state,
            object_id="c1",
            ref="obj_c1",
            oracle_id=BATTLEFIELD_IMPROVISATION_ORACLE_ID,
            name="Attacking Knight",
            type_line="Creature — Human Knight",
            controller="p1",
            attacking=True,
        )
        eq1 = _add_card(
            state,
            object_id="eq1",
            ref="obj_eq1",
            oracle_id=BATTLEFIELD_IMPROVISATION_ORACLE_ID,
            name="Own Sword",
            type_line="Artifact — Equipment",
            controller="p1",
        )
        eq1.attached_to = other.object_id
        other.attachments = [eq1.object_id]
        attacker.attachments = []
        _add_card(
            state,
            object_id="eq2",
            ref="obj_eq2",
            oracle_id=BATTLEFIELD_IMPROVISATION_ORACLE_ID,
            name="Own Shield",
            type_line="Artifact — Equipment",
            controller="p1",
        )
        _add_card(
            state,
            object_id="eq_opp",
            ref="obj_eq_opp",
            oracle_id=BATTLEFIELD_IMPROVISATION_ORACLE_ID,
            name="Opponent Blade",
            type_line="Artifact — Equipment",
            owner="p2",
            controller="p2",
        )

        item = _make_stack_item("stk_bi2", BATTLEFIELD_IMPROVISATION_NAME, "p1", BATTLEFIELD_IMPROVISATION_OP)
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": BATTLEFIELD_IMPROVISATION_OP, "player": "$controller"}
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BATTLEFIELD_IMPROVISATION_OP)
        prep = handler.prepare(sink, item, bound)
        comp = handler.complete(sink, item, bound, prep.request, "obj_c1")
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(len(comp.prepend_effects), 1)
        attach_eff = comp.prepend_effects[0]
        self.assertEqual(attach_eff["op"], BATTLEFIELD_IMPROVISATION_ATTACH_OP)

        attach_handler = registry.handler_for_operation(BATTLEFIELD_IMPROVISATION_ATTACH_OP)
        attach_prep = attach_handler.prepare(sink, item, attach_eff)
        self.assertIsNotNone(attach_prep.request)
        self.assertEqual(attach_prep.request.choice.minimum, 0)
        self.assertEqual(attach_prep.request.choice.maximum, 2)
        self.assertNotIn("obj_eq_opp", attach_prep.request.choice.legal_refs)

        with self.assertRaises(SemanticChoiceError):
            attach_handler.complete(sink, item, attach_eff, attach_prep.request, ["obj_eq_opp"])

        attach_comp = attach_handler.complete(sink, item, attach_eff, attach_prep.request, ["obj_eq1", "obj_eq2"])
        _, attach_details = execute_creation_intent(sink, attach_comp.intents[0])
        self.assertEqual(attach_details["attached_refs"], ["obj_eq1", "obj_eq2"])
        self.assertEqual(eq1.attached_to, "c1")
        self.assertNotIn("eq1", other.attachments)
        self.assertIn("eq1", attacker.attachments)
        self.assertIn("eq2", attacker.attachments)
        self.assertEqual(state.events[-1].code, BATTLEFIELD_IMPROVISATION_ATTACH_EVENT)

    def test_battlefield_improvisation_decline_and_fizzle_p2_sb_263(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        attacker = _add_card(
            state,
            object_id="c1",
            ref="obj_c1",
            oracle_id=BATTLEFIELD_IMPROVISATION_ORACLE_ID,
            name="Attacking Knight",
            type_line="Creature — Human Knight",
            controller="p1",
            attacking=True,
        )
        _add_card(
            state,
            object_id="eq1",
            ref="obj_eq1",
            oracle_id=BATTLEFIELD_IMPROVISATION_ORACLE_ID,
            name="Own Sword",
            type_line="Artifact — Equipment",
            controller="p1",
        )
        item = _make_stack_item("stk_bi3", BATTLEFIELD_IMPROVISATION_NAME, "p1", BATTLEFIELD_IMPROVISATION_ATTACH_OP)
        attach_eff = {
            "op": BATTLEFIELD_IMPROVISATION_ATTACH_OP,
            "controller": "p1",
            "source_ref": "stk_bi3",
            "target_ref": "obj_c1",
        }
        attach_handler = default_semantic_choice_registry().handler_for_operation(
            BATTLEFIELD_IMPROVISATION_ATTACH_OP
        )
        prep = attach_handler.prepare(sink, item, attach_eff)
        comp = attach_handler.complete(sink, item, attach_eff, prep.request, [])
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(details["attached_refs"], [])

        attacker.zone = "graveyard"
        _, fizzle = execute_creation_intent(
            sink,
            BattlefieldImprovisationPumpIntent(
                controller="p1",
                source_ref="stk_bi3",
                target_ref="obj_c1",
                turn_sequence=0,
            ),
        )
        self.assertTrue(fizzle["fizzled"])
        self.assertFalse(fizzle["pump_applied"])

    def test_misthioss_fury_no_equipment_p2_sb_263(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        target = _add_card(
            state,
            object_id="c2",
            ref="obj_c2",
            oracle_id=MISTHIOSS_FURY_ORACLE_ID,
            name="Opp Creature",
            type_line="Creature — Beast",
            owner="p2",
            controller="p2",
        )
        item = _make_stack_item("stk_mf1", MISTHIOSS_FURY_NAME, "p1", MISTHIOSS_FURY_OP)
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": MISTHIOSS_FURY_OP, "player": "$controller"}
        )
        handler = default_semantic_choice_registry().handler_for_operation(MISTHIOSS_FURY_OP)
        prep = handler.prepare(sink, item, bound)
        comp = handler.complete(sink, item, bound, prep.request, "obj_c2")
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(target.marked_damage, 3)
        self.assertEqual(state.players["p2"].life, 40)
        self.assertFalse(details["equipment_controlled"])
        self.assertEqual(details["controller_damage"], 0)
        self.assertEqual(state.events[-1].code, MISTHIOSS_FURY_EVENT)

    def test_misthioss_fury_with_equipment_and_fizzle_p2_sb_263(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        target = _add_card(
            state,
            object_id="c2",
            ref="obj_c2",
            oracle_id=MISTHIOSS_FURY_ORACLE_ID,
            name="Opp Creature",
            type_line="Creature — Beast",
            owner="p2",
            controller="p2",
        )
        _add_card(
            state,
            object_id="eq1",
            ref="obj_eq1",
            oracle_id=MISTHIOSS_FURY_ORACLE_ID,
            name="Own Dagger",
            type_line="Artifact — Equipment",
            controller="p1",
        )
        _, details = execute_creation_intent(
            sink,
            MisthiossFuryIntent(controller="p1", source_ref="stk_mf2", target_ref="obj_c2"),
        )
        self.assertEqual(target.marked_damage, 3)
        self.assertEqual(state.players["p2"].life, 38)
        self.assertTrue(details["equipment_controlled"])
        self.assertEqual(details["controller_damage"], 2)

        target.zone = "exile"
        _, fizzle = execute_creation_intent(
            sink,
            MisthiossFuryIntent(controller="p1", source_ref="stk_mf3", target_ref="obj_c2"),
        )
        self.assertTrue(fizzle["fizzled"])
        self.assertEqual(state.players["p2"].life, 38)
        self.assertEqual(fizzle["creature_damage"], 0)
        self.assertEqual(fizzle["controller_damage"], 0)


if __name__ == "__main__":
    unittest.main()
