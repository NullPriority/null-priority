"""Unit tests for P2 Stage B batch ``p2-sb-305`` (``p2-b7-05``).

Cards covered:
- Aether Gust
- Mastermind's Acquisition
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.draw_library_10_runtime import (
    AETHER_GUST_CAPABILITY,
    AETHER_GUST_OP,
    AETHER_GUST_POSITION_OP,
    AETHER_GUST_STATS_KEY,
    MASTERMINDS_ACQUISITION_CAPABILITY,
    MASTERMINDS_ACQUISITION_OP,
    MASTERMINDS_ACQUISITION_SEARCH_OP,
    MASTERMINDS_ACQUISITION_STATS_KEY,
    MASTERMINDS_ACQUISITION_WISH_OP,
    legal_aether_gust_targets,
    legal_masterminds_outside_cards,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

OID_AETHER_GUST = "ecf1e378-d6bc-4ee0-800e-eb8a955d781f"
OID_MASTERMINDS = "6aec5b1f-cea6-4ec3-9759-e4544da8c52b"
OID_BOLT = "4457ed35-7c10-48c8-9776-456485fdf070"
OID_ELVES = "68954295-54e3-4303-a6bc-fc4547a4e3a3"
OID_COUNTERSPELL = "cc187110-1148-4090-bbb8-e205694a39f5"
OID_SOL_RING = "6ad8011d-3471-4369-9d68-b264cc027487"
OID_PLAINS = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"
OID_MOUNTAIN = "a3fb7228-e76b-4e96-a40e-20b5fed75685"
OID_FOREST = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"
OID_DUNGEON = "5c446a7f-0301-4343-b0df-146cf2db605b"

WIRE_SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_05.json"


def _make_state() -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("exile", [])
        p.zones.setdefault("stack", [])
        p.zones.setdefault("outside", [])
    return GameState(
        game_id="test-p2-sb-305",
        config=GameConfig(),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "D1", "p2": "D2"},
        commander_oracle_ids={"p1": (), "p2": ()},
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
    controller: str | None = None,
    is_token: bool = False,
) -> CardInstance:
    inst = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations={},
        zone=zone,
        owner=owner,
        controller=controller or owner,
        is_token=is_token,
    )
    state.cards[object_id] = inst
    seat = inst.controller if zone in {"battlefield", "stack"} else owner
    state.players[seat].zones.setdefault(zone, []).append(object_id)
    return inst


def _make_host(state: GameState, card_db: CardDatabase) -> SimpleNamespace:
    return SimpleNamespace(state=state, card_db=card_db)


def _make_stack_item(ref: str, controller: str, op: str, *, kind: str = "spell", card_oid: str = "99") -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id="1",
        label=ref,
        kind=kind,
        controller=controller,
        source_object_id=card_oid,
        card_object_id=card_oid if kind == "spell" else None,
        op=op,
        effect_fields={"player": "$controller"},
    )


class P2StageB305Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_registry_and_binding_p2_sb_305(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Aether Gust", by_name)
        self.assertIn("Mastermind's Acquisition", by_name)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            node = handler["nodes"][0]
            self.assertTrue(node["lowerable"])
            db_rec = self.card_db.lookup(handler["card_name"])
            self.assertEqual(node["match"]["exact_material"], db_rec.oracle_text)

        registry = default_semantic_choice_registry()
        for op, cap in (
            (AETHER_GUST_OP, AETHER_GUST_CAPABILITY),
            (AETHER_GUST_POSITION_OP, AETHER_GUST_CAPABILITY),
            (MASTERMINDS_ACQUISITION_OP, MASTERMINDS_ACQUISITION_CAPABILITY),
            (MASTERMINDS_ACQUISITION_SEARCH_OP, MASTERMINDS_ACQUISITION_CAPABILITY),
            (MASTERMINDS_ACQUISITION_WISH_OP, MASTERMINDS_ACQUISITION_CAPABILITY),
        ):
            handler = registry.handler_for_operation(op)
            self.assertEqual(handler.operation, op)
            self.assertEqual(handler.capability, cap)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability_dependencies)
            self.assertTrue(handler.rule_references)

        state = _make_state()
        host = _make_host(state, self.card_db)
        ag_item = _make_stack_item("gust-ref", "p1", AETHER_GUST_OP, card_oid="10")
        _, bound_ag = _bind_original_occurrence_result(host, ag_item, {"op": AETHER_GUST_OP})
        self.assertEqual(bound_ag["controller"], "p1")
        self.assertEqual(bound_ag["source_ref"], "gust-ref")

        ma_item = _make_stack_item("ma-ref", "p2", MASTERMINDS_ACQUISITION_OP, card_oid="11")
        _, bound_ma = _bind_original_occurrence_result(host, ma_item, {"op": MASTERMINDS_ACQUISITION_OP})
        self.assertEqual(bound_ma["controller"], "p2")
        self.assertEqual(bound_ma["source_ref"], "ma-ref")

    def test_aether_gust_targets_only_red_or_green_spells_and_permanents_p2_sb_305(self) -> None:
        state = _make_state()
        host = _make_host(state, self.card_db)
        _add_card(state, object_id="1", ref="bolt-stack", oracle_id=OID_BOLT, printed_name="Lightning Bolt", zone="stack", owner="p2")
        _add_card(state, object_id="2", ref="elves-bf", oracle_id=OID_ELVES, printed_name="Llanowar Elves", zone="battlefield", owner="p2")
        _add_card(state, object_id="3", ref="cs-stack", oracle_id=OID_COUNTERSPELL, printed_name="Counterspell", zone="stack", owner="p2")
        _add_card(state, object_id="4", ref="ring-bf", oracle_id=OID_SOL_RING, printed_name="Sol Ring", zone="battlefield", owner="p2")
        _add_card(state, object_id="5", ref="elves-gy", oracle_id=OID_ELVES, printed_name="Llanowar Elves", zone="graveyard", owner="p2")
        _add_card(state, object_id="6", ref="bolt-hand", oracle_id=OID_BOLT, printed_name="Lightning Bolt", zone="hand", owner="p2")

        legal = legal_aether_gust_targets(host, source_ref="gust-1")
        self.assertEqual(legal, ("bolt-stack", "elves-bf"))

    def test_aether_gust_owner_puts_permanent_on_top_p2_sb_305(self) -> None:
        state = _make_state()
        host = _make_host(state, self.card_db)
        _add_card(state, object_id="1", ref="p2-lib-1", oracle_id=OID_FOREST, printed_name="Forest", zone="library", owner="p2")
        elves = _add_card(
            state,
            object_id="2",
            ref="elves-stolen",
            oracle_id=OID_ELVES,
            printed_name="Llanowar Elves",
            zone="battlefield",
            owner="p2",
            controller="p1",
        )
        registry = default_semantic_choice_registry()
        item = _make_stack_item("gust-1", "p1", AETHER_GUST_OP, card_oid="10")
        target_handler = registry.handler_for_operation(AETHER_GUST_OP)
        pos_handler = registry.handler_for_operation(AETHER_GUST_POSITION_OP)

        prep1 = target_handler.prepare(host, item, {"op": AETHER_GUST_OP, "controller": "p1", "source_ref": "gust-1"})
        self.assertIsNotNone(prep1.request)
        comp1 = target_handler.complete(host, item, prep1.continuation_effect, prep1.request, "elves-stolen")
        self.assertEqual(len(comp1.prepend_effects), 1)
        follow_up = comp1.prepend_effects[0]
        # Target's OWNER (p2), not spell controller (p1), chooses top or bottom.
        self.assertEqual(follow_up["controller"], "p2")
        self.assertEqual(follow_up["spell_controller"], "p1")

        prep2 = pos_handler.prepare(host, item, follow_up)
        self.assertIsNotNone(prep2.request)
        comp2 = pos_handler.complete(host, item, prep2.continuation_effect, prep2.request, "top")
        self.assertEqual(len(comp2.intents), 1)
        execute_creation_intent(host, comp2.intents[0])

        self.assertEqual(elves.zone, "library")
        self.assertEqual(elves.controller, "p2")
        self.assertEqual(state.players["p2"].zones["library"][-1], "2")
        self.assertNotIn("2", state.players["p1"].zones["battlefield"])
        self.assertEqual(state.players["p1"].stats[AETHER_GUST_STATS_KEY][-1]["position"], "top")

    def test_aether_gust_owner_puts_spell_on_bottom_p2_sb_305(self) -> None:
        state = _make_state()
        host = _make_host(state, self.card_db)
        _add_card(state, object_id="1", ref="p2-lib-top", oracle_id=OID_MOUNTAIN, printed_name="Mountain", zone="library", owner="p2")
        bolt = _add_card(state, object_id="2", ref="bolt-stack", oracle_id=OID_BOLT, printed_name="Lightning Bolt", zone="stack", owner="p2")
        state.stack.append(_make_stack_item("bolt-stack", "p2", "noop", card_oid="2"))

        registry = default_semantic_choice_registry()
        item = _make_stack_item("gust-2", "p1", AETHER_GUST_OP, card_oid="10")
        target_handler = registry.handler_for_operation(AETHER_GUST_OP)
        pos_handler = registry.handler_for_operation(AETHER_GUST_POSITION_OP)

        prep1 = target_handler.prepare(host, item, {"op": AETHER_GUST_OP, "controller": "p1", "source_ref": "gust-2"})
        comp1 = target_handler.complete(host, item, prep1.continuation_effect, prep1.request, "bolt-stack")
        follow_up = comp1.prepend_effects[0]
        prep2 = pos_handler.prepare(host, item, follow_up)
        comp2 = pos_handler.complete(host, item, prep2.continuation_effect, prep2.request, "bottom")
        execute_creation_intent(host, comp2.intents[0])

        self.assertEqual(bolt.zone, "library")
        self.assertEqual(state.players["p2"].zones["library"][0], "2")
        self.assertEqual(state.players["p2"].zones["library"][-1], "1")
        self.assertEqual(state.stack, [])

    def test_aether_gust_no_targets_and_fizzle_p2_sb_305(self) -> None:
        state = _make_state()
        host = _make_host(state, self.card_db)
        registry = default_semantic_choice_registry()
        item = _make_stack_item("gust-3", "p1", AETHER_GUST_OP, card_oid="10")
        target_handler = registry.handler_for_operation(AETHER_GUST_OP)
        pos_handler = registry.handler_for_operation(AETHER_GUST_POSITION_OP)

        prep_empty = target_handler.prepare(host, item, {"op": AETHER_GUST_OP, "controller": "p1", "source_ref": "gust-3"})
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)

        elves = _add_card(state, object_id="2", ref="elves-bf", oracle_id=OID_ELVES, printed_name="Llanowar Elves", zone="battlefield", owner="p2")
        prep1 = target_handler.prepare(host, item, {"op": AETHER_GUST_OP, "controller": "p1", "source_ref": "gust-3"})
        comp1 = target_handler.complete(host, item, prep1.continuation_effect, prep1.request, "elves-bf")
        # Target leaves battlefield before position choice resolves.
        elves.zone = "graveyard"
        prep2 = pos_handler.prepare(host, item, comp1.prepend_effects[0])
        self.assertIsNone(prep2.request)
        self.assertEqual(prep2.auto_continue.reason, "target_no_longer_legal")

    def test_masterminds_acquisition_modal_search_library_to_hand_and_shuffle_p2_sb_305(self) -> None:
        state = _make_state()
        host = _make_host(state, self.card_db)
        _add_card(state, object_id="1", ref="lib-plains", oracle_id=OID_PLAINS, printed_name="Plains", zone="library", owner="p1")
        bolt = _add_card(state, object_id="2", ref="lib-bolt", oracle_id=OID_BOLT, printed_name="Lightning Bolt", zone="library", owner="p1")
        _add_card(state, object_id="3", ref="lib-forest", oracle_id=OID_FOREST, printed_name="Forest", zone="library", owner="p1")

        registry = default_semantic_choice_registry()
        item = _make_stack_item("ma-1", "p1", MASTERMINDS_ACQUISITION_OP, card_oid="20")
        modal_h = registry.handler_for_operation(MASTERMINDS_ACQUISITION_OP)
        search_h = registry.handler_for_operation(MASTERMINDS_ACQUISITION_SEARCH_OP)

        prep_m = modal_h.prepare(host, item, {"op": MASTERMINDS_ACQUISITION_OP, "controller": "p1", "source_ref": "ma-1"})
        comp_m = modal_h.complete(host, item, prep_m.continuation_effect, prep_m.request, "search_library")
        self.assertEqual(comp_m.prepend_effects[0]["op"], MASTERMINDS_ACQUISITION_SEARCH_OP)

        prep_s = search_h.prepare(host, item, comp_m.prepend_effects[0])
        self.assertEqual(prep_s.request.choice.minimum, 0)
        comp_s = search_h.complete(host, item, prep_s.continuation_effect, prep_s.request, "lib-bolt")
        execute_creation_intent(host, comp_s.intents[0])

        self.assertEqual(bolt.zone, "hand")
        self.assertIn("2", state.players["p1"].zones["hand"])
        self.assertNotIn("2", state.players["p1"].zones["library"])
        rec = state.players["p1"].stats[MASTERMINDS_ACQUISITION_STATS_KEY][-1]
        self.assertTrue(rec["moved"])
        self.assertTrue(rec["shuffled"])

    def test_masterminds_acquisition_search_fail_to_find_and_empty_library_p2_sb_305(self) -> None:
        state = _make_state()
        host = _make_host(state, self.card_db)
        registry = default_semantic_choice_registry()
        item = _make_stack_item("ma-2", "p1", MASTERMINDS_ACQUISITION_OP, card_oid="20")
        search_h = registry.handler_for_operation(MASTERMINDS_ACQUISITION_SEARCH_OP)

        # Empty library -> auto-continue with shuffle intent.
        prep_empty = search_h.prepare(host, item, {"op": MASTERMINDS_ACQUISITION_SEARCH_OP, "controller": "p1", "source_ref": "ma-2"})
        self.assertIsNone(prep_empty.request)
        self.assertEqual(prep_empty.auto_continue.reason, "library_empty")
        execute_creation_intent(host, prep_empty.preparation_intents[0])
        rec = state.players["p1"].stats[MASTERMINDS_ACQUISITION_STATS_KEY][-1]
        self.assertFalse(rec["moved"])
        self.assertTrue(rec["shuffled"])

        # Non-empty library -> fail to find allowed (CR 701.23b) and still shuffles.
        _add_card(state, object_id="1", ref="lib-mountain", oracle_id=OID_MOUNTAIN, printed_name="Mountain", zone="library", owner="p1")
        prep = search_h.prepare(host, item, {"op": MASTERMINDS_ACQUISITION_SEARCH_OP, "controller": "p1", "source_ref": "ma-2"})
        comp = search_h.complete(host, item, prep.continuation_effect, prep.request, [])
        execute_creation_intent(host, comp.intents[0])
        rec2 = state.players["p1"].stats[MASTERMINDS_ACQUISITION_STATS_KEY][-1]
        self.assertFalse(rec2["moved"])
        self.assertTrue(rec2["shuffled"])
        self.assertEqual(rec2["reason"], "failed_to_find")

    def test_masterminds_acquisition_modal_wish_from_outside_to_hand_p2_sb_305(self) -> None:
        state = _make_state()
        host = _make_host(state, self.card_db)
        wish_card = _add_card(state, object_id="1", ref="p1-outside-bolt", oracle_id=OID_BOLT, printed_name="Lightning Bolt", zone="outside", owner="p1")
        _add_card(state, object_id="2", ref="p2-outside-elves", oracle_id=OID_ELVES, printed_name="Llanowar Elves", zone="outside", owner="p2")
        _add_card(state, object_id="3", ref="p1-outside-token", oracle_id=OID_SOL_RING, printed_name="Sol Ring", zone="outside", owner="p1", is_token=True)
        _add_card(state, object_id="4", ref="p1-outside-dungeon", oracle_id=OID_DUNGEON, printed_name="Lost Mine of Phandelver", zone="outside", owner="p1")

        self.assertEqual(legal_masterminds_outside_cards(host, "p1"), ("p1-outside-bolt",))

        registry = default_semantic_choice_registry()
        item = _make_stack_item("ma-3", "p1", MASTERMINDS_ACQUISITION_OP, card_oid="20")
        modal_h = registry.handler_for_operation(MASTERMINDS_ACQUISITION_OP)
        wish_h = registry.handler_for_operation(MASTERMINDS_ACQUISITION_WISH_OP)

        prep_m = modal_h.prepare(host, item, {"op": MASTERMINDS_ACQUISITION_OP, "controller": "p1", "source_ref": "ma-3"})
        comp_m = modal_h.complete(host, item, prep_m.continuation_effect, prep_m.request, "outside_the_game")
        self.assertEqual(comp_m.prepend_effects[0]["op"], MASTERMINDS_ACQUISITION_WISH_OP)

        prep_w = wish_h.prepare(host, item, comp_m.prepend_effects[0])
        with self.assertRaises(SemanticChoiceError):
            wish_h.complete(host, item, prep_w.continuation_effect, prep_w.request, "p2-outside-elves")

        comp_w = wish_h.complete(host, item, prep_w.continuation_effect, prep_w.request, "p1-outside-bolt")
        execute_creation_intent(host, comp_w.intents[0])

        self.assertEqual(wish_card.zone, "hand")
        self.assertIn("1", state.players["p1"].zones["hand"])
        self.assertNotIn("1", state.players["p1"].zones["outside"])
        rec = state.players["p1"].stats[MASTERMINDS_ACQUISITION_STATS_KEY][-1]
        self.assertTrue(rec["moved"])
        self.assertEqual(rec["reason"], "put_outside_card_into_hand")


if __name__ == "__main__":
    unittest.main()
