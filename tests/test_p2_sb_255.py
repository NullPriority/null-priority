"""Unit tests for P2 Stage B batch ``p2-sb-255`` (``p2-b6-15``).

Cards covered:
1. Caparocti Sunborn (``7f87a770-af47-4345-8dc1-0a1e8bae75c5``)
2. Case of the Crimson Pulse (``955504bc-050a-42a2-b2e4-ab213183b2be``)
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.draw_library_caparocti_case_runtime import (
    CAPAROCTI_DISCOVER_EVENT,
    CAPAROCTI_DISCOVER_OP,
    CAPAROCTI_NAME,
    CAPAROCTI_OPTION_CAST,
    CAPAROCTI_OPTION_DECLINE,
    CAPAROCTI_OPTION_HAND,
    CAPAROCTI_TAP_COST_OP,
    CAPAROCTI_TAP_EVENT,
    CASE_CRIMSON_PULSE_ETB_EVENT,
    CASE_CRIMSON_PULSE_ETB_OP,
    CASE_CRIMSON_PULSE_NAME,
    CASE_CRIMSON_PULSE_SOLVE_OP,
    CASE_CRIMSON_PULSE_SOLVED_EVENT,
    CASE_CRIMSON_PULSE_UPKEEP_EVENT,
    CASE_CRIMSON_PULSE_UPKEEP_OP,
    is_case_solved,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

CAPAROCTI_OID = "7f87a770-af47-4345-8dc1-0a1e8bae75c5"
CASE_OID = "955504bc-050a-42a2-b2e4-ab213183b2be"
WIRE_SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_15.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        rev = len(self.state.events) + 1
        self.state.events.append(
            Event(
                event_id=f"ev-{rev}",
                revision=rev,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.turn_order[0],
                phase="main1",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(seed: int = 17) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    for player in players.values():
        for zone in ("library", "hand", "battlefield", "graveyard", "exile", "command", "stack"):
            player.zones.setdefault(zone, [])
    return GameState(
        game_id="test-p2-sb-255",
        config=GameConfig(seed=seed),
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
    oracle_id: str,
    printed_name: str,
    owner: str,
    zone: str,
    controller: str | None = None,
    tapped: bool = False,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=f"ref-{object_id}",
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=ctrl,
        tapped=tapped,
    )
    state.cards[object_id] = card
    bucket_owner = ctrl if zone == "battlefield" else owner
    state.players[bucket_owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(source_oid: str, controller: str, op: str, label: str) -> StackItem:
    return make_effect_stack_item(
        ref=f"stack-{op}",
        stack_id=f"s-{op}",
        label=label,
        kind="triggered_ability",
        controller=controller,
        source_object_id=source_oid,
        card_object_id=None,
        op=op,
        effect_fields={"player": "$controller"},
    )


class TestP2Sb255(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_registry_and_wire_spec_p2_sb_255(self) -> None:
        for op in (
            CAPAROCTI_TAP_COST_OP,
            CAPAROCTI_DISCOVER_OP,
            CASE_CRIMSON_PULSE_ETB_OP,
            CASE_CRIMSON_PULSE_SOLVE_OP,
            CASE_CRIMSON_PULSE_UPKEEP_OP,
        ):
            self.assertIn(op, self.registry.operations)
            self.assertIsNotNone(self.registry.handler_for_operation(op))

        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            rec = self.db.by_oracle_id(
                CAPAROCTI_OID if handler["card_name"] == CAPAROCTI_NAME else CASE_OID
            )
            for node in handler["nodes"]:
                self.assertIn(node["match"]["exact_material"], rec.oracle_text)

    def test_caparocti_tap_two_discover_cast_and_bottom_p2_sb_255(self) -> None:
        state = _make_state(seed=42)
        sink = _FakeSink(state, self.db)

        caparocti = _add_card(
            state,
            object_id="cap-1",
            oracle_id=CAPAROCTI_OID,
            printed_name=CAPAROCTI_NAME,
            owner="p1",
            zone="battlefield",
            tapped=True,
        )
        art1 = _add_card(
            state,
            object_id="art-1",
            oracle_id="fake-art-1",
            printed_name="Sol Ring Proxy",
            owner="p1",
            zone="battlefield",
            annotations={"type_line": "Artifact", "mana_value": 1},
        )
        cre1 = _add_card(
            state,
            object_id="cre-1",
            oracle_id="fake-cre-1",
            printed_name="Knight Proxy",
            owner="p1",
            zone="battlefield",
            annotations={"type_line": "Creature — Knight", "mana_value": 2},
        )
        # Library bottom-to-top: [deep, miss_big, miss_land, hit_mv2]
        _add_card(
            state,
            object_id="lib-deep",
            oracle_id="fake-deep",
            printed_name="Deep Card",
            owner="p1",
            zone="library",
            annotations={"type_line": "Sorcery", "mana_value": 5},
        )
        miss_big = _add_card(
            state,
            object_id="lib-big",
            oracle_id="fake-big",
            printed_name="Expensive Spell",
            owner="p1",
            zone="library",
            annotations={"type_line": "Sorcery", "mana_value": 4},
        )
        miss_land = _add_card(
            state,
            object_id="lib-land",
            oracle_id="fake-land",
            printed_name="Mountain Proxy",
            owner="p1",
            zone="library",
            annotations={"type_line": "Basic Land — Mountain", "mana_value": 0},
        )
        # Put hit directly under the two misses so discover skips land & MV 4 first!
        state.players["p1"].zones["library"] = ["lib-deep", "lib-hit", "lib-big", "lib-land"]
        hit = _add_card(
            state,
            object_id="lib-hit",
            oracle_id="fake-hit",
            printed_name="Lightning Proxy",
            owner="p1",
            zone="library",
            annotations={"type_line": "Instant", "mana_value": 1},
        )
        # Undo duplicate append from _add_card.
        state.players["p1"].zones["library"] = ["lib-deep", "lib-hit", "lib-big", "lib-land"]

        item = _make_stack_item(caparocti.object_id, "p1", CAPAROCTI_TAP_COST_OP, CAPAROCTI_NAME)
        item, bound = _bind_original_occurrence_result(
            sink, item, {"op": CAPAROCTI_TAP_COST_OP, "player": "$controller"}
        )
        tap_handler = self.registry.handler_for_operation(CAPAROCTI_TAP_COST_OP)
        prep = tap_handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(set(prep.request.choice.legal_refs), {art1.ref, cre1.ref})

        # Invalid single selection rejected
        with self.assertRaises(SemanticChoiceError):
            tap_handler.complete(sink, item, prep.continuation_effect, {"tap_refs": [art1.ref]})

        comp = tap_handler.complete(sink, item, prep.continuation_effect, {"tap_refs": [art1.ref, cre1.ref]})
        self.assertEqual(len(comp.intents), 1)
        execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(art1.tapped)
        self.assertTrue(cre1.tapped)
        self.assertEqual(state.events[-1].code, CAPAROCTI_TAP_EVENT)

        # Follow-up discover step
        self.assertEqual(len(comp.prepend_effects), 1)
        disc_effect = comp.prepend_effects[0]
        self.assertEqual(disc_effect["op"], CAPAROCTI_DISCOVER_OP)
        disc_handler = self.registry.handler_for_operation(CAPAROCTI_DISCOVER_OP)
        disc_prep = disc_handler.prepare(sink, item, disc_effect)
        self.assertIsNotNone(disc_prep.request)
        self.assertEqual(disc_prep.continuation_effect["hit_ref"], hit.ref)
        self.assertEqual(set(disc_prep.continuation_effect["missed_refs"]), {miss_land.ref, miss_big.ref})

        disc_comp = disc_handler.complete(
            sink, item, disc_prep.continuation_effect, {"discover_action": CAPAROCTI_OPTION_CAST}
        )
        execute_creation_intent(sink, disc_comp.intents[0])
        self.assertEqual(hit.zone, "stack")
        self.assertTrue(hit.annotations.get("cast_without_paying_mana_cost"))
        self.assertEqual(miss_land.zone, "library")
        self.assertEqual(miss_big.zone, "library")
        # Both missed cards placed on bottom (before lib-deep)
        self.assertEqual(state.players["p1"].zones["library"][-1], "lib-deep")
        self.assertEqual(state.events[-1].code, CAPAROCTI_DISCOVER_EVENT)

    def test_caparocti_decline_and_discover_to_hand_p2_sb_255(self) -> None:
        state = _make_state(seed=7)
        sink = _FakeSink(state, self.db)
        caparocti = _add_card(
            state,
            object_id="cap-2",
            oracle_id=CAPAROCTI_OID,
            printed_name=CAPAROCTI_NAME,
            owner="p1",
            zone="battlefield",
            tapped=True,
        )
        art1 = _add_card(
            state,
            object_id="art-2a",
            oracle_id="fake-art-2a",
            printed_name="Artifact A",
            owner="p1",
            zone="battlefield",
            annotations={"type_line": "Artifact", "mana_value": 1},
        )
        art2 = _add_card(
            state,
            object_id="art-2b",
            oracle_id="fake-art-2b",
            printed_name="Artifact B",
            owner="p1",
            zone="battlefield",
            annotations={"type_line": "Artifact", "mana_value": 2},
        )
        item = _make_stack_item(caparocti.object_id, "p1", CAPAROCTI_TAP_COST_OP, CAPAROCTI_NAME)
        item, bound = _bind_original_occurrence_result(
            sink, item, {"op": CAPAROCTI_TAP_COST_OP, "player": "$controller"}
        )
        tap_handler = self.registry.handler_for_operation(CAPAROCTI_TAP_COST_OP)
        prep = tap_handler.prepare(sink, item, bound)
        comp = tap_handler.complete(sink, item, prep.continuation_effect, CAPAROCTI_OPTION_DECLINE)
        self.assertEqual(comp.intents, ())
        self.assertEqual(comp.prepend_effects, ())
        self.assertFalse(art1.tapped)
        self.assertFalse(art2.tapped)

        # Direct discover to hand
        hit = _add_card(
            state,
            object_id="lib-hit-2",
            oracle_id="fake-hit-2",
            printed_name="Bear Proxy",
            owner="p1",
            zone="library",
            annotations={"type_line": "Creature — Bear", "mana_value": 2},
        )
        disc_handler = self.registry.handler_for_operation(CAPAROCTI_DISCOVER_OP)
        disc_prep = disc_handler.prepare(
            sink,
            item,
            {"op": CAPAROCTI_DISCOVER_OP, "controller": "p1", "source_ref": caparocti.object_id, "discover_value": 3},
        )
        disc_comp = disc_handler.complete(
            sink, item, disc_prep.continuation_effect, {"discover_action": CAPAROCTI_OPTION_HAND}
        )
        execute_creation_intent(sink, disc_comp.intents[0])
        self.assertEqual(hit.zone, "hand")

    def test_case_crimson_pulse_etb_solve_and_upkeep_p2_sb_255(self) -> None:
        state = _make_state(seed=99)
        sink = _FakeSink(state, self.db)
        case = _add_card(
            state,
            object_id="case-1",
            oracle_id=CASE_OID,
            printed_name=CASE_CRIMSON_PULSE_NAME,
            owner="p1",
            zone="battlefield",
        )
        h1 = _add_card(state, object_id="h1", oracle_id="fh1", printed_name="Card 1", owner="p1", zone="hand")
        _add_card(state, object_id="l1", oracle_id="fl1", printed_name="Lib 1", owner="p1", zone="library")
        _add_card(state, object_id="l2", oracle_id="fl2", printed_name="Lib 2", owner="p1", zone="library")
        _add_card(state, object_id="l3", oracle_id="fl3", printed_name="Lib 3", owner="p1", zone="library")
        _add_card(state, object_id="l4", oracle_id="fl4", printed_name="Lib 4", owner="p1", zone="library")

        # 1. ETB: discard h1, draw l4 & l3
        etb_item = _make_stack_item(case.object_id, "p1", CASE_CRIMSON_PULSE_ETB_OP, CASE_CRIMSON_PULSE_NAME)
        etb_item, etb_bound = _bind_original_occurrence_result(
            sink, etb_item, {"op": CASE_CRIMSON_PULSE_ETB_OP, "player": "$controller"}
        )
        etb_handler = self.registry.handler_for_operation(CASE_CRIMSON_PULSE_ETB_OP)
        etb_prep = etb_handler.prepare(sink, etb_item, etb_bound)
        self.assertEqual(etb_prep.request.choice.legal_refs, (h1.ref,))
        etb_comp = etb_handler.complete(sink, etb_item, etb_prep.continuation_effect, {"discard_ref": h1.ref})
        execute_creation_intent(sink, etb_comp.intents[0])
        self.assertEqual(h1.zone, "graveyard")
        self.assertEqual(len(state.players["p1"].zones["hand"]), 2)
        self.assertEqual(state.events[-1].code, CASE_CRIMSON_PULSE_ETB_EVENT)

        # 2. Solve check with non-empty hand -> does NOT solve
        solve_item = _make_stack_item(case.object_id, "p1", CASE_CRIMSON_PULSE_SOLVE_OP, CASE_CRIMSON_PULSE_NAME)
        solve_item, solve_bound = _bind_original_occurrence_result(
            sink, solve_item, {"op": CASE_CRIMSON_PULSE_SOLVE_OP, "player": "$controller"}
        )
        solve_handler = self.registry.handler_for_operation(CASE_CRIMSON_PULSE_SOLVE_OP)
        s_prep = solve_handler.prepare(sink, solve_item, solve_bound)
        s_comp = solve_handler.complete(sink, solve_item, s_prep.continuation_effect)
        execute_creation_intent(sink, s_comp.intents[0])
        self.assertFalse(is_case_solved(sink, case))

        # Upkeep while unsolved -> no-op
        upkeep_item = _make_stack_item(case.object_id, "p1", CASE_CRIMSON_PULSE_UPKEEP_OP, CASE_CRIMSON_PULSE_NAME)
        upkeep_item, upkeep_bound = _bind_original_occurrence_result(
            sink, upkeep_item, {"op": CASE_CRIMSON_PULSE_UPKEEP_OP, "player": "$controller"}
        )
        upkeep_handler = self.registry.handler_for_operation(CASE_CRIMSON_PULSE_UPKEEP_OP)
        u_prep = upkeep_handler.prepare(sink, upkeep_item, upkeep_bound)
        self.assertEqual(u_prep.auto_continue.reason, "case_not_solved")
        u_comp = upkeep_handler.complete(sink, upkeep_item, u_prep.continuation_effect)
        execute_creation_intent(sink, u_comp.intents[0])
        self.assertEqual(len(state.players["p1"].zones["hand"]), 2)

        # 3. Empty hand and solve
        for oid in list(state.players["p1"].zones["hand"]):
            state.players["p1"].zones["hand"].remove(oid)
            state.cards[oid].zone = "graveyard"
            state.players["p1"].zones["graveyard"].append(oid)
        s_comp2 = solve_handler.complete(sink, solve_item, s_prep.continuation_effect)
        execute_creation_intent(sink, s_comp2.intents[0])
        self.assertTrue(is_case_solved(sink, case))
        self.assertEqual(state.events[-1].code, CASE_CRIMSON_PULSE_SOLVED_EVENT)

        # Put one card in hand to verify solved upkeep discards hand and draws 2
        extra = _add_card(state, object_id="hx", oracle_id="fhx", printed_name="Extra", owner="p1", zone="hand")
        u_prep2 = upkeep_handler.prepare(sink, upkeep_item, upkeep_bound)
        self.assertEqual(u_prep2.auto_continue.reason, "case_upkeep_no_choice")
        u_comp2 = upkeep_handler.complete(sink, upkeep_item, u_prep2.continuation_effect)
        execute_creation_intent(sink, u_comp2.intents[0])
        self.assertEqual(extra.zone, "graveyard")
        self.assertEqual(len(state.players["p1"].zones["hand"]), 2)
        self.assertEqual(state.events[-1].code, CASE_CRIMSON_PULSE_UPKEEP_EVENT)


if __name__ == "__main__":
    unittest.main()
