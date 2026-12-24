"""Unit and integration tests for P2 Stage B batch ``p2-sb-182`` (``p2-b5-02``).

Cards covered:
1. Whirlpool Whelm (``7f527852-bf7d-43a3-be0b-784c73ed88aa``)
2. All Hallow's Eve (``ebed900f-6de3-4ae7-9795-fae34882298d``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem, TurnHistory
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.bounce_exile_whirlpool_hallow_runtime import (
    ALL_HALLOWS_EVE_EXILE_OP,
    ALL_HALLOWS_EVE_NAME,
    ALL_HALLOWS_EVE_ORACLE_ID,
    ALL_HALLOWS_EVE_STATS_KEY,
    ALL_HALLOWS_EVE_UPKEEP_OP,
    INITIAL_SCREAM_COUNTERS,
    P2_B5_02_INTENT_TYPES,
    P2_B5_02_OPS,
    SCREAM_COUNTER_KEY,
    WHIRLPOOL_WHELM_DEST_OP,
    WHIRLPOOL_WHELM_NAME,
    WHIRLPOOL_WHELM_OP,
    WHIRLPOOL_WHELM_ORACLE_ID,
    AllHallowsEveExileIntent,
    AllHallowsEveUpkeepIntent,
    WhirlpoolWhelmDestinationIntent,
    WhirlpoolWhelmIntent,
    all_hallows_eve_intervening_if,
    bind_p2_b5_02_effect,
    find_active_all_hallows_eve_riders,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_02.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        from quorune.model import Event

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
    state = GameState(
        game_id="test-p2-sb-182",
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
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Bear",
    mana_cost: str = "{1}{G}",
    mana_value: int | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann: dict = {"type_line": type_line, "mana_cost": mana_cost}
    if mana_value is not None:
        ann["mana_value"] = mana_value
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
    if zone in state.players[ctrl if zone == "battlefield" else owner].zones:
        state.players[ctrl if zone == "battlefield" else owner].zones[zone].append(object_id)
    return card


class TestP2Sb182(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_182(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = spec["handlers"]
        self.assertEqual(len(handlers), 2)
        for h in handlers:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)
            for node in h["nodes"]:
                self.assertTrue(node["lowerable"])
                self.assertNotIn("(", node["match"]["exact_material"])

        registry = default_semantic_choice_registry()
        for op in P2_B5_02_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B5_02_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_db_records_match_oracle_ids_p2_sb_182(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        ww = db.lookup(WHIRLPOOL_WHELM_NAME)
        self.assertIsNotNone(ww)
        self.assertEqual(ww.oracle_id, WHIRLPOOL_WHELM_ORACLE_ID)
        ahe = db.lookup(ALL_HALLOWS_EVE_NAME)
        self.assertIsNotNone(ahe)
        self.assertEqual(ahe.oracle_id, ALL_HALLOWS_EVE_ORACLE_ID)

    def test_whirlpool_whelm_win_clash_put_on_top_p2_sb_182(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)

        target = _add_card(
            state,
            object_id="obj-bear-1",
            ref="bear_one",
            oracle_id="00000000-0000-0000-0000-000000000001",
            printed_name="Grizzly Bears",
            owner="p2",
            zone="battlefield",
            type_line="Creature — Bear",
            mana_value=2,
        )
        p1_top = _add_card(
            state,
            object_id="obj-p1-top",
            ref="p1_high",
            oracle_id="00000000-0000-0000-0000-000000000002",
            printed_name="High MV Spell",
            owner="p1",
            zone="library",
            type_line="Sorcery",
            mana_value=6,
        )
        _add_card(
            state,
            object_id="obj-p1-second",
            ref="p1_second",
            oracle_id="00000000-0000-0000-0000-000000000003",
            printed_name="Second Card",
            owner="p1",
            zone="library",
            type_line="Land",
            mana_value=0,
        )
        p2_top = _add_card(
            state,
            object_id="obj-p2-top",
            ref="p2_low",
            oracle_id="00000000-0000-0000-0000-000000000004",
            printed_name="Low MV Spell",
            owner="p2",
            zone="library",
            type_line="Instant",
            mana_value=1,
        )

        # Verify binder works on StackItem
        item = StackItem(
            ref="stack-ww-1",
            stack_id="1",
            label=WHIRLPOOL_WHELM_NAME,
            kind="spell",
            controller="p1",
            source_object_id="obj-ww-1",
            context={"effects": [{"op": WHIRLPOOL_WHELM_OP, "p2_b5_02_version": 1}]},
        )
        bound = bind_p2_b5_02_effect(
            sink, item, {"op": WHIRLPOOL_WHELM_OP, "p2_b5_02_version": 1}
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")

        # Prepare prompts for target creature
        handler = default_semantic_choice_registry().handler_for_operation(
            WHIRLPOOL_WHELM_OP
        )
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        self.assertIn("bear_one", prep.request.choice.legal_refs)

        comp = handler.complete(
            prep.continuation_effect,
            {
                "target_ref": "bear_one",
                "opponent_seat": "p2",
                "actor_placement": "bottom",
                "opponent_placement": "top",
                "put_on_top": True,
            },
            sink,
        )
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["actor_won"])
        self.assertEqual(details["destination"], "library_top")
        self.assertTrue(details["moved"])
        # Target is now on top of p2's library
        self.assertEqual(target.zone, "library")
        self.assertEqual(state.players["p2"].zones["library"][0], "obj-bear-1")
        self.assertEqual(state.players["p2"].zones["library"][1], p2_top.object_id)
        # p1's revealed card moved to bottom of p1's library
        self.assertEqual(state.players["p1"].zones["library"][-1], p1_top.object_id)

    def test_whirlpool_whelm_tie_or_loss_returns_to_hand_p2_sb_182(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)

        target = _add_card(
            state,
            object_id="obj-bear-2",
            ref="bear_two",
            oracle_id="00000000-0000-0000-0000-000000000001",
            printed_name="Grizzly Bears",
            owner="p2",
            zone="battlefield",
            type_line="Creature — Bear",
            mana_value=2,
        )
        _add_card(
            state,
            object_id="obj-p1-tie",
            ref="p1_tie",
            oracle_id="00000000-0000-0000-0000-000000000005",
            printed_name="Tie Card",
            owner="p1",
            zone="library",
            type_line="Sorcery",
            mana_value=3,
        )
        _add_card(
            state,
            object_id="obj-p2-tie",
            ref="p2_tie",
            oracle_id="00000000-0000-0000-0000-000000000006",
            printed_name="Tie Card Opp",
            owner="p2",
            zone="library",
            type_line="Sorcery",
            mana_value=3,
        )

        intent = WhirlpoolWhelmIntent(
            actor="p1",
            source_ref="ww_src",
            target_ref="bear_two",
            opponent_seat="p2",
            actor_placement="top",
            opponent_placement="top",
            put_on_top=True,
            turn_sequence=1,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["actor_won"])
        self.assertEqual(details["destination"], "hand")
        self.assertEqual(target.zone, "hand")
        self.assertIn("obj-bear-2", state.players["p2"].zones["hand"])

    def test_whirlpool_whelm_empty_opponent_library_wins_p2_sb_182(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)

        target = _add_card(
            state,
            object_id="obj-bear-3",
            ref="bear_three",
            oracle_id="00000000-0000-0000-0000-000000000001",
            printed_name="Grizzly Bears",
            owner="p2",
            zone="battlefield",
            type_line="Creature — Bear",
            mana_value=2,
        )
        _add_card(
            state,
            object_id="obj-p1-card",
            ref="p1_only",
            oracle_id="00000000-0000-0000-0000-000000000007",
            printed_name="Only Card",
            owner="p1",
            zone="library",
            type_line="Land",
            mana_value=0,
        )

        intent = WhirlpoolWhelmIntent(
            actor="p1",
            source_ref="ww_src",
            target_ref="bear_three",
            opponent_seat="p2",
            actor_placement="top",
            opponent_placement="top",
            put_on_top=True,
            turn_sequence=1,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["actor_won"])
        self.assertEqual(details["destination"], "library_top")
        self.assertEqual(target.zone, "library")
        self.assertEqual(state.players["p2"].zones["library"][0], "obj-bear-3")

    def test_whirlpool_whelm_destination_handler_and_illegal_target_p2_sb_182(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        target = _add_card(
            state,
            object_id="obj-bear-4",
            ref="bear_four",
            oracle_id="00000000-0000-0000-0000-000000000001",
            printed_name="Grizzly Bears",
            owner="p2",
            zone="battlefield",
            type_line="Creature — Bear",
            mana_value=2,
        )

        handler = default_semantic_choice_registry().handler_for_operation(
            WHIRLPOOL_WHELM_DEST_OP
        )
        prep = handler.prepare(
            {
                "op": WHIRLPOOL_WHELM_DEST_OP,
                "p2_b5_02_version": 1,
                "_actor": "p1",
                "_source_ref": "ww_src",
                "target_ref": "bear_four",
            },
            sink,
        )
        self.assertIsNotNone(prep.request)
        comp = handler.complete(prep.continuation_effect, {"put_on_top": False}, sink)
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(details["destination"], "hand")
        self.assertEqual(target.zone, "hand")

        # Calling again when creature already left battlefield is a safe no-op
        _, noop = execute_creation_intent(
            sink,
            WhirlpoolWhelmDestinationIntent(
                actor="p1",
                source_ref="ww_src",
                target_ref="bear_four",
                put_on_top=True,
                turn_sequence=1,
            ),
        )
        self.assertFalse(noop["moved"])
        self.assertEqual(noop["reason"], "illegal_or_missing_target")

        ww_handler = default_semantic_choice_registry().handler_for_operation(
            WHIRLPOOL_WHELM_OP
        )
        with self.assertRaises(SemanticChoiceError):
            ww_handler.prepare(
                {
                    "op": WHIRLPOOL_WHELM_OP,
                    "p2_b5_02_version": 1,
                    "_actor": "p1",
                    "_source_ref": "ww_src",
                    "target_ref": "not_on_battlefield",
                },
                sink,
            )

    def test_all_hallows_eve_exile_two_upkeeps_mass_reanimate_p2_sb_182(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)

        ahe = _add_card(
            state,
            object_id="obj-ahe-1",
            ref="ahe_one",
            oracle_id=ALL_HALLOWS_EVE_ORACLE_ID,
            printed_name=ALL_HALLOWS_EVE_NAME,
            owner="p1",
            zone="stack",
            type_line="Sorcery",
            mana_cost="{2}{B}{B}",
            mana_value=4,
        )
        p1_cre = _add_card(
            state,
            object_id="obj-p1-cre",
            ref="p1_zombie",
            oracle_id="00000000-0000-0000-0000-000000000010",
            printed_name="Walking Corpse",
            owner="p1",
            zone="graveyard",
            type_line="Creature — Zombie",
            mana_value=2,
        )
        p1_sorc = _add_card(
            state,
            object_id="obj-p1-sorc",
            ref="p1_sorcery",
            oracle_id="00000000-0000-0000-0000-000000000011",
            printed_name="Divination",
            owner="p1",
            zone="graveyard",
            type_line="Sorcery",
            mana_value=3,
        )
        p2_cre = _add_card(
            state,
            object_id="obj-p2-cre",
            ref="p2_angel",
            oracle_id="00000000-0000-0000-0000-000000000012",
            printed_name="Serra Angel",
            owner="p2",
            zone="graveyard",
            type_line="Creature — Angel",
            mana_value=5,
        )

        # 1. Exile with 2 scream counters
        exile_handler = default_semantic_choice_registry().handler_for_operation(
            ALL_HALLOWS_EVE_EXILE_OP
        )
        exile_prep = exile_handler.prepare(
            {
                "op": ALL_HALLOWS_EVE_EXILE_OP,
                "p2_b5_02_version": 1,
                "_actor": "p1",
                "_source_ref": "ahe_one",
                "_source_object_id": "obj-ahe-1",
            },
            sink,
        )
        self.assertIsNone(exile_prep.request)
        self.assertEqual(len(exile_prep.preparation_intents), 1)
        _, exile_details = execute_creation_intent(sink, exile_prep.preparation_intents[0])
        self.assertTrue(exile_details["exiled"])
        self.assertEqual(ahe.zone, "exile")
        self.assertEqual(ahe.counters[SCREAM_COUNTER_KEY], INITIAL_SCREAM_COUNTERS)
        self.assertTrue(all_hallows_eve_intervening_if(sink, "ahe_one"))
        self.assertEqual(len(find_active_all_hallows_eve_riders(sink, "p1")), 1)
        self.assertEqual(len(find_active_all_hallows_eve_riders(sink, "p2")), 0)

        # 2. First upkeep trigger: 2 -> 1, stays exiled, no reanimation
        upkeep_handler = default_semantic_choice_registry().handler_for_operation(
            ALL_HALLOWS_EVE_UPKEEP_OP
        )
        up1_prep = upkeep_handler.prepare(
            {
                "op": ALL_HALLOWS_EVE_UPKEEP_OP,
                "p2_b5_02_version": 1,
                "_actor": "p1",
                "_source_ref": "ahe_one",
                "_source_object_id": "obj-ahe-1",
            },
            sink,
        )
        _, up1_details = execute_creation_intent(sink, up1_prep.preparation_intents[0])
        self.assertEqual(up1_details["scream_counters_before"], 2)
        self.assertEqual(up1_details["scream_counters_after"], 1)
        self.assertFalse(up1_details["reanimated"])
        self.assertEqual(ahe.zone, "exile")
        self.assertEqual(ahe.counters[SCREAM_COUNTER_KEY], 1)
        self.assertEqual(p1_cre.zone, "graveyard")
        self.assertEqual(p2_cre.zone, "graveyard")

        # 3. Second upkeep trigger: 1 -> 0, moves to graveyard, returns all creatures
        _, up2_details = execute_creation_intent(
            sink,
            AllHallowsEveUpkeepIntent(
                actor="p1",
                source_ref="ahe_one",
                source_object_id="obj-ahe-1",
                turn_sequence=3,
            ),
        )
        self.assertEqual(up2_details["scream_counters_before"], 1)
        self.assertEqual(up2_details["scream_counters_after"], 0)
        self.assertTrue(up2_details["moved_to_graveyard"])
        self.assertTrue(up2_details["reanimated"])
        self.assertEqual(up2_details["returned_count"], 2)
        self.assertEqual(ahe.zone, "graveyard")
        self.assertEqual(p1_cre.zone, "battlefield")
        self.assertEqual(p1_cre.controller, "p1")
        self.assertEqual(p2_cre.zone, "battlefield")
        self.assertEqual(p2_cre.controller, "p2")
        # Non-creature card stays in graveyard
        self.assertEqual(p1_sorc.zone, "graveyard")
        # Rider deactivated
        self.assertEqual(len(find_active_all_hallows_eve_riders(sink, "p1")), 0)
        self.assertFalse(state.players["p1"].stats[ALL_HALLOWS_EVE_STATS_KEY][0]["active"])

        # 4. Third upkeep check fails intervening-if (CR 603.4)
        self.assertFalse(all_hallows_eve_intervening_if(sink, "ahe_one"))
        _, up3_details = execute_creation_intent(
            sink,
            AllHallowsEveUpkeepIntent(
                actor="p1",
                source_ref="ahe_one",
                source_object_id="obj-ahe-1",
                turn_sequence=4,
            ),
        )
        self.assertFalse(up3_details["triggered"])
        self.assertEqual(up3_details["reason"], "intervening_if_not_exiled")


if __name__ == "__main__":
    unittest.main()
