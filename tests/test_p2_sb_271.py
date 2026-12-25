"""Unit tests for P2 Stage B batch ``p2-sb-271`` (bundle ``p2-b6-31``).

Covers:
- ``Ent's Fury`` (conditional +1/+1 counter if power >= 4, +1/+1 EOT, fight)
- ``Gollum, Scheming Guide`` (reorder top two, choose land/nonland, opponent
  guess, remove from combat on correct guess, draw + unblockable on wrong guess)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.model import (
    CardInstance,
    Event,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.combat_triggers_ent_gollum_runtime import (
    ENTS_FURY_CAPABILITY,
    ENTS_FURY_EOT_KEY,
    ENTS_FURY_OP,
    ENTS_FURY_OPPONENT_OP,
    ENTS_FURY_STATS_KEY,
    GOLLUM_CAPABILITY,
    GOLLUM_CHOOSE_KIND_OP,
    GOLLUM_OP,
    GOLLUM_OPPONENT_GUESS_OP,
    GOLLUM_STATS_KEY,
    GOLLUM_UNBLOCKABLE_KEY,
    EntsFuryIntent,
    GollumGuessResolveIntent,
    GollumReorderIntent,
)
from quorune.semantic_runtime.stack_effect_binding import (
    _bind_original_occurrence_result,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item as _build_effect_stack_item

ENTS_FURY_OID = "6bc3c7fd-e371-467f-973c-4c9f0d1ba0bc"
GOLLUM_OID = "3fb5c9a6-3fab-4109-875b-83c92518c5eb"


class _StubSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        ev = Event(
            event_id=len(self.state.events) + 1,
            revision=len(self.state.events) + 1,
            turn_sequence=self.state.turn_sequence,
            active_player=actor,
            phase="main1",
            step="main",
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self.state.events.append(ev)

    def move_card(
        self,
        object_id: str,
        destination: str,
        *,
        controller: str | None = None,
        tapped: bool = False,
    ) -> None:
        card = self.state.cards[object_id]
        old_zone = card.zone
        old_owner = card.owner
        if old_zone and old_owner in self.state.players:
            zone_list = self.state.players[old_owner].zones.get(old_zone, [])
            if object_id in zone_list:
                zone_list.remove(object_id)
        dst_seat = controller or card.owner
        self.state.players[dst_seat].zones.setdefault(destination, []).append(object_id)
        card.zone = destination
        card.controller = dst_seat
        card.tapped = tapped


def _make_state(turn_sequence: int = 3) -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    for p in (p1, p2):
        p.zones.setdefault("stack", [])
    state = GameState(
        game_id="test-p2-sb-271",
        config=GameConfig(seed=42),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": None, "p2": None},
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
    zone: str,
    owner: str,
    controller: str,
    annotations: dict | None = None,
    counters: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=controller,
    )
    if counters:
        card.counters = dict(counters)
    state.cards[object_id] = card
    state.players[owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    ref: str,
    stack_id: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str,
    op: str,
) -> StackItem:
    return _build_effect_stack_item(
        ref=ref, stack_id=stack_id, label=label, kind=kind, controller=controller,
        source_object_id=source_object_id, op=op, effect_fields={"controller": controller},
    )


class P2Sb271Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_271(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b6_31.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            rec = self.db.by_oracle_id(
                ENTS_FURY_OID
                if handler["card_name"] == "Ent's Fury"
                else GOLLUM_OID
            )
            self.assertIsNotNone(rec)
            self.assertEqual(
                handler["nodes"][0]["match"]["exact_material"],
                rec.oracle_text,
            )

        registry = default_semantic_choice_registry()
        for op in (
            ENTS_FURY_OP,
            ENTS_FURY_OPPONENT_OP,
            GOLLUM_OP,
            GOLLUM_CHOOSE_KIND_OP,
            GOLLUM_OPPONENT_GUESS_OP,
        ):
            self.assertIn(op, registry.operations)
            h = registry.handler_for_operation(op)
            self.assertEqual(h.schema_version, 1)
            self.assertTrue(h.capability_dependencies)

        self.assertEqual(
            registry.handler_for_operation(ENTS_FURY_OP).capability,
            ENTS_FURY_CAPABILITY,
        )
        self.assertEqual(
            registry.handler_for_operation(GOLLUM_OP).capability,
            GOLLUM_CAPABILITY,
        )

    def test_ents_fury_power_four_counter_pump_and_fight_p2_sb_271(self) -> None:
        state = _make_state(turn_sequence=4)
        sink = _StubSink(state, self.db)

        own = _add_card(
            state,
            object_id="101",
            ref="obj_own_big",
            oracle_id=GOLLUM_OID,
            printed_name="Big Creature",
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Creature — Treefolk", "base_power": 4},
        )
        opp = _add_card(
            state,
            object_id="102",
            ref="obj_opp",
            oracle_id=GOLLUM_OID,
            printed_name="Opp Creature",
            zone="battlefield",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Creature — Orc", "base_power": 3},
        )
        item = _make_stack_item(
            ref="stk_1",
            stack_id="1",
            label="Ent's Fury",
            kind="spell",
            controller="p1",
            source_object_id="201",
            op=ENTS_FURY_OP,
        )

        registry = default_semantic_choice_registry()
        h1 = registry.handler_for_operation(ENTS_FURY_OP)
        bound_item, bound_eff = _bind_original_occurrence_result(
            sink, item, {"op": ENTS_FURY_OP, "controller": "p1"}
        )
        prep1 = h1.prepare(sink, bound_item, bound_eff)
        self.assertIsNotNone(prep1.request)
        comp1 = h1.complete(sink, bound_item, bound_eff, prep1.request, "obj_own_big")
        self.assertEqual(len(comp1.prepend_effects), 1)

        eff2 = dict(comp1.prepend_effects[0])
        h2 = registry.handler_for_operation(ENTS_FURY_OPPONENT_OP)
        prep2 = h2.prepare(sink, bound_item, eff2)
        self.assertIsNotNone(prep2.request)
        comp2 = h2.complete(sink, bound_item, eff2, prep2.request, "obj_opp")
        self.assertEqual(len(comp2.intents), 1)
        self.assertIsInstance(comp2.intents[0], EntsFuryIntent)

        actor, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["counter_added"])
        self.assertTrue(details["pumped_until_eot"])
        self.assertTrue(details["fought"])
        # Base 4 + 1 counter + 1 EOT = 6 damage to opp; opp base 3 damage to own
        self.assertEqual(own.counters.get("+1/+1"), 1)
        self.assertEqual(opp.marked_damage, 6)
        self.assertEqual(own.marked_damage, 3)
        self.assertIn(ENTS_FURY_EOT_KEY, own.annotations)
        self.assertEqual(len(state.players["p1"].stats[ENTS_FURY_STATS_KEY]), 1)

    def test_ents_fury_power_under_four_no_counter_still_pumps_and_fights_p2_sb_271(
        self,
    ) -> None:
        state = _make_state(turn_sequence=5)
        sink = _StubSink(state, self.db)

        own = _add_card(
            state,
            object_id="103",
            ref="obj_own_small",
            oracle_id=GOLLUM_OID,
            printed_name="Small Creature",
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Creature — Halfling", "base_power": 3},
        )
        opp = _add_card(
            state,
            object_id="104",
            ref="obj_opp_two",
            oracle_id=GOLLUM_OID,
            printed_name="Opp Creature",
            zone="battlefield",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Creature — Goblin", "base_power": 2},
        )

        intent = EntsFuryIntent(
            controller="p1",
            source_ref="src_ents_2",
            target_own_ref=own.ref,
            target_opp_ref=opp.ref,
            turn_sequence=5,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["counter_added"])
        self.assertTrue(details["pumped_until_eot"])
        self.assertTrue(details["fought"])
        # Base 3 + 0 counter + 1 EOT = 4 damage to opp; opp base 2 damage to own
        self.assertEqual(int(getattr(own, "counters", {}).get("+1/+1", 0)), 0)
        self.assertEqual(opp.marked_damage, 4)
        self.assertEqual(own.marked_damage, 2)

    def test_ents_fury_no_legal_targets_and_fizzle_p2_sb_271(self) -> None:
        state = _make_state(turn_sequence=2)
        sink = _StubSink(state, self.db)
        registry = default_semantic_choice_registry()
        h1 = registry.handler_for_operation(ENTS_FURY_OP)
        item = _make_stack_item(
            ref="stk_fizzle",
            stack_id="2",
            label="Ent's Fury",
            kind="spell",
            controller="p1",
            source_object_id="202",
            op=ENTS_FURY_OP,
        )
        prep = h1.prepare(sink, item, {"op": ENTS_FURY_OP, "controller": "p1"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        _, details = execute_creation_intent(
            sink,
            EntsFuryIntent(
                controller="p1",
                source_ref="src_missing",
                target_own_ref="missing_own",
                target_opp_ref="missing_opp",
                turn_sequence=2,
            ),
        )
        self.assertTrue(details["fizzled"])
        self.assertFalse(details["fought"])

    def test_gollum_swap_correct_guess_removes_from_combat_p2_sb_271(self) -> None:
        state = _make_state(turn_sequence=6)
        sink = _StubSink(state, self.db)

        gollum = _add_card(
            state,
            object_id="301",
            ref="obj_gollum",
            oracle_id=GOLLUM_OID,
            printed_name="Gollum, Scheming Guide",
            zone="battlefield",
            owner="p1",
            controller="p1",
        )
        # Put a combat object on state so removal from combat can be verified.
        state.combat = SimpleNamespace(
            attackers={"301": "p2"},
            blockers={},
            blocked_attackers=set(),
        )
        # Library bottom-to-top: [land_card, nonland_card] (top is nonland_card)
        _add_card(
            state,
            object_id="302",
            ref="obj_land",
            oracle_id=ENTS_FURY_OID,
            printed_name="Swamp",
            zone="library",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Basic Land — Swamp"},
        )
        _add_card(
            state,
            object_id="303",
            ref="obj_spell",
            oracle_id=ENTS_FURY_OID,
            printed_name="Ent's Fury",
            zone="library",
            owner="p1",
            controller="p1",
        )

        item = _make_stack_item(
            ref="stk_gollum_1",
            stack_id="3",
            label="Gollum trigger",
            kind="trigger",
            controller="p1",
            source_object_id="301",
            op=GOLLUM_OP,
        )
        registry = default_semantic_choice_registry()

        # Step 1: swap top two so Swamp becomes the top card
        h1 = registry.handler_for_operation(GOLLUM_OP)
        bound_item, bound_eff = _bind_original_occurrence_result(
            sink, item, {"op": GOLLUM_OP, "controller": "p1"}
        )
        p1 = h1.prepare(sink, bound_item, bound_eff)
        c1 = h1.complete(sink, bound_item, bound_eff, p1.request, "swap")
        self.assertIsInstance(c1.intents[0], GollumReorderIntent)
        _, reorder_details = execute_creation_intent(sink, c1.intents[0])
        self.assertTrue(reorder_details["swapped"])
        self.assertEqual(state.players["p1"].zones["library"][-1], "302")

        # Step 2: choose "land"
        h2 = registry.handler_for_operation(GOLLUM_CHOOSE_KIND_OP)
        eff2 = dict(c1.prepend_effects[0])
        p2 = h2.prepare(sink, bound_item, eff2)
        c2 = h2.complete(sink, bound_item, eff2, p2.request, "land")

        # Step 3: opponent guesses "yes" (right, since top card is Swamp)
        h3 = registry.handler_for_operation(GOLLUM_OPPONENT_GUESS_OP)
        eff3 = dict(c2.prepend_effects[0])
        p3 = h3.prepare(sink, bound_item, eff3)
        self.assertEqual(p3.request.public_context["opponent_seat"], "p2")
        c3 = h3.complete(sink, bound_item, eff3, p3.request, "yes")
        self.assertIsInstance(c3.intents[0], GollumGuessResolveIntent)

        _, details = execute_creation_intent(sink, c3.intents[0])
        self.assertTrue(details["guessed_right"])
        self.assertTrue(details["removed_from_combat"])
        self.assertFalse(details["drew_card"])
        self.assertFalse(details["made_unblockable"])
        self.assertNotIn("301", state.combat.attackers)
        self.assertNotIn(GOLLUM_UNBLOCKABLE_KEY, gollum.annotations)
        self.assertEqual(len(state.players["p1"].zones["hand"]), 0)

    def test_gollum_wrong_guess_draws_and_unblockable_p2_sb_271(self) -> None:
        state = _make_state(turn_sequence=7)
        sink = _StubSink(state, self.db)

        gollum = _add_card(
            state,
            object_id="401",
            ref="obj_gollum_2",
            oracle_id=GOLLUM_OID,
            printed_name="Gollum, Scheming Guide",
            zone="battlefield",
            owner="p1",
            controller="p1",
        )
        state.combat = SimpleNamespace(
            attackers={"401": "p2"},
            blockers={},
            blocked_attackers=set(),
        )
        _add_card(
            state,
            object_id="402",
            ref="obj_top_nonland",
            oracle_id=ENTS_FURY_OID,
            printed_name="Ent's Fury",
            zone="library",
            owner="p1",
            controller="p1",
        )

        intent = GollumGuessResolveIntent(
            controller="p1",
            opponent_seat="p2",
            source_ref=gollum.ref,
            chosen_kind="land",
            guess="yes",
            turn_sequence=7,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["guessed_right"])
        self.assertFalse(details["removed_from_combat"])
        self.assertTrue(details["drew_card"])
        self.assertEqual(details["drawn_ref"], "obj_top_nonland")
        self.assertTrue(details["made_unblockable"])
        self.assertIn("401", state.combat.attackers)
        self.assertEqual(state.players["p1"].zones["hand"], ["402"])
        self.assertEqual(gollum.annotations.get(GOLLUM_UNBLOCKABLE_KEY), 7)
        self.assertEqual(len(state.players["p1"].stats[GOLLUM_STATS_KEY]), 1)


if __name__ == "__main__":
    unittest.main()
