"""Stage B tests for P2 Batch 5 ``p2-sb-223`` (``p2-b5-43``).

Covers:
1. Waterbending Lesson (``3d28886c-46bf-4d2e-a257-cb9016cc3573``)
2. Sold Out (``6a69d4b1-72dd-4599-a16d-32299de5b0b9``)
"""

from __future__ import annotations

import json
import pathlib
import unittest
from typing import Any

from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.tokens_counters_14_choices import (
    SoldOutChoiceHandler,
    WaterbendingLessonChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.tokens_counters_waterbending_sold_runtime import (
    SOLD_OUT_EVENT,
    SOLD_OUT_NAME,
    SOLD_OUT_OP,
    SOLD_OUT_ORACLE_ID,
    WATERBENDING_LESSON_EVENT,
    WATERBENDING_LESSON_NAME,
    WATERBENDING_LESSON_OP,
    WATERBENDING_LESSON_ORACLE_ID,
    SoldOutIntent,
    WaterbendingLessonIntent,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_43.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_223.json"


def _make_card(
    oid: str,
    ref: str,
    name: str,
    *,
    owner: str = "p1",
    controller: str | None = None,
    zone: str = "battlefield",
    oracle_id: str = "",
    type_line: str = "Creature — Bear",
    marked_damage: int = 0,
    tapped: bool = False,
    annotations: dict[str, Any] | None = None,
) -> CardInstance:
    ann: dict[str, Any] = {"type_line": type_line}
    if annotations:
        ann.update(annotations)
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=marked_damage,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=controller if controller is not None else owner,
    )
    card.tapped = tapped
    return card


def _make_state(
    cards: list[CardInstance] | None = None,
    *,
    seats: tuple[str, ...] = ("p1", "p2"),
    active_player: str = "p1",
    turn_sequence: int = 1,
) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    card_map: dict[str, CardInstance] = {}
    for card in cards or ():
        card_map[card.object_id] = card
        bucket_owner = card.controller if card.zone == "battlefield" else card.owner
        if bucket_owner in players:
            players[bucket_owner].zones.setdefault(card.zone, []).append(card.object_id)
    state = GameState(
        game_id="test_p2_sb_223",
        config=GameConfig(seed=42),
        players=players,
        turn_order=list(seats),
        cards=card_map,
        deck_names={seat: f"deck_{seat}" for seat in seats},
        commander_oracle_ids={seat: () for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = active_player
    state.turn_sequence = turn_sequence
    return state


class _TestSink:
    def __init__(self, state: GameState, actor: str = "p1") -> None:
        self.state = state
        self.actor = actor
        self.card_db = None

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
                active_player=getattr(self.state, "active_player", None),
                phase=str(getattr(self.state, "phase", "") or ""),
                step=str(getattr(self.state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _add_damage_event(
    state: GameState,
    target_ref: str,
    amount: int,
    *,
    turn_sequence: int = 1,
    code: str = "damage.dealt",
) -> None:
    state.events.append(
        Event(
            event_id=len(state.events) + 1,
            revision=0,
            turn_sequence=turn_sequence,
            active_player=state.active_player,
            phase="combat",
            step="combat_damage",
            actor="p2",
            code=code,
            summary=f"Dealt {amount} damage to {target_ref}",
            details={"target_ref": target_ref, "amount": amount},
        )
    )


class TestP2Sb223(unittest.TestCase):
    def test_wire_spec_registry_and_fragment_p2_sb_223(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                mat = node["match"]["exact_material"]
                self.assertNotIn("(", mat)
                self.assertNotIn(")", mat)

        registry = default_semantic_choice_registry()
        self.assertIn(WATERBENDING_LESSON_OP, registry.operations)
        self.assertIn(SOLD_OUT_OP, registry.operations)
        self.assertIsInstance(
            registry.handler_for_operation(WATERBENDING_LESSON_OP),
            WaterbendingLessonChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(SOLD_OUT_OP),
            SoldOutChoiceHandler,
        )
        self.assertIn(WaterbendingLessonIntent, CREATION_INTENT_TYPES)
        self.assertIn(SoldOutIntent, CREATION_INTENT_TYPES)

        if FRAGMENT_PATH.exists():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(frag["batch_id"], "p2-sb-223")
            self.assertNotIn("test_modules", frag)
            by_name = {c["name"]: c["oracle_id"] for c in frag["cards"]}
            self.assertEqual(by_name[WATERBENDING_LESSON_NAME], WATERBENDING_LESSON_ORACLE_ID)
            self.assertEqual(by_name[SOLD_OUT_NAME], SOLD_OUT_ORACLE_ID)

    def test_waterbending_lesson_draw_three_and_discard_p2_sb_223(self) -> None:
        lib_cards = [
            _make_card(f"lib_{i}", f"lib_ref_{i}", f"Card {i}", zone="library", type_line="Instant")
            for i in range(4)
        ]
        hand_card = _make_card("h_0", "hand_ref_0", "Extra", zone="hand", type_line="Sorcery")
        state = _make_state([*lib_cards, hand_card])
        sink = _TestSink(state, actor="p1")

        handler = WaterbendingLessonChoiceHandler()
        effect = {
            "op": WATERBENDING_LESSON_OP,
            "p2_b5_43_version": 1,
            "_actor": "p1",
            "_source_ref": "wl_ref",
        }
        prep = handler.prepare(effect, sink)
        self.assertIsNotNone(prep.request)
        self.assertIsNone(prep.auto_continue)

        completion = handler.complete(
            prep.continuation_effect,
            {"action": "discard", "discard_ref": "hand_ref_0"},
            sink,
        )
        self.assertEqual(len(completion.intents), 1)
        actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["draw_count"], 3)
        self.assertFalse(details["waterbent"])
        self.assertEqual(details["discarded_ref"], "hand_ref_0")
        self.assertEqual(len(state.players["p1"].zones["library"]), 1)
        self.assertEqual(len(state.players["p1"].zones["hand"]), 3)
        self.assertIn("h_0", state.players["p1"].zones["graveyard"])
        self.assertEqual(state.events[-1].code, WATERBENDING_LESSON_EVENT)

    def test_waterbending_lesson_pay_by_tapping_two_objects_p2_sb_223(self) -> None:
        lib_cards = [
            _make_card(f"lib_{i}", f"lib_ref_{i}", f"Card {i}", zone="library", type_line="Instant")
            for i in range(3)
        ]
        art = _make_card("art_1", "art_ref_1", "Sol Ring", zone="battlefield", type_line="Artifact")
        cre = _make_card("cre_1", "cre_ref_1", "Bear", zone="battlefield", type_line="Creature — Bear")
        tapped_cre = _make_card(
            "cre_2",
            "cre_ref_2",
            "Tapped Bear",
            zone="battlefield",
            type_line="Creature — Bear",
            tapped=True,
        )
        state = _make_state([*lib_cards, art, cre, tapped_cre])
        sink = _TestSink(state, actor="p1")

        handler = WaterbendingLessonChoiceHandler()
        effect = {
            "op": WATERBENDING_LESSON_OP,
            "p2_b5_43_version": 1,
            "_actor": "p1",
            "_source_ref": "wl_ref",
        }
        prep = handler.prepare(effect, sink)
        self.assertEqual(
            prep.request.public_context["legal_waterbend_refs"],
            ("art_ref_1", "cre_ref_1"),
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep.continuation_effect,
                {"action": "waterbend", "waterbend_refs": ["cre_ref_2", "art_ref_1"]},
                sink,
            )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep.continuation_effect,
                {"action": "waterbend", "waterbend_refs": ["art_ref_1", "art_ref_1"]},
                sink,
            )

        completion = handler.complete(
            prep.continuation_effect,
            {"action": "waterbend", "waterbend_refs": ["art_ref_1", "cre_ref_1"]},
            sink,
        )
        _actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertTrue(details["waterbent"])
        self.assertEqual(set(details["tapped_refs"]), {"art_ref_1", "cre_ref_1"})
        self.assertEqual(details["mana_paid"], 0)
        self.assertEqual(details["discarded_ref"], "")
        self.assertTrue(art.tapped)
        self.assertTrue(cre.tapped)
        self.assertEqual(len(state.players["p1"].zones["hand"]), 3)
        self.assertEqual(len(state.players["p1"].zones["graveyard"]), 0)

    def test_waterbending_lesson_mixed_tap_and_mana_and_fallback_p2_sb_223(self) -> None:
        lib_cards = [
            _make_card(f"lib_{i}", f"lib_ref_{i}", f"Card {i}", zone="library", type_line="Instant")
            for i in range(3)
        ]
        art = _make_card("art_1", "art_ref_1", "Clue", zone="battlefield", type_line="Artifact — Clue")
        state = _make_state([*lib_cards, art])
        state.players["p1"].mana_pool = {"U": 1}
        sink = _TestSink(state, actor="p1")

        intent = WaterbendingLessonIntent(
            actor="p1",
            source_ref="wl_ref",
            waterbend=True,
            waterbend_refs=("art_ref_1",),
            mana_paid=1,
            turn_sequence=1,
        )
        _actor, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["waterbent"])
        self.assertEqual(details["tapped_refs"], ["art_ref_1"])
        self.assertEqual(details["mana_paid"], 1)
        self.assertEqual(state.players["p1"].mana_pool["U"], 0)
        self.assertEqual(details["discarded_ref"], "")

        # Without mana or a second tappable object, waterbend fails and player discards.
        lib2 = [
            _make_card(f"lib2_{i}", f"lib2_ref_{i}", f"Card2 {i}", zone="library", type_line="Instant")
            for i in range(3)
        ]
        state2 = _make_state(lib2)
        state2.players["p1"].mana_pool = {}
        sink2 = _TestSink(state2, actor="p1")
        intent2 = WaterbendingLessonIntent(
            actor="p1",
            source_ref="wl_ref2",
            waterbend=True,
            waterbend_refs=(),
            mana_paid=2,
            turn_sequence=1,
        )
        _actor2, details2 = execute_creation_intent(sink2, intent2)
        self.assertFalse(details2["waterbent"])
        self.assertTrue(details2["discarded_ref"])
        self.assertEqual(len(state2.players["p1"].zones["hand"]), 2)
        self.assertEqual(len(state2.players["p1"].zones["graveyard"]), 1)

    def test_sold_out_exile_undamaged_no_clue_p2_sb_223(self) -> None:
        target = _make_card(
            "cre_1",
            "target_bear",
            "Grizzly Bears",
            owner="p2",
            controller="p2",
            zone="battlefield",
            marked_damage=0,
        )
        non_creature = _make_card(
            "art_1",
            "some_artifact",
            "Mind Stone",
            owner="p2",
            controller="p2",
            zone="battlefield",
            type_line="Artifact",
        )
        state = _make_state([target, non_creature])
        sink = _TestSink(state, actor="p1")

        handler = SoldOutChoiceHandler()
        effect = {
            "op": SOLD_OUT_OP,
            "p2_b5_43_version": 1,
            "_actor": "p1",
            "_source_ref": "so_ref",
        }
        prep = handler.prepare(effect, sink)
        self.assertEqual(prep.request.choice.legal_refs, ("target_bear",))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_ref": "some_artifact"}, sink)

        completion = handler.complete(prep.continuation_effect, {"target_ref": "target_bear"}, sink)
        actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["exiled"])
        self.assertFalse(details["was_dealt_damage"])
        self.assertEqual(details["clue_token_ref"], "")
        self.assertEqual(target.zone, "exile")
        self.assertIn("cre_1", state.players["p2"].zones["exile"])
        self.assertEqual(len(state.players["p1"].zones["battlefield"]), 0)
        self.assertEqual(state.events[-1].code, SOLD_OUT_EVENT)

    def test_sold_out_exile_damaged_creates_clue_p2_sb_223(self) -> None:
        target = _make_card(
            "cre_1",
            "damaged_bear",
            "Hill Giant",
            owner="p2",
            controller="p2",
            zone="battlefield",
            marked_damage=2,
        )
        state = _make_state([target], turn_sequence=3)
        sink = _TestSink(state, actor="p1")

        intent = SoldOutIntent(
            actor="p1",
            source_ref="so_ref",
            target_ref="damaged_bear",
            turn_sequence=3,
        )
        _actor, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["exiled"])
        self.assertTrue(details["was_dealt_damage"])
        self.assertTrue(details["clue_token_ref"])
        self.assertEqual(target.zone, "exile")
        self.assertEqual(target.marked_damage, 0)
        clue_oid = state.players["p1"].zones["battlefield"][0]
        clue = state.cards[clue_oid]
        self.assertEqual(clue.printed_name, "Clue")
        self.assertEqual(clue.annotations.get("is_token"), True)
        self.assertIn("Artifact", clue.annotations.get("type_line", ""))

    def test_sold_out_event_damage_this_turn_vs_previous_turn_p2_sb_223(self) -> None:
        # Damage this turn via state.events (even with marked_damage == 0).
        t1 = _make_card("c1", "ref_c1", "Bear 1", owner="p2", zone="battlefield", marked_damage=0)
        state1 = _make_state([t1], turn_sequence=4)
        _add_damage_event(state1, "ref_c1", 1, turn_sequence=4)
        sink1 = _TestSink(state1, actor="p1")
        _a1, d1 = execute_creation_intent(
            sink1, SoldOutIntent(actor="p1", source_ref="so1", target_ref="ref_c1", turn_sequence=4)
        )
        self.assertTrue(d1["was_dealt_damage"])
        self.assertTrue(d1["clue_token_ref"])

        # Damage from a previous turn must NOT create a Clue token.
        t2 = _make_card("c2", "ref_c2", "Bear 2", owner="p2", zone="battlefield", marked_damage=0)
        state2 = _make_state([t2], turn_sequence=4)
        _add_damage_event(state2, "ref_c2", 1, turn_sequence=3)
        sink2 = _TestSink(state2, actor="p1")
        _a2, d2 = execute_creation_intent(
            sink2, SoldOutIntent(actor="p1", source_ref="so2", target_ref="ref_c2", turn_sequence=4)
        )
        self.assertFalse(d2["was_dealt_damage"])
        self.assertEqual(d2["clue_token_ref"], "")

    def test_sold_out_no_legal_targets_auto_continues_p2_sb_223(self) -> None:
        state = _make_state([])
        sink = _TestSink(state, actor="p1")
        handler = SoldOutChoiceHandler()
        prep = handler.prepare(
            {
                "op": SOLD_OUT_OP,
                "p2_b5_43_version": 1,
                "_actor": "p1",
                "_source_ref": "so_empty",
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        _actor, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertFalse(details["exiled"])
        self.assertEqual(details["clue_token_ref"], "")

    def test_stack_effect_binding_p2_sb_223(self) -> None:
        wl_card = _make_card(
            "wl_oid",
            "wl_ref",
            WATERBENDING_LESSON_NAME,
            zone="stack",
            oracle_id=WATERBENDING_LESSON_ORACLE_ID,
            type_line="Sorcery — Lesson",
        )
        so_card = _make_card(
            "so_oid",
            "so_ref",
            SOLD_OUT_NAME,
            zone="stack",
            oracle_id=SOLD_OUT_ORACLE_ID,
            type_line="Instant",
        )
        target = _make_card("t_oid", "t_ref", "Bear", owner="p2", zone="battlefield")
        state = _make_state([wl_card, so_card, target], turn_sequence=2)
        sink = _TestSink(state, actor="p1")

        wl_item = StackItem(
            ref="stack_wl",
            stack_id="1",
            label=WATERBENDING_LESSON_NAME,
            kind="spell",
            controller="p1",
            source_object_id="wl_oid",
            context={"effects": []},
        )
        _item, bound_wl = _bind_original_occurrence_result(
            sink,
            wl_item,
            {"op": WATERBENDING_LESSON_OP, "p2_b5_43_version": 1},
        )
        self.assertEqual(bound_wl["_actor"], "p1")
        self.assertEqual(bound_wl["_source_ref"], "wl_ref")
        self.assertEqual(bound_wl["turn_sequence"], 2)

        so_item = StackItem(
            ref="stack_so",
            stack_id="2",
            label=SOLD_OUT_NAME,
            kind="spell",
            controller="p1",
            source_object_id="so_oid",
            context={"effects": []},
        )
        _item2, bound_so = _bind_original_occurrence_result(
            sink,
            so_item,
            {"op": SOLD_OUT_OP, "p2_b5_43_version": 1},
        )
        self.assertEqual(bound_so["_actor"], "p1")
        self.assertEqual(bound_so["_source_ref"], "so_ref")
        self.assertEqual(bound_so["legal_target_refs"], ["t_ref"])


if __name__ == "__main__":
    unittest.main()
