"""Unit tests for P2 Stage B batch ``p2-sb-221`` (``p2-b5-41``).

Cards covered:
1. Splinter & Leo, Father & Son (``c01095ba-b9c9-44e0-97d1-35cc47c4ed04``)
2. Study the Classics (``bfff503e-3d16-436c-afe5-ec6a03794725``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.model import (
    CardInstance,
    Event,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
    TurnHistory,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.modal_spells_splinter_study_runtime import (
    P2_B5_41_INTENT_TYPES,
    P2_B5_41_OPS,
    SPLINTER_LEO_COUNTERS_OP,
    SPLINTER_LEO_NAME,
    SPLINTER_LEO_OP,
    SPLINTER_LEO_ORACLE_ID,
    SPLINTER_LEO_STATS_KEY,
    SPLINTER_LEO_TOKEN_OP,
    SPLINTER_MODE_BOTH,
    SPLINTER_MODE_COUNTERS_ONLY,
    SPLINTER_MODE_TOKEN_ONLY,
    STUDY_CLASSICS_NAME,
    STUDY_CLASSICS_OP,
    STUDY_CLASSICS_ORACLE_ID,
    STUDY_CLASSICS_STATS_KEY,
    SplinterLeoCountersIntent,
    SplinterLeoTokenIntent,
    StudyTheClassicsIntent,
    bind_p2_b5_41_effect,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_41.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=0,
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


def _make_state(seats: tuple[str, ...] = ("p1", "p2"), *, turn_seq: int = 1) -> GameState:
    players = {}
    for seat in seats:
        p = PlayerState(seat=seat, name=seat, in_game=True)
        p.zones = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
        }
        players[seat] = p
    return GameState(
        game_id="test-p2-sb-221",
        config=GameConfig(seed=1),
        players=players,
        cards={},
        deck_names={seat: f"{seat}-deck" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=list(seats),
        current_turn=None,
        last_normal_turn_player=None,
        active_player=seats[0],
        turn_sequence=turn_seq,
        stack=[],
        events=[],
        annotations=[],
        turn_history=TurnHistory(schema_version=1),
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    name: str,
    oracle_id: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Bear",
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=f"card:{object_id}",
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        marked_damage=0,
        annotations={"type_line": type_line},
    )
    if counters:
        card.counters = dict(counters)
    state.cards[object_id] = card
    state.players[ctrl if zone == "battlefield" else owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    stack_id: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
) -> StackItem:
    return StackItem(
        ref=f"stack:{stack_id}",
        stack_id=stack_id,
        label=label,
        kind="triggered_ability",
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=None,
        context={"effects": [{"op": op, "p2_b5_41_version": 1, "player": "$controller"}]},
    )


class TestP2SB221(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_221(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        seen_ops: set[str] = set()
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                for eff in node["effects"]:
                    seen_ops.add(eff["op"])
        self.assertEqual(seen_ops, P2_B5_41_OPS)

        registry = default_semantic_choice_registry()
        for op in P2_B5_41_OPS:
            self.assertIsNotNone(registry.handler_for_operation(op), f"missing handler for {op}")

        for intent_cls in P2_B5_41_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_db_oracle_ids_p2_sb_221(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        sl = db.lookup(SPLINTER_LEO_NAME)
        sc = db.lookup(STUDY_CLASSICS_NAME)
        self.assertIsNotNone(sl)
        self.assertIsNotNone(sc)
        self.assertEqual(sl.oracle_id, SPLINTER_LEO_ORACLE_ID)
        self.assertEqual(sc.oracle_id, STUDY_CLASSICS_ORACLE_ID)

    def test_splinter_leo_token_only_p2_sb_221(self) -> None:
        state = _make_state(("p1", "p2"))
        sl = _add_card(
            state,
            object_id="1",
            name=SPLINTER_LEO_NAME,
            oracle_id=SPLINTER_LEO_ORACLE_ID,
            owner="p1",
            type_line="Legendary Creature — Mutant Ninja Rat Turtle",
        )
        sink = _FakeSink(state)
        item = _make_stack_item(
            stack_id="1",
            label=SPLINTER_LEO_NAME,
            controller="p1",
            source_object_id=sl.object_id,
            op=SPLINTER_LEO_OP,
        )
        bound = bind_p2_b5_41_effect(sink, item, {"op": SPLINTER_LEO_OP, "p2_b5_41_version": 1})
        self.assertIsNotNone(bound)
        registry = default_semantic_choice_registry()
        modal_h = registry.handler_for_operation(SPLINTER_LEO_OP)
        prep = modal_h.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        self.assertIn(SPLINTER_MODE_BOTH, prep.request.choice.legal_values)

        comp = modal_h.complete(bound, {"mode": SPLINTER_MODE_TOKEN_ONLY}, sink)
        self.assertEqual(len(comp.prepend_effects), 1)
        tok_eff = comp.prepend_effects[0]
        self.assertEqual(tok_eff["op"], SPLINTER_LEO_TOKEN_OP)

        tok_h = registry.handler_for_operation(SPLINTER_LEO_TOKEN_OP)
        tok_prep = tok_h.prepare(tok_eff, sink)
        self.assertEqual(tuple(tok_prep.request.choice.legal_values), ("p1", "p2"))
        tok_comp = tok_h.complete(tok_eff, {"target_player": "p2"}, sink)
        self.assertEqual(tok_comp.prepend_effects, ())
        self.assertEqual(len(tok_comp.intents), 1)
        self.assertIsInstance(tok_comp.intents[0], SplinterLeoTokenIntent)

        actor, details = execute_creation_intent(sink, tok_comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(len(state.players["p2"].zones["battlefield"]), 1)
        tok_oid = state.players["p2"].zones["battlefield"][0]
        tok_card = state.cards[tok_oid]
        self.assertTrue(tok_card.is_token)
        self.assertEqual(tok_card.printed_name, "Mutant")
        self.assertEqual(tok_card.controller, "p2")
        self.assertEqual(tok_card.annotations["power"], 2)
        self.assertEqual(tok_card.annotations["toughness"], 2)
        self.assertEqual(tok_card.annotations["colors"], ["R"])

    def test_splinter_leo_counters_only_excludes_self_p2_sb_221(self) -> None:
        state = _make_state(("p1", "p2"))
        sl = _add_card(
            state,
            object_id="1",
            name=SPLINTER_LEO_NAME,
            oracle_id=SPLINTER_LEO_ORACLE_ID,
            owner="p1",
            type_line="Legendary Creature — Mutant Ninja Rat Turtle",
        )
        ally = _add_card(state, object_id="2", name="Grizzly Bears", oracle_id="bear-1", owner="p1")
        art = _add_card(
            state,
            object_id="3",
            name="Sol Ring",
            oracle_id="sol-1",
            owner="p1",
            type_line="Artifact",
        )
        sink = _FakeSink(state)
        intent = SplinterLeoCountersIntent(
            source_ref=sl.ref,
            controller="p1",
            target_player="p1",
            turn_sequence=1,
        )
        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["affected_refs"], [ally.ref])
        self.assertEqual(ally.counters.get("+1/+1"), 1)
        self.assertEqual((getattr(sl, "counters", None) or {}).get("+1/+1", 0), 0)
        self.assertEqual((getattr(art, "counters", None) or {}).get("+1/+1", 0), 0)

    def test_splinter_leo_both_enforces_distinct_players_p2_sb_221(self) -> None:
        state = _make_state(("p1", "p2"))
        sl = _add_card(
            state,
            object_id="1",
            name=SPLINTER_LEO_NAME,
            oracle_id=SPLINTER_LEO_ORACLE_ID,
            owner="p1",
            type_line="Legendary Creature — Mutant Ninja Rat Turtle",
        )
        p2_creature = _add_card(state, object_id="2", name="Grizzly Bears", oracle_id="bear-2", owner="p2")
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        modal_h = registry.handler_for_operation(SPLINTER_LEO_OP)
        tok_h = registry.handler_for_operation(SPLINTER_LEO_TOKEN_OP)
        cnt_h = registry.handler_for_operation(SPLINTER_LEO_COUNTERS_OP)

        eff = {
            "op": SPLINTER_LEO_OP,
            "p2_b5_41_version": 1,
            "_actor": "p1",
            "_source_ref": sl.ref,
            "turn_sequence": 1,
        }
        comp = modal_h.complete(eff, {"mode": SPLINTER_MODE_BOTH}, sink)
        tok_eff = comp.prepend_effects[0]
        self.assertTrue(tok_eff["then_counters"])

        tok_comp = tok_h.complete(tok_eff, {"target_player": "p1"}, sink)
        execute_creation_intent(sink, tok_comp.intents[0])
        self.assertEqual(len(tok_comp.prepend_effects), 1)
        cnt_eff = tok_comp.prepend_effects[0]
        self.assertEqual(cnt_eff["op"], SPLINTER_LEO_COUNTERS_OP)
        self.assertEqual(cnt_eff["excluded_players"], ("p1",))

        # Choosing the same player p1 must raise SemanticChoiceError
        with self.assertRaises(SemanticChoiceError):
            cnt_h.complete(cnt_eff, {"target_player": "p1"}, sink)

        cnt_prep = cnt_h.prepare(cnt_eff, sink)
        self.assertEqual(tuple(cnt_prep.request.choice.legal_values), ("p2",))
        cnt_comp = cnt_h.complete(cnt_eff, {"target_player": "p2"}, sink)
        execute_creation_intent(sink, cnt_comp.intents[0])

        self.assertEqual(p2_creature.counters.get("+1/+1"), 1)
        self.assertEqual(len(state.players["p1"].stats[SPLINTER_LEO_STATS_KEY]), 2)

    def test_splinter_leo_single_player_hides_both_p2_sb_221(self) -> None:
        state = _make_state(("p1",))
        sl = _add_card(
            state,
            object_id="1",
            name=SPLINTER_LEO_NAME,
            oracle_id=SPLINTER_LEO_ORACLE_ID,
            owner="p1",
            type_line="Legendary Creature — Mutant Ninja Rat Turtle",
        )
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        modal_h = registry.handler_for_operation(SPLINTER_LEO_OP)
        eff = {
            "op": SPLINTER_LEO_OP,
            "p2_b5_41_version": 1,
            "_actor": "p1",
            "_source_ref": sl.ref,
            "turn_sequence": 1,
        }
        prep = modal_h.prepare(eff, sink)
        self.assertNotIn(SPLINTER_MODE_BOTH, prep.request.choice.legal_values)
        with self.assertRaises(SemanticChoiceError):
            modal_h.complete(eff, {"mode": SPLINTER_MODE_BOTH}, sink)

    def test_splinter_leo_eliminated_player_fizzles_p2_sb_221(self) -> None:
        state = _make_state(("p1", "p2"))
        state.players["p2"].in_game = False
        sink = _FakeSink(state)
        tok_actor, tok_det = execute_creation_intent(
            sink,
            SplinterLeoTokenIntent(source_ref="card:1", controller="p1", target_player="p2"),
        )
        cnt_actor, cnt_det = execute_creation_intent(
            sink,
            SplinterLeoCountersIntent(source_ref="card:1", controller="p1", target_player="p2"),
        )
        self.assertEqual(tok_actor, "p1")
        self.assertTrue(tok_det["fizzled"])
        self.assertEqual(cnt_actor, "p1")
        self.assertTrue(cnt_det["fizzled"])

    def test_study_the_classics_from_zero_and_existing_counters_p2_sb_221(self) -> None:
        state = _make_state(("p1", "p2"))
        start_life = state.players["p1"].life
        c_zero = _add_card(state, object_id="10", name="Bear Zero", oracle_id="b0", owner="p1")
        c_two = _add_card(
            state,
            object_id="11",
            name="Bear Two",
            oracle_id="b2",
            owner="p2",
            counters={"+1/+1": 2},
        )
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(STUDY_CLASSICS_OP)

        item = _make_stack_item(
            stack_id="2",
            label=STUDY_CLASSICS_NAME,
            controller="p1",
            source_object_id="spell-1",
            op=STUDY_CLASSICS_OP,
        )
        bound = bind_p2_b5_41_effect(sink, item, {"op": STUDY_CLASSICS_OP, "p2_b5_41_version": 1})
        self.assertIsNotNone(bound)
        prep = handler.prepare(bound, sink)
        self.assertEqual(set(prep.request.choice.legal_refs), {c_zero.ref, c_two.ref})

        # Target creature with 0 counters -> +1 -> double -> 2 counters, gain 2 life
        comp0 = handler.complete(bound, {"target_ref": c_zero.ref}, sink)
        self.assertIsInstance(comp0.intents[0], StudyTheClassicsIntent)
        _, det0 = execute_creation_intent(sink, comp0.intents[0])
        self.assertFalse(det0["fizzled"])
        self.assertEqual(c_zero.counters["+1/+1"], 2)
        self.assertEqual(det0["life_gained"], 2)
        self.assertEqual(state.players["p1"].life, start_life + 2)

        # Target creature with 2 counters -> +1 -> 3 -> double -> 6 counters, gain 6 life
        comp2 = handler.complete(bound, {"target_ref": c_two.ref}, sink)
        _, det2 = execute_creation_intent(sink, comp2.intents[0])
        self.assertFalse(det2["fizzled"])
        self.assertEqual(c_two.counters["+1/+1"], 6)
        self.assertEqual(det2["life_gained"], 6)
        self.assertEqual(state.players["p1"].life, start_life + 8)
        self.assertEqual(len(state.players["p1"].stats[STUDY_CLASSICS_STATS_KEY]), 2)

    def test_study_the_classics_no_targets_and_fizzle_p2_sb_221(self) -> None:
        state = _make_state(("p1", "p2"))
        start_life = state.players["p1"].life
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(STUDY_CLASSICS_OP)
        eff = {
            "op": STUDY_CLASSICS_OP,
            "p2_b5_41_version": 1,
            "_actor": "p1",
            "_source_ref": "spell:1",
            "turn_sequence": 1,
        }
        prep = handler.prepare(eff, sink)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(eff, {"target_ref": "card:missing"}, sink)

        _, det = execute_creation_intent(
            sink,
            StudyTheClassicsIntent(
                source_ref="spell:1",
                controller="p1",
                target_ref="card:missing",
                turn_sequence=1,
            ),
        )
        self.assertTrue(det["fizzled"])
        self.assertEqual(det["life_gained"], 0)
        self.assertEqual(state.players["p1"].life, start_life)


if __name__ == "__main__":
    unittest.main()
