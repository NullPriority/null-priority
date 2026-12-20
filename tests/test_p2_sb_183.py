"""Unit tests for P2 Stage B batch ``p2-sb-183`` (bundle ``p2-b5-03``).

Covers:
1. Chain Lightning (``8785f42f-87b9-4a0a-89ce-ea423649ba9c``)
2. Edge of Autumn (``42d86827-6459-42fc-86b6-6eb055604c36``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.db import CardDatabase, resolve_pinned_card_db
from quorune.model import CardInstance, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import build_default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_b5_03_runtime import (
    CHAIN_LIGHTNING_COPY_OP,
    CHAIN_LIGHTNING_NAME,
    CHAIN_LIGHTNING_OP,
    CHAIN_LIGHTNING_ORACLE_ID,
    EDGE_OF_AUTUMN_CYCLING_OP,
    EDGE_OF_AUTUMN_NAME,
    EDGE_OF_AUTUMN_OP,
    EDGE_OF_AUTUMN_ORACLE_ID,
    P2_B5_03_OPS,
    bind_p2_b5_03_effect,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_03.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_183.json"


def _make_card(
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    *,
    owner: str = "p1",
    controller: str = "p1",
    zone: str = "battlefield",
    type_line: str = "",
    tapped: bool = False,
    annotations: dict | None = None,
) -> CardInstance:
    ann = dict(annotations or {})
    if type_line:
        ann["type_line"] = type_line
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=owner,
        controller=controller,
        zone=zone,
        tapped=tapped,
        annotations=ann,
    )


def _make_sink(
    cards: list[CardInstance] | None = None,
    *,
    turn_sequence: int = 1,
    active_player: str = "p1",
) -> SimpleNamespace:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    card_map: dict[str, CardInstance] = {}
    for card in cards or ():
        card_map[card.object_id] = card
        owner_state = p1 if card.owner == "p1" else p2
        ctrl_state = p1 if card.controller == "p1" else p2
        if card.zone == "battlefield":
            ctrl_state.zones["battlefield"].append(card.object_id)
        else:
            owner_state.zones.setdefault(card.zone, []).append(card.object_id)

    state = SimpleNamespace(
        players={"p1": p1, "p2": p2},
        cards=card_map,
        stack=[],
        events=[],
        annotations=[],
        turn_order=["p1", "p2"],
        active_player=active_player,
        turn_sequence=turn_sequence,
        turn_history=SimpleNamespace(schema_version=1, turn_sequence=turn_sequence),
    )
    return SimpleNamespace(
        state=state,
        actor=active_player,
        card_db=None,
    )


class TestP2Sb183(unittest.TestCase):
    def test_wire_spec_registry_and_fragment_p2_sb_183(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertNotIn("(", node["match"]["exact_material"])
                self.assertNotIn(")", node["match"]["exact_material"])

        db = CardDatabase(resolve_pinned_card_db())
        cl_rec = db.lookup(CHAIN_LIGHTNING_NAME)
        ea_rec = db.lookup(EDGE_OF_AUTUMN_NAME)
        self.assertEqual(cl_rec.oracle_id, CHAIN_LIGHTNING_ORACLE_ID)
        self.assertEqual(ea_rec.oracle_id, EDGE_OF_AUTUMN_ORACLE_ID)

        registry = build_default_semantic_choice_registry()
        for op in P2_B5_03_OPS:
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing handler for op={op}")
            self.assertIn(op, registry.operations)

        if FRAGMENT_PATH.exists():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", frag)
            self.assertEqual(frag["batch_id"], "p2-sb-183")
            ids = {c["oracle_id"] for c in frag["cards"]}
            self.assertEqual(ids, {CHAIN_LIGHTNING_ORACLE_ID, EDGE_OF_AUTUMN_ORACLE_ID})

    def test_chain_lightning_damage_player_and_copy_p2_sb_183(self) -> None:
        registry = build_default_semantic_choice_registry()
        cl_handler = registry.handler_for_operation(CHAIN_LIGHTNING_OP)
        copy_handler = registry.handler_for_operation(CHAIN_LIGHTNING_COPY_OP)

        bear = _make_card(
            "10",
            "obj_bear",
            "00000000-0000-0000-0000-000000000001",
            "Grizzly Bears",
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Creature — Bear",
        )
        sink = _make_sink([bear])
        sink.state.players["p2"].mana_pool["R"] = 2

        prep = cl_handler.prepare(
            {
                "op": CHAIN_LIGHTNING_OP,
                "p2_b5_03_version": 1,
                "_actor": "p1",
                "_source_ref": "obj_cl",
            },
            sink,
        )
        self.assertIsNotNone(prep.request)
        self.assertIn("p2", prep.request.choice.legal_refs)
        self.assertIn("obj_bear", prep.request.choice.legal_refs)

        comp = cl_handler.complete(prep.continuation_effect, {"target_ref": "p2"}, sink)
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["damage_dealt"], 3)
        self.assertEqual(sink.state.players["p2"].life, 37)
        self.assertEqual(details["deciding_player"], "p2")

        self.assertEqual(len(comp.prepend_effects), 1)
        copy_effect = comp.prepend_effects[0]
        self.assertEqual(copy_effect["op"], CHAIN_LIGHTNING_COPY_OP)
        self.assertEqual(copy_effect["_actor"], "p2")

        copy_prep = copy_handler.prepare(copy_effect, sink)
        self.assertIsNotNone(copy_prep.request)
        copy_comp = copy_handler.complete(
            copy_prep.continuation_effect,
            {"pay_rr": True, "copy_spell": True, "new_target_ref": "obj_bear"},
            sink,
        )
        c_actor, c_details = execute_creation_intent(sink, copy_comp.intents[0])
        self.assertEqual(c_actor, "p2")
        self.assertTrue(c_details["copied"])
        self.assertTrue(c_details["paid_rr"])
        self.assertEqual(sink.state.players["p2"].mana_pool["R"], 0)
        self.assertEqual(len(sink.state.stack), 1)
        copy_item = sink.state.stack[0]
        self.assertEqual(copy_item.kind, "spell_copy")
        self.assertEqual(copy_item.controller, "p2")
        self.assertEqual(copy_item.targets, ["obj_bear"])

        # Resolving the copy deals 3 damage to Grizzly Bears.
        bound = bind_p2_b5_03_effect(sink, copy_item, copy_item.context["effects"][0])
        self.assertIsNotNone(bound)
        copy_res = cl_handler.prepare(bound, sink)
        self.assertIsNone(copy_res.request)
        execute_creation_intent(sink, copy_res.preparation_intents[0])
        self.assertEqual(bear.marked_damage, 3)

    def test_chain_lightning_decline_and_insufficient_mana_p2_sb_183(self) -> None:
        registry = build_default_semantic_choice_registry()
        copy_handler = registry.handler_for_operation(CHAIN_LIGHTNING_COPY_OP)
        sink = _make_sink([])
        sink.state.players["p2"].mana_pool["R"] = 1

        # Insufficient red mana prevents copy.
        prep_short = copy_handler.prepare(
            {
                "op": CHAIN_LIGHTNING_COPY_OP,
                "p2_b5_03_version": 1,
                "_actor": "p2",
                "_source_ref": "obj_cl",
                "original_target_ref": "p2",
                "pay_rr": True,
                "copy_spell": True,
            },
            sink,
        )
        _, short_details = execute_creation_intent(sink, prep_short.preparation_intents[0])
        self.assertFalse(short_details["copied"])
        self.assertEqual(short_details["reason"], "insufficient_red_mana")
        self.assertEqual(sink.state.players["p2"].mana_pool["R"], 1)
        self.assertEqual(len(sink.state.stack), 0)

        # Explicit decline does not spend mana or copy.
        sink.state.players["p2"].mana_pool["R"] = 2
        prep_dec = copy_handler.prepare(
            {
                "op": CHAIN_LIGHTNING_COPY_OP,
                "p2_b5_03_version": 1,
                "_actor": "p2",
                "_source_ref": "obj_cl",
                "original_target_ref": "p2",
                "pay_rr": False,
            },
            sink,
        )
        _, dec_details = execute_creation_intent(sink, prep_dec.preparation_intents[0])
        self.assertFalse(dec_details["copied"])
        self.assertEqual(dec_details["reason"], "declined_payment")
        self.assertEqual(sink.state.players["p2"].mana_pool["R"], 2)

    def test_edge_of_autumn_ramp_and_land_threshold_p2_sb_183(self) -> None:
        registry = build_default_semantic_choice_registry()
        ea_handler = registry.handler_for_operation(EDGE_OF_AUTUMN_OP)

        lands = [
            _make_card(
                str(i),
                f"obj_land_{i}",
                "00000000-0000-0000-0000-000000000002",
                "Forest",
                zone="battlefield",
                type_line="Basic Land — Forest",
            )
            for i in range(1, 5)
        ]
        lib_basic = _make_card(
            "20",
            "obj_lib_forest",
            "00000000-0000-0000-0000-000000000002",
            "Forest",
            zone="library",
            type_line="Basic Land — Forest",
        )
        lib_nonbasic = _make_card(
            "21",
            "obj_lib_dual",
            "00000000-0000-0000-0000-000000000003",
            "Taiga",
            zone="library",
            type_line="Land — Mountain Forest",
        )

        # With exactly 4 lands, search is allowed and only basic lands are legal.
        sink = _make_sink([*lands, lib_basic, lib_nonbasic])
        prep = ea_handler.prepare(
            {
                "op": EDGE_OF_AUTUMN_OP,
                "p2_b5_03_version": 1,
                "_actor": "p1",
                "_source_ref": "obj_ea",
            },
            sink,
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("obj_lib_forest",))
        self.assertEqual(prep.request.choice.minimum, 0)

        with self.assertRaises(SemanticChoiceError):
            ea_handler.complete(prep.continuation_effect, {"card_ref": "obj_lib_dual"}, sink)

        comp = ea_handler.complete(prep.continuation_effect, {"card_ref": "obj_lib_forest"}, sink)
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["searched"])
        self.assertTrue(details["shuffled"])
        self.assertTrue(details["put_onto_battlefield_tapped"])
        self.assertEqual(lib_basic.zone, "battlefield")
        self.assertTrue(lib_basic.tapped)

        # With 5 lands now on the battlefield, search is skipped completely.
        prep_five = ea_handler.prepare(
            {
                "op": EDGE_OF_AUTUMN_OP,
                "p2_b5_03_version": 1,
                "_actor": "p1",
                "_source_ref": "obj_ea",
            },
            sink,
        )
        self.assertIsNone(prep_five.request)
        self.assertEqual(prep_five.auto_continue.reason, "controls_more_than_four_lands")
        _, five_details = execute_creation_intent(sink, prep_five.preparation_intents[0])
        self.assertFalse(five_details["searched"])
        self.assertFalse(five_details["shuffled"])

    def test_edge_of_autumn_cycling_sacrifice_and_draw_p2_sb_183(self) -> None:
        registry = build_default_semantic_choice_registry()
        cyc_handler = registry.handler_for_operation(EDGE_OF_AUTUMN_CYCLING_OP)

        ea_card = _make_card(
            "30",
            "obj_ea",
            EDGE_OF_AUTUMN_ORACLE_ID,
            EDGE_OF_AUTUMN_NAME,
            zone="hand",
            type_line="Sorcery",
        )
        forest = _make_card(
            "31",
            "obj_forest",
            "00000000-0000-0000-0000-000000000002",
            "Forest",
            zone="battlefield",
            type_line="Basic Land — Forest",
        )
        drawn = _make_card(
            "32",
            "obj_drawn",
            "00000000-0000-0000-0000-000000000004",
            "Mountain",
            zone="library",
            type_line="Basic Land — Mountain",
        )
        sink = _make_sink([ea_card, forest, drawn])

        prep = cyc_handler.prepare(
            {
                "op": EDGE_OF_AUTUMN_CYCLING_OP,
                "p2_b5_03_version": 1,
                "_actor": "p1",
                "_source_ref": "obj_ea",
            },
            sink,
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("obj_forest",))

        comp = cyc_handler.complete(
            prep.continuation_effect,
            {"sacrifice_land_ref": "obj_forest"},
            sink,
        )
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["cycled"])
        self.assertEqual(forest.zone, "graveyard")
        self.assertEqual(ea_card.zone, "graveyard")
        self.assertEqual(drawn.zone, "hand")
        self.assertEqual(details["drawn_card_ref"], "obj_drawn")

        # No land left -> auto-continue no-op.
        ea_card2 = _make_card(
            "33",
            "obj_ea2",
            EDGE_OF_AUTUMN_ORACLE_ID,
            EDGE_OF_AUTUMN_NAME,
            zone="hand",
            type_line="Sorcery",
        )
        sink2 = _make_sink([ea_card2])
        prep_none = cyc_handler.prepare(
            {
                "op": EDGE_OF_AUTUMN_CYCLING_OP,
                "p2_b5_03_version": 1,
                "_actor": "p1",
                "_source_ref": "obj_ea2",
            },
            sink2,
        )
        self.assertIsNone(prep_none.request)
        self.assertEqual(prep_none.auto_continue.reason, "no_land_to_sacrifice")
        _, none_details = execute_creation_intent(sink2, prep_none.preparation_intents[0])
        self.assertFalse(none_details["cycled"])


if __name__ == "__main__":
    unittest.main()
