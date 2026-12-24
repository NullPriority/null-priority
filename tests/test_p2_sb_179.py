"""Stage B tests for P2 Batch 4 ``p2-sb-179`` (``p2-b4-59``).

Cards covered:
1. Nemesis Trap (``1c6f95fd-f8d0-4d22-aa21-29e5c70b2f85``)
2. Pollen Lullaby (``1f64d70d-ea38-4419-be91-8b68aab3401e``)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.model import CardInstance, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.static_control_09_choices import (
    NemesisTrapAltCostChoiceHandler,
    NemesisTrapDelayedExileChoiceHandler,
    NemesisTrapResolveChoiceHandler,
    PollenLullabyChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.static_control_nemesis_pollen_runtime import (
    NEMESIS_TRAP_ALT_COST,
    NEMESIS_TRAP_ALT_COST_EVENT,
    NEMESIS_TRAP_ALT_COST_OP,
    NEMESIS_TRAP_ANNOTATION,
    NEMESIS_TRAP_DELAYED_EXILE_OP,
    NEMESIS_TRAP_DELAYED_STATS_KEY,
    NEMESIS_TRAP_FIZZLED_EVENT,
    NEMESIS_TRAP_NAME,
    NEMESIS_TRAP_ORACLE_ID,
    NEMESIS_TRAP_RESOLVE_OP,
    NEMESIS_TRAP_RESOLVED_EVENT,
    NEMESIS_TRAP_TOKEN_EXILED_EVENT,
    NEMESIS_TRAP_TOKEN_EXILE_SKIPPED_EVENT,
    POLLEN_LULLABY_NAME,
    POLLEN_LULLABY_OP,
    POLLEN_LULLABY_ORACLE_ID,
    POLLEN_LULLABY_RESOLVED_EVENT,
    POLLEN_LULLABY_SHIELD_STATS_KEY,
    POLLEN_LULLABY_UNTAP_STATS_KEY,
    NemesisTrapAltCostIntent,
    NemesisTrapDelayedExileIntent,
    NemesisTrapResolveIntent,
    P2_B4_59_INTENT_TYPES,
    PollenLullabyIntent,
    bind_p2_b4_59_effect,
    consume_pollen_lullaby_untap_lock,
    legal_targets_for_nemesis_trap,
    nemesis_trap_can_use_alt_cost,
    pollen_lullaby_prevents_combat_damage,
    pollen_lullaby_prevents_untap,
)


def _make_card(
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    *,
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
    )


def _make_sink(
    cards: list[CardInstance],
    active_seat: str = "p1",
    *,
    turn_sequence: int = 1,
    libraries: dict[str, list[str]] | None = None,
) -> SimpleNamespace:
    players = {
        "p1": PlayerState(seat="p1", name="P1", in_game=True, life=40, stats={}),
        "p2": PlayerState(seat="p2", name="P2", in_game=True, life=40, stats={}),
    }
    if libraries:
        for seat, oids in libraries.items():
            if seat in players:
                zones = getattr(players[seat], "zones", None)
                if isinstance(zones, dict):
                    zones["library"] = list(oids)
                else:
                    players[seat].zones = {"library": list(oids)}
    state = SimpleNamespace(
        cards={card.object_id: card for card in cards},
        players=players,
        events=[],
        annotations=[],
        turn_order=("p1", "p2"),
        turn_number=turn_sequence,
        turn_sequence=turn_sequence,
        active_seat=active_seat,
    )

    def move_card(
        object_id: str,
        dest: str,
        *,
        controller: str | None = None,
        reason: str = "",
    ) -> None:
        card = state.cards[object_id]
        card.zone = dest
        if controller is not None:
            card.controller = controller

    def emit_event(kind: str, payload: dict) -> None:
        state.events.append({"kind": kind, "payload": payload})

    return SimpleNamespace(
        state=state,
        actor=active_seat,
        move_card=move_card,
        emit_event=emit_event,
    )


class TestP2Sb179(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_179(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_59.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        handlers = data["handlers"]
        self.assertEqual(len(handlers), 2)
        for h in handlers:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)
        by_name = {h["card_name"]: h for h in handlers}
        self.assertEqual(by_name[NEMESIS_TRAP_NAME]["expected_node_count"], 2)
        self.assertEqual(by_name[POLLEN_LULLABY_NAME]["expected_node_count"], 1)
        # Ensure reminder text was stripped from Pollen Lullaby exact_material
        pl_material = by_name[POLLEN_LULLABY_NAME]["nodes"][0]["match"]["exact_material"]
        self.assertNotIn("(", pl_material)
        self.assertNotIn(")", pl_material)

        registry = default_semantic_choice_registry()
        self.assertIsInstance(
            registry.handler_for_operation(NEMESIS_TRAP_ALT_COST_OP),
            NemesisTrapAltCostChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(NEMESIS_TRAP_RESOLVE_OP),
            NemesisTrapResolveChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(NEMESIS_TRAP_DELAYED_EXILE_OP),
            NemesisTrapDelayedExileChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(POLLEN_LULLABY_OP),
            PollenLullabyChoiceHandler,
        )
        for intent_type in P2_B4_59_INTENT_TYPES:
            self.assertIn(intent_type, CREATION_INTENT_TYPES)

    def test_nemesis_trap_alt_cost_white_attacker_p2_sb_179(self) -> None:
        white_attacker = _make_card(
            "w1",
            "ref_w1",
            "00000000-0000-0000-0000-000000000001",
            "Serra Angel",
            "battlefield",
            "p2",
            annotations={
                "type_line": "Creature — Angel",
                "colors": ["W"],
                "power": "4",
                "toughness": "4",
                "attacking": True,
            },
        )
        red_attacker = _make_card(
            "r1",
            "ref_r1",
            "00000000-0000-0000-0000-000000000002",
            "Goblin Piker",
            "battlefield",
            "p2",
            annotations={
                "type_line": "Creature — Goblin Warrior",
                "colors": ["R"],
                "power": "2",
                "toughness": "1",
                "attacking": True,
            },
        )
        white_non_attacker = _make_card(
            "w2",
            "ref_w2",
            "00000000-0000-0000-0000-000000000003",
            "Savannah Lions",
            "battlefield",
            "p2",
            annotations={
                "type_line": "Creature — Cat",
                "colors": ["W"],
                "power": "2",
                "toughness": "1",
                "attacking": False,
            },
        )
        trap = _make_card("nt1", "ref_nt1", NEMESIS_TRAP_ORACLE_ID, NEMESIS_TRAP_NAME, "stack", "p1")

        # Only red attacking + white not attacking -> NOT eligible
        sink_no = _make_sink([red_attacker, white_non_attacker, trap], active_seat="p2")
        self.assertFalse(nemesis_trap_can_use_alt_cost(sink_no))
        res_no = execute_creation_intent(
            sink_no,
            NemesisTrapAltCostIntent(
                controller="p1",
                source_ref="ref_nt1",
                source_object_id="nt1",
            ),
        )
        self.assertFalse(res_no["eligible"])
        self.assertIsNone(res_no["alternative_cost"])
        self.assertEqual(sink_no.state.events[-1]["kind"], NEMESIS_TRAP_ALT_COST_EVENT)

        # White creature attacking -> eligible for {B}{B}
        sink_yes = _make_sink([white_attacker, red_attacker, trap], active_seat="p2")
        self.assertTrue(nemesis_trap_can_use_alt_cost(sink_yes))
        res_yes = execute_creation_intent(
            sink_yes,
            NemesisTrapAltCostIntent(
                controller="p1",
                source_ref="ref_nt1",
                source_object_id="nt1",
            ),
        )
        self.assertTrue(res_yes["eligible"])
        self.assertEqual(res_yes["alternative_cost"], NEMESIS_TRAP_ALT_COST)

    def test_nemesis_trap_exile_token_copy_and_delayed_exile_p2_sb_179(self) -> None:
        attacker = _make_card(
            "a1",
            "ref_a1",
            "00000000-0000-0000-0000-000000000010",
            "Baneslayer Angel",
            "battlefield",
            "p2",
            annotations={
                "type_line": "Creature — Angel",
                "colors": ["W"],
                "mana_cost": "{3}{W}{W}",
                "power": "5",
                "toughness": "5",
                "keywords": ["Flying", "First strike", "Lifelink"],
                "attacking": True,
            },
        )
        hexproof_attacker = _make_card(
            "h1",
            "ref_h1",
            "00000000-0000-0000-0000-000000000011",
            "Invisible Stalker",
            "battlefield",
            "p2",
            annotations={
                "type_line": "Creature — Human Rogue",
                "colors": ["U"],
                "power": "1",
                "toughness": "1",
                "keywords": ["Hexproof"],
                "attacking": True,
            },
        )
        trap = _make_card("nt1", "ref_nt1", NEMESIS_TRAP_ORACLE_ID, NEMESIS_TRAP_NAME, "stack", "p1")
        sink = _make_sink([attacker, hexproof_attacker, trap], active_seat="p1")

        # Hexproof opponent attacker excluded from legal targets
        legal = legal_targets_for_nemesis_trap(sink, "p1")
        self.assertEqual(legal, ("ref_a1",))

        handler = NemesisTrapResolveChoiceHandler()
        item = StackItem(
            ref="stack_nt1",
            stack_id="1",
            label=NEMESIS_TRAP_NAME,
            kind="spell",
            controller="p1",
            source_object_id="nt1",
            context={"effects": [{"op": NEMESIS_TRAP_RESOLVE_OP, "p2_b4_59_version": 1, "player": "$controller"}]},
        )
        bound = bind_p2_b4_59_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("ref_a1",))

        comp = handler.complete(prep.continuation_effect, {"target_ref": "ref_a1"}, sink)
        self.assertEqual(len(comp.intents), 1)
        res = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(res["status"], "resolved")
        self.assertTrue(res["exiled"])
        self.assertTrue(res["token_created"])
        self.assertEqual(attacker.zone, "exile")
        self.assertEqual(sink.state.events[-1]["kind"], NEMESIS_TRAP_RESOLVED_EVENT)

        token_oid = res["token_object_id"]
        token_ref = res["token_ref"]
        token = sink.state.cards[token_oid]
        self.assertEqual(token.zone, "battlefield")
        self.assertEqual(token.controller, "p1")
        self.assertEqual(token.owner, "p1")
        self.assertTrue(token.annotations["is_token"])
        self.assertFalse(token.annotations["attacking"])
        self.assertEqual(token.annotations["copied_characteristics"]["name"], "Baneslayer Angel")
        self.assertEqual(token.annotations["copied_characteristics"]["power"], "5")
        self.assertEqual(token.annotations["copied_characteristics"]["toughness"], "5")
        self.assertIn(NEMESIS_TRAP_ANNOTATION, token.annotations)

        # Delayed exile trigger registered on controller's stats
        delayed = sink.state.players["p1"].stats[NEMESIS_TRAP_DELAYED_STATS_KEY]
        self.assertEqual(len(delayed), 1)
        self.assertEqual(delayed[0]["token_object_id"], token_oid)
        self.assertFalse(delayed[0]["resolved"])

        # Delayed exile resolves at next end step
        delayed_handler = NemesisTrapDelayedExileChoiceHandler()
        d_prep = delayed_handler.prepare(
            {
                "op": NEMESIS_TRAP_DELAYED_EXILE_OP,
                "p2_b4_59_version": 1,
                "_actor": "p1",
                "_source_object_id": "nt1",
                "token_object_id": token_oid,
                "token_ref": token_ref,
            },
            sink,
        )
        self.assertIsNone(d_prep.request)
        d_res = execute_creation_intent(sink, d_prep.preparation_intents[0])
        self.assertEqual(d_res["status"], "exiled")
        self.assertTrue(d_res["exiled"])
        self.assertEqual(token.zone, "exile")
        self.assertTrue(delayed[0]["resolved"])
        self.assertEqual(sink.state.events[-1]["kind"], NEMESIS_TRAP_TOKEN_EXILED_EVENT)

        # Firing the same delayed trigger a second time is a no-op (CR 603.7b)
        d_res2 = execute_creation_intent(sink, d_prep.preparation_intents[0])
        self.assertEqual(d_res2["status"], "skipped")
        self.assertFalse(d_res2["exiled"])
        self.assertEqual(sink.state.events[-1]["kind"], NEMESIS_TRAP_TOKEN_EXILE_SKIPPED_EVENT)

    def test_nemesis_trap_fizzles_when_target_no_longer_attacking_p2_sb_179(self) -> None:
        creature = _make_card(
            "c1",
            "ref_c1",
            "00000000-0000-0000-0000-000000000020",
            "Grizzly Bears",
            "battlefield",
            "p2",
            annotations={"type_line": "Creature — Bear", "colors": ["G"], "power": "2", "toughness": "2", "attacking": False},
        )
        trap = _make_card("nt1", "ref_nt1", NEMESIS_TRAP_ORACLE_ID, NEMESIS_TRAP_NAME, "stack", "p1")
        sink = _make_sink([creature, trap], active_seat="p1")
        res = execute_creation_intent(
            sink,
            NemesisTrapResolveIntent(
                controller="p1",
                source_ref="ref_nt1",
                source_object_id="nt1",
                target_ref="ref_c1",
                target_object_id="c1",
            ),
        )
        self.assertEqual(res["status"], "fizzled")
        self.assertFalse(res["exiled"])
        self.assertFalse(res["token_created"])
        self.assertEqual(creature.zone, "battlefield")
        self.assertEqual(sink.state.events[-1]["kind"], NEMESIS_TRAP_FIZZLED_EVENT)

    def test_pollen_lullaby_win_clash_locks_creatures_only_p2_sb_179(self) -> None:
        p1_top = _make_card(
            "lib_p1_1", "ref_lib_p1_1", "00000000-0000-0000-0000-000000000030",
            "Sun Titan", "library", "p1", annotations={"mana_value": 6},
        )
        p1_next = _make_card(
            "lib_p1_2", "ref_lib_p1_2", "00000000-0000-0000-0000-000000000031",
            "Plains", "library", "p1", annotations={"mana_value": 0},
        )
        p2_top = _make_card(
            "lib_p2_1", "ref_lib_p2_1", "00000000-0000-0000-0000-000000000032",
            "Shock", "library", "p2", annotations={"mana_value": 1},
        )
        p2_creature = _make_card(
            "p2_c1", "ref_p2_c1", "00000000-0000-0000-0000-000000000033",
            "Hill Giant", "battlefield", "p2", annotations={"type_line": "Creature — Giant"},
        )
        p2_land = _make_card(
            "p2_l1", "ref_p2_l1", "00000000-0000-0000-0000-000000000034",
            "Mountain", "battlefield", "p2", annotations={"type_line": "Basic Land — Mountain"},
        )
        spell = _make_card("pl1", "ref_pl1", POLLEN_LULLABY_ORACLE_ID, POLLEN_LULLABY_NAME, "stack", "p1")
        sink = _make_sink(
            [p1_top, p1_next, p2_top, p2_creature, p2_land, spell],
            active_seat="p1",
            turn_sequence=3,
            libraries={"p1": ["lib_p1_1", "lib_p1_2"], "p2": ["lib_p2_1"]},
        )

        handler = PollenLullabyChoiceHandler()
        prep = handler.prepare(
            {
                "op": POLLEN_LULLABY_OP,
                "p2_b4_59_version": 1,
                "_actor": "p1",
                "_source_object_id": "pl1",
                "_source_ref": "ref_pl1",
                "opponent_seat": "p2",
                "controller_placement": "bottom",
                "opponent_placement": "top",
            },
            sink,
        )
        self.assertIsNone(prep.request)
        res = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(res["status"], "resolved")
        self.assertTrue(res["combat_damage_prevented"])
        self.assertTrue(res["controller_won"])
        self.assertEqual(res["winner"], "p1")
        self.assertEqual(sink.state.events[-1]["kind"], POLLEN_LULLABY_RESOLVED_EVENT)

        # Turn-scoped fog shield active on turn 3, inactive on turn 4
        self.assertTrue(pollen_lullaby_prevents_combat_damage(sink, 3))
        self.assertFalse(pollen_lullaby_prevents_combat_damage(sink, 4))
        self.assertEqual(len(sink.state.players["p1"].stats[POLLEN_LULLABY_SHIELD_STATS_KEY]), 1)

        # Library placement respected: p1 put Sun Titan on bottom
        self.assertEqual(sink.state.players["p1"].zones["library"], ["lib_p1_2", "lib_p1_1"])
        self.assertEqual(sink.state.players["p2"].zones["library"], ["lib_p2_1"])

        # Opponent's creature locked; opponent's land NOT locked
        self.assertTrue(pollen_lullaby_prevents_untap(sink, "p2", "p2_c1"))
        self.assertFalse(pollen_lullaby_prevents_untap(sink, "p2", "p2_l1"))

        # New creature entering later is NOT locked (snapshot at resolution time)
        p2_late = _make_card(
            "p2_c2", "ref_p2_c2", "00000000-0000-0000-0000-000000000035",
            "Runeclaw Bear", "battlefield", "p2", annotations={"type_line": "Creature — Bear"},
        )
        sink.state.cards["p2_c2"] = p2_late
        self.assertFalse(pollen_lullaby_prevents_untap(sink, "p2", "p2_c2"))

        # Consuming untap lock clears it for subsequent turns
        self.assertEqual(consume_pollen_lullaby_untap_lock(sink, "p2"), 1)
        self.assertFalse(pollen_lullaby_prevents_untap(sink, "p2", "p2_c1"))

    def test_pollen_lullaby_tie_and_loss_still_prevent_damage_no_lock_p2_sb_179(self) -> None:
        # Tie case: both MV 2
        p1_top = _make_card("l1", "rl1", "00000000-0000-0000-0000-000000000040", "Bear", "library", "p1", annotations={"mana_value": 2})
        p2_top = _make_card("l2", "rl2", "00000000-0000-0000-0000-000000000041", "Boomerang", "library", "p2", annotations={"mana_value": 2})
        p2_c = _make_card("c2", "rc2", "00000000-0000-0000-0000-000000000042", "Knight", "battlefield", "p2", annotations={"type_line": "Creature — Knight"})
        spell = _make_card("pl1", "ref_pl1", POLLEN_LULLABY_ORACLE_ID, POLLEN_LULLABY_NAME, "stack", "p1")
        sink_tie = _make_sink(
            [p1_top, p2_top, p2_c, spell],
            active_seat="p1",
            turn_sequence=2,
            libraries={"p1": ["l1"], "p2": ["l2"]},
        )
        res_tie = execute_creation_intent(
            sink_tie,
            PollenLullabyIntent(controller="p1", source_ref="ref_pl1", source_object_id="pl1", opponent_seat="p2"),
        )
        self.assertIsNone(res_tie["winner"])
        self.assertFalse(res_tie["controller_won"])
        self.assertTrue(pollen_lullaby_prevents_combat_damage(sink_tie, 2))
        self.assertFalse(pollen_lullaby_prevents_untap(sink_tie, "p2", "c2"))
        self.assertNotIn(POLLEN_LULLABY_UNTAP_STATS_KEY, sink_tie.state.players["p1"].stats)

        # Empty opponent library: controller reveals a card -> controller wins (CR 701.23c)
        sink_empty = _make_sink(
            [p1_top, p2_c, spell],
            active_seat="p1",
            turn_sequence=5,
            libraries={"p1": ["l1"], "p2": []},
        )
        res_empty = execute_creation_intent(
            sink_empty,
            PollenLullabyIntent(controller="p1", source_ref="ref_pl1", source_object_id="pl1", opponent_seat="p2"),
        )
        self.assertEqual(res_empty["winner"], "p1")
        self.assertTrue(res_empty["controller_won"])
        self.assertTrue(pollen_lullaby_prevents_untap(sink_empty, "p2", "c2"))


if __name__ == "__main__":
    unittest.main()
