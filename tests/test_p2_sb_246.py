"""Unit tests for P2 Stage B batch ``p2-sb-246`` (bundle ``p2-b6-06``).

Cards covered:
1. Goma Fada Vanguard (``74027d31-6efb-471d-9499-cdb1cefc9eae``)
2. Grave Strength (``feb2f08e-79c7-4d51-bf55-e649f5ff5e07``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.combat_triggers_10_runtime import (
    GOMA_FADA_VANGUARD_NAME,
    GOMA_FADA_VANGUARD_OP,
    GOMA_FADA_VANGUARD_ORACLE_ID,
    GRAVE_STRENGTH_NAME,
    GRAVE_STRENGTH_OP,
    GRAVE_STRENGTH_ORACLE_ID,
    bind_p2_b6_06_effect,
    can_creature_block,
    cant_block_refs_this_turn,
    count_creature_cards_in_graveyard,
    count_warriors_controlled,
    legal_goma_fada_vanguard_targets,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item as _build_effect_stack_item

GOBLIN_PIKER_OID = "50608184-90d3-43d2-a221-deb186c78323"
HILL_GIANT_OID = "342199e0-15b6-4824-83da-25caef2592b3"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
MOUNTAIN_OID = "a3fb7228-e76b-4e96-a40e-20b5fed75685"
SWAMP_OID = "56719f6a-1a6c-4c0a-8d21-18f7d7350b68"

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_06.json"


class _MinimalHost:
    def __init__(self, card_db: CardDatabase, seats: tuple[str, ...] = ("p1", "p2")) -> None:
        self.card_db = card_db
        players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
        self.state = GameState(
            game_id="test-p2-sb-246",
            config=GameConfig(seed=246),
            players=players,
            turn_order=list(seats),
            cards={},
            deck_names={seat: f"deck_{seat}" for seat in seats},
            commander_oracle_ids={seat: [] for seat in seats},
            current_turn=None,
            last_normal_turn_player=None,
        )
        self.state.turn_sequence = 3
        self.state.active_player = seats[0]
        self._next_event_id = 1
        self._next_oid = 1

    def add_card(
        self,
        *,
        oracle_id: str,
        printed_name: str,
        zone: str,
        owner: str,
        controller: str | None = None,
        ref: str | None = None,
    ) -> CardInstance:
        oid = str(self._next_oid)
        self._next_oid += 1
        card_ref = ref or f"obj_{oid}"
        ctrl = controller if controller is not None else owner
        card = CardInstance(
            object_id=oid,
            ref=card_ref,
            oracle_id=oracle_id,
            printed_name=printed_name,
            marked_damage=0,
            annotations={},
            zone=zone,
            owner=owner,
            controller=ctrl,
        )
        self.state.cards[oid] = card
        if zone in self.state.players[owner].zones:
            self.state.players[owner].zones[zone].append(oid)
        return card

    def move_card(
        self,
        object_id: str,
        destination_zone: str,
        *,
        controller: str | None = None,
        tapped: bool = False,
    ) -> None:
        card = self.state.cards[object_id]
        old_zone = card.zone
        old_list = self.state.players[card.owner].zones.get(old_zone)
        if old_list and object_id in old_list:
            old_list.remove(object_id)
        card.zone = destination_zone
        if controller is not None:
            card.controller = controller
        card.tapped = tapped
        self.state.players[card.owner].zones[destination_zone].append(object_id)

    def _require_seat(self, seat: str, *, in_game: bool = False) -> None:
        if seat not in self.state.players:
            raise ValueError(f"Unknown seat: {seat}")
        if in_game and not self.state.players[seat].in_game:
            raise ValueError(f"Seat not in game: {seat}")

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any],
        importance: int = 0,
    ) -> None:
        del importance
        eid = self._next_event_id
        self._next_event_id += 1
        self.state.events.append(
            Event(
                event_id=eid,
                revision=eid,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_stack_item(
    *,
    stack_id: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str | None,
    effect: dict[str, Any],
) -> StackItem:
    return _build_effect_stack_item(
        ref=f"stack_{stack_id}", stack_id=stack_id, label=label, kind=kind,
        controller=controller, source_object_id=source_object_id,
        non_card_kind="trigger", effect=effect,
    )


class TestP2Sb246(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_registry_and_spec_p2_sb_246(self) -> None:
        registry = default_semantic_choice_registry()
        self.assertIn(GOMA_FADA_VANGUARD_OP, registry.operations)
        self.assertIn(GRAVE_STRENGTH_OP, registry.operations)

        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_names = {h["card_name"] for h in spec["handlers"]}
        self.assertEqual(handler_names, {GOMA_FADA_VANGUARD_NAME, GRAVE_STRENGTH_NAME})

        goma_handler = registry.handler_for_operation(GOMA_FADA_VANGUARD_OP)
        with self.assertRaises(SemanticChoiceError):
            goma_handler.prepare(
                _MinimalHost(self.card_db),
                _make_stack_item(
                    stack_id="1",
                    label=GOMA_FADA_VANGUARD_NAME,
                    kind="trigger",
                    controller="p1",
                    source_object_id=None,
                    effect={"op": GOMA_FADA_VANGUARD_OP, "p2_b6_06_version": 99},
                ),
                {"op": GOMA_FADA_VANGUARD_OP, "p2_b6_06_version": 99},
                actor="p1",
            )

    def test_goma_fada_vanguard_targets_and_blocks_p2_sb_246(self) -> None:
        host = _MinimalHost(self.card_db)
        vanguard = host.add_card(
            oracle_id=GOMA_FADA_VANGUARD_ORACLE_ID,
            printed_name=GOMA_FADA_VANGUARD_NAME,
            zone="battlefield",
            owner="p1",
            ref="vanguard",
        )
        host.add_card(
            oracle_id=GOBLIN_PIKER_OID,
            printed_name="Goblin Piker",
            zone="battlefield",
            owner="p1",
            ref="piker",
        )
        bears = host.add_card(
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            ref="bears",
        )
        giant = host.add_card(
            oracle_id=HILL_GIANT_OID,
            printed_name="Hill Giant",
            zone="battlefield",
            owner="p2",
            ref="giant",
        )

        # 2 Warriors controlled (Vanguard + Goblin Piker): Grizzly Bears (2) is legal, Hill Giant (3) is not
        self.assertEqual(count_warriors_controlled(host, "p1"), 2)
        legal, w_count = legal_goma_fada_vanguard_targets(host, "p1")
        self.assertEqual(w_count, 2)
        self.assertEqual(legal, (bears.ref,))
        self.assertNotIn(giant.ref, legal)

        raw_effect = {
            "op": GOMA_FADA_VANGUARD_OP,
            "p2_b6_06_version": 1,
            "player": "$controller",
        }
        item = _make_stack_item(
            stack_id="10",
            label=GOMA_FADA_VANGUARD_NAME,
            kind="trigger",
            controller="p1",
            source_object_id=vanguard.object_id,
            effect=raw_effect,
        )
        bound = bind_p2_b6_06_effect(host, item, raw_effect)
        assert bound is not None

        handler = default_semantic_choice_registry().handler_for_operation(GOMA_FADA_VANGUARD_OP)
        prep = handler.prepare(host, item, bound, actor="p1")
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, (bears.ref,))

        completion = handler.complete(host, item, prep.continuation_effect, bears.ref, actor="p1")
        self.assertEqual(len(completion.intents), 1)
        _actor, result = execute_creation_intent(host, completion.intents[0])
        self.assertTrue(result["applied"])
        self.assertFalse(can_creature_block(host, bears.ref))
        self.assertTrue(can_creature_block(host, giant.ref))
        self.assertEqual(cant_block_refs_this_turn(host, "p2"), frozenset({bears.ref}))
        # Next turn the restriction no longer applies
        self.assertTrue(can_creature_block(host, bears.ref, turn_sequence=4))

    def test_goma_fada_vanguard_resolution_recheck_p2_sb_246(self) -> None:
        host = _MinimalHost(self.card_db)
        vanguard = host.add_card(
            oracle_id=GOMA_FADA_VANGUARD_ORACLE_ID,
            printed_name=GOMA_FADA_VANGUARD_NAME,
            zone="battlefield",
            owner="p1",
            ref="vanguard",
        )
        piker = host.add_card(
            oracle_id=GOBLIN_PIKER_OID,
            printed_name="Goblin Piker",
            zone="battlefield",
            owner="p1",
            ref="piker",
        )
        bears = host.add_card(
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            ref="bears",
        )

        raw_effect = {"op": GOMA_FADA_VANGUARD_OP, "p2_b6_06_version": 1, "player": "$controller"}
        item = _make_stack_item(
            stack_id="11",
            label=GOMA_FADA_VANGUARD_NAME,
            kind="trigger",
            controller="p1",
            source_object_id=vanguard.object_id,
            effect=raw_effect,
        )
        bound = bind_p2_b6_06_effect(host, item, raw_effect)
        assert bound is not None
        handler = default_semantic_choice_registry().handler_for_operation(GOMA_FADA_VANGUARD_OP)
        prep = handler.prepare(host, item, bound, actor="p1")
        completion = handler.complete(host, item, prep.continuation_effect, bears.ref, actor="p1")

        # Remove Goblin Piker before resolution -> only 1 Warrior left, Bears (power 2) is now illegal
        host.move_card(piker.object_id, "graveyard")
        _actor, result = execute_creation_intent(host, completion.intents[0])
        self.assertFalse(result["applied"])
        self.assertEqual(result["reason"], "target_power_exceeds_warriors")
        self.assertTrue(can_creature_block(host, bears.ref))

    def test_goma_fada_vanguard_no_legal_targets_p2_sb_246(self) -> None:
        host = _MinimalHost(self.card_db)
        vanguard = host.add_card(
            oracle_id=GOMA_FADA_VANGUARD_ORACLE_ID,
            printed_name=GOMA_FADA_VANGUARD_NAME,
            zone="battlefield",
            owner="p1",
            ref="vanguard",
        )
        # Only a 3-power creature on opponent's board while p1 has 1 Warrior
        host.add_card(
            oracle_id=HILL_GIANT_OID,
            printed_name="Hill Giant",
            zone="battlefield",
            owner="p2",
            ref="giant",
        )
        raw_effect = {"op": GOMA_FADA_VANGUARD_OP, "p2_b6_06_version": 1, "player": "$controller"}
        item = _make_stack_item(
            stack_id="12",
            label=GOMA_FADA_VANGUARD_NAME,
            kind="trigger",
            controller="p1",
            source_object_id=vanguard.object_id,
            effect=raw_effect,
        )
        bound = bind_p2_b6_06_effect(host, item, raw_effect)
        assert bound is not None
        handler = default_semantic_choice_registry().handler_for_operation(GOMA_FADA_VANGUARD_OP)
        prep = handler.prepare(host, item, bound, actor="p1")
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        completion = handler.complete(host, item, prep.continuation_effect, None, actor="p1")
        _actor, result = execute_creation_intent(host, completion.intents[0])
        self.assertFalse(result["applied"])
        self.assertEqual(result["reason"], "no_legal_target")

    def test_grave_strength_mill_and_counters_p2_sb_246(self) -> None:
        host = _MinimalHost(self.card_db)
        target = host.add_card(
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            ref="bears",
        )
        spell = host.add_card(
            oracle_id=GRAVE_STRENGTH_ORACLE_ID,
            printed_name=GRAVE_STRENGTH_NAME,
            zone="stack",
            owner="p1",
            ref="grave_strength",
        )
        # Pre-existing graveyard: 1 creature, 1 land
        host.add_card(
            oracle_id=GOBLIN_PIKER_OID,
            printed_name="Goblin Piker",
            zone="graveyard",
            owner="p1",
            ref="gy_piker",
        )
        host.add_card(
            oracle_id=SWAMP_OID,
            printed_name="Swamp",
            zone="graveyard",
            owner="p1",
            ref="gy_swamp",
        )
        # Bottom card stays in library (top of library in Null Priority is index -1)
        host.add_card(
            oracle_id=SWAMP_OID,
            printed_name="Swamp",
            zone="library",
            owner="p1",
            ref="lib_swamp",
        )
        # Top 3 cards of library (appended last): 2 creatures + 1 land
        host.add_card(
            oracle_id=HILL_GIANT_OID,
            printed_name="Hill Giant",
            zone="library",
            owner="p1",
            ref="lib_giant",
        )
        host.add_card(
            oracle_id=MOUNTAIN_OID,
            printed_name="Mountain",
            zone="library",
            owner="p1",
            ref="lib_mountain",
        )
        host.add_card(
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="library",
            owner="p1",
            ref="lib_bears",
        )

        raw_effect = {"op": GRAVE_STRENGTH_OP, "p2_b6_06_version": 1, "player": "$controller"}
        item = _make_stack_item(
            stack_id="20",
            label=GRAVE_STRENGTH_NAME,
            kind="spell",
            controller="p1",
            source_object_id=spell.object_id,
            effect=raw_effect,
        )
        bound = bind_p2_b6_06_effect(host, item, raw_effect)
        assert bound is not None
        handler = default_semantic_choice_registry().handler_for_operation(GRAVE_STRENGTH_OP)
        prep = handler.prepare(host, item, bound, actor="p1")
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, (target.ref,))

        completion = handler.complete(host, item, prep.continuation_effect, target.ref, actor="p1")
        _actor, result = execute_creation_intent(host, completion.intents[0])
        self.assertTrue(result["applied"])
        self.assertEqual(len(result["milled_refs"]), 3)
        self.assertEqual(len(host.state.players["p1"].zones["library"]), 1)
        # Total creature cards in GY after mill = 1 (pre-existing) + 2 (milled) = 3
        self.assertEqual(count_creature_cards_in_graveyard(host, "p1"), 3)
        self.assertEqual(result["creature_cards_in_graveyard"], 3)
        self.assertEqual(result["counters_added"], 3)
        self.assertEqual(target.counters.get("+1/+1"), 3)

    def test_grave_strength_fizzles_without_mill_p2_sb_246(self) -> None:
        host = _MinimalHost(self.card_db)
        target = host.add_card(
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            ref="bears",
        )
        spell = host.add_card(
            oracle_id=GRAVE_STRENGTH_ORACLE_ID,
            printed_name=GRAVE_STRENGTH_NAME,
            zone="stack",
            owner="p1",
            ref="grave_strength",
        )
        for idx in range(4):
            host.add_card(
                oracle_id=SWAMP_OID,
                printed_name="Swamp",
                zone="library",
                owner="p1",
                ref=f"lib_{idx}",
            )

        raw_effect = {"op": GRAVE_STRENGTH_OP, "p2_b6_06_version": 1, "player": "$controller"}
        item = _make_stack_item(
            stack_id="21",
            label=GRAVE_STRENGTH_NAME,
            kind="spell",
            controller="p1",
            source_object_id=spell.object_id,
            effect=raw_effect,
        )
        bound = bind_p2_b6_06_effect(host, item, raw_effect)
        assert bound is not None
        handler = default_semantic_choice_registry().handler_for_operation(GRAVE_STRENGTH_OP)
        prep = handler.prepare(host, item, bound, actor="p1")
        completion = handler.complete(host, item, prep.continuation_effect, target.ref, actor="p1")

        # Remove target before resolution
        host.move_card(target.object_id, "graveyard")
        _actor, result = execute_creation_intent(host, completion.intents[0])
        self.assertFalse(result["applied"])
        self.assertEqual(result["reason"], "target_not_on_battlefield")
        self.assertEqual(len(host.state.players["p1"].zones["library"]), 4)
        self.assertEqual(result["milled_refs"], [])


if __name__ == "__main__":
    unittest.main()
