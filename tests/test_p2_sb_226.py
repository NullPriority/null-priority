"""Stage B tests for P2 Batch 5 ``p2-sb-226`` (``p2-b5-46``):
Roku's Mastery & Stand United.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from tests.common import resolve_pinned_card_db
from quorune.semantic_runtime.draw_library_roku_stand_runtime import (
    ROKUS_MASTERY_EVENT,
    ROKUS_MASTERY_NAME,
    ROKUS_MASTERY_OP,
    ROKUS_MASTERY_ORACLE_ID,
    STAND_UNITED_EVENT,
    STAND_UNITED_NAME,
    STAND_UNITED_OP,
    STAND_UNITED_ORACLE_ID,
    P2_B5_46_OPS,
    RokusMasteryIntent,
    StandUnitedIntent,
    bind_p2_b5_46_effect,
)


def _make_card(
    object_id: str,
    ref: str,
    printed_name: str,
    *,
    oracle_id: str = "",
    zone: str = "battlefield",
    owner: str = "p1",
    controller: str = "p1",
    type_line: str = "",
    annotations: dict[str, Any] | None = None,
) -> CardInstance:
    ann = dict(annotations or {})
    if type_line:
        ann.setdefault("type_line", type_line)
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=controller,
    )


class _DummySink:
    def __init__(self, state: GameState, card_db: Any = None) -> None:
        self.state = state
        self.card_db = card_db
        self.events: list[tuple[str, str, str, dict[str, Any]]] = []
        self._next_event_id = 1

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.events.append((actor, code, summary, dict(details)))
        self.state.events.append(
            Event(
                event_id=self._next_event_id,
                revision=self._next_event_id,
                turn_sequence=1,
                active_player="p1",
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )
        self._next_event_id += 1


def _make_state(cards: list[CardInstance], *, p1_library: list[str] = ()) -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    p1.zones["library"] = list(p1_library)
    p2.zones["library"] = []
    cards_map: dict[str, CardInstance] = {}
    for card in cards:
        cards_map[card.object_id] = card
        if card.zone == "battlefield":
            owner_ps = p1 if card.controller == "p1" else p2
            owner_ps.zones.setdefault("battlefield", []).append(card.object_id)
        elif card.zone == "library":
            pass
    return GameState(
        game_id="test-p2-sb-226",
        config=GameConfig(seed=42),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards=cards_map,
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )


class TestP2Sb226(unittest.TestCase):
    def test_wire_spec_and_registry_registration_p2_sb_226(self) -> None:
        spec_path = Path("quorune/compiler/p2_wire_specs/p2_b5_46.json")
        self.assertTrue(spec_path.is_file())
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = spec["handlers"]
        self.assertEqual(len(handlers), 2)
        for h in handlers:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        registry = default_semantic_choice_registry()
        for op in P2_B5_46_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        db = CardDatabase(resolve_pinned_card_db())
        roku_rec = db.lookup(ROKUS_MASTERY_NAME)
        stand_rec = db.lookup(STAND_UNITED_NAME)
        self.assertEqual(roku_rec.oracle_id, ROKUS_MASTERY_ORACLE_ID)
        self.assertEqual(stand_rec.oracle_id, STAND_UNITED_ORACLE_ID)

    def test_rokus_mastery_x_lt_4_deals_damage_no_scry_p2_sb_226(self) -> None:
        target = _make_card(
            "10",
            "obj:10",
            "Hill Giant",
            controller="p2",
            owner="p2",
            type_line="Creature — Giant",
        )
        lib1 = _make_card("20", "obj:20", "Mountain", zone="library", type_line="Basic Land — Mountain")
        lib2 = _make_card("21", "obj:21", "Plains", zone="library", type_line="Basic Land — Plains")
        lib3 = _make_card("22", "obj:22", "Forest", zone="library", type_line="Basic Land — Forest")
        state = _make_state([target, lib1, lib2, lib3], p1_library=["20", "21", "22"])
        sink = _DummySink(state)

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(ROKUS_MASTERY_OP)
        effect = {
            "op": ROKUS_MASTERY_OP,
            "p2_b5_46_version": 1,
            "_actor": "p1",
            "_source_ref": "obj:99",
            "x_value": 3,
            "scry_threshold": 4,
            "scry_amount": 2,
        }
        ctx = SimpleNamespace(state=state, actor="p1")
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        completion = handler.complete(
            prep.continuation_effect,
            {"target_ref": "obj:10", "scry_bottom_refs": ["obj:20"]},
            ctx,
        )
        self.assertEqual(len(completion.intents), 1)
        actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(target.marked_damage, 3)
        self.assertFalse(details["scry_triggered"])
        self.assertEqual(state.players["p1"].zones["library"], ["20", "21", "22"])
        self.assertEqual(sink.events[-1][1], ROKUS_MASTERY_EVENT)

    def test_rokus_mastery_x_ge_4_deals_damage_and_scries_2_p2_sb_226(self) -> None:
        target = _make_card(
            "10",
            "obj:10",
            "Craw Wurm",
            controller="p2",
            owner="p2",
            type_line="Creature — Wurm",
        )
        lib1 = _make_card("20", "obj:20", "Mountain", zone="library", type_line="Basic Land — Mountain")
        lib2 = _make_card("21", "obj:21", "Plains", zone="library", type_line="Basic Land — Plains")
        lib3 = _make_card("22", "obj:22", "Forest", zone="library", type_line="Basic Land — Forest")
        state = _make_state([target, lib1, lib2, lib3], p1_library=["20", "21", "22"])
        sink = _DummySink(state)

        item = StackItem(
            ref="stack:1",
            stack_id="1",
            label=ROKUS_MASTERY_NAME,
            kind="spell",
            controller="p1",
            source_object_id="99",
            context={"effects": [], "chosen_x": 4, "scry_bottom_refs": ["obj:20"]},
        )
        raw_effect = {
            "op": ROKUS_MASTERY_OP,
            "p2_b5_46_version": 1,
            "scry_threshold": 4,
            "scry_amount": 2,
        }
        bound = bind_p2_b5_46_effect(sink, item, raw_effect)
        self.assertIsNotNone(bound)
        assert bound is not None
        self.assertEqual(bound["chosen_x"], 4)

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(ROKUS_MASTERY_OP)
        ctx = SimpleNamespace(state=state, actor="p1")
        prep = handler.prepare({**bound, "target_ref": "obj:10"}, ctx)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        actor, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(target.marked_damage, 4)
        self.assertTrue(details["scry_triggered"])
        self.assertEqual(details["scry_top"], ["obj:21"])
        self.assertEqual(details["scry_bottom"], ["obj:20"])
        self.assertEqual(state.players["p1"].zones["library"], ["21", "22", "20"])

    def test_rokus_mastery_illegal_target_raises_and_fizzles_p2_sb_226(self) -> None:
        non_creature = _make_card(
            "11",
            "obj:11",
            "Sol Ring",
            controller="p2",
            owner="p2",
            type_line="Artifact",
        )
        state = _make_state([non_creature])
        sink = _DummySink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(ROKUS_MASTERY_OP)
        ctx = SimpleNamespace(state=state, actor="p1")
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {
                    "op": ROKUS_MASTERY_OP,
                    "p2_b5_46_version": 1,
                    "_actor": "p1",
                    "x_value": 5,
                    "target_ref": "obj:11",
                },
                ctx,
            )

        intent = RokusMasteryIntent(
            actor="p1",
            source_ref="obj:99",
            target_ref="obj:missing",
            x_value=5,
            scry_threshold=4,
            scry_amount=2,
            scry_top_order=(),
            scry_bottom_refs=(),
            turn_sequence=1,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["target_legal"])
        self.assertEqual(details["damage_dealt"], 0)
        self.assertFalse(details["scry_triggered"])

    def test_stand_united_non_ally_pumps_no_scry_p2_sb_226(self) -> None:
        target = _make_card(
            "10",
            "obj:10",
            "Grizzly Bears",
            controller="p1",
            owner="p1",
            type_line="Creature — Bear",
        )
        lib1 = _make_card("20", "obj:20", "Plains", zone="library", type_line="Basic Land — Plains")
        lib2 = _make_card("21", "obj:21", "Forest", zone="library", type_line="Basic Land — Forest")
        state = _make_state([target, lib1, lib2], p1_library=["20", "21"])
        sink = _DummySink(state)

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(STAND_UNITED_OP)
        ctx = SimpleNamespace(state=state, actor="p1")
        effect = {
            "op": STAND_UNITED_OP,
            "p2_b5_46_version": 1,
            "_actor": "p1",
            "_source_ref": "obj:98",
            "power_delta": 2,
            "toughness_delta": 2,
            "subtype": "ally",
            "scry_amount": 2,
            "scry_bottom_refs": ["obj:20"],
        }
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        completion = handler.complete(prep.continuation_effect, {"target_ref": "obj:10"}, ctx)
        _, details = execute_creation_intent(sink, completion.intents[0])
        self.assertTrue(details["pumped"])
        self.assertFalse(details["is_ally"])
        self.assertFalse(details["scry_triggered"])
        self.assertEqual(target.annotations["power_mod"], 2)
        self.assertEqual(target.annotations["toughness_mod"], 2)
        self.assertEqual(state.players["p1"].zones["library"], ["20", "21"])
        self.assertEqual(sink.events[-1][1], STAND_UNITED_EVENT)

    def test_stand_united_ally_pumps_and_scries_2_p2_sb_226(self) -> None:
        ally = _make_card(
            "12",
            "obj:12",
            "Hada Freeblade",
            controller="p1",
            owner="p1",
            type_line="Creature — Human Soldier Ally",
        )
        lib1 = _make_card("20", "obj:20", "Plains", zone="library", type_line="Basic Land — Plains")
        lib2 = _make_card("21", "obj:21", "Forest", zone="library", type_line="Basic Land — Forest")
        lib3 = _make_card("22", "obj:22", "Island", zone="library", type_line="Basic Land — Island")
        state = _make_state([ally, lib1, lib2, lib3], p1_library=["20", "21", "22"])
        sink = _DummySink(state)

        intent = StandUnitedIntent(
            actor="p1",
            source_ref="obj:98",
            target_ref="obj:12",
            power_delta=2,
            toughness_delta=2,
            required_subtype="ally",
            scry_amount=2,
            scry_top_order=("obj:21",),
            scry_bottom_refs=("obj:20",),
            turn_sequence=1,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["target_legal"])
        self.assertTrue(details["pumped"])
        self.assertTrue(details["is_ally"])
        self.assertTrue(details["scry_triggered"])
        self.assertEqual(ally.annotations["power_mod"], 2)
        self.assertEqual(ally.annotations["toughness_mod"], 2)
        self.assertEqual(ally.annotations["pt_modifiers"][0]["duration"], "until_end_of_turn")
        self.assertEqual(ally.annotations["pt_modifiers"][0]["layer"], "7c")
        self.assertEqual(state.players["p1"].zones["library"], ["21", "22", "20"])


if __name__ == "__main__":
    unittest.main()
