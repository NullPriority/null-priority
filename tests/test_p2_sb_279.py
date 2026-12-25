"""Tests for P2 Stage B batch ``p2-sb-279`` (bundle ``p2-b6-39``).

Cards:
1. Fertilid's Favor (``e2da8c3e-6ffc-41dd-a68a-62e64f7e9c60``)
2. Sunder the Gateway (``88d49309-e7d7-486d-8696-cd66bec2fe33``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_fertilid_sunder_runtime import (
    FERTILIDS_FAVOR_CAPABILITY,
    FERTILIDS_FAVOR_COUNTERS_OP,
    FERTILIDS_FAVOR_EVENT,
    FERTILIDS_FAVOR_LAND_OP,
    FERTILIDS_FAVOR_NAME,
    FERTILIDS_FAVOR_OP,
    FERTILIDS_FAVOR_ORACLE_ID,
    INCUBATOR_TYPE_LINE,
    OPTION_DECLINE,
    PHYREXIAN_TYPE_LINE,
    SUNDER_DESTROY_OP,
    SUNDER_MODE_DESTROY,
    SUNDER_MODE_TRANSFORM,
    SUNDER_RESOLVED_EVENT,
    SUNDER_THE_GATEWAY_CAPABILITY,
    SUNDER_THE_GATEWAY_NAME,
    SUNDER_THE_GATEWAY_OP,
    SUNDER_THE_GATEWAY_ORACLE_ID,
    SUNDER_TRANSFORM_OP,
    SUNDER_TRANSFORMED_EVENT,
    FertilidsFavorIntent,
    SunderDestroyAndIncubateIntent,
    SunderIncubateIntent,
    SunderTransformIntent,
    bind_p2_b6_39_effect,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_39.json"


class _HostSink:
    """Minimal deterministic host/sink wrapping a real ``GameState``."""

    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self._event_seq = 0

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self._event_seq += 1
        self.state.events.append(
            Event(
                event_id=self._event_seq,
                revision=self._event_seq,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player or actor,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(seed: int = 279) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="Player 1", in_game=True),
        "p2": PlayerState(seat="p2", name="Player 2", in_game=True),
    }
    return GameState(
        game_id="test-p2-sb-279",
        config=GameConfig(seed=seed),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
    is_token: bool = False,
    annotations: dict[str, Any] | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ann = dict(annotations or {})
    if type_line and "type_line" not in ann:
        ann["type_line"] = type_line
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
        is_token=is_token,
    )
    if counters:
        card.counters.update(counters)
    state.cards[object_id] = card
    zone_owner = ctrl if zone == "battlefield" else owner
    state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(ref: str, controller: str, op: str) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id="1",
        label=op,
        controller=controller,
        source_object_id=ref,
        op=op,
        effect_fields={"controller": controller, "source_ref": ref},
    )


class TestP2SB279(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_db_exact_match_p2_sb_279(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(FERTILIDS_FAVOR_NAME, by_name)
        self.assertIn(SUNDER_THE_GATEWAY_NAME, by_name)

        for oid, name in (
            (FERTILIDS_FAVOR_ORACLE_ID, FERTILIDS_FAVOR_NAME),
            (SUNDER_THE_GATEWAY_ORACLE_ID, SUNDER_THE_GATEWAY_NAME),
        ):
            rec = self.db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            self.assertEqual(rec.name, name)
            handler = by_name[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        ff_rec = self.db.by_oracle_id(FERTILIDS_FAVOR_ORACLE_ID)
        self.assertEqual(
            by_name[FERTILIDS_FAVOR_NAME]["nodes"][0]["match"]["exact_material"],
            ff_rec.oracle_text,
        )
        stg_material = by_name[SUNDER_THE_GATEWAY_NAME]["nodes"][0]["match"]["exact_material"]
        self.assertNotIn("(", stg_material)
        self.assertIn("Destroy target nontoken artifact or enchantment an opponent controls. Incubate 2.", stg_material)
        self.assertIn("Incubate 2, then transform an Incubator token you control.", stg_material)

    def test_registry_and_binding_p2_sb_279(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (
            FERTILIDS_FAVOR_OP,
            FERTILIDS_FAVOR_COUNTERS_OP,
            FERTILIDS_FAVOR_LAND_OP,
            SUNDER_THE_GATEWAY_OP,
            SUNDER_DESTROY_OP,
            SUNDER_TRANSFORM_OP,
        ):
            self.assertIn(op, registry.operations)
            handler = registry.handler_for_operation(op)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability)
            self.assertTrue(handler.capability_dependencies)

        item = _make_stack_item("s1", "p1", FERTILIDS_FAVOR_OP)
        bound = bind_p2_b6_39_effect(None, item, {"op": FERTILIDS_FAVOR_OP})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_ref"], "s1")
        self.assertIsNone(bind_p2_b6_39_effect(None, item, {"op": "unrelated_op"}))

    def test_fertilids_favor_full_flow_p2_sb_279(self) -> None:
        state = _make_state()
        host = _HostSink(state, self.db)
        forest = _add_card(
            state,
            object_id="lib_forest",
            ref="ref_forest",
            oracle_id="",
            name="Forest",
            zone="library",
            owner="p1",
            type_line="Basic Land — Forest",
        )
        _add_card(
            state,
            object_id="lib_nonbasic",
            ref="ref_nonbasic",
            oracle_id="",
            name="Stomping Ground",
            zone="library",
            owner="p1",
            type_line="Land — Mountain Forest",
        )
        creature = _add_card(
            state,
            object_id="bf_bear",
            ref="ref_bear",
            oracle_id="",
            name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Bear",
        )

        registry = default_semantic_choice_registry()
        item = _make_stack_item("spell_ff", "p1", FERTILIDS_FAVOR_OP)
        h1 = registry.handler_for_operation(FERTILIDS_FAVOR_OP)
        prep1 = h1.prepare(host, item, {"op": FERTILIDS_FAVOR_OP, "controller": "p1", "source_ref": "spell_ff"})
        self.assertEqual(prep1.request.choice.legal_values, ("p1", "p2"))
        comp1 = h1.complete(host, item, prep1.continuation_effect, prep1.request, {"target_player": "p1"})
        self.assertEqual(len(comp1.prepend_effects), 1)
        eff2 = comp1.prepend_effects[0]
        self.assertEqual(eff2["op"], FERTILIDS_FAVOR_COUNTERS_OP)

        h2 = registry.handler_for_operation(FERTILIDS_FAVOR_COUNTERS_OP)
        prep2 = h2.prepare(host, item, eff2)
        self.assertIn(OPTION_DECLINE, prep2.request.choice.legal_values)
        self.assertIn("ref_bear", prep2.request.choice.legal_values)
        comp2 = h2.complete(host, item, prep2.continuation_effect, prep2.request, {"counter_target_ref": "ref_bear"})
        eff3 = comp2.prepend_effects[0]
        self.assertEqual(eff3["op"], FERTILIDS_FAVOR_LAND_OP)

        h3 = registry.handler_for_operation(FERTILIDS_FAVOR_LAND_OP)
        prep3 = h3.prepare(host, item, eff3)
        # Only basic lands are legal, not nonbasic Stomping Ground
        self.assertIn("ref_forest", prep3.request.choice.legal_values)
        self.assertNotIn("ref_nonbasic", prep3.request.choice.legal_values)
        comp3 = h3.complete(host, item, prep3.continuation_effect, prep3.request, {"land_ref": "ref_forest"})
        intent = comp3.intents[0]
        self.assertIsInstance(intent, FertilidsFavorIntent)

        actor, details = execute_creation_intent(host, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(forest.zone, "battlefield")
        self.assertTrue(forest.tapped)
        self.assertEqual(creature.counters.get("+1/+1"), 2)
        self.assertTrue(details["shuffled"])
        self.assertEqual(state.events[-1].code, FERTILIDS_FAVOR_EVENT)

    def test_fertilids_favor_fail_to_find_and_decline_counters_p2_sb_279(self) -> None:
        state = _make_state()
        host = _HostSink(state, self.db)
        _add_card(
            state,
            object_id="lib_plains",
            ref="ref_plains",
            oracle_id="",
            name="Plains",
            zone="library",
            owner="p2",
            type_line="Basic Land — Plains",
        )
        artifact = _add_card(
            state,
            object_id="bf_ring",
            ref="ref_ring",
            oracle_id="",
            name="Sol Ring",
            zone="battlefield",
            owner="p2",
            type_line="Artifact",
        )
        intent = FertilidsFavorIntent(
            controller="p1",
            source_ref="spell_ff2",
            target_player="p2",
            land_ref="",
            counter_target_ref="",
        )
        _, details = execute_creation_intent(host, intent)
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["land_ref"], "")
        self.assertTrue(details["shuffled"])
        self.assertEqual(details["counters_added"], 0)
        self.assertEqual(artifact.counters.get("+1/+1", 0), 0)
        self.assertEqual(state.cards["lib_plains"].zone, "library")

    def test_sunder_the_gateway_destroy_and_incubate_p2_sb_279(self) -> None:
        state = _make_state()
        host = _HostSink(state, self.db)
        opp_art = _add_card(
            state,
            object_id="opp_art",
            ref="ref_opp_art",
            oracle_id="",
            name="Sol Ring",
            zone="battlefield",
            owner="p2",
            type_line="Artifact",
        )
        # Token artifact should NOT be legal
        _add_card(
            state,
            object_id="opp_tok",
            ref="ref_opp_tok",
            oracle_id="",
            name="Treasure",
            zone="battlefield",
            owner="p2",
            type_line="Token Artifact — Treasure",
            is_token=True,
        )
        # Own artifact should NOT be legal
        _add_card(
            state,
            object_id="own_art",
            ref="ref_own_art",
            oracle_id="",
            name="Arcane Signet",
            zone="battlefield",
            owner="p1",
            type_line="Artifact",
        )

        registry = default_semantic_choice_registry()
        item = _make_stack_item("spell_stg", "p1", SUNDER_THE_GATEWAY_OP)
        h_mode = registry.handler_for_operation(SUNDER_THE_GATEWAY_OP)
        prep_mode = h_mode.prepare(host, item, {"op": SUNDER_THE_GATEWAY_OP, "controller": "p1", "source_ref": "spell_stg"})
        self.assertIn(SUNDER_MODE_DESTROY, prep_mode.request.choice.legal_values)
        self.assertIn(SUNDER_MODE_TRANSFORM, prep_mode.request.choice.legal_values)
        comp_mode = h_mode.complete(host, item, prep_mode.continuation_effect, prep_mode.request, {"mode": SUNDER_MODE_DESTROY})

        h_dest = registry.handler_for_operation(SUNDER_DESTROY_OP)
        prep_dest = h_dest.prepare(host, item, comp_mode.prepend_effects[0])
        self.assertEqual(prep_dest.request.choice.legal_refs, ("ref_opp_art",))
        comp_dest = h_dest.complete(host, item, prep_dest.continuation_effect, prep_dest.request, {"target_ref": "ref_opp_art"})
        intent = comp_dest.intents[0]
        self.assertIsInstance(intent, SunderDestroyAndIncubateIntent)

        _, details = execute_creation_intent(host, intent)
        self.assertTrue(details["destroyed"])
        self.assertEqual(opp_art.zone, "graveyard")
        self.assertEqual(state.events[-1].code, SUNDER_RESOLVED_EVENT)
        inc_ref = details["incubator_ref"]
        inc = next(c for c in state.cards.values() if c.ref == inc_ref)
        self.assertTrue(inc.is_token)
        self.assertEqual(inc.counters.get("+1/+1"), 2)
        self.assertEqual(inc.annotations.get("type_line"), INCUBATOR_TYPE_LINE)

    def test_sunder_the_gateway_incubate_then_transform_p2_sb_279(self) -> None:
        state = _make_state()
        host = _HostSink(state, self.db)
        registry = default_semantic_choice_registry()
        item = _make_stack_item("spell_stg2", "p1", SUNDER_THE_GATEWAY_OP)

        # Without opponent nontoken artifact/enchantment, only mode 2 is legal
        h_mode = registry.handler_for_operation(SUNDER_THE_GATEWAY_OP)
        prep_mode = h_mode.prepare(host, item, {"op": SUNDER_THE_GATEWAY_OP, "controller": "p1", "source_ref": "spell_stg2"})
        self.assertEqual(prep_mode.request.choice.legal_values, (SUNDER_MODE_TRANSFORM,))
        with self.assertRaises(SemanticChoiceError):
            h_mode.complete(host, item, prep_mode.continuation_effect, prep_mode.request, {"mode": SUNDER_MODE_DESTROY})

        comp_mode = h_mode.complete(host, item, prep_mode.continuation_effect, prep_mode.request, {"mode": SUNDER_MODE_TRANSFORM})
        self.assertIsInstance(comp_mode.intents[0], SunderIncubateIntent)
        _, inc_details = execute_creation_intent(host, comp_mode.intents[0])
        inc_ref = inc_details["incubator_ref"]

        h_tx = registry.handler_for_operation(SUNDER_TRANSFORM_OP)
        prep_tx = h_tx.prepare(host, item, comp_mode.prepend_effects[0])
        self.assertEqual(prep_tx.request.choice.legal_refs, (inc_ref,))
        comp_tx = h_tx.complete(host, item, prep_tx.continuation_effect, prep_tx.request, {"incubator_ref": inc_ref})
        self.assertIsInstance(comp_tx.intents[0], SunderTransformIntent)

        _, tx_details = execute_creation_intent(host, comp_tx.intents[0])
        self.assertTrue(tx_details["transformed"])
        self.assertEqual(tx_details["plus_one_counters"], 2)
        self.assertEqual(state.events[-1].code, SUNDER_TRANSFORMED_EVENT)
        inc = next(c for c in state.cards.values() if c.ref == inc_ref)
        self.assertTrue(inc.annotations.get("transformed"))
        self.assertEqual(inc.annotations.get("type_line"), PHYREXIAN_TYPE_LINE)
        self.assertEqual(inc.counters.get("+1/+1"), 2)

    def test_sunder_the_gateway_fizzles_when_target_leaves_p2_sb_279(self) -> None:
        state = _make_state()
        host = _HostSink(state, self.db)
        intent = SunderDestroyAndIncubateIntent(
            controller="p1",
            source_ref="spell_stg3",
            target_ref="missing_ref",
            incubate_amount=2,
        )
        _, details = execute_creation_intent(host, intent)
        self.assertTrue(details["fizzled"])
        self.assertFalse(details["destroyed"])
        self.assertEqual(details["incubator_ref"], "")
        self.assertEqual(len(state.cards), 0)


if __name__ == "__main__":
    unittest.main()
