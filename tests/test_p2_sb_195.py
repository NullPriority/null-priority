"""Unit tests for P2 Stage B batch ``p2-sb-195`` (bundle ``p2-b5-15``).

Covers:
1. Cruel Alliance (``6897f9e0-f654-4c0a-9fda-2ad4e264bf9a``)
2. Doomfall (``ba2c2a65-256a-46db-bf2b-b02b7d114a42``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, PlayerState, StackItem
from quorune.rules.casting.additional_tap_costs import TeamworkDeclaration
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.bounce_exile_cruel_doomfall_runtime import (
    CRUEL_ALLIANCE_NAME,
    CRUEL_ALLIANCE_OP,
    CRUEL_ALLIANCE_ORACLE_ID,
    CRUEL_ALLIANCE_TEAMWORK_OP,
    DOOMFALL_EXILE_CREATURE_OP,
    DOOMFALL_EXILE_HAND_CARD_OP,
    DOOMFALL_MODE_EXILE_CREATURE,
    DOOMFALL_MODE_EXILE_HAND_NONLAND,
    DOOMFALL_NAME,
    DOOMFALL_OP,
    DOOMFALL_ORACLE_ID,
    P2_B5_15_OPS,
    bind_p2_b5_15_effect,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_15.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_195.json"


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
    mana_value: int = 0,
    power: int = 0,
    tapped: bool = False,
    annotations: dict | None = None,
) -> CardInstance:
    ann = dict(annotations or {})
    if type_line:
        ann["type_line"] = type_line
    if mana_value:
        ann["mana_value"] = mana_value
    if power:
        ann["power"] = power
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
    stack: list[StackItem] | None = None,
    p1_life: int = 40,
    p2_life: int = 40,
) -> SimpleNamespace:
    p1 = PlayerState(seat="p1", name="p1", in_game=True, life=p1_life)
    p2 = PlayerState(seat="p2", name="p2", in_game=True, life=p2_life)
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
        stack=list(stack or ()),
        events=[],
        annotations=[],
        turn_order=["p1", "p2"],
        active_player=active_player,
        turn_sequence=turn_sequence,
        turn_history=SimpleNamespace(schema_version=1, turn_sequence=turn_sequence),
        revision=1,
        phase="main1",
        step="main1",
    )
    return SimpleNamespace(
        state=state,
        actor=active_player,
        card_db=None,
    )


class TestP2Sb195(unittest.TestCase):
    def test_wire_spec_registry_and_fragment_p2_sb_195(self) -> None:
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
        ca_rec = db.lookup(CRUEL_ALLIANCE_NAME)
        df_rec = db.lookup(DOOMFALL_NAME)
        self.assertEqual(ca_rec.oracle_id, CRUEL_ALLIANCE_ORACLE_ID)
        self.assertEqual(df_rec.oracle_id, DOOMFALL_ORACLE_ID)

        registry = default_semantic_choice_registry()
        for op in P2_B5_15_OPS:
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing handler for {op}")

        if FRAGMENT_PATH.exists():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(frag["schema_version"], 1)
            self.assertEqual(frag["batch_id"], "p2-sb-195")
            self.assertNotIn("test_modules", frag)
            self.assertEqual(
                {c["name"]: c["oracle_id"] for c in frag["cards"]},
                {
                    CRUEL_ALLIANCE_NAME: CRUEL_ALLIANCE_ORACLE_ID,
                    DOOMFALL_NAME: DOOMFALL_ORACLE_ID,
                },
            )

    def test_cruel_alliance_without_teamwork_mv_cap_p2_sb_195(self) -> None:
        spell = _make_card(
            "100",
            "spell:cruel",
            CRUEL_ALLIANCE_ORACLE_ID,
            CRUEL_ALLIANCE_NAME,
            zone="stack",
            type_line="Sorcery",
        )
        small = _make_card(
            "101",
            "bf:small",
            CRUEL_ALLIANCE_ORACLE_ID,
            "Small Bear",
            owner="p2",
            controller="p2",
            type_line="Creature — Bear",
            mana_value=3,
            power=2,
        )
        big = _make_card(
            "102",
            "bf:big",
            CRUEL_ALLIANCE_ORACLE_ID,
            "Big Dragon",
            owner="p2",
            controller="p2",
            type_line="Creature — Dragon",
            mana_value=5,
            power=5,
        )
        stack_item = StackItem(
            ref="stack:1",
            stack_id="1",
            label=CRUEL_ALLIANCE_NAME,
            kind="spell",
            controller="p1",
            source_object_id="100",
            context={"effects": []},
        )
        sink = _make_sink([spell, small, big], stack=[stack_item], p1_life=30)
        registry = default_semantic_choice_registry()

        tw_handler = registry.handler_for_operation(CRUEL_ALLIANCE_TEAMWORK_OP)
        tw_prep = tw_handler.prepare(
            {
                "op": CRUEL_ALLIANCE_TEAMWORK_OP,
                "p2_b5_15_version": 1,
                "_actor": "p1",
                "_source_ref": "spell:cruel",
            },
            sink,
        )
        self.assertIsNone(tw_prep.request)
        self.assertIsInstance(tw_prep.preparation_intents[0].declaration, TeamworkDeclaration)
        self.assertFalse(tw_prep.preparation_intents[0].declaration.declared)
        execute_creation_intent(sink, tw_prep.preparation_intents[0])
        self.assertFalse(stack_item.context.get("teamwork_used", False))

        ca_handler = registry.handler_for_operation(CRUEL_ALLIANCE_OP)
        prep = ca_handler.prepare(
            {
                "op": CRUEL_ALLIANCE_OP,
                "p2_b5_15_version": 1,
                "_actor": "p1",
                "_source_ref": "spell:cruel",
            },
            sink,
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("bf:small",))

        with self.assertRaises(SemanticChoiceError):
            ca_handler.complete(prep.continuation_effect, {"target_ref": "bf:big"}, sink)

        done = ca_handler.complete(prep.continuation_effect, {"target_ref": "bf:small"}, sink)
        execute_creation_intent(sink, done.intents[0])
        self.assertEqual(small.zone, "exile")
        self.assertEqual(big.zone, "battlefield")
        self.assertEqual(sink.state.players["p1"].life, 30)
        self.assertTrue(all(isinstance(ev, Event) for ev in sink.state.events))

    def test_cruel_alliance_with_teamwork_upgrade_p2_sb_195(self) -> None:
        spell = _make_card(
            "200",
            "spell:cruel",
            CRUEL_ALLIANCE_ORACLE_ID,
            CRUEL_ALLIANCE_NAME,
            zone="stack",
            type_line="Sorcery",
        )
        ally_a = _make_card(
            "201",
            "bf:ally_a",
            CRUEL_ALLIANCE_ORACLE_ID,
            "Ally One",
            type_line="Creature — Human",
            mana_value=1,
            power=1,
        )
        ally_b = _make_card(
            "202",
            "bf:ally_b",
            CRUEL_ALLIANCE_ORACLE_ID,
            "Ally Two",
            type_line="Creature — Human",
            mana_value=1,
            power=1,
        )
        big = _make_card(
            "203",
            "bf:big",
            CRUEL_ALLIANCE_ORACLE_ID,
            "Big Dragon",
            owner="p2",
            controller="p2",
            type_line="Creature — Dragon",
            mana_value=5,
            power=5,
        )
        stack_item = StackItem(
            ref="stack:2",
            stack_id="2",
            label=CRUEL_ALLIANCE_NAME,
            kind="spell",
            controller="p1",
            source_object_id="200",
            context={"effects": []},
        )
        sink = _make_sink([spell, ally_a, ally_b, big], stack=[stack_item], p1_life=25)
        registry = default_semantic_choice_registry()

        tw_handler = registry.handler_for_operation(CRUEL_ALLIANCE_TEAMWORK_OP)
        tw_prep = tw_handler.prepare(
            {
                "op": CRUEL_ALLIANCE_TEAMWORK_OP,
                "p2_b5_15_version": 1,
                "_actor": "p1",
                "_source_ref": "spell:cruel",
            },
            sink,
        )
        self.assertIsNotNone(tw_prep.request)
        tw_done = tw_handler.complete(
            tw_prep.continuation_effect,
            {"declared": True, "tap_refs": ["bf:ally_a", "bf:ally_b"]},
            sink,
        )
        self.assertTrue(tw_done.intents[0].declaration.declared)
        execute_creation_intent(sink, tw_done.intents[0])
        self.assertTrue(ally_a.tapped)
        self.assertTrue(ally_b.tapped)
        self.assertTrue(stack_item.context.get("teamwork_used"))

        ca_handler = registry.handler_for_operation(CRUEL_ALLIANCE_OP)
        prep = ca_handler.prepare(
            {
                "op": CRUEL_ALLIANCE_OP,
                "p2_b5_15_version": 1,
                "_actor": "p1",
                "_source_ref": "spell:cruel",
            },
            sink,
        )
        self.assertIn("bf:big", prep.request.choice.legal_refs)
        done = ca_handler.complete(prep.continuation_effect, {"target_ref": "bf:big"}, sink)
        execute_creation_intent(sink, done.intents[0])
        self.assertEqual(big.zone, "exile")
        self.assertEqual(sink.state.players["p1"].life, 28)

    def test_cruel_alliance_teamwork_validation_errors_p2_sb_195(self) -> None:
        spell = _make_card(
            "300",
            "spell:cruel",
            CRUEL_ALLIANCE_ORACLE_ID,
            CRUEL_ALLIANCE_NAME,
            zone="stack",
            type_line="Sorcery",
        )
        weak = _make_card(
            "301",
            "bf:weak",
            CRUEL_ALLIANCE_ORACLE_ID,
            "Weakling",
            type_line="Creature — Goblin",
            power=1,
        )
        tapped = _make_card(
            "302",
            "bf:tapped",
            CRUEL_ALLIANCE_ORACLE_ID,
            "Tired Knight",
            type_line="Creature — Knight",
            power=3,
            tapped=True,
        )
        opp_creature = _make_card(
            "303",
            "bf:opp",
            CRUEL_ALLIANCE_ORACLE_ID,
            "Opponent Beast",
            owner="p2",
            controller="p2",
            type_line="Creature — Beast",
            power=4,
        )
        sink = _make_sink([spell, weak, tapped, opp_creature])
        registry = default_semantic_choice_registry()
        tw_handler = registry.handler_for_operation(CRUEL_ALLIANCE_TEAMWORK_OP)
        effect = {
            "op": CRUEL_ALLIANCE_TEAMWORK_OP,
            "p2_b5_15_version": 1,
            "_actor": "p1",
            "_source_ref": "spell:cruel",
        }

        with self.assertRaises(SemanticChoiceError):
            tw_handler.complete(effect, {"declared": True, "tap_refs": ["bf:weak"]}, sink)
        with self.assertRaises(SemanticChoiceError):
            tw_handler.complete(effect, {"declared": True, "tap_refs": ["bf:weak", "bf:weak"]}, sink)
        with self.assertRaises(SemanticChoiceError):
            tw_handler.complete(effect, {"declared": True, "tap_refs": ["bf:tapped"]}, sink)
        with self.assertRaises(SemanticChoiceError):
            tw_handler.complete(effect, {"declared": True, "tap_refs": ["bf:opp"]}, sink)
        with self.assertRaises(SemanticChoiceError):
            tw_handler.complete(effect, {"declared": False, "tap_refs": ["bf:weak"]}, sink)

    def test_doomfall_mode_exile_creature_opponent_chooses_p2_sb_195(self) -> None:
        caster_creature = _make_card(
            "401",
            "bf:mine",
            DOOMFALL_ORACLE_ID,
            "My Bird",
            owner="p1",
            controller="p1",
            type_line="Creature — Bird",
        )
        opp_a = _make_card(
            "402",
            "bf:opp_a",
            DOOMFALL_ORACLE_ID,
            "Opp Wolf",
            owner="p2",
            controller="p2",
            type_line="Creature — Wolf",
        )
        opp_b = _make_card(
            "403",
            "bf:opp_b",
            DOOMFALL_ORACLE_ID,
            "Opp Bear",
            owner="p2",
            controller="p2",
            type_line="Creature — Bear",
        )
        sink = _make_sink([caster_creature, opp_a, opp_b])
        registry = default_semantic_choice_registry()

        df_handler = registry.handler_for_operation(DOOMFALL_OP)
        prep = df_handler.prepare(
            {
                "op": DOOMFALL_OP,
                "p2_b5_15_version": 1,
                "_actor": "p1",
                "_source_ref": "spell:doomfall",
            },
            sink,
        )
        done = df_handler.complete(
            prep.continuation_effect,
            {"mode": DOOMFALL_MODE_EXILE_CREATURE, "target_opponent": "p2"},
            sink,
        )
        execute_creation_intent(sink, done.intents[0])
        self.assertEqual(len(done.prepend_effects), 1)
        followup = done.prepend_effects[0]
        self.assertEqual(followup["op"], DOOMFALL_EXILE_CREATURE_OP)
        self.assertEqual(followup["_actor"], "p2")
        self.assertEqual(followup["_controller"], "p1")

        ex_handler = registry.handler_for_operation(DOOMFALL_EXILE_CREATURE_OP)
        ex_prep = ex_handler.prepare(followup, sink)
        self.assertEqual(ex_prep.request.choice.legal_refs, ("bf:opp_a", "bf:opp_b"))
        with self.assertRaises(SemanticChoiceError):
            ex_handler.complete(ex_prep.continuation_effect, {"creature_ref": "bf:mine"}, sink)

        ex_done = ex_handler.complete(
            ex_prep.continuation_effect, {"creature_ref": "bf:opp_b"}, sink
        )
        execute_creation_intent(sink, ex_done.intents[0])
        self.assertEqual(opp_b.zone, "exile")
        self.assertEqual(opp_a.zone, "battlefield")
        self.assertEqual(caster_creature.zone, "battlefield")

    def test_doomfall_mode_reveal_hand_exile_nonland_p2_sb_195(self) -> None:
        opp_land = _make_card(
            "501",
            "hand:land",
            DOOMFALL_ORACLE_ID,
            "Swamp",
            owner="p2",
            controller="p2",
            zone="hand",
            type_line="Basic Land — Swamp",
        )
        opp_spell = _make_card(
            "502",
            "hand:spell",
            DOOMFALL_ORACLE_ID,
            "Thoughtseize",
            owner="p2",
            controller="p2",
            zone="hand",
            type_line="Sorcery",
        )
        sink = _make_sink([opp_land, opp_spell])
        registry = default_semantic_choice_registry()

        df_handler = registry.handler_for_operation(DOOMFALL_OP)
        done = df_handler.prepare(
            {
                "op": DOOMFALL_OP,
                "p2_b5_15_version": 1,
                "_actor": "p1",
                "_source_ref": "spell:doomfall",
                "mode": DOOMFALL_MODE_EXILE_HAND_NONLAND,
                "target_opponent": "p2",
            },
            sink,
        )
        execute_creation_intent(sink, done.preparation_intents[0])
        followup = done.auto_continue.prepend_effects[0]
        self.assertEqual(followup["op"], DOOMFALL_EXILE_HAND_CARD_OP)
        self.assertEqual(followup["_actor"], "p1")

        hc_handler = registry.handler_for_operation(DOOMFALL_EXILE_HAND_CARD_OP)
        hc_prep = hc_handler.prepare(followup, sink)
        self.assertEqual(
            hc_prep.request.public_context["revealed_refs"],
            ("hand:land", "hand:spell"),
        )
        self.assertEqual(hc_prep.request.choice.legal_refs, ("hand:spell",))
        with self.assertRaises(SemanticChoiceError):
            hc_handler.complete(hc_prep.continuation_effect, {"chosen_ref": "hand:land"}, sink)

        hc_done = hc_handler.complete(
            hc_prep.continuation_effect, {"chosen_ref": "hand:spell"}, sink
        )
        execute_creation_intent(sink, hc_done.intents[0])
        self.assertEqual(opp_spell.zone, "exile")
        self.assertEqual(opp_land.zone, "hand")

    def test_doomfall_empty_nonland_hand_auto_continues_p2_sb_195(self) -> None:
        opp_land = _make_card(
            "601",
            "hand:only_land",
            DOOMFALL_ORACLE_ID,
            "Plains",
            owner="p2",
            controller="p2",
            zone="hand",
            type_line="Basic Land — Plains",
        )
        sink = _make_sink([opp_land])
        registry = default_semantic_choice_registry()
        hc_handler = registry.handler_for_operation(DOOMFALL_EXILE_HAND_CARD_OP)
        hc_prep = hc_handler.prepare(
            {
                "op": DOOMFALL_EXILE_HAND_CARD_OP,
                "p2_b5_15_version": 1,
                "_actor": "p1",
                "_source_ref": "spell:doomfall",
                "target_opponent": "p2",
            },
            sink,
        )
        self.assertIsNone(hc_prep.request)
        self.assertEqual(hc_prep.auto_continue.reason, "no_nonland_cards_in_hand")
        execute_creation_intent(sink, hc_prep.preparation_intents[0])
        self.assertEqual(opp_land.zone, "hand")
        self.assertTrue(any(ev.code == "p2.b5_15.doomfall.hand_revealed" for ev in sink.state.events))

    def test_stack_effect_binding_p2_sb_195(self) -> None:
        spell = _make_card(
            "701",
            "spell:ca",
            CRUEL_ALLIANCE_ORACLE_ID,
            CRUEL_ALLIANCE_NAME,
            zone="stack",
            type_line="Sorcery",
        )
        item = StackItem(
            ref="stack:701",
            stack_id="701",
            label=CRUEL_ALLIANCE_NAME,
            kind="spell",
            controller="p1",
            source_object_id="701",
            context={"teamwork_used": True, "target_ref": "bf:x"},
        )
        sink = _make_sink([spell], stack=[item])
        bound = bind_p2_b5_15_effect(
            sink,
            item,
            {"op": CRUEL_ALLIANCE_OP, "p2_b5_15_version": 1},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "spell:ca")
        self.assertTrue(bound["teamwork_used"])
        self.assertEqual(bound["target_ref"], "bf:x")
        self.assertIsNone(bind_p2_b5_15_effect(sink, item, {"op": "other_op"}))


if __name__ == "__main__":
    unittest.main()
