"""Focused Stage B unit tests for P2 Batch 7 ``p2-sb-318`` (``p2-b7-18``).

Covers:
1. Tavern Swindler (``81674138-08d0-4126-9e6d-27f6e7dd2403``)
2. Back for More (``670df8be-21cd-49d8-92e3-d7cc38b256d6``)
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import unittest

from quorune.carddb import CardDatabase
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
from quorune.semantic_runtime.p2_damage_removal_10_runtime import (
    BACK_FOR_MORE_CAPABILITY,
    BACK_FOR_MORE_EVENT,
    BACK_FOR_MORE_FIGHT_OP,
    BACK_FOR_MORE_OP,
    BACK_FOR_MORE_STATS_KEY,
    TAVERN_SWINDLER_CAPABILITY,
    TAVERN_SWINDLER_EVENT,
    TAVERN_SWINDLER_LIFE_COST,
    TAVERN_SWINDLER_LIFE_GAIN,
    TAVERN_SWINDLER_OP,
    TAVERN_SWINDLER_STATS_KEY,
    BackForMoreIntent,
    can_activate_tavern_swindler,
    legal_back_for_more_fight_refs,
    legal_back_for_more_graveyard_refs,
    tavern_swindler_flip_coin,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

TAVERN_SWINDLER_OID = "81674138-08d0-4126-9e6d-27f6e7dd2403"
BACK_FOR_MORE_OID = "670df8be-21cd-49d8-92e3-d7cc38b256d6"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
HILL_GIANT_OID = "342199e0-15b6-4824-83da-25caef2592b3"
PLAINS_OID = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_18.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 1) or 1),
                active_player=str(getattr(self.state, "active_player", actor) or actor),
                phase=str(getattr(self.state, "phase", "main1") or "main1"),
                step=str(getattr(self.state, "step", "main1") or "main1"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _strip_reminder_text(oracle_text: str) -> str:
    return re.sub(r"\s*\([^)]*\)", "", oracle_text).strip()


def _make_state(*, seed: int = 42, life_p1: int = 20, life_p2: int = 20) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    players["p1"].life = life_p1
    players["p2"].life = life_p2
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("stack", [])
    config = GameConfig()
    config.seed = seed
    return GameState(
        game_id="test-p2-sb-318",
        config=config,
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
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
    controller: str,
    tapped: bool = False,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations={},
        zone=zone,
        owner=owner,
        controller=controller,
    )
    card.tapped = tapped
    state.cards[object_id] = card
    zone_owner = owner if zone in {"graveyard", "library", "hand"} else controller
    state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2SB318(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def _sink(self, *, seed: int = 42, life_p1: int = 20, life_p2: int = 20) -> _FakeSink:
        return _FakeSink(_make_state(seed=seed, life_p1=life_p1, life_p2=life_p2), self.card_db)

    def test_wire_spec_matches_db_p2_sb_318(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(by_name.keys()), {"Tavern Swindler", "Back for More"})
        for handler in by_name.values():
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        ts_rec = self.card_db.by_oracle_id(TAVERN_SWINDLER_OID)
        bfm_rec = self.card_db.by_oracle_id(BACK_FOR_MORE_OID)
        self.assertEqual(
            by_name["Tavern Swindler"]["nodes"][0]["match"]["exact_material"],
            _strip_reminder_text(ts_rec.oracle_text),
        )
        self.assertEqual(
            by_name["Back for More"]["nodes"][0]["match"]["exact_material"],
            _strip_reminder_text(bfm_rec.oracle_text),
        )

    def test_registry_and_stack_binding_p2_sb_318(self) -> None:
        registry = default_semantic_choice_registry()
        for op, cap in (
            (TAVERN_SWINDLER_OP, TAVERN_SWINDLER_CAPABILITY),
            (BACK_FOR_MORE_OP, BACK_FOR_MORE_CAPABILITY),
            (BACK_FOR_MORE_FIGHT_OP, BACK_FOR_MORE_CAPABILITY),
        ):
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing handler for {op}")
            self.assertEqual(handler.operation, op)
            self.assertEqual(handler.capability, cap)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.rule_references)
            self.assertTrue(handler.capability_dependencies)

        sink = self._sink()
        item = StackItem(
            ref="stack:1",
            stack_id="1",
            label="Tavern Swindler",
            kind="ability",
            controller="p1",
            source_object_id="obj-ts",
            context={"effects": [{"op": TAVERN_SWINDLER_OP}], "coin_flip_won_override": True},
        )
        bound_item, bound = _bind_original_occurrence_result(
            sink, item, {"op": TAVERN_SWINDLER_OP}
        )
        self.assertIs(bound_item, item)
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_ref"], "stack:1")
        self.assertTrue(bound["coin_flip_won_override"])

    def test_tavern_swindler_cost_checks_p2_sb_318(self) -> None:
        sink = self._sink(life_p1=TAVERN_SWINDLER_LIFE_COST)
        card = _add_card(
            sink.state,
            object_id="ts-1",
            ref="obj:ts-1",
            oracle_id=TAVERN_SWINDLER_OID,
            printed_name="Tavern Swindler",
            zone="battlefield",
            owner="p1",
            controller="p1",
            tapped=False,
        )
        self.assertTrue(can_activate_tavern_swindler(sink, "p1", card))
        self.assertFalse(can_activate_tavern_swindler(sink, "p2", card))
        card.tapped = True
        self.assertFalse(can_activate_tavern_swindler(sink, "p1", card))
        card.tapped = False
        sink.state.players["p1"].life = TAVERN_SWINDLER_LIFE_COST - 1
        self.assertFalse(can_activate_tavern_swindler(sink, "p1", card))

    def test_tavern_swindler_flip_win_and_lose_p2_sb_318(self) -> None:
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(TAVERN_SWINDLER_OP)

        # Win flip -> +6 life
        sink_win = self._sink(life_p1=17)
        item_win = StackItem(
            ref="stack:ts-win",
            stack_id="ts-win",
            label="Tavern Swindler",
            kind="ability",
            controller="p1",
            source_object_id="ts-1",
            context={"effects": [{"op": TAVERN_SWINDLER_OP}], "coin_flip_won_override": True},
        )
        prep_win = handler.prepare(
            sink_win, item_win, {"op": TAVERN_SWINDLER_OP, "controller": "p1", "source_ref": "obj:ts-1", "coin_flip_won_override": True}
        )
        self.assertIsNone(prep_win.request)
        self.assertEqual(prep_win.auto_continue.reason, "tavern_swindler_coin_won")
        for intent in prep_win.preparation_intents:
            execute_creation_intent(sink_win, intent)
        self.assertEqual(sink_win.state.players["p1"].life, 17 + TAVERN_SWINDLER_LIFE_GAIN)
        self.assertEqual(sink_win.state.events[-1].code, TAVERN_SWINDLER_EVENT)
        self.assertTrue(sink_win.state.players["p1"].stats[TAVERN_SWINDLER_STATS_KEY][-1]["won_flip"])

        # Lose flip -> +0 life
        sink_lose = self._sink(life_p1=17)
        item_lose = StackItem(
            ref="stack:ts-lose",
            stack_id="ts-lose",
            label="Tavern Swindler",
            kind="ability",
            controller="p1",
            source_object_id="ts-1",
            context={"effects": [{"op": TAVERN_SWINDLER_OP}], "coin_flip_won_override": False},
        )
        prep_lose = handler.prepare(
            sink_lose, item_lose, {"op": TAVERN_SWINDLER_OP, "controller": "p1", "source_ref": "obj:ts-1", "coin_flip_won_override": False}
        )
        self.assertIsNone(prep_lose.request)
        self.assertEqual(prep_lose.auto_continue.reason, "tavern_swindler_coin_lost")
        for intent in prep_lose.preparation_intents:
            execute_creation_intent(sink_lose, intent)
        self.assertEqual(sink_lose.state.players["p1"].life, 17)
        self.assertFalse(sink_lose.state.players["p1"].stats[TAVERN_SWINDLER_STATS_KEY][-1]["won_flip"])

        # Determinism without override
        flip_a = tavern_swindler_flip_coin(sink_win, actor="p1", source_ref="obj:ts-1", stack_ref="s1")
        flip_b = tavern_swindler_flip_coin(sink_win, actor="p1", source_ref="obj:ts-1", stack_ref="s1")
        self.assertEqual(flip_a, flip_b)

    def test_back_for_more_reanimate_and_fight_p2_sb_318(self) -> None:
        sink = self._sink()
        gy_creature = _add_card(
            sink.state,
            object_id="gb-1",
            ref="obj:gb-1",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="graveyard",
            owner="p1",
            controller="p1",
        )
        _add_card(
            sink.state,
            object_id="pl-1",
            ref="obj:pl-1",
            oracle_id=PLAINS_OID,
            printed_name="Plains",
            zone="graveyard",
            owner="p1",
            controller="p1",
        )
        opp_creature = _add_card(
            sink.state,
            object_id="hg-1",
            ref="obj:hg-1",
            oracle_id=HILL_GIANT_OID,
            printed_name="Hill Giant",
            zone="battlefield",
            owner="p2",
            controller="p2",
        )
        self.assertEqual(legal_back_for_more_graveyard_refs(sink, "p1"), ("obj:gb-1",))
        self.assertEqual(legal_back_for_more_fight_refs(sink, "p1"), ("obj:hg-1",))

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BACK_FOR_MORE_OP)
        item = StackItem(
            ref="stack:bfm-1",
            stack_id="bfm-1",
            label="Back for More",
            kind="spell",
            controller="p1",
            source_object_id="bfm-1",
            context={"effects": [{"op": BACK_FOR_MORE_OP}]},
        )
        effect = {"op": BACK_FOR_MORE_OP, "controller": "p1", "source_ref": "stack:bfm-1"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("obj:gb-1",))
        comp = handler.complete(
            sink,
            item,
            prep.continuation_effect,
            prep.request,
            {"reanimated_ref": "obj:gb-1", "fight_target_ref": "obj:hg-1"},
        )
        for intent in comp.intents:
            execute_creation_intent(sink, intent)

        self.assertEqual(gy_creature.zone, "battlefield")
        self.assertEqual(gy_creature.controller, "p1")
        # Grizzly Bears (2 power) deals 2 to Hill Giant; Hill Giant (3 power) deals 3 to Grizzly Bears.
        self.assertEqual(opp_creature.marked_damage, 2)
        self.assertEqual(gy_creature.marked_damage, 3)
        self.assertEqual(sink.state.events[-1].code, BACK_FOR_MORE_EVENT)
        rec = sink.state.players["p1"].stats[BACK_FOR_MORE_STATS_KEY][-1]
        self.assertTrue(rec["reanimated"])
        self.assertTrue(rec["fought"])

    def test_back_for_more_empty_graveyard_autocontinues_p2_sb_318(self) -> None:
        sink = self._sink()
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BACK_FOR_MORE_OP)
        item = StackItem(
            ref="stack:bfm-empty",
            stack_id="bfm-empty",
            label="Back for More",
            kind="spell",
            controller="p1",
            source_object_id="bfm-empty",
            context={"effects": [{"op": BACK_FOR_MORE_OP}]},
        )
        prep = handler.prepare(
            sink, item, {"op": BACK_FOR_MORE_OP, "controller": "p1", "source_ref": "stack:bfm-empty"}
        )
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "back_for_more_no_legal_graveyard_creature")
        for intent in prep.preparation_intents:
            execute_creation_intent(sink, intent)
        rec = sink.state.players["p1"].stats[BACK_FOR_MORE_STATS_KEY][-1]
        self.assertFalse(rec["reanimated"])
        self.assertFalse(rec["fought"])

    def test_back_for_more_reflexive_fight_optional_and_illegal_p2_sb_318(self) -> None:
        sink = self._sink()
        reanimated = _add_card(
            sink.state,
            object_id="gb-1",
            ref="obj:gb-1",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            controller="p1",
        )
        own_other = _add_card(
            sink.state,
            object_id="hg-own",
            ref="obj:hg-own",
            oracle_id=HILL_GIANT_OID,
            printed_name="Hill Giant",
            zone="battlefield",
            owner="p1",
            controller="p1",
        )
        opp_creature = _add_card(
            sink.state,
            object_id="hg-opp",
            ref="obj:hg-opp",
            oracle_id=HILL_GIANT_OID,
            printed_name="Hill Giant",
            zone="battlefield",
            owner="p2",
            controller="p2",
        )
        registry = default_semantic_choice_registry()
        fight_handler = registry.handler_for_operation(BACK_FOR_MORE_FIGHT_OP)
        item = StackItem(
            ref="stack:bfm-fight",
            stack_id="bfm-fight",
            label="Back for More",
            kind="trigger",
            controller="p1",
            source_object_id=None,
            context={"effects": [{"op": BACK_FOR_MORE_FIGHT_OP}]},
        )
        effect = {
            "op": BACK_FOR_MORE_FIGHT_OP,
            "controller": "p1",
            "source_ref": "stack:bfm-fight",
            "reanimated_ref": "obj:gb-1",
        }
        prep = fight_handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.legal_refs, ("obj:hg-opp",))

        # Choosing own creature is rejected.
        with self.assertRaises(SemanticChoiceError):
            fight_handler.complete(
                sink, item, prep.continuation_effect, prep.request, {"fight_target_ref": "obj:hg-own"}
            )

        # Declining fight ("up to one") succeeds with no damage dealt.
        comp_decline = fight_handler.complete(
            sink, item, prep.continuation_effect, prep.request, {"fight_target_ref": None}
        )
        for intent in comp_decline.intents:
            execute_creation_intent(sink, intent)
        self.assertEqual(reanimated.marked_damage, 0)
        self.assertEqual(opp_creature.marked_damage, 0)
        self.assertEqual(own_other.marked_damage, 0)

        # Direct intent with illegal own target reanimates but does not fight (CR 701.12b).
        gy2 = _add_card(
            sink.state,
            object_id="gb-2",
            ref="obj:gb-2",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="graveyard",
            owner="p1",
            controller="p1",
        )
        execute_creation_intent(
            sink,
            BackForMoreIntent(
                controller="p1",
                source_ref="stack:bfm-illegal",
                reanimated_ref="obj:gb-2",
                fight_target_ref="obj:hg-own",
            ),
        )
        self.assertEqual(gy2.zone, "battlefield")
        self.assertEqual(gy2.marked_damage, 0)
        self.assertEqual(own_other.marked_damage, 0)


if __name__ == "__main__":
    unittest.main()
