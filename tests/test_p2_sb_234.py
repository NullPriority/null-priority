"""Stage B tests for P2 Batch 5 ``p2-sb-234`` (``p2-b5-54``):
Crashing Wave and Fatal Fissure.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_mana_casting_06_runtime import (
    CRASHING_WAVE_OP,
    CRASHING_WAVE_ORACLE_ID,
    CRASHING_WAVE_STATS_KEY,
    CRASHING_WAVE_STUN_OP,
    CRASHING_WAVE_WATERBEND_OP,
    FATAL_FISSURE_DELAYED_STATS_KEY,
    FATAL_FISSURE_EARTHBEND_OP,
    FATAL_FISSURE_EARTHBEND_RETURN_STATS_KEY,
    FATAL_FISSURE_OP,
    FATAL_FISSURE_ORACLE_ID,
    P2_B5_54_INTENT_TYPES,
    CrashingWaveStunIntent,
    CrashingWaveTapIntent,
    CrashingWaveWaterbendIntent,
    FatalFissureEarthbendIntent,
    FatalFissureIntent,
    return_earthbent_land_if_departed,
    trigger_fatal_fissure_if_died,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_card(
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    owner: str,
    *,
    zone: str = "battlefield",
    controller: str | None = None,
    tapped: bool = False,
    annotations: dict | None = None,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=controller or owner,
        tapped=tapped,
    )


def _make_state(cards: dict[str, CardInstance], *, turn_sequence: int = 3) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    state = GameState(
        game_id="test_p2_sb_234",
        config=GameConfig(seed=42),
        players=players,
        turn_order=["p1", "p2"],
        cards=cards,
        deck_names={"p1": "Deck1", "p2": "Deck2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = "p1"
    state.phase = "main"
    state.step = "main1"
    state.turn_sequence = turn_sequence
    for card in cards.values():
        seat = card.controller if card.zone == "battlefield" else card.owner
        state.players[seat].zones.setdefault(card.zone, []).append(card.object_id)
    return state


class TestP2Sb234(unittest.TestCase):
    def test_wire_spec_and_registrations_p2_sb_234(self) -> None:
        spec_path = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_54.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertNotIn("(", node["match"]["exact_material"])
                self.assertTrue(node["lowerable"])

        registry = default_semantic_choice_registry()
        for op in (
            CRASHING_WAVE_WATERBEND_OP,
            CRASHING_WAVE_OP,
            CRASHING_WAVE_STUN_OP,
            FATAL_FISSURE_OP,
            FATAL_FISSURE_EARTHBEND_OP,
        ):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B5_54_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_crashing_wave_waterbend_and_tap_and_stun_p2_sb_234(self) -> None:
        cards = {
            "1": _make_card("1", "cw_ref", CRASHING_WAVE_ORACLE_ID, "Crashing Wave", "p1", zone="stack"),
            "2": _make_card(
                "2", "p1_art", "00000000-0000-0000-0000-000000000001", "Sol Ring", "p1",
                annotations={"type_line": "Artifact"},
            ),
            "3": _make_card(
                "3", "p1_cre", "00000000-0000-0000-0000-000000000002", "Merfolk", "p1",
                annotations={"type_line": "Creature — Merfolk"},
            ),
            "4": _make_card(
                "4", "p2_c1", "00000000-0000-0000-0000-000000000003", "Bear", "p2",
                annotations={"type_line": "Creature — Bear"},
            ),
            "5": _make_card(
                "5", "p2_c2", "00000000-0000-0000-0000-000000000004", "Wolf", "p2",
                annotations={"type_line": "Creature — Wolf"},
            ),
            "6": _make_card(
                "6", "p2_c3", "00000000-0000-0000-0000-000000000005", "Elk", "p2",
                annotations={"type_line": "Creature — Elk"},
            ),
        }
        state = _make_state(cards, turn_sequence=4)
        sink = SimpleNamespace(state=state, card_db=None)
        registry = default_semantic_choice_registry()

        # 1. Waterbend {3}: tap p1_art and p1_cre, pay 1 generic mana
        wb_handler = registry.handler_for_operation(CRASHING_WAVE_WATERBEND_OP)
        wb_effect = {
            "op": CRASHING_WAVE_WATERBEND_OP,
            "p2_b5_54_version": 1,
            "_actor": "p1",
            "_source_ref": "cw_ref",
            "x_value": 3,
        }
        prep = wb_handler.prepare(wb_effect, sink)
        self.assertIsNotNone(prep.request)
        comp = wb_handler.complete(prep.continuation_effect, {"tapped_refs": ["p1_art", "p1_cre"]}, sink)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], CrashingWaveWaterbendIntent)
        _, wb_res = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(cards["2"].tapped)
        self.assertTrue(cards["3"].tapped)
        self.assertEqual(wb_res["mana_paid"], 1)
        self.assertEqual(state.players["p1"].stats[CRASHING_WAVE_STATS_KEY]["cw_ref"]["x_value"], 3)

        # 2. Resolution: tap up to X=3 creatures (pick p2_c1 and p2_c2)
        tap_handler = registry.handler_for_operation(CRASHING_WAVE_OP)
        tap_effect = {
            "op": CRASHING_WAVE_OP,
            "p2_b5_54_version": 1,
            "_actor": "p1",
            "_source_ref": "cw_ref",
        }
        tap_prep = tap_handler.prepare(tap_effect, sink)
        self.assertIsNotNone(tap_prep.request)
        self.assertEqual(tap_prep.continuation_effect["x_value"], 3)
        tap_comp = tap_handler.complete(tap_prep.continuation_effect, {"target_refs": ["p2_c1", "p2_c2"]}, sink)
        self.assertIsInstance(tap_comp.intents[0], CrashingWaveTapIntent)
        execute_creation_intent(sink, tap_comp.intents[0])
        self.assertTrue(cards["4"].tapped)
        self.assertTrue(cards["5"].tapped)
        self.assertFalse(cards["6"].tapped)

        # 3. Followup: distribute 3 stun counters among tapped opponent creatures
        self.assertEqual(len(tap_comp.prepend_effects), 1)
        stun_effect = tap_comp.prepend_effects[0]
        self.assertEqual(stun_effect["op"], CRASHING_WAVE_STUN_OP)
        stun_handler = registry.handler_for_operation(CRASHING_WAVE_STUN_OP)
        stun_prep = stun_handler.prepare(stun_effect, sink)
        self.assertIsNotNone(stun_prep.request)
        self.assertEqual(tuple(stun_prep.request.public_context["legal_refs"]), ("p2_c1", "p2_c2"))

        # Reject wrong total or untapped creature
        with self.assertRaises(SemanticChoiceError):
            stun_handler.complete(stun_prep.continuation_effect, {"stun_distribution": {"p2_c1": 2}}, sink)
        with self.assertRaises(SemanticChoiceError):
            stun_handler.complete(stun_prep.continuation_effect, {"stun_distribution": {"p2_c3": 3}}, sink)

        stun_comp = stun_handler.complete(
            stun_prep.continuation_effect,
            {"stun_distribution": {"p2_c1": 2, "p2_c2": 1}},
            sink,
        )
        self.assertIsInstance(stun_comp.intents[0], CrashingWaveStunIntent)
        _, stun_res = execute_creation_intent(sink, stun_comp.intents[0])
        self.assertEqual(cards["4"].counters["stun"], 2)
        self.assertEqual(cards["5"].counters["stun"], 1)
        self.assertEqual(stun_res["total_stun_counters"], 3)

    def test_crashing_wave_no_tapped_opponent_creatures_p2_sb_234(self) -> None:
        cards = {
            "1": _make_card("1", "cw_ref", CRASHING_WAVE_ORACLE_ID, "Crashing Wave", "p1", zone="stack"),
            "2": _make_card(
                "2", "p1_cre", "00000000-0000-0000-0000-000000000002", "Merfolk", "p1",
                tapped=True, annotations={"type_line": "Creature — Merfolk"},
            ),
        }
        state = _make_state(cards)
        sink = SimpleNamespace(state=state, card_db=None)
        registry = default_semantic_choice_registry()
        stun_handler = registry.handler_for_operation(CRASHING_WAVE_STUN_OP)
        prep = stun_handler.prepare(
            {"op": CRASHING_WAVE_STUN_OP, "p2_b5_54_version": 1, "_actor": "p1", "_source_ref": "cw_ref"},
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        _, res = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(res["total_stun_counters"], 0)

    def test_crashing_wave_stack_binding_p2_sb_234(self) -> None:
        cards = {
            "1": _make_card("1", "cw_ref", CRASHING_WAVE_ORACLE_ID, "Crashing Wave", "p1", zone="stack"),
        }
        state = _make_state(cards)
        host = SimpleNamespace(state=state, card_db=None)
        item = StackItem(
            ref="stk_1",
            stack_id="10",
            label="Crashing Wave",
            kind="spell",
            controller="p1",
            source_object_id="1",
            context={"effects": [], "x_value": 2},
        )
        bound_item, bound = _bind_original_occurrence_result(
            host,
            item,
            {"op": CRASHING_WAVE_OP, "p2_b5_54_version": 1, "player": "$controller"},
        )
        self.assertIs(bound_item, item)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "cw_ref")
        self.assertEqual(bound["x_value"], 2)

    def test_fatal_fissure_delayed_trigger_and_earthbend_return_p2_sb_234(self) -> None:
        cards = {
            "1": _make_card("1", "ff_ref", FATAL_FISSURE_ORACLE_ID, "Fatal Fissure", "p1", zone="stack"),
            "2": _make_card(
                "2", "p2_cre", "00000000-0000-0000-0000-000000000010", "Bear", "p2",
                annotations={"type_line": "Creature — Bear"},
            ),
            "3": _make_card(
                "3", "p1_land", "00000000-0000-0000-0000-000000000011", "Swamp", "p1",
                annotations={"type_line": "Basic Land — Swamp"},
            ),
        }
        state = _make_state(cards, turn_sequence=5)
        sink = SimpleNamespace(state=state, card_db=None)
        registry = default_semantic_choice_registry()

        ff_handler = registry.handler_for_operation(FATAL_FISSURE_OP)
        prep = ff_handler.prepare(
            {
                "op": FATAL_FISSURE_OP,
                "p2_b5_54_version": 1,
                "_actor": "p1",
                "_source_ref": "ff_ref",
                "earthbend_amount": 4,
            },
            sink,
        )
        self.assertIsNotNone(prep.request)
        comp = ff_handler.complete(prep.continuation_effect, {"target_ref": "p2_cre"}, sink)
        self.assertIsInstance(comp.intents[0], FatalFissureIntent)
        _, reg_res = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(reg_res["delayed_trigger_registered"])
        self.assertEqual(len(state.players["p1"].stats[FATAL_FISSURE_DELAYED_STATS_KEY]), 1)

        # Does not trigger on a different turn
        self.assertEqual(trigger_fatal_fissure_if_died(sink, "p1", "p2_cre", turn_sequence=6), [])

        # Triggers when that creature dies this turn (and only once)
        followups = trigger_fatal_fissure_if_died(sink, "p1", "p2_cre", turn_sequence=5)
        self.assertEqual(len(followups), 1)
        self.assertEqual(trigger_fatal_fissure_if_died(sink, "p1", "p2_cre", turn_sequence=5), [])

        eb_handler = registry.handler_for_operation(FATAL_FISSURE_EARTHBEND_OP)
        eb_prep = eb_handler.prepare(followups[0], sink)
        self.assertIsNotNone(eb_prep.request)
        self.assertEqual(tuple(eb_prep.request.public_context["legal_refs"]), ("p1_land",))
        eb_comp = eb_handler.complete(eb_prep.continuation_effect, {"land_ref": "p1_land"}, sink)
        self.assertIsInstance(eb_comp.intents[0], FatalFissureEarthbendIntent)
        _, eb_res = execute_creation_intent(sink, eb_comp.intents[0])
        self.assertTrue(eb_res["applied"])
        land = cards["3"]
        self.assertTrue(land.annotations["earthbent"])
        self.assertTrue(land.annotations["is_creature"])
        self.assertTrue(land.annotations["is_land"])
        self.assertEqual(land.annotations["base_power"], 0)
        self.assertEqual(land.annotations["base_toughness"], 0)
        self.assertIn("Haste", land.annotations["keywords"])
        self.assertEqual(land.counters["+1/+1"], 4)
        self.assertEqual(len(state.players["p1"].stats[FATAL_FISSURE_EARTHBEND_RETURN_STATS_KEY]), 1)

        # When the earthbent land dies or is exiled, return it to battlefield tapped
        land.zone = "graveyard"
        state.players["p1"].zones["battlefield"].remove("3")
        state.players["p1"].zones.setdefault("graveyard", []).append("3")
        returned = return_earthbent_land_if_departed(sink, "p1", "p1_land")
        self.assertTrue(returned)
        self.assertEqual(land.zone, "battlefield")
        self.assertTrue(land.tapped)
        # Consumed rider does not trigger twice
        land.zone = "exile"
        self.assertFalse(return_earthbent_land_if_departed(sink, "p1", "p1_land"))


if __name__ == "__main__":
    unittest.main()
