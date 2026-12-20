"""Stage B unit tests for P2 Batch 5 ``p2-sb-229`` (``p2-b5-49``).

Cards covered:
1. Lost Days (``3bc47eae-cf6f-4b5e-96e1-94a4f307f474``)
2. Match the Odds (``797d8776-9dcf-45b1-8c5e-1d025f916773``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from tests.common import resolve_pinned_card_db
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.tokens_counters_lost_match_runtime import (
    LOST_DAYS_CAPABILITY,
    LOST_DAYS_EVENT,
    LOST_DAYS_NAME,
    LOST_DAYS_OP,
    LOST_DAYS_ORACLE_ID,
    LOST_DAYS_POSITION_BOTTOM,
    LOST_DAYS_POSITION_SECOND,
    MATCH_THE_ODDS_CAPABILITY,
    MATCH_THE_ODDS_EVENT,
    MATCH_THE_ODDS_NAME,
    MATCH_THE_ODDS_OP,
    MATCH_THE_ODDS_ORACLE_ID,
    LostDaysIntent,
    MatchTheOddsIntent,
    bind_p2_b5_49_effect,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_49.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_229.json"


class _StubContext:
    def __init__(self, state: GameState, actor: str = "p1") -> None:
        self.state = state
        self.actor = actor


class _StubSink:
    def __init__(self, state: GameState) -> None:
        self.state = state

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        from quorune.model import Event

        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 1) or 1),
                active_player=self.state.active_player,
                phase=str(self.state.phase or ""),
                step=str(self.state.step or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(seats: tuple[str, ...] = ("p1", "p2", "p3")) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("graveyard", [])
    return GameState(
        game_id="test_p2_sb_229",
        config=GameConfig(seed=229),
        cards={},
        deck_names={seat: f"deck_{seat}" for seat in seats},
        commander_oracle_ids={seat: () for seat in seats},
        players=players,
        turn_order=list(seats),
        active_player=seats[0],
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    name: str,
    type_line: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    oracle_id: str = "00000000-0000-0000-0000-000000000000",
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={"type_line": type_line},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    state.players[ctrl if zone == "battlefield" else owner].zones.setdefault(zone, []).append(
        object_id
    )
    return card


class TestP2Sb229(unittest.TestCase):
    def test_wire_spec_and_fragment_p2_sb_229(self) -> None:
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
                self.assertTrue(node["lowerable"])

        if FRAGMENT_PATH.exists():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(frag["batch_id"], "p2-sb-229")
            self.assertNotIn("test_modules", frag)
            self.assertEqual(
                frag["capabilities"],
                [LOST_DAYS_CAPABILITY, MATCH_THE_ODDS_CAPABILITY],
            )
            by_name = {c["name"]: c["oracle_id"] for c in frag["cards"]}
            self.assertEqual(by_name[LOST_DAYS_NAME], LOST_DAYS_ORACLE_ID)
            self.assertEqual(by_name[MATCH_THE_ODDS_NAME], MATCH_THE_ODDS_ORACLE_ID)

    def test_db_oracle_ids_p2_sb_229(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        lost_days = db.lookup(LOST_DAYS_NAME)
        match_odds = db.lookup(MATCH_THE_ODDS_NAME)
        self.assertEqual(lost_days.oracle_id, LOST_DAYS_ORACLE_ID)
        self.assertEqual(match_odds.oracle_id, MATCH_THE_ODDS_ORACLE_ID)

    def test_registry_and_binding_p2_sb_229(self) -> None:
        reg = default_semantic_choice_registry()
        self.assertIsNotNone(reg.handler_for_operation(LOST_DAYS_OP))
        self.assertIsNotNone(reg.handler_for_operation(MATCH_THE_ODDS_OP))

        state = _make_state()
        src = _add_card(
            state,
            object_id="src_ld",
            ref="card:src_ld",
            name=LOST_DAYS_NAME,
            type_line="Instant — Lesson",
            zone="stack",
            owner="p1",
            oracle_id=LOST_DAYS_ORACLE_ID,
        )
        item = StackItem(
            ref="stack:1",
            stack_id="1",
            label=LOST_DAYS_NAME,
            kind="spell",
            controller="p1",
            source_object_id=src.object_id,
            context={"target_ref": "card:t1", "position": LOST_DAYS_POSITION_SECOND},
        )
        bound = bind_p2_b5_49_effect(
            _StubContext(state),
            item,
            {"op": LOST_DAYS_OP, "p2_b5_49_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        assert bound is not None
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "card:src_ld")
        self.assertEqual(bound["target_ref"], "card:t1")
        self.assertEqual(bound["position"], LOST_DAYS_POSITION_SECOND)

    def test_lost_days_second_from_top_and_clue_p2_sb_229(self) -> None:
        state = _make_state()
        # p2 library: bottom -> top
        _add_card(
            state,
            object_id="lib_bot",
            ref="card:lib_bot",
            name="Island",
            type_line="Basic Land — Island",
            zone="library",
            owner="p2",
        )
        _add_card(
            state,
            object_id="lib_top",
            ref="card:lib_top",
            name="Opt",
            type_line="Instant",
            zone="library",
            owner="p2",
        )
        target = _add_card(
            state,
            object_id="target_ench",
            ref="card:target_ench",
            name="Rhystic Study",
            type_line="Enchantment",
            zone="battlefield",
            owner="p2",
            controller="p3",  # stolen by p3; must return to p2's library
        )

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(LOST_DAYS_OP)
        ctx = _StubContext(state, actor="p1")
        prep = handler.prepare(
            {
                "op": LOST_DAYS_OP,
                "p2_b5_49_version": 1,
                "_actor": "p1",
                "_source_ref": "card:lost_days",
                "target_ref": target.ref,
            },
            ctx,
        )
        self.assertIsNotNone(prep.request)
        comp = handler.complete(
            prep.continuation_effect,
            {"target_ref": target.ref, "position": LOST_DAYS_POSITION_SECOND},
            ctx,
        )
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(_StubSink(state), comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["position"], LOST_DAYS_POSITION_SECOND)
        self.assertEqual(details["target_owner"], "p2")
        self.assertEqual(
            state.players["p2"].zones["library"],
            ["lib_bot", target.object_id, "lib_top"],
        )
        self.assertNotIn(target.object_id, state.players["p3"].zones["battlefield"])
        self.assertEqual(target.zone, "library")
        self.assertEqual(target.controller, "p2")

        clue_oid = details["clue_object_id"]
        self.assertIsNotNone(clue_oid)
        self.assertIn(clue_oid, state.players["p1"].zones["battlefield"])
        clue = state.cards[clue_oid]
        self.assertEqual(clue.printed_name, "Clue")
        self.assertTrue(clue.annotations.get("is_token"))
        self.assertEqual(state.events[-1].code, LOST_DAYS_EVENT)

    def test_lost_days_bottom_and_illegal_validation_p2_sb_229(self) -> None:
        state = _make_state(("p1", "p2"))
        _add_card(
            state,
            object_id="lib_top",
            ref="card:lib_top",
            name="Forest",
            type_line="Basic Land — Forest",
            zone="library",
            owner="p2",
        )
        creature = _add_card(
            state,
            object_id="bear",
            ref="card:bear",
            name="Grizzly Bears",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p2",
        )
        land = _add_card(
            state,
            object_id="plains",
            ref="card:plains",
            name="Plains",
            type_line="Basic Land — Plains",
            zone="battlefield",
            owner="p2",
        )

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(LOST_DAYS_OP)
        ctx = _StubContext(state, actor="p1")

        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {
                    "op": LOST_DAYS_OP,
                    "p2_b5_49_version": 1,
                    "_actor": "p1",
                    "_source_ref": "card:ld",
                    "target_ref": land.ref,
                    "position": LOST_DAYS_POSITION_BOTTOM,
                },
                ctx,
            )

        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {
                    "op": LOST_DAYS_OP,
                    "p2_b5_49_version": 1,
                    "_actor": "p1",
                    "_source_ref": "card:ld",
                    "target_ref": creature.ref,
                    "position": "top",
                },
                ctx,
            )

        prep = handler.prepare(
            {
                "op": LOST_DAYS_OP,
                "p2_b5_49_version": 1,
                "_actor": "p1",
                "_source_ref": "card:ld",
                "target_ref": creature.ref,
                "position": LOST_DAYS_POSITION_BOTTOM,
            },
            ctx,
        )
        self.assertIsNone(prep.request)
        _, details = execute_creation_intent(_StubSink(state), prep.preparation_intents[0])
        self.assertEqual(state.players["p2"].zones["library"], [creature.object_id, "lib_top"])
        self.assertIsNotNone(details["clue_object_id"])

    def test_lost_days_no_target_and_fizzle_p2_sb_229(self) -> None:
        state = _make_state(("p1", "p2"))
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(LOST_DAYS_OP)
        ctx = _StubContext(state, actor="p1")
        prep = handler.prepare(
            {
                "op": LOST_DAYS_OP,
                "p2_b5_49_version": 1,
                "_actor": "p1",
                "_source_ref": "card:ld",
            },
            ctx,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        _, details = execute_creation_intent(_StubSink(state), prep.preparation_intents[0])
        self.assertIsNone(details["clue_object_id"])

        # Target no longer on battlefield at resolution -> skipped, no Clue token
        _, fizzle = execute_creation_intent(
            _StubSink(state),
            LostDaysIntent(
                actor="p1",
                source_ref="card:ld",
                target_ref="card:missing",
                position=LOST_DAYS_POSITION_BOTTOM,
                turn_sequence=1,
            ),
        )
        self.assertTrue(fizzle["skipped_target"])
        self.assertIsNone(fizzle["clue_object_id"])

    def test_match_the_odds_counts_opponents_creatures_p2_sb_229(self) -> None:
        state = _make_state(("p1", "p2", "p3"))
        # Caster's own creature must NOT be counted
        _add_card(
            state,
            object_id="p1_bear",
            ref="card:p1_bear",
            name="Own Bear",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p1",
        )
        # Opponents' creatures (2 on p2, 1 on p3)
        for idx, owner in enumerate(("p2", "p2", "p3"), start=1):
            _add_card(
                state,
                object_id=f"opp_c_{idx}",
                ref=f"card:opp_c_{idx}",
                name=f"Opp Creature {idx}",
                type_line="Creature — Soldier",
                zone="battlefield",
                owner=owner,
            )
        # Opponent non-creature must NOT be counted
        _add_card(
            state,
            object_id="opp_ench",
            ref="card:opp_ench",
            name="Pacifism",
            type_line="Enchantment",
            zone="battlefield",
            owner="p2",
        )

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(MATCH_THE_ODDS_OP)
        prep = handler.prepare(
            {
                "op": MATCH_THE_ODDS_OP,
                "p2_b5_49_version": 1,
                "_actor": "p1",
                "_source_ref": "card:mto",
            },
            _StubContext(state, actor="p1"),
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        actor, details = execute_creation_intent(_StubSink(state), prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["opponent_creature_count"], 3)
        self.assertEqual(details["counters_placed"], 3)

        tok = state.cards[details["token_object_id"]]
        self.assertEqual(tok.printed_name, "Ally")
        self.assertEqual(tok.controller, "p1")
        self.assertEqual(tok.annotations["base_power"], 1)
        self.assertEqual(tok.annotations["base_toughness"], 1)
        self.assertEqual(tok.annotations["colors"], ("W",))
        self.assertEqual(tok.counters.get("+1/+1"), 3)
        self.assertEqual(state.events[-1].code, MATCH_THE_ODDS_EVENT)

    def test_match_the_odds_zero_opponents_creatures_p2_sb_229(self) -> None:
        state = _make_state(("p1", "p2"))
        _, details = execute_creation_intent(
            _StubSink(state),
            MatchTheOddsIntent(actor="p1", source_ref="card:mto", turn_sequence=1),
        )
        self.assertEqual(details["opponent_creature_count"], 0)
        self.assertEqual(details["counters_placed"], 0)
        tok = state.cards[details["token_object_id"]]
        self.assertEqual(tok.counters.get("+1/+1", 0), 0)
