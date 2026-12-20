"""Unit tests for P2 Stage B batch ``p2-sb-294`` (``p2-b6-54``):
1. Triskaidekaphobia
2. Tawnos's Tinkering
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
from quorune.semantic_runtime.p2_static_control_01_runtime import (
    TAWNOSS_ANIMATION_ANNOTATION,
    TAWNOSS_CAPABILITY,
    TAWNOSS_EVENT,
    TAWNOSS_OP,
    TAWNOSS_STATS_KEY,
    TRISKAIDEKAPHOBIA_CAPABILITY,
    TRISKAIDEKAPHOBIA_EVENT,
    TRISKAIDEKAPHOBIA_OP,
    TRISKAIDEKAPHOBIA_STATS_KEY,
    TawnossTinkeringIntent,
    TriskaidekaphobiaIntent,
    legal_tawnoss_tinkering_targets,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

TRISKAIDEKAPHOBIA_OID = "d5b131c7-29d4-4745-95e3-70bdf9bf54b3"
TAWNOSS_TINKERING_OID = "bd101a9b-4c1e-44c8-b9ef-cd79c4d28f36"

SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_54.json"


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
    seats: tuple[str, ...] = ("p1", "p2", "p3"),
    lives: dict[str, int] | None = None,
    active_player: str = "p1",
) -> GameState:
    players = {}
    for seat in seats:
        ps = PlayerState(seat=seat, name=seat, in_game=True)
        ps.zones.setdefault("battlefield", [])
        ps.zones.setdefault("hand", [])
        ps.zones.setdefault("graveyard", [])
        ps.zones.setdefault("exile", [])
        ps.zones.setdefault("library", [])
        ps.zones.setdefault("stack", [])
        if lives and seat in lives:
            ps.life = lives[seat]
        players[seat] = ps
    state = GameState(
        game_id="test-p2-sb-294",
        config=GameConfig(seed=294),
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
    tapped: bool = False,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=str(object_id),
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations) if annotations else {},
        zone=zone,
        owner=owner,
        controller=ctrl,
        tapped=tapped,
    )
    state.cards[str(object_id)] = card
    state.players[ctrl].zones.setdefault(zone, []).append(str(object_id))
    return card


def _make_stack_item(ref: str, op: str, controller: str, source_oid: str, kind: str = "spell") -> StackItem:
    return StackItem(
        ref=ref,
        stack_id=str(ref),
        label=op,
        kind=kind,
        controller=controller,
        source_object_id=source_oid,
        context={"effects": [{"op": op, "player": "$controller"}]},
    )


class TestP2Sb294(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_matches_db_p2_sb_294(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(by_name.keys()), {"Triskaidekaphobia", "Tawnos's Tinkering"})

        for name, oid in (
            ("Triskaidekaphobia", TRISKAIDEKAPHOBIA_OID),
            ("Tawnos's Tinkering", TAWNOSS_TINKERING_OID),
        ):
            rec = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            handler = by_name[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            self.assertEqual(handler["nodes"][0]["match"]["exact_material"], rec.oracle_text)

    def test_registry_and_metadata_p2_sb_294(self) -> None:
        for op, cap in (
            (TRISKAIDEKAPHOBIA_OP, TRISKAIDEKAPHOBIA_CAPABILITY),
            (TAWNOSS_OP, TAWNOSS_CAPABILITY),
        ):
            self.assertIn(op, self.registry.operations)
            handler = self.registry.handler_for_operation(op)
            self.assertEqual(handler.operation, op)
            self.assertEqual(handler.capability, cap)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability_dependencies)
            self.assertTrue(handler.rule_references)

    def test_triskaidekaphobia_gain_1_eliminates_13_first_p2_sb_294(self) -> None:
        state = _make_state(lives={"p1": 40, "p2": 13, "p3": 12})
        sink = _FakeSink(state, self.card_db)
        src = _add_card(
            state,
            object_id="1",
            ref="card:1",
            oracle_id=TRISKAIDEKAPHOBIA_OID,
            printed_name="Triskaidekaphobia",
            zone="battlefield",
            owner="p1",
        )
        item = _make_stack_item("stack:1", TRISKAIDEKAPHOBIA_OP, "p1", src.object_id, kind="trigger")
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": TRISKAIDEKAPHOBIA_OP, "controller": "p1"}
        )
        handler = self.registry.handler_for_operation(TRISKAIDEKAPHOBIA_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(tuple(prep.request.choice.legal_values), ("gain_1", "lose_1"))

        completion = handler.complete(sink, item, bound, prep.request, {"mode": "gain_1"})
        self.assertEqual(len(completion.intents), 1)
        self.assertIsInstance(completion.intents[0], TriskaidekaphobiaIntent)

        _, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(details["eliminated_seats"], ["p2"])
        self.assertFalse(state.players["p2"].in_game)
        self.assertEqual(state.players["p2"].life, 13)
        self.assertTrue(state.players["p1"].in_game)
        self.assertEqual(state.players["p1"].life, 41)
        self.assertTrue(state.players["p3"].in_game)
        self.assertEqual(state.players["p3"].life, 13)
        self.assertTrue(state.players["p1"].stats[TRISKAIDEKAPHOBIA_STATS_KEY])
        self.assertEqual(state.events[-1].code, TRISKAIDEKAPHOBIA_EVENT)

    def test_triskaidekaphobia_lose_1_multiple_eliminations_p2_sb_294(self) -> None:
        state = _make_state(seats=("p1", "p2", "p3", "p4"), lives={"p1": 13, "p2": 14, "p3": 13, "p4": 20})
        sink = _FakeSink(state, self.card_db)
        intent = TriskaidekaphobiaIntent(controller="p1", source_ref="card:1", mode="lose_1")
        _, details = execute_creation_intent(sink, intent)

        self.assertEqual(set(details["eliminated_seats"]), {"p1", "p3"})
        self.assertFalse(state.players["p1"].in_game)
        self.assertFalse(state.players["p3"].in_game)
        self.assertEqual(state.players["p1"].life, 13)
        self.assertEqual(state.players["p3"].life, 13)
        self.assertTrue(state.players["p2"].in_game)
        self.assertEqual(state.players["p2"].life, 13)
        self.assertTrue(state.players["p4"].in_game)
        self.assertEqual(state.players["p4"].life, 19)

    def test_triskaidekaphobia_illegal_mode_rejected_p2_sb_294(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item("stack:1", TRISKAIDEKAPHOBIA_OP, "p1", "1", kind="trigger")
        handler = self.registry.handler_for_operation(TRISKAIDEKAPHOBIA_OP)
        prep = handler.prepare(sink, item, {"op": TRISKAIDEKAPHOBIA_OP, "controller": "p1", "source_ref": "card:1"})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, {"mode": "invalid"})

    def test_tawnoss_tinkering_target_filtering_and_auto_continue_p2_sb_294(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item("stack:2", TAWNOSS_OP, "p1", "99")
        handler = self.registry.handler_for_operation(TAWNOSS_OP)

        # No legal targets -> AutoContinue
        prep_empty = handler.prepare(sink, item, {"op": TAWNOSS_OP, "controller": "p1", "source_ref": "card:99"})
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)

        _add_card(
            state, object_id="10", ref="card:art", oracle_id="00000000-0000-0000-0000-000000000010",
            printed_name="Sol Ring", zone="battlefield", owner="p1",
            annotations={"type_line": "Artifact"},
        )
        _add_card(
            state, object_id="11", ref="card:land", oracle_id="00000000-0000-0000-0000-000000000011",
            printed_name="Forest", zone="battlefield", owner="p1",
            annotations={"type_line": "Basic Land — Forest"},
        )
        _add_card(
            state, object_id="12", ref="card:creat", oracle_id="00000000-0000-0000-0000-000000000012",
            printed_name="Bear", zone="battlefield", owner="p1",
            annotations={"type_line": "Creature — Bear"},
        )
        # Excluded: enchantment you control
        _add_card(
            state, object_id="13", ref="card:ench", oracle_id=TRISKAIDEKAPHOBIA_OID,
            printed_name="Triskaidekaphobia", zone="battlefield", owner="p1",
        )
        # Excluded: opponent artifact
        _add_card(
            state, object_id="14", ref="card:opp_art", oracle_id="00000000-0000-0000-0000-000000000014",
            printed_name="Sol Ring", zone="battlefield", owner="p2",
            annotations={"type_line": "Artifact"},
        )
        # Excluded: artifact in hand
        _add_card(
            state, object_id="15", ref="card:hand_art", oracle_id="00000000-0000-0000-0000-000000000015",
            printed_name="Sol Ring", zone="hand", owner="p1",
            annotations={"type_line": "Artifact"},
        )

        legal = legal_tawnoss_tinkering_targets(sink, "p1")
        self.assertEqual(legal, ("card:art", "card:creat", "card:land"))

        prep = handler.prepare(sink, item, {"op": TAWNOSS_OP, "controller": "p1", "source_ref": "card:99"})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, {"target_ref": "card:opp_art"})

    def test_tawnoss_tinkering_animates_tapped_artifact_p2_sb_294(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        art = _add_card(
            state, object_id="20", ref="card:20", oracle_id="00000000-0000-0000-0000-000000000020",
            printed_name="Icy Manipulator", zone="battlefield", owner="p1", tapped=True,
            annotations={"type_line": "Artifact"},
        )
        item = _make_stack_item("stack:20", TAWNOSS_OP, "p1", "200")
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": TAWNOSS_OP, "controller": "p1"}
        )
        handler = self.registry.handler_for_operation(TAWNOSS_OP)
        prep = handler.prepare(sink, item, bound)
        completion = handler.complete(sink, item, bound, prep.request, {"target_ref": "card:20"})
        self.assertIsInstance(completion.intents[0], TawnossTinkeringIntent)

        _, details = execute_creation_intent(sink, completion.intents[0])
        self.assertTrue(details["resolved"])
        self.assertEqual(details["counters_added"], 2)
        self.assertTrue(details["untapped"])
        self.assertFalse(art.tapped)
        self.assertEqual(art.counters.get("+1/+1"), 2)
        self.assertTrue(details["animated"])
        self.assertIn("creature", art.annotations["added_types"])
        self.assertEqual(art.annotations["base_power"], 0)
        self.assertEqual(art.annotations["base_toughness"], 0)
        self.assertIn(TAWNOSS_ANIMATION_ANNOTATION, art.annotations)
        self.assertTrue(state.players["p1"].stats[TAWNOSS_STATS_KEY])
        self.assertEqual(state.events[-1].code, TAWNOSS_EVENT)

    def test_tawnoss_tinkering_existing_creature_not_reset_p2_sb_294(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        creat = _add_card(
            state, object_id="21", ref="card:21", oracle_id="00000000-0000-0000-0000-000000000021",
            printed_name="Grizzly Bears", zone="battlefield", owner="p1", tapped=True,
            annotations={"type_line": "Creature — Bear", "base_power": 2, "base_toughness": 2},
        )
        intent = TawnossTinkeringIntent(controller="p1", source_ref="card:201", target_ref="card:21")
        _, details = execute_creation_intent(sink, intent)

        self.assertTrue(details["resolved"])
        self.assertTrue(details["was_creature"])
        self.assertFalse(details["animated"])
        self.assertFalse(creat.tapped)
        self.assertEqual(creat.counters.get("+1/+1"), 2)
        self.assertEqual(creat.annotations["base_power"], 2)
        self.assertEqual(creat.annotations["base_toughness"], 2)
        self.assertNotIn(TAWNOSS_ANIMATION_ANNOTATION, creat.annotations)

    def test_tawnoss_tinkering_missing_target_on_resolution_p2_sb_294(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        intent = TawnossTinkeringIntent(controller="p1", source_ref="card:202", target_ref="card:gone")
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["resolved"])
        self.assertEqual(details["reason"], "target_no_longer_legal")


if __name__ == "__main__":
    unittest.main()
