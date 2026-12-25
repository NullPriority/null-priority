"""Tests for P2 Stage B batch ``p2-sb-273`` (bundle ``p2-b6-33``).

Covers:
1. Uglúk of the White Hand (Legendary Creature — Orc Soldier)
2. You Cannot Pass! (Instant)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.static_control_05_runtime import (
    UGLUK_CAPABILITY,
    UGLUK_OP,
    UGLUK_STATS_KEY,
    YOU_CANNOT_PASS_CAPABILITY,
    YOU_CANNOT_PASS_OP,
    YOU_CANNOT_PASS_STATS_KEY,
    UglukDiesIntent,
    YouCannotPassIntent,
    legal_you_cannot_pass_targets,
    record_block_event,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_stack_item as _build_stack_item

UGLUK_ORACLE_ID = "ebd6a3a0-ae8d-44e6-8d0b-048da6dd1f03"
YOU_CANNOT_PASS_ORACLE_ID = "8e94ccdb-5978-440b-b7cd-11c7ca6b2c98"

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_33.json"


class _MockSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self._event_counter = 0

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self._event_counter += 1
        self.state.events.append(
            Event(
                event_id=self._event_counter,
                revision=self._event_counter,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.turn_order[0],
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(turn_sequence: int = 3) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    state = GameState(
        game_id="test_p2_sb_273",
        config=GameConfig(seed=42),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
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
    type_line: str = "Creature — Human",
    keywords: list[str] | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann: dict = {"type_line": type_line}
    if keywords:
        ann["keywords"] = list(keywords)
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
    state.cards[object_id] = card
    state.players[ctrl if zone == "battlefield" else owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str,
    context: dict,
) -> StackItem:
    return _build_stack_item(
        ref=ref, stack_id=stack_id, label=label, kind=kind, controller=controller,
        source_object_id=source_object_id,
        card_object_id=None if kind == "triggered_ability" else source_object_id, context=context,
    )


class TestP2Sb273(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_matches_db_p2_sb_273(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Uglúk of the White Hand", by_name)
        self.assertIn("You Cannot Pass!", by_name)

        ugluk_rec = self.db.by_oracle_id(UGLUK_ORACLE_ID)
        self.assertIsNotNone(ugluk_rec)
        self.assertEqual(
            by_name["Uglúk of the White Hand"]["nodes"][0]["match"]["exact_material"],
            ugluk_rec.oracle_text,
        )

        ycp_rec = self.db.by_oracle_id(YOU_CANNOT_PASS_ORACLE_ID)
        self.assertIsNotNone(ycp_rec)
        self.assertEqual(
            by_name["You Cannot Pass!"]["nodes"][0]["match"]["exact_material"],
            ycp_rec.oracle_text,
        )

    def test_handlers_registered_p2_sb_273(self) -> None:
        self.assertIn(UGLUK_OP, self.registry.operations)
        self.assertIn(YOU_CANNOT_PASS_OP, self.registry.operations)

        h_ugluk = self.registry.handler_for_operation(UGLUK_OP)
        self.assertEqual(h_ugluk.capability, UGLUK_CAPABILITY)
        self.assertEqual(h_ugluk.schema_version, 1)
        self.assertIn(UGLUK_CAPABILITY, h_ugluk.capability_dependencies)

        h_ycp = self.registry.handler_for_operation(YOU_CANNOT_PASS_OP)
        self.assertEqual(h_ycp.capability, YOU_CANNOT_PASS_CAPABILITY)
        self.assertEqual(h_ycp.schema_version, 1)
        self.assertIn(YOU_CANNOT_PASS_CAPABILITY, h_ycp.capability_dependencies)

    def test_ugluk_non_goblin_orc_gets_one_counter_p2_sb_273(self) -> None:
        state = _make_state()
        sink = _MockSink(state, self.db)
        ugluk = _add_card(
            state,
            object_id="1",
            ref="ugluk_1",
            oracle_id=UGLUK_ORACLE_ID,
            printed_name="Uglúk of the White Hand",
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature — Orc Soldier",
        )
        human = _add_card(
            state,
            object_id="2",
            ref="human_1",
            oracle_id=UGLUK_ORACLE_ID,
            printed_name="Human Token",
            zone="graveyard",
            owner="p1",
            type_line="Creature — Human Soldier",
        )
        item = _make_stack_item(
            stack_id="s1",
            ref="ugluk_1",
            label="Uglúk trigger",
            kind="triggered_ability",
            controller="p1",
            source_object_id="1",
            context={
                "dying_ref": human.ref,
                "dying_type_line": "Creature — Human Soldier",
                "dying_controller": "p1",
            },
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": UGLUK_OP, "player": "$controller"}
        )
        handler = self.registry.handler_for_operation(UGLUK_OP)
        prep = handler.prepare(sink, item, bound)
        comp = handler.complete(sink, item, bound, prep.request, "resolve")
        self.assertEqual(len(comp.intents), 1)
        execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(ugluk.counters.get("+1/+1"), 1)
        self.assertEqual(state.players["p1"].stats[UGLUK_STATS_KEY][-1]["counters_added"], 1)

    def test_ugluk_goblin_and_orc_get_two_counters_p2_sb_273(self) -> None:
        state = _make_state()
        sink = _MockSink(state, self.db)
        ugluk = _add_card(
            state,
            object_id="1",
            ref="ugluk_1",
            oracle_id=UGLUK_ORACLE_ID,
            printed_name="Uglúk of the White Hand",
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature — Orc Soldier",
        )
        for idx, tl in enumerate(
            (
                "Creature — Goblin",
                "Creature — Orc Warrior",
                "Creature — Goblin Orc",
            ),
            start=1,
        ):
            execute_creation_intent(
                sink,
                UglukDiesIntent(
                    controller="p1",
                    source_ref=ugluk.ref,
                    dying_ref=f"dying_{idx}",
                    dying_type_line=tl,
                    dying_controller="p1",
                ),
            )
        # 2 + 2 + 2 = 6 (Goblin Orc grants 2, not 4).
        self.assertEqual(ugluk.counters.get("+1/+1"), 6)

    def test_ugluk_ignores_self_opponent_and_absent_source_p2_sb_273(self) -> None:
        state = _make_state()
        sink = _MockSink(state, self.db)
        ugluk = _add_card(
            state,
            object_id="1",
            ref="ugluk_1",
            oracle_id=UGLUK_ORACLE_ID,
            printed_name="Uglúk of the White Hand",
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature — Orc Soldier",
        )
        # Self death
        _, d_self = execute_creation_intent(
            sink,
            UglukDiesIntent(
                controller="p1",
                source_ref=ugluk.ref,
                dying_ref=ugluk.ref,
                dying_type_line="Legendary Creature — Orc Soldier",
                dying_controller="p1",
            ),
        )
        self.assertFalse(d_self["applied"])
        self.assertEqual(ugluk.counters.get("+1/+1", 0), 0)

        # Opponent creature dies
        _, d_opp = execute_creation_intent(
            sink,
            UglukDiesIntent(
                controller="p1",
                source_ref=ugluk.ref,
                dying_ref="opp_goblin",
                dying_type_line="Creature — Goblin",
                dying_controller="p2",
            ),
        )
        self.assertFalse(d_opp["applied"])
        self.assertEqual(ugluk.counters.get("+1/+1", 0), 0)

        # Uglúk left battlefield before resolution
        ugluk.zone = "graveyard"
        _, d_gone = execute_creation_intent(
            sink,
            UglukDiesIntent(
                controller="p1",
                source_ref=ugluk.ref,
                dying_ref="my_orc",
                dying_type_line="Creature — Orc",
                dying_controller="p1",
            ),
        )
        self.assertFalse(d_gone["applied"])
        self.assertEqual(d_gone["reason"], "source_not_on_battlefield")

    def test_you_cannot_pass_destroys_blocker_of_legendary_p2_sb_273(self) -> None:
        state = _make_state(turn_sequence=4)
        sink = _MockSink(state, self.db)
        leg_att = _add_card(
            state,
            object_id="10",
            ref="leg_att",
            oracle_id=UGLUK_ORACLE_ID,
            printed_name="Uglúk of the White Hand",
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature — Orc Soldier",
        )
        blocker = _add_card(
            state,
            object_id="11",
            ref="blocker_1",
            oracle_id=YOU_CANNOT_PASS_ORACLE_ID,
            printed_name="Blocker",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
        )
        nonleg_att = _add_card(
            state,
            object_id="12",
            ref="nonleg_att",
            oracle_id=YOU_CANNOT_PASS_ORACLE_ID,
            printed_name="Vanilla Attacker",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Elf",
        )
        nonleg_blk = _add_card(
            state,
            object_id="13",
            ref="nonleg_blk",
            oracle_id=YOU_CANNOT_PASS_ORACLE_ID,
            printed_name="Vanilla Blocker",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Elf",
        )
        record_block_event(sink, blocker.ref, leg_att.ref)
        record_block_event(sink, nonleg_blk.ref, nonleg_att.ref)

        # blocker_1 blocked legendary leg_att -> legal.
        # leg_att was blocked by non-legendary blocker_1 -> NOT legal.
        legal = legal_you_cannot_pass_targets(sink)
        self.assertEqual(legal, (blocker.ref,))

        item = _make_stack_item(
            stack_id="s2",
            ref="ycp_1",
            label="You Cannot Pass!",
            kind="spell",
            controller="p1",
            source_object_id="99",
            context={},
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": YOU_CANNOT_PASS_OP, "player": "$controller"}
        )
        handler = self.registry.handler_for_operation(YOU_CANNOT_PASS_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, bound, prep.request, nonleg_blk.ref)

        comp = handler.complete(sink, item, bound, prep.request, blocker.ref)
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(blocker.zone, "graveyard")
        self.assertIn(blocker.object_id, state.players["p2"].zones["graveyard"])
        self.assertTrue(state.players["p1"].stats[YOU_CANNOT_PASS_STATS_KEY][-1]["destroyed"])

    def test_you_cannot_pass_previous_turn_no_legal_targets_p2_sb_273(self) -> None:
        state = _make_state(turn_sequence=5)
        sink = _MockSink(state, self.db)
        leg = _add_card(
            state,
            object_id="20",
            ref="leg_prev",
            oracle_id=UGLUK_ORACLE_ID,
            printed_name="Uglúk of the White Hand",
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature — Orc Soldier",
        )
        blk = _add_card(
            state,
            object_id="21",
            ref="blk_prev",
            oracle_id=YOU_CANNOT_PASS_ORACLE_ID,
            printed_name="Old Blocker",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Goblin",
        )
        record_block_event(sink, blk.ref, leg.ref, turn_sequence=4)

        self.assertEqual(legal_you_cannot_pass_targets(sink), ())
        handler = self.registry.handler_for_operation(YOU_CANNOT_PASS_OP)
        item = _make_stack_item(
            stack_id="s3",
            ref="ycp_2",
            label="You Cannot Pass!",
            kind="spell",
            controller="p1",
            source_object_id="99",
            context={},
        )
        prep = handler.prepare(sink, item, {"controller": "p1", "source_ref": "ycp_2"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.auto_continue.reason, "no_legal_target")

    def test_you_cannot_pass_indestructible_and_stolen_owner_p2_sb_273(self) -> None:
        state = _make_state(turn_sequence=6)
        sink = _MockSink(state, self.db)
        leg = _add_card(
            state,
            object_id="30",
            ref="leg_30",
            oracle_id=UGLUK_ORACLE_ID,
            printed_name="Uglúk of the White Hand",
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature — Orc Soldier",
        )
        indestr = _add_card(
            state,
            object_id="31",
            ref="indestr_31",
            oracle_id=YOU_CANNOT_PASS_ORACLE_ID,
            printed_name="Indestructible Wall",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Wall",
            keywords=["Indestructible"],
        )
        stolen = _add_card(
            state,
            object_id="32",
            ref="stolen_32",
            oracle_id=YOU_CANNOT_PASS_ORACLE_ID,
            printed_name="Stolen Creature",
            zone="battlefield",
            owner="p2",
            controller="p1",
            type_line="Creature — Zombie",
        )
        record_block_event(sink, indestr.ref, leg.ref)
        record_block_event(sink, leg.ref, stolen.ref)

        _, d_ind = execute_creation_intent(
            sink,
            YouCannotPassIntent(
                controller="p1",
                source_ref="ycp_3",
                target_ref=indestr.ref,
                turn_sequence=6,
            ),
        )
        self.assertFalse(d_ind["destroyed"])
        self.assertEqual(d_ind["reason"], "indestructible")
        self.assertEqual(indestr.zone, "battlefield")

        _, d_stolen = execute_creation_intent(
            sink,
            YouCannotPassIntent(
                controller="p1",
                source_ref="ycp_4",
                target_ref=stolen.ref,
                turn_sequence=6,
            ),
        )
        self.assertTrue(d_stolen["destroyed"])
        self.assertEqual(stolen.zone, "graveyard")
        self.assertEqual(stolen.controller, "p2")
        self.assertIn(stolen.object_id, state.players["p2"].zones["graveyard"])


if __name__ == "__main__":
    unittest.main()
