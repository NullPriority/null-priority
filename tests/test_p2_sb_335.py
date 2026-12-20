"""Tests for P2 Stage B batch ``p2-sb-335`` (bundle ``p2-b7-35``).

Cards:
1. Demonfire (``314a5c76-1a68-433b-a383-1834400254a8``)
2. Rubblebelt Raiders (``7904dd02-f231-4538-b1bb-81bce69309b1``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_combat_triggers_18_runtime import (
    DEMONFIRE_CAPABILITY,
    DEMONFIRE_EXILE_RIDERS_KEY,
    DEMONFIRE_OP,
    DEMONFIRE_STATS_KEY,
    RUBBLEBELT_RAIDERS_CAPABILITY,
    RUBBLEBELT_RAIDERS_OP,
    RUBBLEBELT_RAIDERS_STATS_KEY,
    apply_demonfire_exile_replacement,
    bind_p2_b7_35_effect,
    count_attacking_creatures_controlled_by,
    demonfire_cant_be_countered,
    demonfire_damage_cant_be_prevented,
    demonfire_should_exile_instead,
    is_demonfire_hellbent,
)
from tests.common import resolve_pinned_card_db

DEMONFIRE_OID = "314a5c76-1a68-433b-a383-1834400254a8"
RUBBLEBELT_RAIDERS_OID = "7904dd02-f231-4538-b1bb-81bce69309b1"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
REPO_ROOT = Path(__file__).resolve().parents[1]


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logs: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logs.append((actor, code, summary, dict(details)))


def _make_state(turn_sequence: int = 1) -> GameState:
    players = {
        "P1": PlayerState(seat="P1", name="P1", in_game=True),
        "P2": PlayerState(seat="P2", name="P2", in_game=True),
    }
    state = GameState(
        game_id="test-p2-sb-335",
        config=GameConfig(),
        players=players,
        turn_order=["P1", "P2"],
        cards={},
        deck_names={"P1": "Deck1", "P2": "Deck2"},
        commander_oracle_ids={"P1": [], "P2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = owner if controller is None else controller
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
    state.cards[object_id] = card
    state.players[owner if zone != "battlefield" else ctrl].zones.setdefault(
        zone, []
    ).append(object_id)
    return card


def _make_stack_item(
    *,
    ref: str,
    stack_id: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str | None,
    effect: dict,
    extra_context: dict | None = None,
) -> StackItem:
    ctx = {"effects": [effect]}
    if extra_context:
        ctx.update(extra_context)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        context=ctx,
    )


class TestP2Sb335(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_335(self) -> None:
        spec_path = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_35.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Demonfire", handlers)
        self.assertIn("Rubblebelt Raiders", handlers)

        df_rec = self.card_db.by_oracle_id(DEMONFIRE_OID)
        rr_rec = self.card_db.by_oracle_id(RUBBLEBELT_RAIDERS_OID)
        self.assertIsNotNone(df_rec)
        self.assertIsNotNone(rr_rec)
        self.assertEqual(
            handlers["Demonfire"]["nodes"][0]["match"]["exact_material"],
            df_rec.oracle_text,
        )
        self.assertEqual(
            handlers["Rubblebelt Raiders"]["nodes"][0]["match"]["exact_material"],
            rr_rec.oracle_text,
        )

        registry = default_semantic_choice_registry()
        df_handler = registry.handler_for_operation(DEMONFIRE_OP)
        rr_handler = registry.handler_for_operation(RUBBLEBELT_RAIDERS_OP)
        self.assertIsNotNone(df_handler)
        self.assertIsNotNone(rr_handler)
        self.assertEqual(df_handler.capability, DEMONFIRE_CAPABILITY)
        self.assertEqual(rr_handler.capability, RUBBLEBELT_RAIDERS_CAPABILITY)
        self.assertEqual(df_handler.schema_version, 1)
        self.assertEqual(rr_handler.schema_version, 1)
        self.assertTrue(df_handler.rule_references)
        self.assertTrue(rr_handler.rule_references)

    def test_demonfire_creature_damage_and_exile_replacement_p2_sb_335(self) -> None:
        state = _make_state(turn_sequence=3)
        # P1 has a card in hand -> NOT hellbent.
        _add_card(
            state,
            object_id="100",
            ref="card:hand1",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            owner="P1",
            zone="hand",
            annotations={"type_line": "Creature — Bear"},
        )
        target = _add_card(
            state,
            object_id="101",
            ref="perm:target_bear",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            owner="P2",
            zone="battlefield",
            annotations={"type_line": "Creature — Bear"},
        )
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item(
            ref="spell:demonfire1",
            stack_id="1",
            label="Demonfire",
            kind="spell",
            controller="P1",
            source_object_id="200",
            effect={"op": DEMONFIRE_OP, "x_value": 4, "target_ref": target.ref},
        )
        bound = bind_p2_b7_35_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        self.assertFalse(bound["hellbent"])
        self.assertFalse(bound["cant_be_countered"])
        self.assertFalse(bound["damage_cant_be_prevented"])

        handler = default_semantic_choice_registry().handler_for_operation(DEMONFIRE_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)

        execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(target.marked_damage, 4)
        self.assertTrue(demonfire_should_exile_instead(sink, target.ref, turn_sequence=3))
        self.assertFalse(demonfire_should_exile_instead(sink, target.ref, turn_sequence=4))

        replaced = apply_demonfire_exile_replacement(sink, target.ref, turn_sequence=3)
        self.assertTrue(replaced["replaced"])
        self.assertEqual(target.zone, "exile")
        self.assertIn(target.object_id, state.players["P2"].zones["exile"])
        self.assertFalse(demonfire_should_exile_instead(sink, target.ref, turn_sequence=3))
        self.assertEqual(len(state.players["P1"].stats[DEMONFIRE_EXILE_RIDERS_KEY]), 1)

    def test_demonfire_hellbent_unpreventable_and_non_hellbent_prevented_p2_sb_335(self) -> None:
        state = _make_state(turn_sequence=2)
        sink = _FakeSink(state, self.card_db)

        # P1 has empty hand -> hellbent active.
        self.assertTrue(is_demonfire_hellbent(sink, "P1"))
        self.assertTrue(demonfire_cant_be_countered(sink, "P1"))
        self.assertTrue(demonfire_damage_cant_be_prevented(sink, "P1"))

        item_hb = _make_stack_item(
            ref="spell:demonfire_hb",
            stack_id="2",
            label="Demonfire",
            kind="spell",
            controller="P1",
            source_object_id="201",
            effect={
                "op": DEMONFIRE_OP,
                "x_value": 5,
                "target_player": "P2",
                "prevent_damage": True,
            },
        )
        bound_hb = bind_p2_b7_35_effect(sink, item_hb, item_hb.context["effects"][0])
        self.assertTrue(bound_hb["hellbent"])
        handler = default_semantic_choice_registry().handler_for_operation(DEMONFIRE_OP)
        prep_hb = handler.prepare(sink, item_hb, bound_hb)
        execute_creation_intent(sink, prep_hb.preparation_intents[0])
        self.assertEqual(state.players["P2"].life, 35)
        rec_hb = state.players["P1"].stats[DEMONFIRE_STATS_KEY][-1]
        self.assertFalse(rec_hb["damage_prevented"])
        self.assertEqual(rec_hb["damage_dealt"], 5)

        # Now add a card to P1's hand -> NOT hellbent, so prevention applies.
        _add_card(
            state,
            object_id="102",
            ref="card:hand_block",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            owner="P1",
            zone="hand",
            annotations={"type_line": "Creature — Bear"},
        )
        self.assertFalse(is_demonfire_hellbent(sink, "P1"))
        bound_nhb = bind_p2_b7_35_effect(sink, item_hb, item_hb.context["effects"][0])
        prep_nhb = handler.prepare(sink, item_hb, bound_nhb)
        execute_creation_intent(sink, prep_nhb.preparation_intents[0])
        self.assertEqual(state.players["P2"].life, 35)
        rec_nhb = state.players["P1"].stats[DEMONFIRE_STATS_KEY][-1]
        self.assertTrue(rec_nhb["damage_prevented"])
        self.assertEqual(rec_nhb["damage_dealt"], 0)

    def test_demonfire_interactive_target_choice_p2_sb_335(self) -> None:
        state = _make_state(turn_sequence=1)
        sink = _FakeSink(state, self.card_db)
        bear = _add_card(
            state,
            object_id="105",
            ref="perm:bear_choice",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            owner="P2",
            zone="battlefield",
            annotations={"type_line": "Creature — Bear"},
        )
        item = _make_stack_item(
            ref="spell:demonfire_choice",
            stack_id="3",
            label="Demonfire",
            kind="spell",
            controller="P1",
            source_object_id="202",
            effect={"op": DEMONFIRE_OP, "x_value": 2},
        )
        bound = bind_p2_b7_35_effect(sink, item, item.context["effects"][0])
        handler = default_semantic_choice_registry().handler_for_operation(DEMONFIRE_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertIn("P2", prep.request.choice.legal_values)
        self.assertIn(bear.ref, prep.request.choice.legal_values)

        completion = handler.complete(
            sink, item, prep.continuation_effect, prep.request, {"target": "P2"}
        )
        execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(state.players["P2"].life, 38)

    def test_rubblebelt_raiders_counts_attacking_creatures_p2_sb_335(self) -> None:
        state = _make_state(turn_sequence=4)
        raiders = _add_card(
            state,
            object_id="301",
            ref="perm:raiders",
            oracle_id=RUBBLEBELT_RAIDERS_OID,
            printed_name="Rubblebelt Raiders",
            owner="P1",
            zone="battlefield",
            annotations={"type_line": "Creature — Human Warrior", "attacking": True},
        )
        raiders.attacking = "P2"
        ally1 = _add_card(
            state,
            object_id="302",
            ref="perm:ally1",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            owner="P1",
            zone="battlefield",
            annotations={"type_line": "Creature — Bear", "attacking": True},
        )
        ally1.attacking = "P2"
        # Non-attacking ally should not be counted.
        _add_card(
            state,
            object_id="303",
            ref="perm:blocker",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            owner="P1",
            zone="battlefield",
            annotations={"type_line": "Creature — Bear"},
        )
        # Opponent attacking creature should not be counted.
        opp_att = _add_card(
            state,
            object_id="304",
            ref="perm:opp_att",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            owner="P2",
            zone="battlefield",
            annotations={"type_line": "Creature — Bear", "attacking": True},
        )
        opp_att.attacking = "P1"
        state.combat = SimpleNamespace(attackers=[raiders.object_id, ally1.object_id, opp_att.object_id])

        sink = _FakeSink(state, self.card_db)
        self.assertEqual(
            count_attacking_creatures_controlled_by(sink, "P1", source_card=raiders),
            2,
        )

        item = _make_stack_item(
            ref=raiders.ref,
            stack_id="4",
            label="Rubblebelt Raiders",
            kind="trigger",
            controller="P1",
            source_object_id=None,
            effect={"op": RUBBLEBELT_RAIDERS_OP},
        )
        bound = bind_p2_b7_35_effect(sink, item, item.context["effects"][0])
        handler = default_semantic_choice_registry().handler_for_operation(
            RUBBLEBELT_RAIDERS_OP
        )
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(raiders.counters.get("+1/+1"), 2)
        rec = state.players["P1"].stats[RUBBLEBELT_RAIDERS_STATS_KEY][-1]
        self.assertEqual(rec["attacking_count"], 2)
        self.assertEqual(rec["counters_added"], 2)

        # Attack again with an explicit attacking count of 3 -> stacks to 5 counters.
        item2 = _make_stack_item(
            ref=raiders.ref,
            stack_id="5",
            label="Rubblebelt Raiders",
            kind="trigger",
            controller="P1",
            source_object_id=None,
            effect={"op": RUBBLEBELT_RAIDERS_OP},
            extra_context={"attacking_count": 3},
        )
        bound2 = bind_p2_b7_35_effect(sink, item2, item2.context["effects"][0])
        prep2 = handler.prepare(sink, item2, bound2)
        execute_creation_intent(sink, prep2.preparation_intents[0])
        self.assertEqual(raiders.counters.get("+1/+1"), 5)

    def test_rubblebelt_raiders_left_battlefield_p2_sb_335(self) -> None:
        state = _make_state(turn_sequence=5)
        raiders = _add_card(
            state,
            object_id="310",
            ref="perm:raiders_gone",
            oracle_id=RUBBLEBELT_RAIDERS_OID,
            printed_name="Rubblebelt Raiders",
            owner="P1",
            zone="graveyard",
            annotations={"type_line": "Creature — Human Warrior"},
        )
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item(
            ref=raiders.ref,
            stack_id="6",
            label="Rubblebelt Raiders",
            kind="trigger",
            controller="P1",
            source_object_id=None,
            effect={"op": RUBBLEBELT_RAIDERS_OP},
        )
        bound = bind_p2_b7_35_effect(sink, item, item.context["effects"][0])
        handler = default_semantic_choice_registry().handler_for_operation(
            RUBBLEBELT_RAIDERS_OP
        )
        prep = handler.prepare(sink, item, bound)
        execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(raiders.counters.get("+1/+1", 0), 0)
        rec = state.players["P1"].stats[RUBBLEBELT_RAIDERS_STATS_KEY][-1]
        self.assertEqual(rec["reason"], "source_left_battlefield")


if __name__ == "__main__":
    unittest.main()
