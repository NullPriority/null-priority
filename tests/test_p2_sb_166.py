"""Stage B tests for P2 Batch 4 ``p2-sb-166`` (``p2-b4-46``).

Cards covered:
1. Gigantoplasm (``52fdfe4b-10a7-421d-80ea-f6c39013062b``)
2. Grave Peril (``f5a74cee-6b17-4ed4-bc05-94fac53f87d7``)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.model import CardInstance, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.p2_damage_removal_16_choices import (
    GigantoplasmCloneChoiceHandler,
    GigantoplasmSetPtChoiceHandler,
    GravePerilEtbChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_damage_removal_04_runtime import (
    GIGANTOPLASM_CLONED_EVENT,
    GIGANTOPLASM_CLONE_OP,
    GIGANTOPLASM_COPY_STATS_KEY,
    GIGANTOPLASM_DECLINED_EVENT,
    GIGANTOPLASM_NAME,
    GIGANTOPLASM_ORACLE_ID,
    GIGANTOPLASM_PT_OVERRIDE_STATS_KEY,
    GIGANTOPLASM_SET_PT_EVENT,
    GIGANTOPLASM_SET_PT_NOOP_EVENT,
    GIGANTOPLASM_SET_PT_OP,
    GIGANTOPLASM_X_ABILITY_TEXT,
    GRAVE_PERIL_ETB_OP,
    GRAVE_PERIL_NAME,
    GRAVE_PERIL_ORACLE_ID,
    GRAVE_PERIL_RESOLVED_EVENT,
    GRAVE_PERIL_SKIPPED_EVENT,
    GRAVE_PERIL_STATS_KEY,
    GigantoplasmCloneIntent,
    GigantoplasmSetPtIntent,
    GravePerilEtbIntent,
    P2_B4_46_INTENT_TYPES,
    bind_p2_b4_46_effect,
    gigantoplasm_copied_profile,
    gigantoplasm_effective_base_pt,
    grave_peril_should_trigger,
    legal_copy_targets_for_gigantoplasm,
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


def _make_sink(cards: list[CardInstance], active_seat: str = "p1") -> SimpleNamespace:
    players = {
        "p1": PlayerState(seat="p1", name="P1", in_game=True, life=40, stats={}),
        "p2": PlayerState(seat="p2", name="P2", in_game=True, life=40, stats={}),
    }
    state = SimpleNamespace(
        cards={card.object_id: card for card in cards},
        players=players,
        events=[],
        turn_order=("p1", "p2"),
        turn_number=1,
        turn_sequence=1,
        active_seat=active_seat,
    )

    def move_card(object_id: str, dest: str, *, controller: str | None = None, reason: str = "") -> None:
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


class TestP2Sb166(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_166(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_46.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        names = [h["card_name"] for h in data["handlers"]]
        self.assertEqual(names, [GIGANTOPLASM_NAME, GRAVE_PERIL_NAME])
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            self.assertTrue(all(node["lowerable"] for node in handler["nodes"]))

        registry = default_semantic_choice_registry()
        for op in (GIGANTOPLASM_CLONE_OP, GIGANTOPLASM_SET_PT_OP, GRAVE_PERIL_ETB_OP):
            self.assertIsNotNone(registry.handler_for_operation(op))
        for intent_cls in P2_B4_46_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_gigantoplasm_clone_and_copy_chain_p2_sb_166(self) -> None:
        gp1 = _make_card(
            "oid-gp1",
            "ref-gp1",
            GIGANTOPLASM_ORACLE_ID,
            GIGANTOPLASM_NAME,
            "battlefield",
            "p1",
            annotations={"type_line": "Creature — Shapeshifter", "power": "0", "toughness": "0"},
        )
        bear = _make_card(
            "oid-bear",
            "ref-bear",
            "00000000-0000-0000-0000-000000000001",
            "Runeclaw Bear",
            "battlefield",
            "p2",
            annotations={
                "type_line": "Creature — Bear",
                "power": "2",
                "toughness": "2",
                "mana_cost": "{1}{G}",
                "colors": ["G"],
            },
        )
        sink = _make_sink([gp1, bear], active_seat="p1")
        legal = legal_copy_targets_for_gigantoplasm(sink, "ref-gp1")
        self.assertEqual(legal, ("ref-bear",))

        handler = GigantoplasmCloneChoiceHandler()
        prep = handler.prepare(
            {
                "op": GIGANTOPLASM_CLONE_OP,
                "p2_b4_46_version": 1,
                "_actor": "p1",
                "_source_object_id": "oid-gp1",
                "_source_ref": "ref-gp1",
            },
            sink,
        )
        self.assertIsNotNone(prep.request)
        comp = handler.complete(
            dict(prep.continuation_effect),
            {"chosen_ref": "ref-bear"},
            sink,
        )
        self.assertEqual(len(comp.intents), 1)
        res = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(res["copied"])
        self.assertEqual(sink.state.events[-1]["kind"], GIGANTOPLASM_CLONED_EVENT)
        profile = gigantoplasm_copied_profile(sink, "oid-gp1")
        self.assertIsNotNone(profile)
        self.assertEqual(profile["name"], "Runeclaw Bear")
        self.assertIn(GIGANTOPLASM_X_ABILITY_TEXT, profile["gained_abilities"])
        self.assertFalse(profile["is_token"])
        self.assertEqual(gigantoplasm_effective_base_pt(sink, "oid-gp1"), (2, 2))
        self.assertEqual(len(sink.state.players["p1"].stats[GIGANTOPLASM_COPY_STATS_KEY]), 1)

        # Activate {X}: base P/T X/X with X=5, then overwrite with X=7.
        set_handler = GigantoplasmSetPtChoiceHandler()
        prep5 = set_handler.prepare(
            {
                "op": GIGANTOPLASM_SET_PT_OP,
                "p2_b4_46_version": 1,
                "_actor": "p1",
                "_source_object_id": "oid-gp1",
                "_source_ref": "ref-gp1",
                "x_value": 5,
            },
            sink,
        )
        self.assertIsNone(prep5.request)
        execute_creation_intent(sink, prep5.preparation_intents[0])
        self.assertEqual(gigantoplasm_effective_base_pt(sink, "oid-gp1"), (5, 5))
        self.assertEqual(sink.state.events[-1]["kind"], GIGANTOPLASM_SET_PT_EVENT)

        execute_creation_intent(
            sink,
            GigantoplasmSetPtIntent(
                controller="p1",
                source_ref="ref-gp1",
                source_object_id="oid-gp1",
                x_value=7,
                turn_sequence=1,
            ),
        )
        self.assertEqual(gigantoplasm_effective_base_pt(sink, "oid-gp1"), (7, 7))
        self.assertEqual(len(sink.state.players["p1"].stats[GIGANTOPLASM_PT_OVERRIDE_STATS_KEY]), 2)

        # Second Gigantoplasm copies first: gets Bear 2/2 + X ability, NOT 7/7!
        gp2 = _make_card(
            "oid-gp2",
            "ref-gp2",
            GIGANTOPLASM_ORACLE_ID,
            GIGANTOPLASM_NAME,
            "battlefield",
            "p1",
            annotations={"type_line": "Creature — Shapeshifter", "power": "0", "toughness": "0"},
        )
        sink.state.cards[gp2.object_id] = gp2
        execute_creation_intent(
            sink,
            GigantoplasmCloneIntent(
                controller="p1",
                source_ref="ref-gp2",
                source_object_id="oid-gp2",
                chosen_ref="ref-gp1",
                turn_sequence=1,
            ),
        )
        self.assertEqual(gigantoplasm_effective_base_pt(sink, "oid-gp2"), (2, 2))
        gp2_profile = gigantoplasm_copied_profile(sink, "oid-gp2")
        self.assertIn(GIGANTOPLASM_X_ABILITY_TEXT, gp2_profile["gained_abilities"])

    def test_gigantoplasm_decline_and_non_creature_noop_p2_sb_166(self) -> None:
        gp = _make_card(
            "oid-gp",
            "ref-gp",
            GIGANTOPLASM_ORACLE_ID,
            GIGANTOPLASM_NAME,
            "battlefield",
            "p1",
            annotations={"type_line": "Creature — Shapeshifter", "power": "0", "toughness": "0"},
        )
        sink = _make_sink([gp], active_seat="p1")
        handler = GigantoplasmCloneChoiceHandler()
        prep = handler.prepare(
            {
                "op": GIGANTOPLASM_CLONE_OP,
                "p2_b4_46_version": 1,
                "_actor": "p1",
                "_source_object_id": "oid-gp",
                "_source_ref": "ref-gp",
            },
            sink,
        )
        self.assertIsNone(prep.request)
        res = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertFalse(res["copied"])
        self.assertEqual(sink.state.events[-1]["kind"], GIGANTOPLASM_DECLINED_EVENT)

        # If permanent stops being a creature, {X}: base P/T X/X is a no-op.
        gp.annotations["type_line"] = "Land — Forest"
        res_noop = execute_creation_intent(
            sink,
            GigantoplasmSetPtIntent(
                controller="p1",
                source_ref="ref-gp",
                source_object_id="oid-gp",
                x_value=4,
                turn_sequence=1,
            ),
        )
        self.assertFalse(res_noop["applied"])
        self.assertEqual(sink.state.events[-1]["kind"], GIGANTOPLASM_SET_PT_NOOP_EVENT)
        self.assertIsNone(gigantoplasm_effective_base_pt(sink, "oid-gp"))

    def test_grave_peril_triggers_and_simultaneous_etb_p2_sb_166(self) -> None:
        gp = _make_card(
            "oid-peril",
            "ref-peril",
            GRAVE_PERIL_ORACLE_ID,
            GRAVE_PERIL_NAME,
            "battlefield",
            "p1",
            annotations={"type_line": "Enchantment", "mana_cost": "{1}{B}", "colors": ["B"]},
        )
        black_c = _make_card(
            "oid-black",
            "ref-black",
            "00000000-0000-0000-0000-000000000002",
            "Black Knight",
            "battlefield",
            "p2",
            annotations={"type_line": "Creature — Human Knight", "mana_cost": "{B}{B}", "colors": ["B"]},
        )
        white_c1 = _make_card(
            "oid-w1",
            "ref-w1",
            "00000000-0000-0000-0000-000000000003",
            "White Knight",
            "battlefield",
            "p2",
            annotations={"type_line": "Creature — Human Knight", "mana_cost": "{W}{W}", "colors": ["W"]},
        )
        white_c2 = _make_card(
            "oid-w2",
            "ref-w2",
            "00000000-0000-0000-0000-000000000004",
            "Silver Knight",
            "battlefield",
            "p2",
            annotations={"type_line": "Creature — Human Knight", "mana_cost": "{W}{W}", "colors": ["W"]},
        )
        artifact = _make_card(
            "oid-art",
            "ref-art",
            "00000000-0000-0000-0000-000000000005",
            "Sol Ring",
            "battlefield",
            "p2",
            annotations={"type_line": "Artifact", "mana_cost": "{1}", "colors": []},
        )
        sink = _make_sink([gp, black_c, white_c1, white_c2, artifact], active_seat="p1")

        self.assertFalse(grave_peril_should_trigger(sink, "oid-black"))
        self.assertFalse(grave_peril_should_trigger(sink, "oid-art"))
        self.assertTrue(grave_peril_should_trigger(sink, "oid-w1"))
        self.assertTrue(grave_peril_should_trigger(sink, "oid-w2"))

        # First trigger resolves: sacrifices Grave Peril and destroys white_c1.
        handler = GravePerilEtbChoiceHandler()
        prep1 = handler.prepare(
            {
                "op": GRAVE_PERIL_ETB_OP,
                "p2_b4_46_version": 1,
                "_actor": "p1",
                "_source_object_id": "oid-peril",
                "_source_ref": "ref-peril",
                "entering_object_id": "oid-w1",
                "entering_ref": "ref-w1",
            },
            sink,
        )
        self.assertIsNone(prep1.request)
        res1 = execute_creation_intent(sink, prep1.preparation_intents[0])
        self.assertTrue(res1["sacrificed"])
        self.assertTrue(res1["destroyed"])
        self.assertEqual(gp.zone, "graveyard")
        self.assertEqual(white_c1.zone, "graveyard")
        self.assertEqual(sink.state.events[-1]["kind"], GRAVE_PERIL_RESOLVED_EVENT)
        self.assertEqual(len(sink.state.players["p1"].stats[GRAVE_PERIL_STATS_KEY]), 1)

        # Second trigger (e.g. simultaneous ETB or earlier LIFO trigger): Grave Peril is gone -> skipped.
        res2 = execute_creation_intent(
            sink,
            GravePerilEtbIntent(
                controller="p1",
                source_ref="ref-peril",
                source_object_id="oid-peril",
                entering_ref="ref-w2",
                entering_object_id="oid-w2",
                turn_sequence=1,
            ),
        )
        self.assertFalse(res2["sacrificed"])
        self.assertFalse(res2["destroyed"])
        self.assertEqual(white_c2.zone, "battlefield")
        self.assertEqual(sink.state.events[-1]["kind"], GRAVE_PERIL_SKIPPED_EVENT)

    def test_grave_peril_indestructible_and_stack_binding_p2_sb_166(self) -> None:
        gp = _make_card(
            "oid-peril",
            "ref-peril",
            GRAVE_PERIL_ORACLE_ID,
            GRAVE_PERIL_NAME,
            "battlefield",
            "p1",
            annotations={"type_line": "Enchantment", "mana_cost": "{1}{B}", "colors": ["B"]},
        )
        ind_c = _make_card(
            "oid-ind",
            "ref-ind",
            "00000000-0000-0000-0000-000000000006",
            "Darksteel Myr",
            "battlefield",
            "p2",
            annotations={"type_line": "Artifact Creature — Myr", "colors": [], "indestructible": True},
        )
        sink = _make_sink([gp, ind_c], active_seat="p1")
        item = StackItem(
            stack_id="1",
            ref="stack-1",
            kind="trigger",
            controller="p1",
            label="Grave Peril",
            source_object_id="oid-peril",
            card_object_id=None,
            context={"entering_object_id": "oid-ind", "entering_ref": "ref-ind"},
        )
        bound = bind_p2_b4_46_effect(
            sink,
            item,
            {"op": GRAVE_PERIL_ETB_OP, "p2_b4_46_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["player"], "p1")
        self.assertEqual(bound["entering_object_id"], "oid-ind")

        res = execute_creation_intent(
            sink,
            GravePerilEtbIntent(
                controller="p1",
                source_ref="ref-peril",
                source_object_id="oid-peril",
                entering_ref="ref-ind",
                entering_object_id="oid-ind",
                turn_sequence=1,
            ),
        )
        self.assertTrue(res["sacrificed"])
        self.assertFalse(res["destroyed"])
        self.assertEqual(res["destroy_reason"], "indestructible")
        self.assertEqual(gp.zone, "graveyard")
        self.assertEqual(ind_c.zone, "battlefield")


if __name__ == "__main__":
    unittest.main()
