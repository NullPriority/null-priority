"""Unit tests for P2 Stage B batch ``p2-sb-206`` (``p2-b5-26``).

Cards covered:
1. Bob, Reluctant HYDRA Agent (``9caa490e-dc28-4069-9ffb-4b1afd8fdd54``)
2. Call Damage Control (``49a32f34-01a9-4f25-bf38-b4d46ca67b2d``)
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
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_damage_removal_06_runtime import (
    BOB_NAME,
    BOB_OP,
    BOB_ORACLE_ID,
    CALL_DAMAGE_CONTROL_MODE_ARTIFACT,
    CALL_DAMAGE_CONTROL_MODE_CREATURE,
    CALL_DAMAGE_CONTROL_MODE_ENCHANTMENT,
    CALL_DAMAGE_CONTROL_MODE_LAND,
    CALL_DAMAGE_CONTROL_NAME,
    CALL_DAMAGE_CONTROL_OP,
    CALL_DAMAGE_CONTROL_ORACLE_ID,
    CALL_DAMAGE_CONTROL_RETURN_OP,
    P2_B5_26_INTENT_TYPES,
    P2_B5_26_OPS,
    BobReluctantHydraAgentIntent,
    CallDamageControlReturnIntent,
    bind_p2_b5_26_effect,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_26.json"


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


def _make_state(*seats: str, active: str | None = None, turn_sequence: int = 1) -> GameState:
    seat_list = list(seats) if seats else ["p1", "p2", "p3"]
    active_seat = active or seat_list[0]
    players = {}
    for seat in seat_list:
        p = PlayerState(seat=seat, name=seat, in_game=True, life=40)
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
        game_id="test-p2-sb-206",
        config=GameConfig(seed=206),
        players=players,
        cards={},
        deck_names={seat: f"{seat}-deck" for seat in seat_list},
        commander_oracle_ids={seat: [] for seat in seat_list},
        turn_order=list(seat_list),
        current_turn=None,
        last_normal_turn_player=None,
        active_player=active_seat,
        priority_player=active_seat,
        phase="main",
        step="precombat_main",
        turn_sequence=turn_sequence,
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
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations={"type_line": type_line} if type_line else {},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    zone_owner = owner if zone in ("hand", "graveyard", "library", "exile") else ctrl
    state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2Sb206(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_206(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = spec["handlers"]
        self.assertEqual(len(handlers), 2)

        for handler in handlers:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        bob_rec = self.card_db.lookup(BOB_NAME)
        cdc_rec = self.card_db.lookup(CALL_DAMAGE_CONTROL_NAME)
        self.assertEqual(bob_rec.oracle_id, BOB_ORACLE_ID)
        self.assertEqual(cdc_rec.oracle_id, CALL_DAMAGE_CONTROL_ORACLE_ID)

        registry = default_semantic_choice_registry()
        for op in P2_B5_26_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B5_26_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_bob_attacks_alone_bounces_and_drains_opponents_p2_sb_206(self) -> None:
        state = _make_state("p1", "p2", "p3", active="p1")
        bob = _add_card(
            state,
            object_id="1",
            ref="bob_1",
            oracle_id=BOB_ORACLE_ID,
            printed_name=BOB_NAME,
            zone="battlefield",
            owner="p2",
            controller="p1",
            type_line="Legendary Creature — Human Coward Villain",
        )
        sink = _FakeSink(state, self.card_db)
        item = StackItem(
            ref="stk_bob_1",
            stack_id="10",
            label=BOB_NAME,
            kind="triggered_ability",
            controller="p1",
            source_object_id=bob.object_id,
            card_object_id=None,
            context={"effects": [{"op": BOB_OP, "p2_b5_26_version": 1, "player": "$controller"}]},
        )
        bound = bind_p2_b5_26_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "bob_1")

        handler = default_semantic_choice_registry().handler_for_operation(BOB_OP)
        prep = handler.prepare(bound, sink)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], BobReluctantHydraAgentIntent)

        actor, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["returned"])
        # Returned to owner's (p2's) hand, not controller's (p1's) hand
        self.assertEqual(bob.zone, "hand")
        self.assertEqual(bob.controller, "p2")
        self.assertIn("1", state.players["p2"].zones["hand"])
        self.assertNotIn("1", state.players["p1"].zones.get("battlefield", []))
        # Controller p1 gains 2; opponents p2 and p3 each lose 2
        self.assertEqual(state.players["p1"].life, 42)
        self.assertEqual(state.players["p2"].life, 38)
        self.assertEqual(state.players["p3"].life, 38)
        self.assertEqual(details["life_lost_by"], {"p2": 2, "p3": 2})
        self.assertEqual(details["life_gained"], 2)

    def test_bob_removed_before_resolve_no_drain_p2_sb_206(self) -> None:
        state = _make_state("p1", "p2", "p3", active="p1")
        bob = _add_card(
            state,
            object_id="1",
            ref="bob_1",
            oracle_id=BOB_ORACLE_ID,
            printed_name=BOB_NAME,
            zone="graveyard",
            owner="p1",
            type_line="Legendary Creature — Human Coward Villain",
        )
        sink = _FakeSink(state, self.card_db)
        intent = BobReluctantHydraAgentIntent(
            actor="p1",
            source_ref=bob.ref,
            turn_sequence=state.turn_sequence,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["returned"])
        self.assertEqual(bob.zone, "graveyard")
        self.assertEqual(state.players["p1"].life, 40)
        self.assertEqual(state.players["p2"].life, 40)
        self.assertEqual(state.players["p3"].life, 40)

    def test_call_damage_control_interactive_two_modes_p2_sb_206(self) -> None:
        state = _make_state("p1", "p2", active="p1")
        art = _add_card(
            state,
            object_id="11",
            ref="art_1",
            oracle_id="00000000-0000-0000-0000-000000000011",
            printed_name="Sol Ring",
            zone="graveyard",
            owner="p1",
            type_line="Artifact",
        )
        crea = _add_card(
            state,
            object_id="12",
            ref="crea_1",
            oracle_id="00000000-0000-0000-0000-000000000012",
            printed_name="Grizzly Bears",
            zone="graveyard",
            owner="p1",
            type_line="Creature — Bear",
        )
        _add_card(
            state,
            object_id="13",
            ref="opp_art",
            oracle_id="00000000-0000-0000-0000-000000000013",
            printed_name="Arcane Signet",
            zone="graveyard",
            owner="p2",
            type_line="Artifact",
        )
        sink = _FakeSink(state, self.card_db)
        registry = default_semantic_choice_registry()
        mode_handler = registry.handler_for_operation(CALL_DAMAGE_CONTROL_OP)
        ret_handler = registry.handler_for_operation(CALL_DAMAGE_CONTROL_RETURN_OP)

        effect = {
            "op": CALL_DAMAGE_CONTROL_OP,
            "p2_b5_26_version": 1,
            "_actor": "p1",
            "_source_ref": "cdc_1",
        }
        prep = mode_handler.prepare(effect, sink)
        self.assertIsNotNone(prep.request)
        self.assertTrue(prep.request.choice.optional)
        self.assertEqual(
            tuple(prep.request.choice.legal_values),
            (
                CALL_DAMAGE_CONTROL_MODE_ARTIFACT,
                CALL_DAMAGE_CONTROL_MODE_CREATURE,
                CALL_DAMAGE_CONTROL_MODE_ENCHANTMENT,
                CALL_DAMAGE_CONTROL_MODE_LAND,
            ),
        )

        comp = mode_handler.complete(
            prep.continuation_effect,
            {"modes": [CALL_DAMAGE_CONTROL_MODE_ARTIFACT, CALL_DAMAGE_CONTROL_MODE_CREATURE]},
            sink,
        )
        self.assertEqual(len(comp.prepend_effects), 1)
        followup = comp.prepend_effects[0]
        self.assertEqual(followup["op"], CALL_DAMAGE_CONTROL_RETURN_OP)

        ret_prep = ret_handler.prepare(followup, sink)
        self.assertIsNotNone(ret_prep.request)
        self.assertEqual(tuple(ret_prep.request.choice.legal_refs), ("art_1", "crea_1"))

        ret_comp = ret_handler.complete(
            ret_prep.continuation_effect,
            {"card_refs": ["art_1", "crea_1"]},
            sink,
        )
        self.assertEqual(len(ret_comp.intents), 1)
        _, details = execute_creation_intent(sink, ret_comp.intents[0])
        self.assertEqual(details["returned_refs"], ["art_1", "crea_1"])
        self.assertEqual(art.zone, "hand")
        self.assertEqual(crea.zone, "hand")

    def test_call_damage_control_zero_modes_and_validation_p2_sb_206(self) -> None:
        state = _make_state("p1", "p2", active="p1")
        _add_card(
            state,
            object_id="21",
            ref="ench_1",
            oracle_id="00000000-0000-0000-0000-000000000021",
            printed_name="Rancor",
            zone="graveyard",
            owner="p1",
            type_line="Enchantment — Aura",
        )
        _add_card(
            state,
            object_id="22",
            ref="land_1",
            oracle_id="00000000-0000-0000-0000-000000000022",
            printed_name="Forest",
            zone="graveyard",
            owner="p1",
            type_line="Basic Land — Forest",
        )
        sink = _FakeSink(state, self.card_db)
        mode_handler = default_semantic_choice_registry().handler_for_operation(
            CALL_DAMAGE_CONTROL_OP
        )

        # Zero modes is legal
        prep_zero = mode_handler.prepare(
            {
                "op": CALL_DAMAGE_CONTROL_OP,
                "p2_b5_26_version": 1,
                "_actor": "p1",
                "_source_ref": "cdc_2",
                "modes": [],
            },
            sink,
        )
        self.assertIsNone(prep_zero.request)
        self.assertEqual(prep_zero.auto_continue.prepend_effects, ())

        # Duplicate modes rejected
        with self.assertRaises(SemanticChoiceError):
            mode_handler.complete(
                {
                    "op": CALL_DAMAGE_CONTROL_OP,
                    "p2_b5_26_version": 1,
                    "_actor": "p1",
                    "_source_ref": "cdc_2",
                },
                {"modes": [CALL_DAMAGE_CONTROL_MODE_LAND, CALL_DAMAGE_CONTROL_MODE_LAND]},
                sink,
            )

        # Wrong card type for chosen mode rejected
        with self.assertRaises(SemanticChoiceError):
            mode_handler.prepare(
                {
                    "op": CALL_DAMAGE_CONTROL_OP,
                    "p2_b5_26_version": 1,
                    "_actor": "p1",
                    "_source_ref": "cdc_2",
                    "modes": [CALL_DAMAGE_CONTROL_MODE_ENCHANTMENT],
                    "card_refs": ["land_1"],
                },
                sink,
            )

    def test_call_damage_control_partial_resolution_p2_sb_206(self) -> None:
        state = _make_state("p1", "p2", active="p1")
        ench = _add_card(
            state,
            object_id="31",
            ref="ench_2",
            oracle_id="00000000-0000-0000-0000-000000000031",
            printed_name="Sylvan Library",
            zone="graveyard",
            owner="p1",
            type_line="Enchantment",
        )
        land = _add_card(
            state,
            object_id="32",
            ref="land_2",
            oracle_id="00000000-0000-0000-0000-000000000032",
            printed_name="Forest",
            zone="exile",  # Removed in response
            owner="p1",
            type_line="Basic Land — Forest",
        )
        sink = _FakeSink(state, self.card_db)
        intent = CallDamageControlReturnIntent(
            actor="p1",
            source_ref="cdc_3",
            modes=(CALL_DAMAGE_CONTROL_MODE_ENCHANTMENT, CALL_DAMAGE_CONTROL_MODE_LAND),
            card_refs=("ench_2", "land_2"),
            turn_sequence=state.turn_sequence,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertEqual(details["returned_refs"], ["ench_2"])
        self.assertEqual(details["skipped_refs"], ["land_2"])
        self.assertEqual(ench.zone, "hand")
        self.assertEqual(land.zone, "exile")


if __name__ == "__main__":
    unittest.main()
