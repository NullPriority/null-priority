"""Focused unit tests for P2 Stage B batch ``p2-sb-227`` (bundle ``p2-b5-47``).

Covers:
1. Turtle-Duck (``e93782e3-1b93-459a-a7de-06c3b6591e6f``)
2. Desperate Plea (``bc1ea0ba-46bf-49b6-af95-51eaf1ab915e``)
"""

from __future__ import annotations

import json
import pathlib
import unittest
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.mana_casting_turtle_desperate_runtime import (
    DESPERATE_PLEA_ADDITIONAL_COST_OP,
    DESPERATE_PLEA_EVENT,
    DESPERATE_PLEA_OP,
    DESPERATE_PLEA_ORACLE_ID,
    DP_MODE_BOTH,
    DP_MODE_DESTROY,
    DP_MODE_REANIMATE,
    TURTLE_DUCK_EVENT,
    TURTLE_DUCK_KEYWORD,
    TURTLE_DUCK_OP,
    TURTLE_DUCK_ORACLE_ID,
    DesperatePleaAdditionalCostIntent,
    DesperatePleaIntent,
    TurtleDuckIntent,
    bind_p2_b5_47_effect,
    clear_turtle_duck_eot_effects,
    desperate_plea_sacrifice_record,
    turtle_duck_active_effect,
)
from tests.common import resolve_pinned_card_db

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_47.json"


