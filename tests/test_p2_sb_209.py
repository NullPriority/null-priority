"""Unit tests for P2 Stage B batch ``p2-sb-209`` (``p2-b5-29``).

Cards covered:
1. Hyperion's Atomic Vision (``e1e82283-01ec-447f-b0d4-5bd4619ab3d8``)
2. Mister Immortal (``f016ad56-4f73-4091-a1c2-937782642ecb``)
"""

from __future__ import annotations

import json
import re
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
from quorune.semantic_runtime.p2_static_control_13_runtime import (
    HYPERIONS_ATOMIC_VISION_BEHOLD_OP,
    HYPERIONS_ATOMIC_VISION_NAME,
    HYPERIONS_ATOMIC_VISION_OP,
    HYPERIONS_ATOMIC_VISION_ORACLE_ID,
    HYPERIONS_ATOMIC_VISION_STATS_KEY,
    MISTER_IMMORTAL_NAME,
    MISTER_IMMORTAL_ORACLE_ID,
    MISTER_IMMORTAL_RETURN_OP,
    MISTER_IMMORTAL_STATS_KEY,
    P2_B5_29_INTENT_TYPES,
    P2_B5_29_OPS,
    HyperionsAtomicVisionIntent,
    MisterImmortalReturnIntent,
    bind_p2_b5_29_effect,
    build_hero_behold_cost,
    legal_behold_hero_candidates,
    legal_tapped_creatures_on_battlefield,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_29.json"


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
        game_id="test-p2-sb-209",
        config=GameConfig(seed=1),
        players=players,
        cards={},
        deck_names={seat: f"{seat}-deck" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=list(seats),
        current_turn=None,
        last_normal_turn_player=None,
        turn_sequence=turn_seq,
        active_player=seats[0],
        priority_player=seats[0],
        phase="main1",
        step="main1",
        stack=[],
        events=[],
        annotations=[],
        turn_history=TurnHistory(schema_version=1),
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
    tapped: bool = False,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations={},
        zone=zone,
        owner=owner,
        controller=ctrl,
        tapped=tapped,
    )
    state.cards[object_id] = card
    state.players[owner if zone in ("graveyard", "hand", "library", "command") else ctrl].zones.setdefault(
        zone, []
    ).append(object_id)
    return card


def _strip_reminder(text: str) -> str:
    return re.sub(r"\s*\([^)]*\)", "", text).strip()


class TestP2Sb209(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_db_oracle_ids_p2_sb_209(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(
            set(handlers.keys()),
            {HYPERIONS_ATOMIC_VISION_NAME, MISTER_IMMORTAL_NAME},
        )
        for h in handlers.values():
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        hav_rec = self.db.lookup(HYPERIONS_ATOMIC_VISION_NAME)
        self.assertEqual(hav_rec.oracle_id, HYPERIONS_ATOMIC_VISION_ORACLE_ID)
        hav_lines = [_strip_reminder(line) for line in (hav_rec.oracle_text or "").splitlines() if line.strip()]
        hav_handler = handlers[HYPERIONS_ATOMIC_VISION_NAME]
        self.assertEqual(hav_handler["expected_node_count"], len(hav_lines))
        for i, node in enumerate(hav_handler["nodes"]):
            self.assertEqual(node["match"]["exact_material"], hav_lines[i])

        mi_rec = self.db.lookup(MISTER_IMMORTAL_NAME)
        self.assertEqual(mi_rec.oracle_id, MISTER_IMMORTAL_ORACLE_ID)
        mi_lines = [_strip_reminder(line) for line in (mi_rec.oracle_text or "").splitlines() if line.strip()]
        mi_handler = handlers[MISTER_IMMORTAL_NAME]
        self.assertEqual(mi_handler["expected_node_count"], len(mi_lines))
        self.assertEqual(mi_handler["nodes"][0]["match"]["exact_material"], mi_lines[0])

    def test_registry_and_intent_types_p2_sb_209(self) -> None:
        registry = default_semantic_choice_registry()
        for op in P2_B5_29_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))
        for intent_cls in P2_B5_29_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_behold_cost_helper_and_candidates_p2_sb_209(self) -> None:
        cost = build_hero_behold_cost()
        self.assertEqual(cost.kind, "behold")
        self.assertEqual(cost.subtype, "hero")
        self.assertEqual(cost.schema_version, 1)

        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="10",
            ref="hero_hand",
            oracle_id=MISTER_IMMORTAL_ORACLE_ID,
            printed_name=MISTER_IMMORTAL_NAME,
            zone="hand",
            owner="p1",
        )
        _add_card(
            state,
            object_id="11",
            ref="hero_bf",
            oracle_id=MISTER_IMMORTAL_ORACLE_ID,
            printed_name=MISTER_IMMORTAL_NAME,
            zone="battlefield",
            owner="p1",
        )
        _add_card(
            state,
            object_id="12",
            ref="opp_hero",
            oracle_id=MISTER_IMMORTAL_ORACLE_ID,
            printed_name=MISTER_IMMORTAL_NAME,
            zone="battlefield",
            owner="p2",
        )
        self.assertEqual(legal_behold_hero_candidates(sink, "p1"), ("hero_bf", "hero_hand"))

    def test_hyperions_atomic_vision_behold_node_auto_continues_p2_sb_209(self) -> None:
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(HYPERIONS_ATOMIC_VISION_BEHOLD_OP)
        prep = handler.prepare(
            {"op": HYPERIONS_ATOMIC_VISION_BEHOLD_OP, "p2_b5_29_version": 1, "controller": "p1"},
            None,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

    def test_hyperions_atomic_vision_destroy_without_behold_p2_sb_209(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="1",
            ref="hav_1",
            oracle_id=HYPERIONS_ATOMIC_VISION_ORACLE_ID,
            printed_name=HYPERIONS_ATOMIC_VISION_NAME,
            zone="stack",
            owner="p1",
        )
        tapped_creature = _add_card(
            state,
            object_id="2",
            ref="tapped_hero",
            oracle_id=MISTER_IMMORTAL_ORACLE_ID,
            printed_name=MISTER_IMMORTAL_NAME,
            zone="battlefield",
            owner="p2",
            tapped=True,
        )
        _add_card(
            state,
            object_id="3",
            ref="untapped_hero",
            oracle_id=MISTER_IMMORTAL_ORACLE_ID,
            printed_name=MISTER_IMMORTAL_NAME,
            zone="battlefield",
            owner="p2",
            tapped=False,
        )
        _add_card(
            state,
            object_id="20",
            ref="lib_top_1",
            oracle_id=MISTER_IMMORTAL_ORACLE_ID,
            printed_name=MISTER_IMMORTAL_NAME,
            zone="library",
            owner="p1",
        )
        _add_card(
            state,
            object_id="21",
            ref="lib_top_2",
            oracle_id=MISTER_IMMORTAL_ORACLE_ID,
            printed_name=MISTER_IMMORTAL_NAME,
            zone="library",
            owner="p1",
        )

        self.assertEqual(legal_tapped_creatures_on_battlefield(sink), ("tapped_hero",))

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(HYPERIONS_ATOMIC_VISION_OP)
        effect = {
            "op": HYPERIONS_ATOMIC_VISION_OP,
            "p2_b5_29_version": 1,
            "controller": "p1",
            "source_ref": "hav_1",
            "hero_beheld": False,
        }
        prep = handler.prepare(effect, sink)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("tapped_hero",))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_ref": "untapped_hero"}, sink)

        comp = handler.complete(prep.continuation_effect, {"target_ref": "tapped_hero"}, sink)
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["destroyed"])
        self.assertFalse(details["hero_beheld"])
        self.assertEqual(details["scry_top_refs"], [])
        self.assertEqual(details["scry_bottom_refs"], [])
        self.assertEqual(tapped_creature.zone, "graveyard")
        self.assertIn("2", state.players["p2"].zones["graveyard"])
        self.assertEqual(state.players["p1"].zones["library"], ["20", "21"])
        self.assertEqual(len(state.players["p1"].stats[HYPERIONS_ATOMIC_VISION_STATS_KEY]), 1)

    def test_hyperions_atomic_vision_destroy_with_behold_scry_2_p2_sb_209(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="1",
            ref="hav_1",
            oracle_id=HYPERIONS_ATOMIC_VISION_ORACLE_ID,
            printed_name=HYPERIONS_ATOMIC_VISION_NAME,
            zone="stack",
            owner="p1",
        )
        tapped_creature = _add_card(
            state,
            object_id="2",
            ref="tapped_target",
            oracle_id=MISTER_IMMORTAL_ORACLE_ID,
            printed_name=MISTER_IMMORTAL_NAME,
            zone="battlefield",
            owner="p2",
            tapped=True,
        )
        _add_card(
            state,
            object_id="20",
            ref="lib_a",
            oracle_id=MISTER_IMMORTAL_ORACLE_ID,
            printed_name=MISTER_IMMORTAL_NAME,
            zone="library",
            owner="p1",
        )
        _add_card(
            state,
            object_id="21",
            ref="lib_b",
            oracle_id=MISTER_IMMORTAL_ORACLE_ID,
            printed_name=MISTER_IMMORTAL_NAME,
            zone="library",
            owner="p1",
        )
        _add_card(
            state,
            object_id="22",
            ref="lib_c",
            oracle_id=MISTER_IMMORTAL_ORACLE_ID,
            printed_name=MISTER_IMMORTAL_NAME,
            zone="library",
            owner="p1",
        )

        item = StackItem(
            ref="stack_1",
            stack_id="1",
            label=HYPERIONS_ATOMIC_VISION_NAME,
            kind="spell",
            controller="p1",
            source_object_id="1",
            context={"effects": [{"op": HYPERIONS_ATOMIC_VISION_OP}], "hero_beheld": True, "beheld_ref": "hero_1"},
        )
        bound = bind_p2_b5_29_effect(
            sink,
            item,
            {"op": HYPERIONS_ATOMIC_VISION_OP, "p2_b5_29_version": 1},
        )
        self.assertTrue(bound["hero_beheld"])
        self.assertEqual(bound["beheld_ref"], "hero_1")

        intent = HyperionsAtomicVisionIntent(
            source_ref="hav_1",
            controller="p1",
            target_ref="tapped_target",
            hero_beheld=True,
            beheld_ref="hero_1",
            scry_amount=2,
            scry_top_order=("lib_b",),
            scry_bottom_refs=("lib_a",),
            turn_sequence=1,
        )
        _actor, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["destroyed"])
        self.assertTrue(details["hero_beheld"])
        self.assertEqual(details["scry_top_refs"], ["lib_b"])
        self.assertEqual(details["scry_bottom_refs"], ["lib_a"])
        self.assertEqual(tapped_creature.zone, "graveyard")
        self.assertEqual(state.players["p1"].zones["library"], ["21", "22", "20"])

    def test_hyperions_atomic_vision_fizzles_when_untapped_p2_sb_209(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        target = _add_card(
            state,
            object_id="2",
            ref="target_1",
            oracle_id=MISTER_IMMORTAL_ORACLE_ID,
            printed_name=MISTER_IMMORTAL_NAME,
            zone="battlefield",
            owner="p2",
            tapped=False,
        )
        intent = HyperionsAtomicVisionIntent(
            source_ref="hav_1",
            controller="p1",
            target_ref="target_1",
            hero_beheld=True,
            turn_sequence=1,
        )
        _actor, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["fizzled"])
        self.assertFalse(details["destroyed"])
        self.assertEqual(target.zone, "battlefield")

    def test_mister_immortal_return_from_graveyard_tapped_p2_sb_209(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        mi = _add_card(
            state,
            object_id="50",
            ref="mi_1",
            oracle_id=MISTER_IMMORTAL_ORACLE_ID,
            printed_name=MISTER_IMMORTAL_NAME,
            zone="graveyard",
            owner="p1",
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MISTER_IMMORTAL_RETURN_OP)
        prep = handler.prepare(
            {
                "op": MISTER_IMMORTAL_RETURN_OP,
                "p2_b5_29_version": 1,
                "controller": "p1",
                "source_ref": "mi_1",
                "source_object_id": "50",
                "from_zone": "graveyard",
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        _actor, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertTrue(details["returned"])
        self.assertTrue(details["tapped"])
        self.assertFalse(details["fizzled"])
        self.assertEqual(mi.zone, "battlefield")
        self.assertTrue(mi.tapped)
        self.assertIn("50", state.players["p1"].zones["battlefield"])
        self.assertNotIn("50", state.players["p1"].zones["graveyard"])
        self.assertEqual(len(state.players["p1"].stats[MISTER_IMMORTAL_STATS_KEY]), 1)

    def test_mister_immortal_return_from_exile_tapped_p2_sb_209(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        mi = _add_card(
            state,
            object_id="51",
            ref="mi_exile",
            oracle_id=MISTER_IMMORTAL_ORACLE_ID,
            printed_name=MISTER_IMMORTAL_NAME,
            zone="exile",
            owner="p1",
        )
        intent = MisterImmortalReturnIntent(
            source_ref="mi_exile",
            source_object_id="51",
            controller="p1",
            from_zone="exile",
            enter_tapped=True,
            turn_sequence=1,
        )
        _actor, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["returned"])
        self.assertTrue(details["tapped"])
        self.assertEqual(mi.zone, "battlefield")
        self.assertTrue(mi.tapped)
        self.assertIn("51", state.players["p1"].zones["battlefield"])
        self.assertNotIn("51", state.players["p1"].zones["exile"])

    def test_mister_immortal_fizzles_on_zone_mismatch_p2_sb_209(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        mi = _add_card(
            state,
            object_id="52",
            ref="mi_moved",
            oracle_id=MISTER_IMMORTAL_ORACLE_ID,
            printed_name=MISTER_IMMORTAL_NAME,
            zone="exile",
            owner="p1",
        )
        intent = MisterImmortalReturnIntent(
            source_ref="mi_moved",
            source_object_id="52",
            controller="p1",
            from_zone="graveyard",
            enter_tapped=True,
            turn_sequence=1,
        )
        _actor, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["fizzled"])
        self.assertFalse(details["returned"])
        self.assertEqual(mi.zone, "exile")


if __name__ == "__main__":
    unittest.main()
