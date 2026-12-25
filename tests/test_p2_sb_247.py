"""Unit tests for P2 Stage B batch ``p2-sb-247`` (``p2-b6-07``).

Covers:
1. Pyrophobia (``fa70903d-3c8b-49f7-8817-f708b5ba250f``)
2. Trueheart Twins (``5d3be0d2-0940-4904-9f12-de592c990bdb``)
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from quorune.carddb import CardDatabase
from quorune.exert_model import EXERT_PLAYER_ANNOTATION
from quorune.model import (
    CardInstance,
    Event,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.static_control_08_runtime import (
    PYROPHOBIA_CAPABILITY,
    PYROPHOBIA_EVENT,
    PYROPHOBIA_NAME,
    PYROPHOBIA_OP,
    PYROPHOBIA_ORACLE_ID,
    PYROPHOBIA_STATS_KEY,
    TRUEHEART_OPTION_DECLINE,
    TRUEHEART_OPTION_EXERT,
    TRUEHEART_TWINS_EXERT_CAPABILITY,
    TRUEHEART_TWINS_EXERT_EVENT,
    TRUEHEART_TWINS_EXERT_OP,
    TRUEHEART_TWINS_NAME,
    TRUEHEART_TWINS_ORACLE_ID,
    TRUEHEART_TWINS_PUMP_CAPABILITY,
    TRUEHEART_TWINS_PUMP_EVENT,
    TRUEHEART_TWINS_PUMP_OP,
    TRUEHEART_TWINS_STATS_KEY,
    cowards_can_block,
    cowards_cant_block_active,
    trueheart_twins_pump_bonus,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_07.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_247.json"


def _strip_reminder(text: str) -> str:
    return re.sub(r"\s*\([^)]*\)", "", text).strip()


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
        next_id = len(self.state.events) + 1
        self.state.events.append(
            Event(
                event_id=next_id,
                revision=next_id,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.turn_order[0],
                phase="main1",
                step="",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(
    *,
    cards: dict[str, CardInstance] | None = None,
    turn_sequence: int = 1,
) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    state = GameState(
        game_id="test-p2-sb-247",
        config=GameConfig(seed=42),
        players=players,
        turn_order=["p1", "p2"],
        cards=dict(cards or {}),
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    for oid, card in state.cards.items():
        if card.zone in state.players[card.owner].zones:
            state.players[card.owner].zones[card.zone].append(oid)
    return state


def _make_creature(
    object_id: str,
    ref: str,
    name: str,
    owner: str,
    *,
    oracle_id: str,
    type_line: str = "Creature — Human",
    marked_damage: int = 0,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=marked_damage,
        annotations={"type_line": type_line},
        zone="battlefield",
        owner=owner,
        controller=owner,
    )


def _make_stack_item(
    ref: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=f"stack_{ref}",
        label=label,
        controller=controller,
        source_object_id=source_object_id,
        op=op,
        effect_fields={"player": "$controller"},
    )


class TestP2Sb247(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_fragment_metadata_p2_sb_247(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = spec["handlers"]
        self.assertEqual(len(handlers), 2)

        by_name = {h["card_name"]: h for h in handlers}
        self.assertEqual(set(by_name.keys()), {PYROPHOBIA_NAME, TRUEHEART_TWINS_NAME})

        for name, expected_oid in (
            (PYROPHOBIA_NAME, PYROPHOBIA_ORACLE_ID),
            (TRUEHEART_TWINS_NAME, TRUEHEART_TWINS_ORACLE_ID),
        ):
            handler = by_name[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            record = self.card_db.lookup(name)
            self.assertEqual(record.oracle_id, expected_oid)
            expected_lines = [
                _strip_reminder(line)
                for line in record.oracle_text.splitlines()
                if line.strip()
            ]
            actual_lines = [node["match"]["exact_material"] for node in handler["nodes"]]
            self.assertEqual(actual_lines, expected_lines)
            self.assertEqual(handler["expected_node_count"], len(actual_lines))

        if FRAGMENT_PATH.exists():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(frag["batch_id"], "p2-sb-247")
            self.assertNotIn("test_modules", frag)
            self.assertEqual(
                frag["capabilities"],
                [
                    PYROPHOBIA_CAPABILITY,
                    TRUEHEART_TWINS_EXERT_CAPABILITY,
                    TRUEHEART_TWINS_PUMP_CAPABILITY,
                ],
            )
            card_oids = {c["name"]: c["oracle_id"] for c in frag["cards"]}
            self.assertEqual(
                card_oids,
                {
                    PYROPHOBIA_NAME: PYROPHOBIA_ORACLE_ID,
                    TRUEHEART_TWINS_NAME: TRUEHEART_TWINS_ORACLE_ID,
                },
            )

    def test_registry_and_stack_binding_p2_sb_247(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (PYROPHOBIA_OP, TRUEHEART_TWINS_EXERT_OP, TRUEHEART_TWINS_PUMP_OP):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        state = _make_state()
        host = _FakeSink(state, self.card_db)
        for op in (PYROPHOBIA_OP, TRUEHEART_TWINS_EXERT_OP, TRUEHEART_TWINS_PUMP_OP):
            item = _make_stack_item(f"s_{op}", op, "p1", "obj_src", op)
            bound_item, bound = _bind_original_occurrence_result(
                host,
                item,
                {"op": op, "player": "$controller"},
            )
            self.assertIs(bound_item, item)
            self.assertEqual(bound["controller"], "p1")
            self.assertEqual(bound["source_ref"], item.ref)

    def test_pyrophobia_deals_3_and_prevents_cowards_blocking_p2_sb_247(self) -> None:
        coward = _make_creature(
            "c1",
            "obj_coward",
            "Cowardly Defender",
            "p2",
            oracle_id=PYROPHOBIA_ORACLE_ID,
            type_line="Creature — Coward",
        )
        warrior = _make_creature(
            "c2",
            "obj_warrior",
            "Trueheart Twins",
            "p2",
            oracle_id=TRUEHEART_TWINS_ORACLE_ID,
            type_line="Creature — Jackal Warrior",
        )
        state = _make_state(cards={"c1": coward, "c2": warrior}, turn_sequence=3)
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item("pyro_1", PYROPHOBIA_NAME, "p1", "obj_pyro", PYROPHOBIA_OP)
        handler = default_semantic_choice_registry().handler_for_operation(PYROPHOBIA_OP)

        prep = handler.prepare(sink, item, {"op": PYROPHOBIA_OP, "controller": "p1", "source_ref": "pyro_1"})
        self.assertIsNotNone(prep.request)
        self.assertIsNone(prep.auto_continue)
        self.assertEqual(set(prep.request.choice.legal_refs), {"obj_coward", "obj_warrior"})

        completion = handler.complete(
            sink,
            item,
            prep.continuation_effect,
            prep.request,
            {"target_ref": "obj_warrior"},
        )
        self.assertEqual(len(completion.intents), 1)
        actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["damage_dealt"], 3)
        self.assertEqual(warrior.marked_damage, 3)
        self.assertTrue(cowards_cant_block_active(sink, turn_sequence=3))
        self.assertFalse(cowards_can_block(sink, coward, turn_sequence=3))
        self.assertTrue(cowards_can_block(sink, warrior, turn_sequence=3))
        # Restriction expires next turn
        self.assertFalse(cowards_cant_block_active(sink, turn_sequence=4))
        self.assertTrue(cowards_can_block(sink, coward, turn_sequence=4))
        # CR 400.7 rider persisted on PlayerState.stats
        self.assertEqual(len(state.players["p1"].stats[PYROPHOBIA_STATS_KEY]), 1)
        self.assertTrue(any(ev.code == PYROPHOBIA_EVENT for ev in state.events))

    def test_pyrophobia_no_target_auto_continues_p2_sb_247(self) -> None:
        state = _make_state(cards={}, turn_sequence=1)
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item("pyro_empty", PYROPHOBIA_NAME, "p1", "obj_pyro", PYROPHOBIA_OP)
        handler = default_semantic_choice_registry().handler_for_operation(PYROPHOBIA_OP)

        prep = handler.prepare(sink, item, {"op": PYROPHOBIA_OP, "controller": "p1", "source_ref": "pyro_empty"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertFalse(prep.continuation_effect)

    def test_pyrophobia_illegal_target_rejected_p2_sb_247(self) -> None:
        warrior = _make_creature(
            "c1",
            "obj_warrior",
            "Trueheart Twins",
            "p2",
            oracle_id=TRUEHEART_TWINS_ORACLE_ID,
            type_line="Creature — Jackal Warrior",
        )
        state = _make_state(cards={"c1": warrior}, turn_sequence=1)
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item("pyro_bad", PYROPHOBIA_NAME, "p1", "obj_pyro", PYROPHOBIA_OP)
        handler = default_semantic_choice_registry().handler_for_operation(PYROPHOBIA_OP)

        prep = handler.prepare(sink, item, {"op": PYROPHOBIA_OP, "controller": "p1", "source_ref": "pyro_bad"})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink,
                item,
                prep.continuation_effect,
                prep.request,
                {"target_ref": "nonexistent_ref"},
            )

    def test_trueheart_twins_exert_and_decline_p2_sb_247(self) -> None:
        twins = _make_creature(
            "t1",
            "obj_twins",
            TRUEHEART_TWINS_NAME,
            "p1",
            oracle_id=TRUEHEART_TWINS_ORACLE_ID,
            type_line="Creature — Jackal Warrior",
        )
        state = _make_state(cards={"t1": twins}, turn_sequence=2)
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item(
            "obj_twins",
            TRUEHEART_TWINS_NAME,
            "p1",
            "t1",
            TRUEHEART_TWINS_EXERT_OP,
        )
        handler = default_semantic_choice_registry().handler_for_operation(TRUEHEART_TWINS_EXERT_OP)

        prep = handler.prepare(
            sink,
            item,
            {"op": TRUEHEART_TWINS_EXERT_OP, "controller": "p1", "source_ref": "obj_twins"},
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(
            prep.request.choice.legal_values,
            (TRUEHEART_OPTION_EXERT, TRUEHEART_OPTION_DECLINE),
        )

        # Decline produces no intents and leaves annotations untouched
        declined = handler.complete(
            sink,
            item,
            prep.continuation_effect,
            prep.request,
            {"option": TRUEHEART_OPTION_DECLINE},
        )
        self.assertEqual(declined.intents, ())
        self.assertNotIn(EXERT_PLAYER_ANNOTATION, twins.annotations)

        # Exert marks the creature so it won't untap on p1's next untap step
        exerted = handler.complete(
            sink,
            item,
            prep.continuation_effect,
            prep.request,
            {"option": TRUEHEART_OPTION_EXERT},
        )
        self.assertEqual(len(exerted.intents), 1)
        actor, details = execute_creation_intent(sink, exerted.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["exerted"])
        self.assertEqual(twins.annotations[EXERT_PLAYER_ANNOTATION], ["p1"])
        self.assertTrue(any(ev.code == TRUEHEART_TWINS_EXERT_EVENT for ev in state.events))

    def test_trueheart_twins_pump_gives_controlled_creatures_plus_1_0_p2_sb_247(self) -> None:
        twins = _make_creature(
            "t1",
            "obj_twins",
            TRUEHEART_TWINS_NAME,
            "p1",
            oracle_id=TRUEHEART_TWINS_ORACLE_ID,
            type_line="Creature — Jackal Warrior",
        )
        ally = _make_creature(
            "t2",
            "obj_ally",
            "Ally Bear",
            "p1",
            oracle_id=TRUEHEART_TWINS_ORACLE_ID,
            type_line="Creature — Bear",
        )
        foe = _make_creature(
            "t3",
            "obj_foe",
            "Foe Bear",
            "p2",
            oracle_id=TRUEHEART_TWINS_ORACLE_ID,
            type_line="Creature — Bear",
        )
        state = _make_state(cards={"t1": twins, "t2": ally, "t3": foe}, turn_sequence=5)
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item(
            "obj_twins",
            TRUEHEART_TWINS_NAME,
            "p1",
            "t1",
            TRUEHEART_TWINS_PUMP_OP,
        )
        handler = default_semantic_choice_registry().handler_for_operation(TRUEHEART_TWINS_PUMP_OP)

        prep = handler.prepare(
            sink,
            item,
            {
                "op": TRUEHEART_TWINS_PUMP_OP,
                "controller": "p1",
                "source_ref": "obj_twins",
                "exerted_ref": "obj_twins",
            },
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        completion = handler.complete(
            sink,
            item,
            prep.continuation_effect,
            SimpleNamespace(),
            None,
        )
        self.assertEqual(len(completion.intents), 1)
        actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(set(details["pumped_refs"]), {"obj_ally", "obj_twins"})
        self.assertEqual(trueheart_twins_pump_bonus(sink, twins, turn_sequence=5), (1, 0))
        self.assertEqual(trueheart_twins_pump_bonus(sink, ally, turn_sequence=5), (1, 0))
        self.assertEqual(trueheart_twins_pump_bonus(sink, foe, turn_sequence=5), (0, 0))
        # Expires on next turn
        self.assertEqual(trueheart_twins_pump_bonus(sink, twins, turn_sequence=6), (0, 0))
        # CR 400.7 rider persisted on PlayerState.stats
        self.assertEqual(len(state.players["p1"].stats[TRUEHEART_TWINS_STATS_KEY]), 1)
        self.assertTrue(any(ev.code == TRUEHEART_TWINS_PUMP_EVENT for ev in state.events))


if __name__ == "__main__":
    unittest.main()