class _TestSink:
    """Minimal deterministic host/sink satisfying golden API invariants."""

    def __init__(self, card_db: CardDatabase, *, turn_sequence: int = 1) -> None:
        self.card_db = card_db
        p1 = PlayerState(seat="p1", name="p1", in_game=True)
        p2 = PlayerState(seat="p2", name="p2", in_game=True)
        self.state = GameState(
            game_id="test_p2_sb_227",
            config=GameConfig(seed=227),
            cards={},
            deck_names={"p1": "d1", "p2": "d2"},
            commander_oracle_ids={"p1": (), "p2": ()},
            players={"p1": p1, "p2": p2},
            turn_order=["p1", "p2"],
            active_player="p1",
            turn_sequence=turn_sequence,
            current_turn=None,
            last_normal_turn_player=None,
        )
        self._event_seq = 0

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self._event_seq += 1
        self.state.events.append(
            Event(
                event_id=self._event_seq,
                revision=self._event_seq,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player or actor,
                phase="main1",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    def add_card(
        self,
        *,
        object_id: str,
        ref: str,
        name: str,
        oracle_id: str,
        owner: str,
        controller: str | None = None,
        zone: str = "battlefield",
        annotations: dict[str, Any] | None = None,
    ) -> CardInstance:
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=name,
            marked_damage=0,
            annotations=dict(annotations) if annotations else {},
            zone=zone,
            owner=owner,
            controller=controller or owner,
        )
        self.state.cards[object_id] = card
        self.state.players[card.controller if zone == "battlefield" else owner].zones.setdefault(
            zone, []
        ).append(object_id)
        return card


class TestP2Sb227(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_registration_p2_sb_227(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = spec["handlers"]
        self.assertEqual(len(handlers), 2)

        by_name = {h["card_name"]: h for h in handlers}
        self.assertIn("Turtle-Duck", by_name)
        self.assertIn("Desperate Plea", by_name)

        for handler in handlers:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            record = self.card_db.lookup(handler["card_name"])
            self.assertIsNotNone(record)
            oracle_text = record.oracle_text or ""
            for node in handler["nodes"]:
                exact = node["match"]["exact_material"]
                self.assertIn(exact, oracle_text)

        self.assertEqual(self.card_db.lookup("Turtle-Duck").oracle_id, TURTLE_DUCK_ORACLE_ID)
        self.assertEqual(self.card_db.lookup("Desperate Plea").oracle_id, DESPERATE_PLEA_ORACLE_ID)

        registry = default_semantic_choice_registry()
        for op in (TURTLE_DUCK_OP, DESPERATE_PLEA_ADDITIONAL_COST_OP, DESPERATE_PLEA_OP):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

    def test_turtle_duck_sets_base_power_4_and_trample_eot_p2_sb_227(self) -> None:
        sink = _TestSink(self.card_db, turn_sequence=3)
        duck = sink.add_card(
            object_id="1",
            ref="duck_1",
            name="Turtle-Duck",
            oracle_id=TURTLE_DUCK_ORACLE_ID,
            owner="p1",
            zone="battlefield",
        )
        item = StackItem(
            ref="stack_1",
            stack_id="1",
            label="Turtle-Duck ability",
            kind="ability",
            controller="p1",
            source_object_id=duck.object_id,
            context={"effects": [{"op": TURTLE_DUCK_OP, "p2_b5_47_version": 1}]},
        )
        bound = bind_p2_b5_47_effect(sink, item, {"op": TURTLE_DUCK_OP, "p2_b5_47_version": 1})
        self.assertIsNotNone(bound)
        handler = default_semantic_choice_registry().handler_for_operation(TURTLE_DUCK_OP)
        prep = handler.prepare(bound, sink)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        intent = prep.preparation_intents[0]
        self.assertIsInstance(intent, TurtleDuckIntent)

        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(details["resolved"])
        self.assertEqual(details["base_power"], 4)
        self.assertEqual(details["keyword"], TURTLE_DUCK_KEYWORD)
        self.assertEqual(duck.annotations["base_power_override"], 4)
        self.assertIn(TURTLE_DUCK_KEYWORD, duck.annotations["eot_granted_keywords"])

        active = turtle_duck_active_effect(sink, "duck_1", 3)
        self.assertIsNotNone(active)
        self.assertEqual(active["base_power"], 4)
        self.assertEqual(sink.state.events[-1].code, TURTLE_DUCK_EVENT)

        removed = clear_turtle_duck_eot_effects(sink.state, 3)
        self.assertEqual(removed, 1)
        self.assertIsNone(turtle_duck_active_effect(sink, "duck_1", 3))
        self.assertNotIn("base_power_override", duck.annotations)
        self.assertNotIn("eot_granted_keywords", duck.annotations)

    def test_turtle_duck_source_left_battlefield_p2_sb_227(self) -> None:
        sink = _TestSink(self.card_db, turn_sequence=1)
        sink.add_card(
            object_id="1",
            ref="duck_1",
            name="Turtle-Duck",
            oracle_id=TURTLE_DUCK_ORACLE_ID,
            owner="p1",
            zone="graveyard",
        )
        intent = TurtleDuckIntent(source_ref="duck_1", controller="p1", turn_sequence=1)
        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertFalse(details["resolved"])
        self.assertEqual(details["reason"], "source_left_battlefield")

    def test_desperate_plea_additional_cost_and_reanimate_by_power_p2_sb_227(self) -> None:
        sink = _TestSink(self.card_db, turn_sequence=4)
        plea = sink.add_card(
            object_id="10",
            ref="plea_1",
            name="Desperate Plea",
            oracle_id=DESPERATE_PLEA_ORACLE_ID,
            owner="p1",
            zone="stack",
        )
        sac = sink.add_card(
            object_id="11",
            ref="sac_1",
            name="Sac Bear",
            oracle_id="",
            owner="p1",
            zone="battlefield",
            annotations={"type_line": "Creature — Bear", "power": "2", "toughness": "2"},
        )
        small_gy = sink.add_card(
            object_id="12",
            ref="gy_small",
            name="Small Creature",
            oracle_id="",
            owner="p1",
            zone="graveyard",
            annotations={"type_line": "Creature — Human", "power": "2", "toughness": "1"},
        )
        big_gy = sink.add_card(
            object_id="13",
            ref="gy_big",
            name="Big Creature",
            oracle_id="",
            owner="p1",
            zone="graveyard",
            annotations={"type_line": "Creature — Dragon", "power": "5", "toughness": "5"},
        )

        # Step 1: Additional cost sacrifice
        cost_item = StackItem(
            ref="stack_cost",
            stack_id="10",
            label="Desperate Plea additional cost",
            kind="spell",
            controller="p1",
            source_object_id=plea.object_id,
            context={"effects": [{"op": DESPERATE_PLEA_ADDITIONAL_COST_OP, "p2_b5_47_version": 1}]},
        )
        bound_cost = bind_p2_b5_47_effect(
            sink, cost_item, {"op": DESPERATE_PLEA_ADDITIONAL_COST_OP, "p2_b5_47_version": 1}
        )
        cost_handler = default_semantic_choice_registry().handler_for_operation(
            DESPERATE_PLEA_ADDITIONAL_COST_OP
        )
        cost_prep = cost_handler.prepare(bound_cost, sink)
        self.assertIsNotNone(cost_prep.request)
        cost_comp = cost_handler.complete(bound_cost, {"sacrificed_ref": "sac_1"}, sink)
        self.assertIsInstance(cost_comp.intents[0], DesperatePleaAdditionalCostIntent)
        _, cost_details = execute_creation_intent(sink, cost_comp.intents[0])
        self.assertTrue(cost_details["paid"])
        self.assertEqual(cost_details["sacrificed_power"], 2)
        self.assertEqual(sac.zone, "graveyard")

        rider = desperate_plea_sacrifice_record(sink, "p1", "plea_1")
        self.assertIsNotNone(rider)
        self.assertEqual(rider["sacrificed_power"], 2)

        # Step 2: Reanimate small creature (power 2 <= 2) succeeds
        spell_item = StackItem(
            ref="stack_spell",
            stack_id="11",
            label="Desperate Plea",
            kind="spell",
            controller="p1",
            source_object_id=plea.object_id,
            context={"effects": [{"op": DESPERATE_PLEA_OP, "p2_b5_47_version": 1}]},
        )
        bound_spell = bind_p2_b5_47_effect(
            sink, spell_item, {"op": DESPERATE_PLEA_OP, "p2_b5_47_version": 1}
        )
        self.assertTrue(bound_spell["sacrifice_paid"])
        self.assertEqual(bound_spell["sacrificed_power"], 2)

        spell_handler = default_semantic_choice_registry().handler_for_operation(DESPERATE_PLEA_OP)
        comp_small = spell_handler.complete(
            bound_spell,
            {"mode": DP_MODE_REANIMATE, "reanimate_target_ref": "gy_small"},
            sink,
        )
        _, small_details = execute_creation_intent(sink, comp_small.intents[0])
        self.assertTrue(small_details["reanimated"])
        self.assertEqual(small_gy.zone, "battlefield")
        self.assertEqual(sink.state.events[-1].code, DESPERATE_PLEA_EVENT)

        # Step 3: Reanimate big creature (power 5 > 2) fails condition cleanly
        comp_big = spell_handler.complete(
            bound_spell,
            {"mode": DP_MODE_REANIMATE, "reanimate_target_ref": "gy_big"},
            sink,
        )
        _, big_details = execute_creation_intent(sink, comp_big.intents[0])
        self.assertFalse(big_details["reanimated"])
        self.assertEqual(big_details["reanimate_reason"], "power_exceeds_sacrificed_power")
        self.assertEqual(big_gy.zone, "graveyard")

    def test_desperate_plea_destroy_and_both_modes_p2_sb_227(self) -> None:
        sink = _TestSink(self.card_db, turn_sequence=5)
        sink.add_card(
            object_id="20",
            ref="plea_2",
            name="Desperate Plea",
            oracle_id=DESPERATE_PLEA_ORACLE_ID,
            owner="p1",
            zone="stack",
        )
        gy_target = sink.add_card(
            object_id="21",
            ref="gy_1",
            name="Returned Creature",
            oracle_id="",
            owner="p1",
            zone="graveyard",
            annotations={"type_line": "Creature — Elf", "power": "3", "toughness": "2"},
        )
        opp_target = sink.add_card(
            object_id="22",
            ref="opp_1",
            name="Opponent Creature",
            oracle_id="",
            owner="p2",
            zone="battlefield",
            annotations={"type_line": "Creature — Zombie", "power": "2", "toughness": "2"},
        )
        indestr = sink.add_card(
            object_id="23",
            ref="ind_1",
            name="Indestructible Creature",
            oracle_id="",
            owner="p2",
            zone="battlefield",
            annotations={
                "type_line": "Creature — God",
                "power": "4",
                "toughness": "4",
                "keywords": ["Indestructible"],
            },
        )

        # Destroy respects indestructible
        ind_intent = DesperatePleaIntent(
            source_ref="plea_2",
            controller="p1",
            mode=DP_MODE_DESTROY,
            destroy_target_ref="ind_1",
            turn_sequence=5,
        )
        _, ind_details = execute_creation_intent(sink, ind_intent)
        self.assertFalse(ind_details["destroyed"])
        self.assertEqual(ind_details["destroy_reason"], "indestructible")
        self.assertEqual(indestr.zone, "battlefield")

        # Both mode reanimates and destroys
        both_intent = DesperatePleaIntent(
            source_ref="plea_2",
            controller="p1",
            mode=DP_MODE_BOTH,
            reanimate_target_ref="gy_1",
            destroy_target_ref="opp_1",
            sacrifice_paid=True,
            sacrificed_power=3,
            turn_sequence=5,
        )
        _, both_details = execute_creation_intent(sink, both_intent)
        self.assertTrue(both_details["reanimated"])
        self.assertTrue(both_details["destroyed"])
        self.assertEqual(gy_target.zone, "battlefield")
        self.assertEqual(opp_target.zone, "graveyard")

    def test_desperate_plea_illegal_responses_rejected_p2_sb_227(self) -> None:
        sink = _TestSink(self.card_db, turn_sequence=1)
        registry = default_semantic_choice_registry()
        cost_handler = registry.handler_for_operation(DESPERATE_PLEA_ADDITIONAL_COST_OP)
        spell_handler = registry.handler_for_operation(DESPERATE_PLEA_OP)

        with self.assertRaises(SemanticChoiceError):
            cost_handler.complete(
                {
                    "op": DESPERATE_PLEA_ADDITIONAL_COST_OP,
                    "p2_b5_47_version": 1,
                    "_actor": "p1",
                    "_source_ref": "plea_x",
                    "legal_sacrifice_refs": ("c1",),
                },
                {"sacrificed_ref": "missing"},
                sink,
            )

        with self.assertRaises(SemanticChoiceError):
            spell_handler.complete(
                {
                    "op": DESPERATE_PLEA_OP,
                    "p2_b5_47_version": 1,
                    "_actor": "p1",
                    "_source_ref": "plea_x",
                    "legal_graveyard_refs": ("gy1",),
                    "legal_battlefield_refs": ("bf1",),
                },
                {"mode": "invalid"},
                sink,
            )

        with self.assertRaises(SemanticChoiceError):
            spell_handler.complete(
                {
                    "op": DESPERATE_PLEA_OP,
                    "p2_b5_47_version": 1,
                    "_actor": "p1",
                    "_source_ref": "plea_x",
                    "legal_graveyard_refs": ("gy1",),
                    "legal_battlefield_refs": ("bf1",),
                },
                {"mode": DP_MODE_BOTH, "reanimate_target_ref": "gy1"},
                sink,
            )

        with self.assertRaises(SemanticChoiceError):
            spell_handler.prepare({"op": DESPERATE_PLEA_OP, "p2_b5_47_version": 99}, sink)


if __name__ == "__main__":
    unittest.main()
