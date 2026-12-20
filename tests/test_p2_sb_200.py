"""Unit and integration tests for P2 Stage B batch ``p2-sb-200`` (``p2-b5-20``).

Cards covered:
1. Claim the Kingdom (``3cd15225-e9b6-4998-b545-76536c72e948``)
2. Crossover Collaboration (``150cefd2-061d-43b2-8470-c17be0144021``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.characteristic_evaluation import type_parts
from quorune.model import (
    CardInstance,
    Event,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
    TurnHistory,
)
from quorune.rules.activation_costs import FixedTapCostCandidate
from quorune.rules.casting.additional_tap_costs import TeamworkDeclaration
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.tokens_counters_claim_crossover_runtime import (
    CLAIM_THE_KINGDOM_FOURTH_PLAN_OP,
    CLAIM_THE_KINGDOM_LANDFALL_OP,
    CLAIM_THE_KINGDOM_NAME,
    CLAIM_THE_KINGDOM_ORACLE_ID,
    CROSSOVER_COLLABORATION_NAME,
    CROSSOVER_COLLABORATION_OP,
    CROSSOVER_COLLABORATION_ORACLE_ID,
    CROSSOVER_COLLABORATION_STATS_KEY,
    INDESTRUCTIBLE_COUNTER_KEY,
    P2_B5_20_OPS,
    PLAN_COUNTER_KEY,
    PLUS_ONE_COUNTER_KEY,
    advance_crossover_collaboration_end_of_turn,
    bind_p2_b5_20_effect,
    is_crossover_collaboration_card_playable,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_20.json"


class _FakeHost:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
                active_player=self.state.active_player,
                phase=str(self.state.phase or "main"),
                step=str(self.state.step or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    def _effective_card_data(self, card: CardInstance) -> dict:
        ann = card.annotations if isinstance(card.annotations, dict) else {}
        return {
            "name": card.printed_name,
            "type_line": ann.get("type_line", ""),
            "oracle_text": ann.get("oracle_text", ""),
            "power": ann.get("power"),
            "toughness": ann.get("toughness"),
            "colors": ann.get("colors", ()),
            "keywords": ann.get("keywords", ()),
        }

    def _type_parts(self, tl: str):
        return type_parts(tl)

    def _numeric_stat(self, object_id: str, stat: str) -> int:
        card = self.state.cards[object_id]
        ann = card.annotations if isinstance(card.annotations, dict) else {}
        base = int(ann.get(stat, 0) or 0)
        if stat == "power" and isinstance(card.counters, dict):
            base += int(card.counters.get("+1/+1", 0) or 0)
            base -= int(card.counters.get("-1/-1", 0) or 0)
        return base


def _make_state(active_player: str = "p1", turn_sequence: int = 1) -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    for p in (p1, p2):
        p.zones = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
        }
        p.stats = {}
    state = GameState(
        game_id="test-p2-sb-200",
        config=GameConfig(seed=200),
        players={"p1": p1, "p2": p2},
        cards={},
        deck_names={"p1": "p1-deck", "p2": "p2-deck"},
        commander_oracle_ids={"p1": [], "p2": []},
        turn_order=["p1", "p2"],
        current_turn=None,
        last_normal_turn_player=None,
        active_player=active_player,
        turn_sequence=turn_sequence,
        phase="main",
        step="main1",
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
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "Creature — Bear",
    power: int | None = 2,
    toughness: int | None = 2,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann: dict = {"type_line": type_line}
    if power is not None:
        ann["power"] = power
    if toughness is not None:
        ann["toughness"] = toughness
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    if counters:
        card.counters = dict(counters)
    state.cards[object_id] = card
    seat = ctrl if zone == "battlefield" else owner
    if zone in state.players[seat].zones:
        state.players[seat].zones[zone].append(object_id)
    return card


class TestP2Sb200(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_200(self) -> None:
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

        reg = default_semantic_choice_registry()
        for op in P2_B5_20_OPS:
            self.assertIn(op, reg.operations)
            self.assertIsNotNone(reg.handler_for_operation(op))

        claim_rec = self.db.lookup(CLAIM_THE_KINGDOM_NAME)
        self.assertEqual(claim_rec.oracle_id, CLAIM_THE_KINGDOM_ORACLE_ID)
        cross_rec = self.db.lookup(CROSSOVER_COLLABORATION_NAME)
        self.assertEqual(cross_rec.oracle_id, CROSSOVER_COLLABORATION_ORACLE_ID)

    def test_stack_effect_binding_p2_sb_200(self) -> None:
        state = _make_state()
        host = _FakeHost(state, self.db)
        claim = _add_card(
            state,
            object_id="1",
            ref="obj:1",
            oracle_id=CLAIM_THE_KINGDOM_ORACLE_ID,
            name=CLAIM_THE_KINGDOM_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Enchantment — Plan",
            power=None,
            toughness=None,
        )
        item = StackItem(
            ref="stk:1",
            stack_id="1",
            label=CLAIM_THE_KINGDOM_NAME,
            kind="triggered_ability",
            controller="p1",
            source_object_id=claim.object_id,
            card_object_id=None,
            context={
                "effects": [
                    {
                        "op": CLAIM_THE_KINGDOM_LANDFALL_OP,
                        "p2_b5_20_version": 1,
                        "player": "$controller",
                    }
                ],
                "target_ref": "obj:2",
            },
        )
        bound = bind_p2_b5_20_effect(host, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "obj:1")
        self.assertEqual(bound["target_ref"], "obj:2")

    def test_claim_the_kingdom_landfall_and_fourth_plan_p2_sb_200(self) -> None:
        state = _make_state()
        host = _FakeHost(state, self.db)
        claim = _add_card(
            state,
            object_id="1",
            ref="obj:1",
            oracle_id=CLAIM_THE_KINGDOM_ORACLE_ID,
            name=CLAIM_THE_KINGDOM_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Enchantment — Plan",
            power=None,
            toughness=None,
        )
        own_creature = _add_card(
            state,
            object_id="2",
            ref="obj:2",
            oracle_id="00000000-0000-0000-0000-000000000002",
            name="Own Bear",
            zone="battlefield",
            owner="p1",
        )
        opp_creature = _add_card(
            state,
            object_id="3",
            ref="obj:3",
            oracle_id="00000000-0000-0000-0000-000000000003",
            name="Opp Bear",
            zone="battlefield",
            owner="p2",
        )

        reg = default_semantic_choice_registry()
        landfall_handler = reg.handler_for_operation(CLAIM_THE_KINGDOM_LANDFALL_OP)
        fourth_handler = reg.handler_for_operation(CLAIM_THE_KINGDOM_FOURTH_PLAN_OP)

        # Prompt only offers creatures controlled by p1 (not p2's creature).
        prep = landfall_handler.prepare(
            {
                "op": CLAIM_THE_KINGDOM_LANDFALL_OP,
                "p2_b5_20_version": 1,
                "_actor": "p1",
                "_source_ref": claim.ref,
                "_source_object_id": claim.object_id,
            },
            host,
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, (own_creature.ref,))
        self.assertNotIn(opp_creature.ref, prep.request.choice.legal_refs)

        # First 3 landfall triggers add +1/+1 & plan counters without triggering sacrifice.
        for expected_count in (1, 2, 3):
            comp = landfall_handler.complete(
                prep.continuation_effect,
                {"target_ref": own_creature.ref},
                host,
            )
            self.assertEqual(comp.prepend_effects, ())
            for intent in comp.intents:
                execute_creation_intent(host, intent)
            self.assertEqual(own_creature.counters[PLUS_ONE_COUNTER_KEY], expected_count)
            self.assertEqual(claim.counters[PLAN_COUNTER_KEY], expected_count)
            self.assertEqual(claim.zone, "battlefield")

        # 4th landfall trigger prepends the fourth-plan sacrifice/indestructible effect.
        comp4 = landfall_handler.complete(
            prep.continuation_effect,
            {"target_ref": own_creature.ref},
            host,
        )
        self.assertEqual(len(comp4.prepend_effects), 1)
        self.assertEqual(
            comp4.prepend_effects[0]["op"],
            CLAIM_THE_KINGDOM_FOURTH_PLAN_OP,
        )
        for intent in comp4.intents:
            execute_creation_intent(host, intent)
        self.assertEqual(claim.counters[PLAN_COUNTER_KEY], 4)

        # Execute the reflexive fourth-plan trigger: sacrifices enchantment, adds indestructible counter.
        prep4 = fourth_handler.prepare(comp4.prepend_effects[0], host)
        self.assertIsNotNone(prep4.request)
        comp_fourth = fourth_handler.complete(
            prep4.continuation_effect,
            {"target_ref": own_creature.ref},
            host,
        )
        for intent in comp_fourth.intents:
            execute_creation_intent(host, intent)

        self.assertEqual(claim.zone, "graveyard")
        self.assertEqual(own_creature.counters[INDESTRUCTIBLE_COUNTER_KEY], 1)

    def test_claim_the_kingdom_no_sacrifice_no_indestructible_p2_sb_200(self) -> None:
        state = _make_state()
        host = _FakeHost(state, self.db)
        claim = _add_card(
            state,
            object_id="1",
            ref="obj:1",
            oracle_id=CLAIM_THE_KINGDOM_ORACLE_ID,
            name=CLAIM_THE_KINGDOM_NAME,
            zone="graveyard",  # Already removed before sacrifice resolves
            owner="p1",
            type_line="Enchantment — Plan",
            power=None,
            toughness=None,
            counters={PLAN_COUNTER_KEY: 4},
        )
        own_creature = _add_card(
            state,
            object_id="2",
            ref="obj:2",
            oracle_id="00000000-0000-0000-0000-000000000002",
            name="Own Bear",
            zone="battlefield",
            owner="p1",
        )
        reg = default_semantic_choice_registry()
        fourth_handler = reg.handler_for_operation(CLAIM_THE_KINGDOM_FOURTH_PLAN_OP)
        prep = fourth_handler.prepare(
            {
                "op": CLAIM_THE_KINGDOM_FOURTH_PLAN_OP,
                "p2_b5_20_version": 1,
                "_actor": "p1",
                "_source_ref": claim.ref,
                "_source_object_id": claim.object_id,
                "target_ref": own_creature.ref,
            },
            host,
        )
        for intent in prep.preparation_intents:
            _, details = execute_creation_intent(host, intent)
            self.assertFalse(details["sacrificed"])
            self.assertFalse(details["indestructible_added"])
            self.assertEqual(details["reason"], "not_sacrificed")
        self.assertEqual(
            (own_creature.counters or {}).get(INDESTRUCTIBLE_COUNTER_KEY, 0), 0
        )

    def test_crossover_collaboration_teamwork_and_duration_p2_sb_200(self) -> None:
        state = _make_state(active_player="p1", turn_sequence=3)
        host = _FakeHost(state, self.db)
        spell = _add_card(
            state,
            object_id="10",
            ref="obj:10",
            oracle_id=CROSSOVER_COLLABORATION_ORACLE_ID,
            name=CROSSOVER_COLLABORATION_NAME,
            zone="stack",
            owner="p1",
            type_line="Instant",
            power=None,
            toughness=None,
        )
        elf_a = _add_card(
            state,
            object_id="11",
            ref="obj:11",
            oracle_id="00000000-0000-0000-0000-000000000011",
            name="Elf A",
            zone="battlefield",
            owner="p1",
            power=1,
            toughness=1,
        )
        elf_b = _add_card(
            state,
            object_id="12",
            ref="obj:12",
            oracle_id="00000000-0000-0000-0000-000000000012",
            name="Elf B",
            zone="battlefield",
            owner="p1",
            power=1,
            toughness=1,
        )
        lib1 = _add_card(
            state,
            object_id="21",
            ref="obj:21",
            oracle_id="00000000-0000-0000-0000-000000000021",
            name="Lib Card 1",
            zone="library",
            owner="p1",
        )
        lib2 = _add_card(
            state,
            object_id="22",
            ref="obj:22",
            oracle_id="00000000-0000-0000-0000-000000000022",
            name="Lib Card 2",
            zone="library",
            owner="p1",
        )
        lib3 = _add_card(
            state,
            object_id="23",
            ref="obj:23",
            oracle_id="00000000-0000-0000-0000-000000000023",
            name="Lib Card 3",
            zone="library",
            owner="p1",
        )

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(CROSSOVER_COLLABORATION_OP)

        # Insufficient teamwork power (only 1 power) is rejected when validating payment.
        bad_decl = TeamworkDeclaration(
            threshold=2,
            declared=True,
            identities=(
                FixedTapCostCandidate(
                    elf_a.object_id, elf_a.ref, elf_a.logical_object_id
                ),
            ),
        )
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {
                    "op": CROSSOVER_COLLABORATION_OP,
                    "p2_b5_20_version": 1,
                    "_actor": "p1",
                    "_source_ref": spell.ref,
                    "_source_object_id": spell.object_id,
                    "teamwork_declaration": bad_decl,
                    "validate_teamwork_payment": True,
                },
                host,
            )

        # Valid Teamwork 2 declaration taps both 1/1 creatures, exiles top 2, creates Treasure.
        good_decl = TeamworkDeclaration(
            threshold=2,
            declared=True,
            identities=(
                FixedTapCostCandidate(
                    elf_a.object_id, elf_a.ref, elf_a.logical_object_id
                ),
                FixedTapCostCandidate(
                    elf_b.object_id, elf_b.ref, elf_b.logical_object_id
                ),
            ),
        )
        prep = handler.prepare(
            {
                "op": CROSSOVER_COLLABORATION_OP,
                "p2_b5_20_version": 1,
                "_actor": "p1",
                "_source_ref": spell.ref,
                "_source_object_id": spell.object_id,
                "teamwork_declaration": good_decl,
                "validate_teamwork_payment": True,
            },
            host,
        )
        self.assertTrue(elf_a.tapped)
        self.assertTrue(elf_b.tapped)
        self.assertIsNone(prep.request)
        for intent in prep.preparation_intents:
            _, details = execute_creation_intent(host, intent)
            self.assertEqual(details["exiled_refs"], [lib1.ref, lib2.ref])
            self.assertTrue(details["used_teamwork"])
            self.assertTrue(details["treasure_token_created"])
            self.assertIsNotNone(details["treasure_token_ref"])

        self.assertEqual(lib1.zone, "exile")
        self.assertEqual(lib2.zone, "exile")
        self.assertEqual(lib3.zone, "library")
        self.assertTrue(is_crossover_collaboration_card_playable(state, "p1", lib1.ref))
        self.assertTrue(is_crossover_collaboration_card_playable(state, "p1", lib2.ref))

        # Cast on p1's own turn: survives end of p1's current turn, opponent's turn,
        # and expires at end of p1's next turn.
        self.assertEqual(advance_crossover_collaboration_end_of_turn(state, "p1"), 0)
        self.assertTrue(is_crossover_collaboration_card_playable(state, "p1", lib1.ref))
        self.assertEqual(advance_crossover_collaboration_end_of_turn(state, "p2"), 0)
        self.assertTrue(is_crossover_collaboration_card_playable(state, "p1", lib1.ref))
        self.assertEqual(advance_crossover_collaboration_end_of_turn(state, "p1"), 2)
        self.assertFalse(is_crossover_collaboration_card_playable(state, "p1", lib1.ref))

    def test_crossover_collaboration_without_teamwork_and_opponent_turn_p2_sb_200(self) -> None:
        state = _make_state(active_player="p2", turn_sequence=4)
        host = _FakeHost(state, self.db)
        spell = _add_card(
            state,
            object_id="30",
            ref="obj:30",
            oracle_id=CROSSOVER_COLLABORATION_ORACLE_ID,
            name=CROSSOVER_COLLABORATION_NAME,
            zone="stack",
            owner="p1",
            type_line="Instant",
            power=None,
            toughness=None,
        )
        lib1 = _add_card(
            state,
            object_id="31",
            ref="obj:31",
            oracle_id="00000000-0000-0000-0000-000000000031",
            name="Lib Card A",
            zone="library",
            owner="p1",
        )
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(CROSSOVER_COLLABORATION_OP)
        prep = handler.prepare(
            {
                "op": CROSSOVER_COLLABORATION_OP,
                "p2_b5_20_version": 1,
                "_actor": "p1",
                "_source_ref": spell.ref,
                "_source_object_id": spell.object_id,
                "teamwork_declaration": TeamworkDeclaration(
                    threshold=2, declared=False, identities=()
                ),
            },
            host,
        )
        for intent in prep.preparation_intents:
            _, details = execute_creation_intent(host, intent)
            self.assertEqual(details["exiled_refs"], [lib1.ref])
            self.assertFalse(details["used_teamwork"])
            self.assertFalse(details["treasure_token_created"])
            self.assertIsNone(details["treasure_token_ref"])

        # Cast on p2's turn: still playable through p2's end step, expires at p1's next end step.
        self.assertEqual(advance_crossover_collaboration_end_of_turn(state, "p2"), 0)
        self.assertTrue(is_crossover_collaboration_card_playable(state, "p1", lib1.ref))
        self.assertEqual(advance_crossover_collaboration_end_of_turn(state, "p1"), 1)
        self.assertFalse(is_crossover_collaboration_card_playable(state, "p1", lib1.ref))

        riders = state.players["p1"].stats[CROSSOVER_COLLABORATION_STATS_KEY]
        self.assertEqual(len(riders), 1)
        self.assertFalse(riders[0]["active"])


if __name__ == "__main__":
    unittest.main()
