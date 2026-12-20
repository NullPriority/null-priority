"""Tests for P2 Stage B batch ``p2-sb-257`` (bundle ``p2-b6-17``).

Covers:
1. Druidic Ritual (``79edf527-2de1-433a-9cac-c91f461b1ebf``)
2. Faerie Fencing (``450a9b73-9024-4103-b9f9-216a2f395cff``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_druidic_faerie_runtime import (
    DRUIDIC_RITUAL_CREATURE_OP,
    DRUIDIC_RITUAL_LAND_OP,
    DRUIDIC_RITUAL_MILL_EVENT,
    DRUIDIC_RITUAL_OP,
    DRUIDIC_RITUAL_RETURN_EVENT,
    FAERIE_FENCING_EVENT,
    FAERIE_FENCING_OP,
    FAERIE_FENCING_STATS_KEY,
    DruidicRitualMillIntent,
    DruidicRitualReturnIntent,
    FaerieFencingIntent,
    legal_graveyard_cards_of_type,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

DRUIDIC_RITUAL_ORACLE_ID = "79edf527-2de1-433a-9cac-c91f461b1ebf"
FAERIE_FENCING_ORACLE_ID = "450a9b73-9024-4103-b9f9-216a2f395cff"
BEAR_ORACLE_ID = "00000000-0000-0000-0000-000000000201"
LAND_ORACLE_ID = "00000000-0000-0000-0000-000000000202"
INSTANT_ORACLE_ID = "00000000-0000-0000-0000-000000000203"
FAERIE_ORACLE_ID = "00000000-0000-0000-0000-000000000204"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        event_id = len(self.state.events) + 1
        self.state.events.append(
            Event(
                event_id=event_id,
                revision=event_id,
                turn_sequence=self.state.turn_sequence,
                active_player="p1",
                phase="main1",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(cards: list[CardInstance], *, turn_sequence: int = 3) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    card_map: dict[str, CardInstance] = {}
    for c in cards:
        card_map[c.object_id] = c
        players[c.owner if c.zone in ("library", "graveyard", "hand") else c.controller].zones.setdefault(
            c.zone, []
        ).append(c.object_id)
    return GameState(
        game_id="test_p2_sb_257",
        config=GameConfig(seed=257),
        players=players,
        turn_order=["p1", "p2"],
        cards=card_map,
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
        turn_sequence=turn_sequence,
    )


def _make_card(
    oid: str,
    ref: str,
    name: str,
    oracle_id: str,
    controller: str,
    *,
    owner: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Bear",
    annotations: dict | None = None,
) -> CardInstance:
    ann = {"type_line": type_line}
    if annotations:
        ann.update(annotations)
    return CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner or controller,
        controller=controller,
    )


def _make_item(
    ref: str,
    controller: str,
    op: str,
    *,
    label: str = "Test Spell",
    context: dict | None = None,
) -> StackItem:
    ctx = {"effects": [{"op": op, "controller": controller}]}
    if context:
        ctx.update(context)
    return StackItem(
        ref=ref,
        stack_id=f"stack_{ref}",
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=f"src_{ref}",
        context=ctx,
    )


class TestP2Sb257(unittest.TestCase):
    def test_wire_spec_and_registry_wiring_p2_sb_257(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b6_17.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        db = CardDatabase(resolve_pinned_card_db())
        druidic_rec = db.by_oracle_id(DRUIDIC_RITUAL_ORACLE_ID)
        faerie_rec = db.by_oracle_id(FAERIE_FENCING_ORACLE_ID)

        by_name = {h["card_name"]: h for h in spec["handlers"]}
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        druidic_expected = (
            "You may mill three cards. Then return up to one creature card "
            "and up to one land card from your graveyard to your hand."
        )
        self.assertIn(druidic_expected, druidic_rec.oracle_text)
        self.assertEqual(
            by_name["Druidic Ritual"]["nodes"][0]["match"]["exact_material"],
            druidic_expected,
        )
        self.assertEqual(
            by_name["Faerie Fencing"]["nodes"][0]["match"]["exact_material"],
            faerie_rec.oracle_text,
        )

        registry = default_semantic_choice_registry()
        for op in (
            DRUIDIC_RITUAL_OP,
            DRUIDIC_RITUAL_CREATURE_OP,
            DRUIDIC_RITUAL_LAND_OP,
            FAERIE_FENCING_OP,
        ):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

    def test_stack_effect_binding_p2_sb_257(self) -> None:
        faerie = _make_card(
            "1",
            "obj_faerie",
            "Faerie Miscreant",
            FAERIE_ORACLE_ID,
            "p1",
            zone="battlefield",
            type_line="Creature — Faerie Rogue",
        )
        state = _make_state([faerie])
        host = _FakeSink(state)

        item_dr = _make_item("stk_dr", "p1", DRUIDIC_RITUAL_OP, label="Druidic Ritual")
        _, bound_dr = _bind_original_occurrence_result(
            host, item_dr, {"op": DRUIDIC_RITUAL_OP}
        )
        self.assertEqual(bound_dr["controller"], "p1")
        self.assertEqual(bound_dr["source_ref"], "stk_dr")

        item_ff = _make_item(
            "stk_ff",
            "p1",
            FAERIE_FENCING_OP,
            label="Faerie Fencing",
            context={"x_value": 4},
        )
        _, bound_ff = _bind_original_occurrence_result(
            host, item_ff, {"op": FAERIE_FENCING_OP}
        )
        self.assertEqual(bound_ff["controller"], "p1")
        self.assertEqual(bound_ff["x_value"], 4)
        self.assertTrue(bound_ff["controlled_faerie_on_cast"])

    def test_druidic_ritual_mill_yes_and_return_both_p2_sb_257(self) -> None:
        # Library bottom-to-top: [filler, land_top2, creature_top1, instant_top0]
        filler = _make_card("1", "obj_filler", "Filler", INSTANT_ORACLE_ID, "p1", zone="library", type_line="Instant")
        land_top = _make_card("2", "obj_land_top", "Forest", LAND_ORACLE_ID, "p1", zone="library", type_line="Basic Land — Forest")
        creat_top = _make_card("3", "obj_creat_top", "Grizzly Bears", BEAR_ORACLE_ID, "p1", zone="library", type_line="Creature — Bear")
        inst_top = _make_card("4", "obj_inst_top", "Opt", INSTANT_ORACLE_ID, "p1", zone="library", type_line="Instant")
        state = _make_state([filler, land_top, creat_top, inst_top])
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        item = _make_item("stk_dr1", "p1", DRUIDIC_RITUAL_OP, label="Druidic Ritual")

        mill_handler = registry.handler_for_operation(DRUIDIC_RITUAL_OP)
        prep_mill = mill_handler.prepare(sink, item, {"op": DRUIDIC_RITUAL_OP, "controller": "p1", "source_ref": "stk_dr1"})
        self.assertIsNotNone(prep_mill.request)
        comp_mill = mill_handler.complete(
            sink, item, prep_mill.continuation_effect, prep_mill.request, "yes"
        )
        self.assertEqual(len(comp_mill.intents), 1)
        self.assertIsInstance(comp_mill.intents[0], DruidicRitualMillIntent)
        self.assertEqual(len(comp_mill.prepend_effects), 2)
        self.assertEqual(comp_mill.prepend_effects[0]["op"], DRUIDIC_RITUAL_CREATURE_OP)
        self.assertEqual(comp_mill.prepend_effects[1]["op"], DRUIDIC_RITUAL_LAND_OP)

        _, mill_res = execute_creation_intent(sink, comp_mill.intents[0])
        self.assertEqual(mill_res["milled_count"], 3)
        self.assertEqual(mill_res["milled_refs"], ["obj_inst_top", "obj_creat_top", "obj_land_top"])
        self.assertEqual(filler.zone, "library")
        self.assertEqual(state.events[-1].code, DRUIDIC_RITUAL_MILL_EVENT)

        # Now return the milled creature and land
        creat_handler = registry.handler_for_operation(DRUIDIC_RITUAL_CREATURE_OP)
        prep_creat = creat_handler.prepare(sink, item, comp_mill.prepend_effects[0])
        self.assertEqual(prep_creat.request.choice.legal_refs, ("obj_creat_top",))
        comp_creat = creat_handler.complete(
            sink, item, prep_creat.continuation_effect, prep_creat.request, "obj_creat_top"
        )
        execute_creation_intent(sink, comp_creat.intents[0])
        self.assertEqual(creat_top.zone, "hand")
        self.assertEqual(state.events[-1].code, DRUIDIC_RITUAL_RETURN_EVENT)

        land_handler = registry.handler_for_operation(DRUIDIC_RITUAL_LAND_OP)
        prep_land = land_handler.prepare(sink, item, comp_mill.prepend_effects[1])
        self.assertEqual(prep_land.request.choice.legal_refs, ("obj_land_top",))
        comp_land = land_handler.complete(
            sink, item, prep_land.continuation_effect, prep_land.request, "obj_land_top"
        )
        execute_creation_intent(sink, comp_land.intents[0])
        self.assertEqual(land_top.zone, "hand")

    def test_druidic_ritual_mill_no_and_empty_graveyard_p2_sb_257(self) -> None:
        lib_card = _make_card("1", "obj_lib", "Forest", LAND_ORACLE_ID, "p1", zone="library", type_line="Basic Land — Forest")
        state = _make_state([lib_card])
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        item = _make_item("stk_dr2", "p1", DRUIDIC_RITUAL_OP, label="Druidic Ritual")

        mill_handler = registry.handler_for_operation(DRUIDIC_RITUAL_OP)
        prep_mill = mill_handler.prepare(sink, item, {"op": DRUIDIC_RITUAL_OP, "controller": "p1", "source_ref": "stk_dr2"})
        comp_mill = mill_handler.complete(
            sink, item, prep_mill.continuation_effect, prep_mill.request, "no"
        )
        self.assertEqual(comp_mill.intents, ())
        self.assertEqual(lib_card.zone, "library")

        creat_handler = registry.handler_for_operation(DRUIDIC_RITUAL_CREATURE_OP)
        prep_creat = creat_handler.prepare(sink, item, comp_mill.prepend_effects[0])
        self.assertIsNone(prep_creat.request)
        self.assertIsNotNone(prep_creat.auto_continue)
        self.assertFalse(prep_creat.continuation_effect)

        land_handler = registry.handler_for_operation(DRUIDIC_RITUAL_LAND_OP)
        prep_land = land_handler.prepare(sink, item, comp_mill.prepend_effects[1])
        self.assertIsNone(prep_land.request)
        self.assertIsNotNone(prep_land.auto_continue)
        self.assertFalse(prep_land.continuation_effect)

    def test_druidic_ritual_decline_and_illegal_choices_p2_sb_257(self) -> None:
        own_bear = _make_card("1", "obj_own_bear", "Bear", BEAR_ORACLE_ID, "p1", zone="graveyard", type_line="Creature — Bear")
        opp_bear = _make_card("2", "obj_opp_bear", "Opp Bear", BEAR_ORACLE_ID, "p2", zone="graveyard", type_line="Creature — Bear")
        own_land = _make_card("3", "obj_own_land", "Forest", LAND_ORACLE_ID, "p1", zone="graveyard", type_line="Basic Land — Forest")
        state = _make_state([own_bear, opp_bear, own_land])
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        item = _make_item("stk_dr3", "p1", DRUIDIC_RITUAL_OP, label="Druidic Ritual")

        self.assertEqual(legal_graveyard_cards_of_type(sink, "p1", "creature"), ("obj_own_bear",))
        self.assertEqual(legal_graveyard_cards_of_type(sink, "p1", "land"), ("obj_own_land",))

        creat_handler = registry.handler_for_operation(DRUIDIC_RITUAL_CREATURE_OP)
        prep = creat_handler.prepare(sink, item, {"op": DRUIDIC_RITUAL_CREATURE_OP, "controller": "p1", "source_ref": "stk_dr3"})
        # Declining optional return
        comp_decline = creat_handler.complete(sink, item, prep.continuation_effect, prep.request, [])
        self.assertEqual(comp_decline.intents, ())
        # Selecting opponent card raises
        with self.assertRaises(SemanticChoiceError):
            creat_handler.complete(sink, item, prep.continuation_effect, prep.request, "obj_opp_bear")

        # Return intent fizzles if card left graveyard
        own_bear.zone = "exile"
        _, res = execute_creation_intent(
            sink,
            DruidicRitualReturnIntent(
                controller="p1",
                source_ref="stk_dr3",
                target_card_ref="obj_own_bear",
                required_type="creature",
            ),
        )
        self.assertFalse(res["returned"])

    def test_druidic_ritual_mill_smaller_library_p2_sb_257(self) -> None:
        only_card = _make_card("1", "obj_only", "Opt", INSTANT_ORACLE_ID, "p1", zone="library", type_line="Instant")
        state = _make_state([only_card])
        sink = _FakeSink(state)
        _, res = execute_creation_intent(
            sink, DruidicRitualMillIntent(controller="p1", source_ref="stk_dr4", count=3)
        )
        self.assertEqual(res["milled_count"], 1)
        self.assertEqual(only_card.zone, "graveyard")

    def test_faerie_fencing_without_and_with_faerie_snapshot_p2_sb_257(self) -> None:
        target = _make_card("1", "obj_target", "Hill Giant", BEAR_ORACLE_ID, "p2", zone="battlefield", type_line="Creature — Giant")
        faerie = _make_card("2", "obj_faerie", "Faerie Miscreant", FAERIE_ORACLE_ID, "p1", zone="battlefield", type_line="Creature — Faerie Rogue")
        state = _make_state([target, faerie])
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(FAERIE_FENCING_OP)

        # Case 1: cast-time snapshot True, then Faerie dies before resolution -> still gets -3/-3 bonus!
        item1 = _make_item(
            "stk_ff1",
            "p1",
            FAERIE_FENCING_OP,
            label="Faerie Fencing",
            context={"x_value": 2, "controlled_faerie_on_cast": True},
        )
        prep1 = handler.prepare(
            sink,
            item1,
            {"op": FAERIE_FENCING_OP, "controller": "p1", "source_ref": "stk_ff1", "x_value": 2, "controlled_faerie_on_cast": True},
        )
        faerie.zone = "graveyard"
        comp1 = handler.complete(sink, item1, prep1.continuation_effect, prep1.request, "obj_target")
        self.assertIsInstance(comp1.intents[0], FaerieFencingIntent)
        _, res1 = execute_creation_intent(sink, comp1.intents[0])
        self.assertFalse(res1["fizzled"])
        self.assertTrue(res1["bonus_applied"])
        self.assertEqual(res1["power_delta"], -5)
        self.assertEqual(res1["toughness_delta"], -5)
        self.assertEqual(state.events[-1].code, FAERIE_FENCING_EVENT)
        self.assertEqual(len(state.players["p1"].stats[FAERIE_FENCING_STATS_KEY]), 1)

        # Case 2: cast-time snapshot False, even though a Faerie is on battlefield now -> NO bonus!
        faerie.zone = "battlefield"
        item2 = _make_item(
            "stk_ff2",
            "p1",
            FAERIE_FENCING_OP,
            label="Faerie Fencing",
            context={"x_value": 2, "controlled_faerie_on_cast": False},
        )
        prep2 = handler.prepare(
            sink,
            item2,
            {"op": FAERIE_FENCING_OP, "controller": "p1", "source_ref": "stk_ff2", "x_value": 2, "controlled_faerie_on_cast": False},
        )
        comp2 = handler.complete(sink, item2, prep2.continuation_effect, prep2.request, "obj_target")
        _, res2 = execute_creation_intent(sink, comp2.intents[0])
        self.assertFalse(res2["bonus_applied"])
        self.assertEqual(res2["power_delta"], -2)
        self.assertEqual(res2["toughness_delta"], -2)

    def test_faerie_fencing_fizzle_empty_and_illegal_target_p2_sb_257(self) -> None:
        state_empty = _make_state([])
        sink_empty = _FakeSink(state_empty)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(FAERIE_FENCING_OP)
        item = _make_item("stk_ff3", "p1", FAERIE_FENCING_OP, label="Faerie Fencing", context={"x_value": 1})

        prep_empty = handler.prepare(
            sink_empty, item, {"op": FAERIE_FENCING_OP, "controller": "p1", "source_ref": "stk_ff3"}
        )
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)
        self.assertFalse(prep_empty.continuation_effect)

        land = _make_card("1", "obj_land", "Swamp", LAND_ORACLE_ID, "p2", zone="battlefield", type_line="Basic Land — Swamp")
        creature = _make_card("2", "obj_creat", "Bear", BEAR_ORACLE_ID, "p2", zone="battlefield", type_line="Creature — Bear")
        state = _make_state([land, creature])
        sink = _FakeSink(state)
        prep = handler.prepare(sink, item, {"op": FAERIE_FENCING_OP, "controller": "p1", "source_ref": "stk_ff3", "x_value": 1})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, "obj_land")

        # Fizzle when target leaves battlefield before execution
        creature.zone = "graveyard"
        _, res = execute_creation_intent(
            sink,
            FaerieFencingIntent(
                controller="p1",
                source_ref="stk_ff3",
                target_creature_ref="obj_creat",
                x_value=3,
                controlled_faerie=True,
                turn_sequence=3,
            ),
        )
        self.assertTrue(res["fizzled"])
        self.assertEqual(res["power_delta"], 0)
        self.assertEqual(res["toughness_delta"], 0)


if __name__ == "__main__":
    unittest.main()
