"""Stage B unit tests for P2 Batch 6 ``p2-sb-277`` (``p2-b6-37``).

Covers:
1. Axgard Artisan (``ce8ec966-ecff-425e-944c-36dc8d4aef23``)
2. Oracle of Tragedy (``f88e1616-a7c7-4122-b626-bfa799cccaa4``)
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
from quorune.semantic_runtime.p2_tokens_counters_16_runtime import (
    AXGARD_ARTISAN_CAPABILITY,
    AXGARD_ARTISAN_NAME,
    AXGARD_ARTISAN_OP,
    AXGARD_ARTISAN_ORACLE_ID,
    ORACLE_MODE_LOOT,
    ORACLE_MODE_SHUFFLE_GY,
    ORACLE_OF_TRAGEDY_CAPABILITY,
    ORACLE_OF_TRAGEDY_DISCARD_OP,
    ORACLE_OF_TRAGEDY_NAME,
    ORACLE_OF_TRAGEDY_OP,
    ORACLE_OF_TRAGEDY_ORACLE_ID,
    ORACLE_OF_TRAGEDY_SHUFFLE_OP,
    P2_B6_37_OPS,
    AxgardArtisanCreateTreasureIntent,
    OracleOfTragedyDiscardIntent,
    OracleOfTragedyDrawIntent,
    OracleOfTragedyShuffleIntent,
    bind_p2_b6_37_effect,
    should_trigger_axgard_artisan,
)
from tests.common import resolve_pinned_card_db

WIRE_SPEC_PATH = (
    Path(__file__).resolve().parent.parent
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b6_37.json"
)


class _Harness:
    """Minimal GameState sink implementing ``_log`` and holding ``card_db``."""

    def __init__(self, card_db: CardDatabase, seed: int = 277) -> None:
        self.card_db = card_db
        p1 = PlayerState(seat="p1", name="p1", in_game=True)
        p2 = PlayerState(seat="p2", name="p2", in_game=True)
        for p in (p1, p2):
            for zone in ("library", "hand", "battlefield", "graveyard", "exile", "command", "stack"):
                p.zones.setdefault(zone, [])
        self.state = GameState(
            game_id="test_p2_sb_277",
            config=GameConfig(seed=seed),
            players={"p1": p1, "p2": p2},
            turn_order=["p1", "p2"],
            cards={},
            deck_names={"p1": "d1", "p2": "d2"},
            commander_oracle_ids={"p1": [], "p2": []},
            current_turn=None,
            last_normal_turn_player=None,
        )
        self.state.turn_sequence = 1

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        ev = Event(
            event_id=len(self.state.events) + 1,
            revision=self.state.revision,
            turn_sequence=self.state.turn_sequence,
            active_player=self.state.active_player or actor,
            phase=self.state.phase,
            step=self.state.step,
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self.state.events.append(ev)

    def add_card(
        self,
        object_id: str,
        ref: str,
        oracle_id: str,
        printed_name: str,
        zone: str,
        owner: str = "p1",
        controller: str | None = None,
        annotations: dict | None = None,
    ) -> CardInstance:
        ctrl = controller or owner
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=printed_name,
            marked_damage=0,
            annotations=dict(annotations or {}),
            zone=zone,
            owner=owner,
            controller=ctrl,
        )
        self.state.cards[object_id] = card
        self.state.players[ctrl].zones.setdefault(zone, []).append(object_id)
        return card

    def make_stack_item(
        self,
        ref: str,
        op: str,
        controller: str = "p1",
        source_object_id: str = "",
        extra: dict | None = None,
    ) -> StackItem:
        effect = {"op": op, "controller": controller, "source_ref": ref}
        if source_object_id:
            effect["source_object_id"] = source_object_id
        if extra:
            effect.update(extra)
        return StackItem(
            ref=ref,
            stack_id=f"stack_{ref}",
            label=op,
            kind="trigger",
            controller=controller,
            source_object_id=source_object_id,
            context={"effects": [effect]},
        )


class TestP2SB277(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_registry_and_wire_spec_p2_sb_277(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
        for op in P2_B6_37_OPS:
            self.assertIn(op, self.registry.operations)
            self.assertIsNotNone(self.registry.handler_for_operation(op))

        ax_rec = self.db.by_oracle_id(AXGARD_ARTISAN_ORACLE_ID)
        or_rec = self.db.by_oracle_id(ORACLE_OF_TRAGEDY_ORACLE_ID)
        self.assertIsNotNone(ax_rec)
        self.assertIsNotNone(or_rec)
        self.assertEqual(ax_rec.name, AXGARD_ARTISAN_NAME)
        self.assertEqual(or_rec.name, ORACLE_OF_TRAGEDY_NAME)

        ax_node = spec["handlers"][0]["nodes"][0]
        or_node = spec["handlers"][1]["nodes"][0]
        self.assertEqual(
            ax_node["match"]["exact_material"],
            "Whenever one or more +1/+1 counters are put on this creature for the first time each turn, create a Treasure token.",
        )
        self.assertEqual(or_node["match"]["exact_material"], or_rec.oracle_text)
        self.assertIn(AXGARD_ARTISAN_CAPABILITY, ax_node["capability_deps"])
        self.assertIn(ORACLE_OF_TRAGEDY_CAPABILITY, or_node["capability_deps"])

    def test_axgard_artisan_first_plus_one_counter_once_per_turn_p2_sb_277(self) -> None:
        harness = _Harness(self.db)
        artisan = harness.add_card(
            "obj_ax_1",
            "ref_ax_1",
            AXGARD_ARTISAN_ORACLE_ID,
            AXGARD_ARTISAN_NAME,
            "battlefield",
            owner="p1",
        )
        self.assertTrue(
            should_trigger_axgard_artisan(harness, "p1", artisan.object_id, "+1/+1", 2)
        )
        self.assertFalse(
            should_trigger_axgard_artisan(harness, "p1", artisan.object_id, "-1/-1", 1)
        )

        handler = self.registry.handler_for_operation(AXGARD_ARTISAN_OP)
        item = harness.make_stack_item(
            "ref_ax_trig_1",
            AXGARD_ARTISAN_OP,
            controller="p1",
            source_object_id=artisan.object_id,
            extra={"counter_kind": "+1/+1", "counter_amount": 2, "turn_sequence": 1},
        )
        bound = bind_p2_b6_37_effect(harness, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        prep = handler.prepare(harness, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        comp = handler.complete(harness, item, prep.continuation_effect, None, None)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], AxgardArtisanCreateTreasureIntent)
        _, res = execute_creation_intent(harness, comp.intents[0])
        self.assertTrue(res["created"])

        tokens = [c for c in harness.state.cards.values() if getattr(c, "is_token", False)]
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0].printed_name, "Treasure")
        self.assertEqual(tokens[0].controller, "p1")

        # Second +1/+1 counter placement on the same turn does NOT trigger.
        self.assertFalse(
            should_trigger_axgard_artisan(harness, "p1", artisan.object_id, "+1/+1", 1, turn_sequence=1)
        )
        _, res2 = execute_creation_intent(
            harness,
            AxgardArtisanCreateTreasureIntent(
                controller="p1",
                source_object_id=artisan.object_id,
                source_ref="ref_ax_trig_2",
                turn_sequence=1,
            ),
        )
        self.assertFalse(res2["created"])
        self.assertEqual(res2["reason"], "already_triggered_this_turn")

        # Next turn DOES trigger again.
        harness.state.turn_sequence = 2
        self.assertTrue(
            should_trigger_axgard_artisan(harness, "p1", artisan.object_id, "+1/+1", 1, turn_sequence=2)
        )
        _, res3 = execute_creation_intent(
            harness,
            AxgardArtisanCreateTreasureIntent(
                controller="p1",
                source_object_id=artisan.object_id,
                source_ref="ref_ax_trig_3",
                turn_sequence=2,
            ),
        )
        self.assertTrue(res3["created"])

        # New object instance on the same turn (CR 400.7) triggers independently.
        artisan_new = harness.add_card(
            "obj_ax_2",
            "ref_ax_2",
            AXGARD_ARTISAN_ORACLE_ID,
            AXGARD_ARTISAN_NAME,
            "battlefield",
            owner="p1",
        )
        self.assertTrue(
            should_trigger_axgard_artisan(harness, "p1", artisan_new.object_id, "+1/+1", 1, turn_sequence=2)
        )

    def test_oracle_of_tragedy_loot_mode_p2_sb_277(self) -> None:
        harness = _Harness(self.db)
        oracle = harness.add_card(
            "obj_ot_1",
            "ref_ot_1",
            ORACLE_OF_TRAGEDY_ORACLE_ID,
            ORACLE_OF_TRAGEDY_NAME,
            "battlefield",
            owner="p1",
        )
        lib_card = harness.add_card(
            "obj_lib_1",
            "ref_lib_1",
            ORACLE_OF_TRAGEDY_ORACLE_ID,
            ORACLE_OF_TRAGEDY_NAME,
            "library",
            owner="p1",
            annotations={"mana_value": 2},
        )
        hand_card = harness.add_card(
            "obj_hand_1",
            "ref_hand_1",
            AXGARD_ARTISAN_ORACLE_ID,
            AXGARD_ARTISAN_NAME,
            "hand",
            owner="p1",
            annotations={"mana_value": 2},
        )

        mode_handler = self.registry.handler_for_operation(ORACLE_OF_TRAGEDY_OP)
        item = harness.make_stack_item(
            "ref_ot_trig",
            ORACLE_OF_TRAGEDY_OP,
            controller="p1",
            source_object_id=oracle.object_id,
        )
        prep = mode_handler.prepare(harness, item, item.context["effects"][0])
        self.assertIsNotNone(prep.request)
        comp = mode_handler.complete(
            harness, item, prep.continuation_effect, prep.request, {"mode": ORACLE_MODE_LOOT}
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], OracleOfTragedyDrawIntent)
        self.assertEqual(len(comp.prepend_effects), 1)
        self.assertEqual(comp.prepend_effects[0]["op"], ORACLE_OF_TRAGEDY_DISCARD_OP)

        _, draw_res = execute_creation_intent(harness, comp.intents[0])
        self.assertEqual(draw_res["drawn_refs"], [lib_card.ref])
        self.assertEqual(lib_card.zone, "hand")

        discard_handler = self.registry.handler_for_operation(ORACLE_OF_TRAGEDY_DISCARD_OP)
        d_prep = discard_handler.prepare(harness, item, comp.prepend_effects[0])
        self.assertIsNotNone(d_prep.request)
        self.assertIn(hand_card.ref, d_prep.request.choice.legal_refs)
        self.assertIn(lib_card.ref, d_prep.request.choice.legal_refs)
        d_comp = discard_handler.complete(
            harness, item, d_prep.continuation_effect, d_prep.request, {"card_ref": hand_card.ref}
        )
        self.assertIsInstance(d_comp.intents[0], OracleOfTragedyDiscardIntent)
        _, disc_res = execute_creation_intent(harness, d_comp.intents[0])
        self.assertFalse(disc_res["fizzled"])
        self.assertEqual(hand_card.zone, "graveyard")

    def test_oracle_of_tragedy_shuffle_mv3_mode_p2_sb_277(self) -> None:
        harness = _Harness(self.db, seed=42)
        oracle = harness.add_card(
            "obj_ot_2",
            "ref_ot_2",
            ORACLE_OF_TRAGEDY_ORACLE_ID,
            ORACLE_OF_TRAGEDY_NAME,
            "battlefield",
            owner="p1",
        )
        # Legal MV >= 3 cards in p1 graveyard
        gy_mv3_refs = []
        for idx, mv in enumerate((3, 4, 5, 6, 7), start=1):
            c = harness.add_card(
                f"obj_gy_big_{idx}",
                f"ref_gy_big_{idx}",
                AXGARD_ARTISAN_ORACLE_ID,
                f"Big Card {idx}",
                "graveyard",
                owner="p1",
                annotations={"mana_value": mv},
            )
            gy_mv3_refs.append(c.ref)
        # Illegal MV < 3 card in p1 graveyard
        gy_small = harness.add_card(
            "obj_gy_small",
            "ref_gy_small",
            AXGARD_ARTISAN_ORACLE_ID,
            "Small Card",
            "graveyard",
            owner="p1",
            annotations={"mana_value": 2},
        )
        # Illegal opponent MV 5 card in p2 graveyard
        opp_big = harness.add_card(
            "obj_opp_big",
            "ref_opp_big",
            AXGARD_ARTISAN_ORACLE_ID,
            "Opp Big Card",
            "graveyard",
            owner="p2",
            annotations={"mana_value": 5},
        )

        mode_handler = self.registry.handler_for_operation(ORACLE_OF_TRAGEDY_OP)
        item = harness.make_stack_item(
            "ref_ot_trig_2",
            ORACLE_OF_TRAGEDY_OP,
            controller="p1",
            source_object_id=oracle.object_id,
        )
        prep = mode_handler.prepare(harness, item, item.context["effects"][0])
        comp = mode_handler.complete(
            harness,
            item,
            prep.continuation_effect,
            prep.request,
            {"mode": ORACLE_MODE_SHUFFLE_GY},
        )
        self.assertEqual(comp.prepend_effects[0]["op"], ORACLE_OF_TRAGEDY_SHUFFLE_OP)

        shuf_handler = self.registry.handler_for_operation(ORACLE_OF_TRAGEDY_SHUFFLE_OP)
        s_prep = shuf_handler.prepare(harness, item, comp.prepend_effects[0])
        self.assertIsNotNone(s_prep.request)
        self.assertEqual(s_prep.request.choice.minimum, 0)
        self.assertEqual(s_prep.request.choice.maximum, 4)
        self.assertNotIn(gy_small.ref, s_prep.request.choice.legal_refs)
        self.assertNotIn(opp_big.ref, s_prep.request.choice.legal_refs)
        for ref in gy_mv3_refs:
            self.assertIn(ref, s_prep.request.choice.legal_refs)

        # Reject > 4 targets
        with self.assertRaises(SemanticChoiceError):
            shuf_handler.complete(
                harness, item, s_prep.continuation_effect, s_prep.request, {"card_refs": gy_mv3_refs}
            )

        # Reject illegal target
        with self.assertRaises(SemanticChoiceError):
            shuf_handler.complete(
                harness, item, s_prep.continuation_effect, s_prep.request, {"card_refs": [gy_small.ref]}
            )

        chosen = gy_mv3_refs[:4]
        s_comp = shuf_handler.complete(
            harness, item, s_prep.continuation_effect, s_prep.request, {"card_refs": chosen}
        )
        self.assertIsInstance(s_comp.intents[0], OracleOfTragedyShuffleIntent)
        _, s_res = execute_creation_intent(harness, s_comp.intents[0])
        self.assertTrue(s_res["shuffled"])
        self.assertEqual(set(s_res["moved_refs"]), set(chosen))
        for oid in ("obj_gy_big_1", "obj_gy_big_2", "obj_gy_big_3", "obj_gy_big_4"):
            self.assertEqual(harness.state.cards[oid].zone, "library")
        self.assertEqual(harness.state.cards["obj_gy_big_5"].zone, "graveyard")
        self.assertEqual(gy_small.zone, "graveyard")
        self.assertEqual(opp_big.zone, "graveyard")

    def test_oracle_of_tragedy_empty_graveyard_auto_continues_p2_sb_277(self) -> None:
        harness = _Harness(self.db)
        item = harness.make_stack_item("ref_ot_empty", ORACLE_OF_TRAGEDY_SHUFFLE_OP, controller="p1")
        shuf_handler = self.registry.handler_for_operation(ORACLE_OF_TRAGEDY_SHUFFLE_OP)
        s_prep = shuf_handler.prepare(harness, item, item.context["effects"][0])
        self.assertIsNone(s_prep.request)
        self.assertIsNotNone(s_prep.auto_continue)
        self.assertEqual(s_prep.continuation_effect, {})


if __name__ == "__main__":
    unittest.main()
