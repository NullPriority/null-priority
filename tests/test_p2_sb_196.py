"""Unit and integration tests for P2 Stage B batch ``p2-sb-196`` (``p2-b5-16``).

Cards covered:
1. Helicarrier Strike (``ca3cda24-0ecd-4edf-b1b3-54311ad58a51``)
2. Mister Hyde, Monster Within (``4a7c7ecc-df72-4da0-af35-dd0af58ec02c``)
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
from quorune.rules.casting.additional_tap_costs import TeamworkDeclaration
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.static_control_helicarrier_mister_runtime import (
    HELICARRIER_STRIKE_BASE_DAMAGE,
    HELICARRIER_STRIKE_DAMAGE_EVENT,
    HELICARRIER_STRIKE_NAME,
    HELICARRIER_STRIKE_OP,
    HELICARRIER_STRIKE_ORACLE_ID,
    HELICARRIER_STRIKE_TEAMWORK_DAMAGE,
    HELICARRIER_STRIKE_THRESHOLD,
    MISTER_HYDE_ADD_COUNTER_EVENT,
    MISTER_HYDE_MODE_ADD,
    MISTER_HYDE_MODE_REMOVE_DRAW,
    MISTER_HYDE_NAME,
    MISTER_HYDE_ORACLE_ID,
    MISTER_HYDE_REMOVE_DRAW_EVENT,
    MISTER_HYDE_REMOVE_OP,
    MISTER_HYDE_UPKEEP_OP,
    P2_B5_16_INTENT_TYPES,
    P2_B5_16_OPS,
    PLUS_ONE_COUNTER,
    HelicarrierStrikeIntent,
    MisterHydeUpkeepIntent,
    bind_p2_b5_16_effect,
    build_teamwork_declaration,
    legal_attacking_or_blocking_creatures,
    legal_creatures_with_counters,
    pay_teamwork_cost,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_16.json"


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

    def _effective_card_data(self, card: CardInstance) -> dict:
        if self.card_db is not None:
            try:
                rec = self.card_db.lookup(card.printed_name)
                if rec is not None:
                    return {
                        "name": rec.name,
                        "type_line": rec.type_line,
                        "power": rec.power,
                        "toughness": rec.toughness,
                        "oracle_text": rec.oracle_text,
                    }
            except KeyError:
                pass
        ann = card.annotations if isinstance(card.annotations, dict) else {}
        return {
            "name": card.printed_name,
            "type_line": ann.get("type_line", "Creature"),
            "power": ann.get("power", "1"),
            "toughness": ann.get("toughness", "1"),
            "oracle_text": "",
        }

    def _type_parts(self, type_line: str):
        from quorune.characteristic_evaluation import type_parts

        return type_parts(type_line)

    def _numeric_stat(self, object_id: str, stat: str) -> int:
        card = self.state.cards[object_id]
        data = self._effective_card_data(card)
        raw = data.get(stat)
        if raw is None or raw == "":
            return 0
        return int(raw)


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
        game_id="test_p2_sb_196",
        config=GameConfig(seed=196),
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
        phase="combat",
        step="declare_blockers",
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
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    tapped: bool = False,
    annotations: dict | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    card.tapped = tapped
    if counters:
        card.counters = dict(counters)
    state.cards[object_id] = card
    state.players[ctrl if zone == "battlefield" else owner].zones[zone].append(object_id)
    return card


class TestP2Sb196(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_oracle_ids_p2_sb_196(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_names = {h["card_name"] for h in spec["handlers"]}
        self.assertEqual(handler_names, {HELICARRIER_STRIKE_NAME, MISTER_HYDE_NAME})
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertNotIn("(", node["match"].get("exact_material", ""))

        hs_rec = self.db.lookup(HELICARRIER_STRIKE_NAME)
        mh_rec = self.db.lookup(MISTER_HYDE_NAME)
        self.assertEqual(hs_rec.oracle_id, HELICARRIER_STRIKE_ORACLE_ID)
        self.assertEqual(mh_rec.oracle_id, MISTER_HYDE_ORACLE_ID)

    def test_registry_and_intent_types_p2_sb_196(self) -> None:
        reg = default_semantic_choice_registry()
        for op in (HELICARRIER_STRIKE_OP, MISTER_HYDE_UPKEEP_OP, MISTER_HYDE_REMOVE_OP):
            self.assertIn(op, reg.operations)
            self.assertIsNotNone(reg.handler_for_operation(op))
        for intent_cls in P2_B5_16_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)
        self.assertIn(HELICARRIER_STRIKE_OP, P2_B5_16_OPS)
        self.assertIn(MISTER_HYDE_UPKEEP_OP, P2_B5_16_OPS)

    def test_helicarrier_strike_no_teamwork_deals_2_p2_sb_196(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        src = _add_card(
            state,
            object_id="hs_1",
            ref="obj_hs_1",
            oracle_id=HELICARRIER_STRIKE_ORACLE_ID,
            name=HELICARRIER_STRIKE_NAME,
            zone="hand",
            owner="p1",
        )
        attacker = _add_card(
            state,
            object_id="atk_1",
            ref="obj_atk_1",
            oracle_id="00000000-0000-0000-0000-000000000001",
            name="Attacker",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Bear", "power": "3", "toughness": "3", "attacking": True},
        )
        _add_card(
            state,
            object_id="idle_1",
            ref="obj_idle_1",
            oracle_id="00000000-0000-0000-0000-000000000002",
            name="Idle Creature",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Bear", "power": "2", "toughness": "2"},
        )

        legal = legal_attacking_or_blocking_creatures(sink)
        self.assertEqual([c.ref for c in legal], [attacker.ref])

        decl = build_teamwork_declaration((), threshold=HELICARRIER_STRIKE_THRESHOLD)
        self.assertIsInstance(decl, TeamworkDeclaration)
        self.assertFalse(decl.declared)

        item = StackItem(
            ref="stk_1",
            stack_id="1",
            label=HELICARRIER_STRIKE_NAME,
            kind="spell",
            controller="p1",
            source_object_id=src.object_id,
            context={"effects": [], "teamwork_declaration": decl},
        )
        bound = bind_p2_b5_16_effect(
            sink,
            item,
            {"op": HELICARRIER_STRIKE_OP, "p2_b5_16_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertFalse(bound["_used_teamwork"])

        handler = default_semantic_choice_registry().handler_for_operation(HELICARRIER_STRIKE_OP)
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(prep.continuation_effect, {"target_ref": attacker.ref}, sink)
        self.assertEqual(len(comp.intents), 1)

        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["damage"], HELICARRIER_STRIKE_BASE_DAMAGE)
        self.assertEqual(attacker.marked_damage, 2)
        self.assertTrue(any(e.code == HELICARRIER_STRIKE_DAMAGE_EVENT for e in state.events))

    def test_helicarrier_strike_with_teamwork_deals_4_p2_sb_196(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        src = _add_card(
            state,
            object_id="hs_2",
            ref="obj_hs_2",
            oracle_id=HELICARRIER_STRIKE_ORACLE_ID,
            name=HELICARRIER_STRIKE_NAME,
            zone="hand",
            owner="p1",
        )
        ally_a = _add_card(
            state,
            object_id="ally_a",
            ref="obj_ally_a",
            oracle_id="00000000-0000-0000-0000-000000000003",
            name="Ally A",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Soldier", "power": "1", "toughness": "1"},
        )
        ally_b = _add_card(
            state,
            object_id="ally_b",
            ref="obj_ally_b",
            oracle_id="00000000-0000-0000-0000-000000000004",
            name="Ally B",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Soldier", "power": "1", "toughness": "1"},
        )
        blocker = _add_card(
            state,
            object_id="blk_1",
            ref="obj_blk_1",
            oracle_id="00000000-0000-0000-0000-000000000005",
            name="Blocker",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Giant", "power": "4", "toughness": "5", "blocking": True},
        )

        # Insufficient power fails payment validation.
        bad_decl = build_teamwork_declaration((ally_a,), threshold=HELICARRIER_STRIKE_THRESHOLD)
        with self.assertRaises(ValueError):
            pay_teamwork_cost(sink, "p1", src, bad_decl)

        # Total power 2 succeeds and taps both allies.
        decl = build_teamwork_declaration((ally_a, ally_b), threshold=HELICARRIER_STRIKE_THRESHOLD)
        tapped = pay_teamwork_cost(sink, "p1", src, decl)
        self.assertEqual(len(tapped), 2)
        self.assertTrue(ally_a.tapped)
        self.assertTrue(ally_b.tapped)

        # Even if allies leave battlefield before resolution, immutable declaration still deals 4.
        ally_a.zone = "graveyard"
        ally_b.zone = "graveyard"

        intent = HelicarrierStrikeIntent(
            actor="p1",
            source_ref=src.ref,
            source_object_id=src.object_id,
            target_ref=blocker.ref,
            used_teamwork=decl.declared,
            teamwork_threshold=decl.threshold,
            tapped_refs=tuple(r.object_ref for r in decl.identities),
            turn_sequence=1,
        )
        _actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(details["damage"], HELICARRIER_STRIKE_TEAMWORK_DAMAGE)
        self.assertEqual(blocker.marked_damage, 4)

    def test_mister_hyde_add_counter_mode_p2_sb_196(self) -> None:
        state = _make_state()
        state.phase = "beginning"
        state.step = "upkeep"
        sink = _FakeSink(state, self.db)
        hyde = _add_card(
            state,
            object_id="mh_1",
            ref="obj_mh_1",
            oracle_id=MISTER_HYDE_ORACLE_ID,
            name=MISTER_HYDE_NAME,
            zone="battlefield",
            owner="p1",
        )
        item = StackItem(
            ref="stk_mh_1",
            stack_id="2",
            label=MISTER_HYDE_NAME,
            kind="trigger",
            controller="p1",
            source_object_id=hyde.object_id,
            card_object_id=None,
            context={"effects": []},
        )
        bound = bind_p2_b5_16_effect(
            sink,
            item,
            {"op": MISTER_HYDE_UPKEEP_OP, "p2_b5_16_version": 1, "player": "$controller"},
        )
        handler = default_semantic_choice_registry().handler_for_operation(MISTER_HYDE_UPKEEP_OP)
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(prep.continuation_effect, {"mode": MISTER_HYDE_MODE_ADD}, sink)
        self.assertEqual(len(comp.intents), 1)

        _actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["counter_added"])
        self.assertEqual(hyde.counters.get(PLUS_ONE_COUNTER), 1)
        self.assertTrue(any(e.code == MISTER_HYDE_ADD_COUNTER_EVENT for e in state.events))

    def test_mister_hyde_remove_counter_draws_card_p2_sb_196(self) -> None:
        state = _make_state()
        state.phase = "beginning"
        state.step = "upkeep"
        sink = _FakeSink(state, self.db)
        hyde = _add_card(
            state,
            object_id="mh_2",
            ref="obj_mh_2",
            oracle_id=MISTER_HYDE_ORACLE_ID,
            name=MISTER_HYDE_NAME,
            zone="battlefield",
            owner="p1",
            counters={PLUS_ONE_COUNTER: 1},
        )
        _add_card(
            state,
            object_id="lib_1",
            ref="obj_lib_1",
            oracle_id="00000000-0000-0000-0000-000000000006",
            name="Top Card",
            zone="library",
            owner="p1",
        )
        self.assertEqual([c.ref for c in legal_creatures_with_counters(sink, "p1")], [hyde.ref])

        reg = default_semantic_choice_registry()
        upkeep_handler = reg.handler_for_operation(MISTER_HYDE_UPKEEP_OP)
        remove_handler = reg.handler_for_operation(MISTER_HYDE_REMOVE_OP)

        effect = {
            "op": MISTER_HYDE_UPKEEP_OP,
            "p2_b5_16_version": 1,
            "_actor": "p1",
            "_source_ref": hyde.ref,
            "_source_object_id": hyde.object_id,
        }
        comp_mode = upkeep_handler.complete(effect, {"mode": MISTER_HYDE_MODE_REMOVE_DRAW}, sink)
        self.assertEqual(len(comp_mode.prepend_effects), 1)
        follow = comp_mode.prepend_effects[0]
        self.assertEqual(follow["op"], MISTER_HYDE_REMOVE_OP)

        prep_rem = remove_handler.prepare(follow, sink)
        self.assertIsNotNone(prep_rem.request)
        comp_rem = remove_handler.complete(
            prep_rem.continuation_effect, {"creature_ref": hyde.ref}, sink
        )
        _actor, details = execute_creation_intent(sink, comp_rem.intents[0])
        self.assertTrue(details["counter_removed"])
        self.assertTrue(details["card_drawn"])
        self.assertEqual(hyde.counters.get(PLUS_ONE_COUNTER, 0), 0)
        self.assertEqual(len(state.players["p1"].zones["hand"]), 1)
        self.assertTrue(any(e.code == MISTER_HYDE_REMOVE_DRAW_EVENT for e in state.events))

    def test_mister_hyde_remove_counter_no_counters_no_draw_p2_sb_196(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        hyde = _add_card(
            state,
            object_id="mh_3",
            ref="obj_mh_3",
            oracle_id=MISTER_HYDE_ORACLE_ID,
            name=MISTER_HYDE_NAME,
            zone="battlefield",
            owner="p1",
        )
        _add_card(
            state,
            object_id="lib_2",
            ref="obj_lib_2",
            oracle_id="00000000-0000-0000-0000-000000000007",
            name="Top Card 2",
            zone="library",
            owner="p1",
        )
        intent = MisterHydeUpkeepIntent(
            actor="p1",
            source_ref=hyde.ref,
            source_object_id=hyde.object_id,
            mode=MISTER_HYDE_MODE_REMOVE_DRAW,
            creature_ref=None,
            counter_type=None,
            turn_sequence=1,
        )
        _actor, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["counter_removed"])
        self.assertFalse(details["card_drawn"])
        self.assertEqual(len(state.players["p1"].zones["hand"]), 0)
        with self.assertRaises(SemanticChoiceError):
            default_semantic_choice_registry().handler_for_operation(
                MISTER_HYDE_REMOVE_OP
            ).complete(
                {
                    "op": MISTER_HYDE_REMOVE_OP,
                    "p2_b5_16_version": 1,
                    "_actor": "p1",
                    "_source_ref": hyde.ref,
                    "_source_object_id": hyde.object_id,
                },
                {"creature_ref": hyde.ref},
                sink,
            )


if __name__ == "__main__":
    unittest.main()
