"""Unit tests for P2 Stage B batch ``p2-sb-319`` (bundle ``p2-b7-19``).

Cards covered:
1. Experimental Overload (``7851e4c8-020c-4a3d-88ed-0c97609cdfed``)
2. Pollywog Symbiote (``0a766368-c982-4cba-9638-c7a56978c240``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.mana_casting_experimental_pollywog_runtime import (
    EXPERIMENTAL_OVERLOAD_CAPABILITY,
    EXPERIMENTAL_OVERLOAD_NAME,
    EXPERIMENTAL_OVERLOAD_OP,
    EXPERIMENTAL_OVERLOAD_STATS_KEY,
    POLLYWOG_SYMBIOTE_COST_CAPABILITY,
    POLLYWOG_SYMBIOTE_COST_OP,
    POLLYWOG_SYMBIOTE_COST_STATS_KEY,
    POLLYWOG_SYMBIOTE_DISCARD_OP,
    POLLYWOG_SYMBIOTE_LOOT_CAPABILITY,
    POLLYWOG_SYMBIOTE_LOOT_OP,
    POLLYWOG_SYMBIOTE_LOOT_STATS_KEY,
    POLLYWOG_SYMBIOTE_NAME,
    bind_p2_b7_19_effect,
    pollywog_symbiote_cost_reduction,
    pollywog_symbiote_should_trigger,
)
from tests.common import resolve_pinned_card_db

EXPERIMENTAL_OVERLOAD_OID = "7851e4c8-020c-4a3d-88ed-0c97609cdfed"
POLLYWOG_SYMBIOTE_OID = "0a766368-c982-4cba-9638-c7a56978c240"
INSTANT_OID = "002965be-a36f-4a09-9ce0-c6535bca1703"  # Veil of Summer
SORCERY_OID = "00078ea3-0462-4a6e-b7b1-25fea012b2b7"  # Kavaron Consumed
CREATURE_OID = "000492bf-7eaa-4939-a51c-4eef74e4c1d1"  # Mine Security
MUTATE_CREATURE_OID = "0b718d21-6873-4613-ad15-660d30527fcd"  # Sea-Dasher Octopus

WIRE_SPEC_PATH = (
    Path(__file__).resolve().parent.parent
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_19.json"
)


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logs: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logs.append((actor, code, summary, dict(details)))


def _make_state() -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    for p in players.values():
        for zone in ("library", "hand", "battlefield", "graveyard", "exile", "stack"):
            p.zones.setdefault(zone, [])
    return GameState(
        game_id="test-p2-sb-319",
        config=GameConfig(),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={},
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
    annotations: dict[str, Any] | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations) if annotations else {},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    state.players[owner if zone in ("library", "graveyard", "exile") else ctrl].zones[zone].append(object_id)
    return card


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str,
    effects: list[dict[str, Any]],
    context_extra: dict[str, Any] | None = None,
) -> StackItem:
    ctx: dict[str, Any] = {"effects": effects}
    if context_extra:
        ctx.update(context_extra)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        context=ctx,
    )


class TestP2Sb319(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_metadata_p2_sb_319(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(EXPERIMENTAL_OVERLOAD_NAME, by_name)
        self.assertIn(POLLYWOG_SYMBIOTE_NAME, by_name)

        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            card_rec = self.card_db.lookup(handler["card_name"])
            self.assertIsNotNone(card_rec)
            self.assertEqual(len(handler["nodes"]), handler["expected_node_count"])
            for node in handler["nodes"]:
                self.assertIn(node["match"]["exact_material"], card_rec.oracle_text)

        for op, expected_cap in (
            (EXPERIMENTAL_OVERLOAD_OP, EXPERIMENTAL_OVERLOAD_CAPABILITY),
            (POLLYWOG_SYMBIOTE_COST_OP, POLLYWOG_SYMBIOTE_COST_CAPABILITY),
            (POLLYWOG_SYMBIOTE_LOOT_OP, POLLYWOG_SYMBIOTE_LOOT_CAPABILITY),
            (POLLYWOG_SYMBIOTE_DISCARD_OP, POLLYWOG_SYMBIOTE_LOOT_CAPABILITY),
        ):
            handler = self.registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing handler for {op}")
            self.assertEqual(handler.operation, op)
            self.assertEqual(handler.capability, expected_cap)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability_dependencies)
            self.assertTrue(handler.rule_references)

    def test_experimental_overload_empty_graveyard_p2_sb_319(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        eo_card = _add_card(
            state,
            object_id="1",
            ref="obj:eo:1",
            oracle_id=EXPERIMENTAL_OVERLOAD_OID,
            printed_name=EXPERIMENTAL_OVERLOAD_NAME,
            zone="stack",
            owner="p1",
        )
        item = _make_stack_item(
            stack_id="100",
            ref="stk:eo:1",
            label=EXPERIMENTAL_OVERLOAD_NAME,
            kind="spell",
            controller="p1",
            source_object_id=eo_card.object_id,
            effects=[{"op": EXPERIMENTAL_OVERLOAD_OP}],
        )
        _, bound = (
            item,
            bind_p2_b7_19_effect(sink, item, {"op": EXPERIMENTAL_OVERLOAD_OP}),
        )
        self.assertIsNotNone(bound)
        handler = self.registry.handler_for_operation(EXPERIMENTAL_OVERLOAD_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)

        execute_creation_intent(sink, prep.preparation_intents[0])
        tokens = [
            state.cards[oid]
            for oid in state.players["p1"].zones["battlefield"]
            if state.cards[oid].is_token
        ]
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0].printed_name, "Weird")
        self.assertEqual(tokens[0].annotations["colors"], ("U", "R"))
        self.assertEqual(tokens[0].annotations["power"], 0)
        self.assertEqual(tokens[0].annotations["toughness"], 0)
        self.assertEqual(eo_card.zone, "exile")
        self.assertIn(eo_card.object_id, state.players["p1"].zones["exile"])

    def test_experimental_overload_token_return_and_exile_p2_sb_319(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        eo_card = _add_card(
            state,
            object_id="1",
            ref="obj:eo:1",
            oracle_id=EXPERIMENTAL_OVERLOAD_OID,
            printed_name=EXPERIMENTAL_OVERLOAD_NAME,
            zone="stack",
            owner="p1",
        )
        inst = _add_card(
            state,
            object_id="2",
            ref="obj:inst:1",
            oracle_id=INSTANT_OID,
            printed_name="Veil of Summer",
            zone="graveyard",
            owner="p1",
        )
        sorc = _add_card(
            state,
            object_id="3",
            ref="obj:sorc:1",
            oracle_id=SORCERY_OID,
            printed_name="Kavaron Consumed",
            zone="graveyard",
            owner="p1",
        )
        creat = _add_card(
            state,
            object_id="4",
            ref="obj:creat:1",
            oracle_id=CREATURE_OID,
            printed_name="Mine Security",
            zone="graveyard",
            owner="p1",
        )
        item = _make_stack_item(
            stack_id="101",
            ref="stk:eo:2",
            label=EXPERIMENTAL_OVERLOAD_NAME,
            kind="spell",
            controller="p1",
            source_object_id=eo_card.object_id,
            effects=[{"op": EXPERIMENTAL_OVERLOAD_OP}],
        )
        bound = bind_p2_b7_19_effect(sink, item, {"op": EXPERIMENTAL_OVERLOAD_OP})
        handler = self.registry.handler_for_operation(EXPERIMENTAL_OVERLOAD_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(
            set(prep.request.choice.legal_refs),
            {inst.ref, sorc.ref},
        )
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, creat.ref)

        completion = handler.complete(
            sink,
            item,
            prep.continuation_effect,
            prep.request,
            inst.ref,
        )
        execute_creation_intent(sink, completion.intents[0])

        tokens = [
            state.cards[oid]
            for oid in state.players["p1"].zones["battlefield"]
            if state.cards[oid].is_token
        ]
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0].annotations["power"], 2)
        self.assertEqual(tokens[0].annotations["toughness"], 2)
        self.assertEqual(inst.zone, "hand")
        self.assertEqual(sorc.zone, "graveyard")
        self.assertEqual(creat.zone, "graveyard")
        self.assertEqual(eo_card.zone, "exile")
        records = state.players["p1"].stats[EXPERIMENTAL_OVERLOAD_STATS_KEY]
        self.assertEqual(records[-1]["x_value"], 2)
        self.assertEqual(records[-1]["returned_ref"], inst.ref)
        self.assertTrue(records[-1]["exiled_source"])

    def test_experimental_overload_decline_return_p2_sb_319(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        eo_card = _add_card(
            state,
            object_id="1",
            ref="obj:eo:1",
            oracle_id=EXPERIMENTAL_OVERLOAD_OID,
            printed_name=EXPERIMENTAL_OVERLOAD_NAME,
            zone="stack",
            owner="p1",
        )
        inst = _add_card(
            state,
            object_id="2",
            ref="obj:inst:1",
            oracle_id=INSTANT_OID,
            printed_name="Veil of Summer",
            zone="graveyard",
            owner="p1",
        )
        item = _make_stack_item(
            stack_id="102",
            ref="stk:eo:3",
            label=EXPERIMENTAL_OVERLOAD_NAME,
            kind="spell",
            controller="p1",
            source_object_id=eo_card.object_id,
            effects=[{"op": EXPERIMENTAL_OVERLOAD_OP}],
        )
        bound = bind_p2_b7_19_effect(sink, item, {"op": EXPERIMENTAL_OVERLOAD_OP})
        handler = self.registry.handler_for_operation(EXPERIMENTAL_OVERLOAD_OP)
        prep = handler.prepare(sink, item, bound)
        completion = handler.complete(sink, item, prep.continuation_effect, prep.request, [])
        execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(inst.zone, "graveyard")
        self.assertEqual(eo_card.zone, "exile")
        tokens = [
            state.cards[oid]
            for oid in state.players["p1"].zones["battlefield"]
            if state.cards[oid].is_token
        ]
        self.assertEqual(tokens[0].annotations["power"], 1)

    def test_pollywog_symbiote_cost_reduction_p2_sb_319(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        frog1 = _add_card(
            state,
            object_id="10",
            ref="obj:frog:1",
            oracle_id=POLLYWOG_SYMBIOTE_OID,
            printed_name=POLLYWOG_SYMBIOTE_NAME,
            zone="battlefield",
            owner="p1",
        )
        _add_card(
            state,
            object_id="11",
            ref="obj:frog:2",
            oracle_id=POLLYWOG_SYMBIOTE_OID,
            printed_name=POLLYWOG_SYMBIOTE_NAME,
            zone="battlefield",
            owner="p1",
        )
        octopus = _add_card(
            state,
            object_id="12",
            ref="obj:octo:1",
            oracle_id=MUTATE_CREATURE_OID,
            printed_name="Sea-Dasher Octopus",
            zone="stack",
            owner="p1",
        )
        vanilla = _add_card(
            state,
            object_id="13",
            ref="obj:van:1",
            oracle_id=CREATURE_OID,
            printed_name="Mine Security",
            zone="stack",
            owner="p1",
        )
        instant = _add_card(
            state,
            object_id="14",
            ref="obj:inst:1",
            oracle_id=INSTANT_OID,
            printed_name="Veil of Summer",
            zone="stack",
            owner="p1",
        )
        self.assertEqual(pollywog_symbiote_cost_reduction(sink, "p1", octopus), 2)
        self.assertEqual(pollywog_symbiote_cost_reduction(sink, "p1", octopus, per_source=True), 1)
        self.assertEqual(pollywog_symbiote_cost_reduction(sink, "p1", vanilla), 0)
        self.assertEqual(pollywog_symbiote_cost_reduction(sink, "p1", instant), 0)

        item = _make_stack_item(
            stack_id="200",
            ref="stk:frog:cost",
            label=POLLYWOG_SYMBIOTE_NAME,
            kind="static",
            controller="p1",
            source_object_id=frog1.object_id,
            effects=[{"op": POLLYWOG_SYMBIOTE_COST_OP}],
            context_extra={"spell_ref": octopus.ref},
        )
        bound = bind_p2_b7_19_effect(sink, item, {"op": POLLYWOG_SYMBIOTE_COST_OP})
        handler = self.registry.handler_for_operation(POLLYWOG_SYMBIOTE_COST_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        execute_creation_intent(sink, prep.preparation_intents[0])
        records = state.players["p1"].stats[POLLYWOG_SYMBIOTE_COST_STATS_KEY]
        self.assertEqual(records[-1]["reduction"], 1)
        self.assertTrue(records[-1]["qualifying_spell"])

    def test_pollywog_symbiote_loot_trigger_and_intervening_if_p2_sb_319(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        frog = _add_card(
            state,
            object_id="20",
            ref="obj:frog:1",
            oracle_id=POLLYWOG_SYMBIOTE_OID,
            printed_name=POLLYWOG_SYMBIOTE_NAME,
            zone="battlefield",
            owner="p1",
        )
        octopus = _add_card(
            state,
            object_id="21",
            ref="obj:octo:1",
            oracle_id=MUTATE_CREATURE_OID,
            printed_name="Sea-Dasher Octopus",
            zone="stack",
            owner="p1",
        )
        opp_octopus = _add_card(
            state,
            object_id="22",
            ref="obj:octo:2",
            oracle_id=MUTATE_CREATURE_OID,
            printed_name="Sea-Dasher Octopus",
            zone="stack",
            owner="p2",
        )
        vanilla = _add_card(
            state,
            object_id="23",
            ref="obj:van:1",
            oracle_id=CREATURE_OID,
            printed_name="Mine Security",
            zone="stack",
            owner="p1",
        )
        hand_card = _add_card(
            state,
            object_id="24",
            ref="obj:hand:1",
            oracle_id=INSTANT_OID,
            printed_name="Veil of Summer",
            zone="hand",
            owner="p1",
        )
        lib_card = _add_card(
            state,
            object_id="25",
            ref="obj:lib:1",
            oracle_id=SORCERY_OID,
            printed_name="Kavaron Consumed",
            zone="library",
            owner="p1",
        )

        self.assertTrue(pollywog_symbiote_should_trigger(sink, "p1", octopus))
        self.assertFalse(pollywog_symbiote_should_trigger(sink, "p1", opp_octopus))
        self.assertFalse(pollywog_symbiote_should_trigger(sink, "p1", vanilla))

        loot_handler = self.registry.handler_for_operation(POLLYWOG_SYMBIOTE_LOOT_OP)
        discard_handler = self.registry.handler_for_operation(POLLYWOG_SYMBIOTE_DISCARD_OP)

        # Intervening-if not met -> auto-continue, no draw
        non_qual_item = _make_stack_item(
            stack_id="300",
            ref="stk:frog:nonqual",
            label=POLLYWOG_SYMBIOTE_NAME,
            kind="trigger",
            controller="p1",
            source_object_id=frog.object_id,
            effects=[{"op": POLLYWOG_SYMBIOTE_LOOT_OP}],
            context_extra={"spell_ref": vanilla.ref},
        )
        non_qual_bound = bind_p2_b7_19_effect(
            sink, non_qual_item, {"op": POLLYWOG_SYMBIOTE_LOOT_OP}
        )
        nq_prep = loot_handler.prepare(sink, non_qual_item, non_qual_bound)
        self.assertIsNone(nq_prep.request)
        self.assertIsNotNone(nq_prep.auto_continue)
        execute_creation_intent(sink, nq_prep.preparation_intents[0])
        self.assertEqual(lib_card.zone, "library")

        # Qualifying mutate creature spell -> draw 1, prepend discard
        qual_item = _make_stack_item(
            stack_id="301",
            ref="stk:frog:qual",
            label=POLLYWOG_SYMBIOTE_NAME,
            kind="trigger",
            controller="p1",
            source_object_id=frog.object_id,
            effects=[{"op": POLLYWOG_SYMBIOTE_LOOT_OP}],
            context_extra={"spell_ref": octopus.ref},
        )
        qual_bound = bind_p2_b7_19_effect(
            sink, qual_item, {"op": POLLYWOG_SYMBIOTE_LOOT_OP}
        )
        prep = loot_handler.prepare(sink, qual_item, qual_bound)
        self.assertIsNotNone(prep.request)
        completion = loot_handler.complete(
            sink, qual_item, prep.continuation_effect, prep.request, "resolve"
        )
        self.assertEqual(len(completion.prepend_effects), 1)
        self.assertEqual(completion.prepend_effects[0]["op"], POLLYWOG_SYMBIOTE_DISCARD_OP)
        execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(lib_card.zone, "hand")

        # Discard step sees both original hand card and newly drawn card
        disc_prep = discard_handler.prepare(
            sink, qual_item, completion.prepend_effects[0]
        )
        self.assertIsNotNone(disc_prep.request)
        self.assertEqual(
            set(disc_prep.request.choice.legal_refs),
            {hand_card.ref, lib_card.ref},
        )
        with self.assertRaises(SemanticChoiceError):
            discard_handler.complete(
                sink, qual_item, disc_prep.continuation_effect, disc_prep.request, octopus.ref
            )
        disc_completion = discard_handler.complete(
            sink, qual_item, disc_prep.continuation_effect, disc_prep.request, hand_card.ref
        )
        execute_creation_intent(sink, disc_completion.intents[0])
        self.assertEqual(hand_card.zone, "graveyard")
        self.assertEqual(lib_card.zone, "hand")
        records = state.players["p1"].stats[POLLYWOG_SYMBIOTE_LOOT_STATS_KEY]
        self.assertTrue(records[-1]["discarded"])


if __name__ == "__main__":
    unittest.main()
