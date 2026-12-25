"""Focused Stage B unit tests for P2 Batch 7 ``p2-sb-308`` (``p2-b7-08``):
- Closing Statement
- Contact Other Plane
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_09_runtime import (
    CLOSING_STATEMENT_CAPABILITY,
    CLOSING_STATEMENT_COST_OP,
    CLOSING_STATEMENT_OP,
    CLOSING_STATEMENT_STATS_KEY,
    CONTACT_OTHER_PLANE_CAPABILITY,
    CONTACT_OTHER_PLANE_OP,
    CONTACT_OTHER_PLANE_STATS_KEY,
    closing_statement_cost_reduction,
    closing_statement_effective_mana_cost,
    contact_other_plane_outcome_for_roll,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

CLOSING_STATEMENT_OID = "79ac7b6a-1c25-45f6-84b4-5c4a78d6fd6e"
CONTACT_OTHER_PLANE_OID = "a352cc67-eae8-4fa5-abba-507821c4cf47"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
LLANOWAR_ELVES_OID = "68954295-54e3-4303-a6bc-fc4547a4e3a3"
JACE_BELEREN_OID = "cc2b6e58-2d6f-495e-95f3-9496105c4cba"
DARKSTEEL_MYR_OID = "f90fe86c-5cca-483b-93c2-6e856fa01c88"
ISLAND_OID = "b2c6aa39-2d2a-459c-a555-fb48ba993373"
PLAINS_OID = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"
SWAMP_OID = "56719f6a-1a6c-4c0a-8d21-18f7d7350b68"
FOREST_OID = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"
MOUNTAIN_OID = "a3fb7228-e76b-4e96-a40e-20b5fed75685"


class _FakeHost:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logs: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logs.append((actor, code, summary, dict(details)))


def _make_state(seed: int = 42, current_turn=None) -> GameState:
    config = GameConfig(seed=seed)
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    return GameState(
        game_id="test-p2-sb-308",
        config=config,
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=current_turn,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    oid: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[oid] = card
    zone_list = state.players[ctrl if zone == "battlefield" else owner].zones.setdefault(zone, [])
    if oid not in zone_list:
        zone_list.append(oid)
    return card


def _make_stack_item(
    *,
    ref: str,
    stack_id: str,
    label: str,
    controller: str,
    source_object_id: str,
    effects: list[dict],
) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=stack_id,
        label=label,
        controller=controller,
        source_object_id=source_object_id,
        effects=effects,
    )


class TestP2Sb308(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_wiring_p2_sb_308(self) -> None:
        spec_path = Path("quorune/compiler/p2_wire_specs/p2_b7_08.json")
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in data["handlers"]}
        self.assertEqual(
            handler_ids,
            {"p2-b7-08-closing-statement", "p2-b7-08-contact-other-plane"},
        )
        cs_handler = self.registry.handler_for_operation(CLOSING_STATEMENT_OP)
        cop_handler = self.registry.handler_for_operation(CONTACT_OTHER_PLANE_OP)
        self.assertIsNotNone(cs_handler)
        self.assertIsNotNone(cop_handler)
        self.assertEqual(cs_handler.capability, CLOSING_STATEMENT_CAPABILITY)
        self.assertEqual(cop_handler.capability, CONTACT_OTHER_PLANE_CAPABILITY)

        for handler in data["handlers"]:
            db_row = None
            oid = (
                CLOSING_STATEMENT_OID
                if handler["card_name"] == "Closing Statement"
                else CONTACT_OTHER_PLANE_OID
            )
            db_row = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(db_row)
            for node in handler["nodes"]:
                self.assertIn(node["match"]["exact_material"], db_row.oracle_text)

    def test_closing_statement_cost_reduction_p2_sb_308(self) -> None:
        own_end_turn = SimpleNamespace(active_seat="p1", step="end")
        host_own_end = _FakeHost(_make_state(current_turn=own_end_turn), self.card_db)
        self.assertEqual(closing_statement_cost_reduction(host_own_end, "p1"), 2)
        self.assertEqual(
            closing_statement_effective_mana_cost(host_own_end, "p1"),
            {"generic": 1, "W": 1, "B": 1},
        )
        # Not p2's end step
        self.assertEqual(closing_statement_cost_reduction(host_own_end, "p2"), 0)
        self.assertEqual(
            closing_statement_effective_mana_cost(host_own_end, "p2"),
            {"generic": 3, "W": 1, "B": 1},
        )

        # Own main phase -> no reduction
        own_main_turn = SimpleNamespace(active_seat="p1", step="main1")
        host_main = _FakeHost(_make_state(current_turn=own_main_turn), self.card_db)
        self.assertEqual(closing_statement_cost_reduction(host_main, "p1"), 0)
        self.assertEqual(
            closing_statement_effective_mana_cost(host_main, "p1"),
            {"generic": 3, "W": 1, "B": 1},
        )

        # Stack binding populates computed_reduction and effective_mana_cost
        item = _make_stack_item(
            ref="stk-cs-cost",
            stack_id="1",
            label="Closing Statement",
            controller="p1",
            source_object_id="obj-cs",
            effects=[{"op": CLOSING_STATEMENT_COST_OP, "player": "$controller"}],
        )
        _item, bound = _bind_original_occurrence_result(
            host_own_end, item, {"op": CLOSING_STATEMENT_COST_OP, "player": "$controller"}
        )
        self.assertEqual(bound["computed_reduction"], 2)
        self.assertEqual(bound["effective_mana_cost"], {"generic": 1, "W": 1, "B": 1})

    def test_closing_statement_destroy_creature_and_counter_p2_sb_308(self) -> None:
        state = _make_state()
        _add_card(
            state,
            oid="obj-p1-elf",
            ref="ref-p1-elf",
            oracle_id=LLANOWAR_ELVES_OID,
            printed_name="Llanowar Elves",
            zone="battlefield",
            owner="p1",
        )
        opp_bear = _add_card(
            state,
            oid="obj-p2-bear",
            ref="ref-p2-bear",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
        )
        host = _FakeHost(state, self.card_db)
        item = _make_stack_item(
            ref="stk-cs-1",
            stack_id="10",
            label="Closing Statement",
            controller="p1",
            source_object_id="obj-cs-1",
            effects=[{"op": CLOSING_STATEMENT_OP, "player": "$controller"}],
        )
        _item, bound = _bind_original_occurrence_result(
            host, item, {"op": CLOSING_STATEMENT_OP, "player": "$controller"}
        )
        handler = self.registry.handler_for_operation(CLOSING_STATEMENT_OP)
        prep1 = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.legal_refs, ("ref-p2-bear",))

        # Step 1: choose destroy target -> prepends counter choice step
        comp1 = handler.complete(host, item, prep1.continuation_effect, prep1.request, "ref-p2-bear")
        self.assertEqual(len(comp1.prepend_effects), 1)
        counter_effect = comp1.prepend_effects[0]

        prep2 = handler.prepare(host, item, counter_effect)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.legal_refs, ("ref-p1-elf",))
        self.assertEqual(prep2.request.choice.minimum, 0)

        # Step 2: choose own creature for +1/+1 counter
        comp2 = handler.complete(host, item, prep2.continuation_effect, prep2.request, "ref-p1-elf")
        self.assertEqual(len(comp2.intents), 1)
        _actor, details = execute_creation_intent(host, comp2.intents[0])

        self.assertTrue(details["destroyed"])
        self.assertEqual(opp_bear.zone, "graveyard")
        self.assertIn("obj-p2-bear", state.players["p2"].zones["graveyard"])
        self.assertTrue(details["counter_added"])
        self.assertEqual(state.cards["obj-p1-elf"].counters["+1/+1"], 1)
        self.assertEqual(len(state.players["p1"].stats[CLOSING_STATEMENT_STATS_KEY]), 1)

    def test_closing_statement_destroy_planeswalker_and_indestructible_p2_sb_308(self) -> None:
        state = _make_state()
        opp_pw = _add_card(
            state,
            oid="obj-p2-jace",
            ref="ref-p2-jace",
            oracle_id=JACE_BELEREN_OID,
            printed_name="Jace Beleren",
            zone="battlefield",
            owner="p2",
        )
        opp_myr = _add_card(
            state,
            oid="obj-p2-myr",
            ref="ref-p2-myr",
            oracle_id=DARKSTEEL_MYR_OID,
            printed_name="Darksteel Myr",
            zone="battlefield",
            owner="p2",
        )
        host = _FakeHost(state, self.card_db)
        handler = self.registry.handler_for_operation(CLOSING_STATEMENT_OP)
        item = _make_stack_item(
            ref="stk-cs-2",
            stack_id="11",
            label="Closing Statement",
            controller="p1",
            source_object_id="obj-cs-2",
            effects=[{"op": CLOSING_STATEMENT_OP, "player": "$controller"}],
        )
        _item, bound = _bind_original_occurrence_result(
            host, item, {"op": CLOSING_STATEMENT_OP, "player": "$controller"}
        )
        # Destroy Jace (planeswalker), no own creatures so single-step intent
        prep_pw = handler.prepare(host, item, bound)
        self.assertIn("ref-p2-jace", prep_pw.request.choice.legal_refs)
        self.assertIn("ref-p2-myr", prep_pw.request.choice.legal_refs)
        comp_pw = handler.complete(host, item, prep_pw.continuation_effect, prep_pw.request, "ref-p2-jace")
        _actor, details_pw = execute_creation_intent(host, comp_pw.intents[0])
        self.assertTrue(details_pw["destroyed"])
        self.assertEqual(opp_pw.zone, "graveyard")

        # Attempt to destroy Darksteel Myr (indestructible) -> survives
        prep_myr = handler.prepare(host, item, bound)
        comp_myr = handler.complete(host, item, prep_myr.continuation_effect, prep_myr.request, "ref-p2-myr")
        _actor, details_myr = execute_creation_intent(host, comp_myr.intents[0])
        self.assertFalse(details_myr["destroyed"])
        self.assertEqual(details_myr["destroy_reason"], "indestructible")
        self.assertEqual(opp_myr.zone, "battlefield")

    def test_contact_other_plane_roll_tiers_and_scry_p2_sb_308(self) -> None:
        self.assertEqual(contact_other_plane_outcome_for_roll(1), (0, 2))
        self.assertEqual(contact_other_plane_outcome_for_roll(9), (0, 2))
        self.assertEqual(contact_other_plane_outcome_for_roll(10), (2, 2))
        self.assertEqual(contact_other_plane_outcome_for_roll(19), (2, 2))
        self.assertEqual(contact_other_plane_outcome_for_roll(20), (3, 3))

        handler = self.registry.handler_for_operation(CONTACT_OTHER_PLANE_OP)

        # Tier 1: roll 5 -> auto-continue, draw 2
        state1 = _make_state()
        for idx, (oid, name) in enumerate([
            (ISLAND_OID, "Island"),
            (PLAINS_OID, "Plains"),
            (SWAMP_OID, "Swamp"),
        ], start=1):
            _add_card(state1, oid=f"lib1-{idx}", ref=f"ref-lib1-{idx}", oracle_id=oid, printed_name=name, zone="library", owner="p1")
        host1 = _FakeHost(state1, self.card_db)
        item1 = _make_stack_item(
            ref="stk-cop-1",
            stack_id="20",
            label="Contact Other Plane",
            controller="p1",
            source_object_id="obj-cop-1",
            effects=[{"op": CONTACT_OTHER_PLANE_OP, "player": "$controller", "forced_roll": 5}],
        )
        _item, bound1 = _bind_original_occurrence_result(
            host1, item1, {"op": CONTACT_OTHER_PLANE_OP, "player": "$controller", "forced_roll": 5}
        )
        prep1 = handler.prepare(host1, item1, bound1)
        self.assertIsNone(prep1.request)
        self.assertIsNotNone(prep1.auto_continue)
        self.assertEqual(len(prep1.preparation_intents), 1)
        _actor, details1 = execute_creation_intent(host1, prep1.preparation_intents[0])
        self.assertEqual(details1["roll_result"], 5)
        self.assertEqual(details1["scry_count"], 0)
        self.assertEqual(details1["cards_drawn"], 2)
        self.assertEqual(len(state1.players["p1"].zones["hand"]), 2)
        self.assertEqual(len(state1.players["p1"].zones["library"]), 1)

        # Tier 2: roll 15 -> scry 2, put top card on bottom, draw next 2
        state2 = _make_state()
        # library order: bottom -> top = [lib2-1, lib2-2, lib2-3, lib2-4]
        for idx, (oid, name) in enumerate([
            (ISLAND_OID, "Island"),
            (PLAINS_OID, "Plains"),
            (SWAMP_OID, "Swamp"),
            (FOREST_OID, "Forest"),
        ], start=1):
            _add_card(state2, oid=f"lib2-{idx}", ref=f"ref-lib2-{idx}", oracle_id=oid, printed_name=name, zone="library", owner="p1")
        host2 = _FakeHost(state2, self.card_db)
        item2 = _make_stack_item(
            ref="stk-cop-2",
            stack_id="21",
            label="Contact Other Plane",
            controller="p1",
            source_object_id="obj-cop-2",
            effects=[{"op": CONTACT_OTHER_PLANE_OP, "player": "$controller", "forced_roll": 15}],
        )
        _item, bound2 = _bind_original_occurrence_result(
            host2, item2, {"op": CONTACT_OTHER_PLANE_OP, "player": "$controller", "forced_roll": 15}
        )
        prep2 = handler.prepare(host2, item2, bound2)
        self.assertIsNotNone(prep2.request)
        # Top 2 in top-first order are ref-lib2-4 (Forest), ref-lib2-3 (Swamp)
        self.assertEqual(prep2.request.choice.legal_refs, ("ref-lib2-4", "ref-lib2-3"))
        comp2 = handler.complete(host2, item2, prep2.continuation_effect, prep2.request, {"bottom_refs": ["ref-lib2-4"]})
        _actor, details2 = execute_creation_intent(host2, comp2.intents[0])
        self.assertEqual(details2["roll_result"], 15)
        self.assertEqual(details2["scried_bottom_refs"], ["ref-lib2-4"])
        self.assertEqual(details2["drawn_refs"], ["ref-lib2-3", "ref-lib2-2"])
        self.assertEqual(state2.players["p1"].zones["library"], ["lib2-4", "lib2-1"])

        # Reject illegal bottom ref
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host2, item2, prep2.continuation_effect, prep2.request, {"bottom_refs": ["ref-lib2-1"]})

        # Tier 3: roll 20 -> scry 3, then draw 3
        state3 = _make_state()
        for idx, (oid, name) in enumerate([
            (ISLAND_OID, "Island"),
            (PLAINS_OID, "Plains"),
            (SWAMP_OID, "Swamp"),
            (FOREST_OID, "Forest"),
            (MOUNTAIN_OID, "Mountain"),
        ], start=1):
            _add_card(state3, oid=f"lib3-{idx}", ref=f"ref-lib3-{idx}", oracle_id=oid, printed_name=name, zone="library", owner="p1")
        host3 = _FakeHost(state3, self.card_db)
        item3 = _make_stack_item(
            ref="stk-cop-3",
            stack_id="22",
            label="Contact Other Plane",
            controller="p1",
            source_object_id="obj-cop-3",
            effects=[{"op": CONTACT_OTHER_PLANE_OP, "player": "$controller", "forced_roll": 20}],
        )
        _item, bound3 = _bind_original_occurrence_result(
            host3, item3, {"op": CONTACT_OTHER_PLANE_OP, "player": "$controller", "forced_roll": 20}
        )
        prep3 = handler.prepare(host3, item3, bound3)
        self.assertEqual(prep3.request.choice.legal_refs, ("ref-lib3-5", "ref-lib3-4", "ref-lib3-3"))
        comp3 = handler.complete(host3, item3, prep3.continuation_effect, prep3.request, {"bottom_refs": ["ref-lib3-5"]})
        _actor, details3 = execute_creation_intent(host3, comp3.intents[0])
        self.assertEqual(details3["roll_result"], 20)
        self.assertEqual(details3["scry_count"], 3)
        self.assertEqual(details3["draw_count"], 3)
        self.assertEqual(details3["cards_drawn"], 3)
        self.assertEqual(details3["drawn_refs"], ["ref-lib3-4", "ref-lib3-3", "ref-lib3-2"])
        self.assertEqual(state3.players["p1"].zones["library"], ["lib3-5", "lib3-1"])

    def test_contact_other_plane_deterministic_seeded_roll_p2_sb_308(self) -> None:
        state_a = _make_state(seed=1337)
        state_b = _make_state(seed=1337)
        host_a = _FakeHost(state_a, self.card_db)
        host_b = _FakeHost(state_b, self.card_db)
        item = _make_stack_item(
            ref="stk-cop-seed",
            stack_id="30",
            label="Contact Other Plane",
            controller="p1",
            source_object_id="obj-cop-seed",
            effects=[{"op": CONTACT_OTHER_PLANE_OP, "player": "$controller"}],
        )
        _item_a, bound_a = _bind_original_occurrence_result(
            host_a, item, {"op": CONTACT_OTHER_PLANE_OP, "player": "$controller"}
        )
        _item_b, bound_b = _bind_original_occurrence_result(
            host_b, item, {"op": CONTACT_OTHER_PLANE_OP, "player": "$controller"}
        )
        self.assertEqual(bound_a["roll_result"], bound_b["roll_result"])
        self.assertTrue(1 <= bound_a["roll_result"] <= 20)
        self.assertEqual(
            (bound_a["scry_count"], bound_a["draw_count"]),
            contact_other_plane_outcome_for_roll(bound_a["roll_result"]),
        )
        # Verify die.roll event log works on execution
        handler = self.registry.handler_for_operation(CONTACT_OTHER_PLANE_OP)
        prep = handler.prepare(host_a, item, bound_a)
        if prep.preparation_intents:
            execute_creation_intent(host_a, prep.preparation_intents[0])
        else:
            comp = handler.complete(host_a, item, prep.continuation_effect, prep.request, {"bottom_refs": []})
            execute_creation_intent(host_a, comp.intents[0])
        self.assertTrue(any(code == "die.roll" for _actor, code, _s, _d in host_a.logs))
        self.assertEqual(len(state_a.players["p1"].stats[CONTACT_OTHER_PLANE_STATS_KEY]), 1)


if __name__ == "__main__":
    unittest.main()
