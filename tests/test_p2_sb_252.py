"""Stage B unit tests for P2 Batch 6 ``p2-sb-252`` (``p2-b6-12``).

Cards covered:
1. Alania, Divergent Storm (``63d50d5e-56de-44c4-b906-b2a21a56e3f3``)
2. Black Sun's Twilight (``af105cda-1f7c-4868-9407-a97c46bd762d``)
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_mana_casting_09_runtime import (
    ALANIA_CAPABILITY,
    ALANIA_EVENT,
    ALANIA_NAME,
    ALANIA_NEW_TARGETS_OP,
    ALANIA_OP,
    ALANIA_OPTION_DECLINE,
    ALANIA_OPTION_KEEP,
    ALANIA_ORACLE_ID,
    BLACK_SUNS_TWILIGHT_CAPABILITY,
    BLACK_SUNS_TWILIGHT_EVENT,
    BLACK_SUNS_TWILIGHT_NAME,
    BLACK_SUNS_TWILIGHT_OP,
    BLACK_SUNS_TWILIGHT_ORACLE_ID,
    BLACK_SUNS_TWILIGHT_REANIMATE_OP,
    AlaniaDivergentStormIntent,
    BlackSunsTwilightIntent,
    effective_black_suns_twilight_delta,
    record_spell_cast_for_alania,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result


REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_12.json"

# Generic real-format fixture IDs for synthetic test cards.
FIXTURE_BEAR_OID = "00000000-0000-0000-0000-000000000101"
FIXTURE_TITAN_OID = "00000000-0000-0000-0000-000000000102"
FIXTURE_OTTER_OID = "00000000-0000-0000-0000-000000000103"
FIXTURE_INSTANT_OID = "00000000-0000-0000-0000-000000000104"
FIXTURE_SORCERY_OID = "00000000-0000-0000-0000-000000000105"


class _TestSink:
    """Lightweight GameState-backed sink implementing _log and move_card."""

    def __init__(self, state: GameState) -> None:
        self.state = state
        self._event_seq = 0

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self._event_seq += 1
        self.state.events.append(
            Event(
                event_id=self._event_seq,
                revision=self._event_seq,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player or "p1",
                phase="main1",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    def move_card(
        self,
        object_id: str,
        destination_zone: str,
        *,
        controller: str | None = None,
        tapped: bool = False,
    ) -> None:
        card = self.state.cards[object_id]
        old_zone = card.zone
        owner = card.owner
        if old_zone and old_zone in self.state.players[owner].zones:
            zlist = self.state.players[owner].zones[old_zone]
            if object_id in zlist:
                zlist.remove(object_id)
        target_seat = controller or card.controller or owner
        self.state.players[target_seat].zones.setdefault(destination_zone, []).append(
            object_id
        )
        card.zone = destination_zone
        card.controller = target_seat
        card.tapped = tapped


def _make_state(turn_sequence: int = 1) -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    p1.zones = {"battlefield": [], "graveyard": [], "hand": [], "library": []}
    p2.zones = {"battlefield": [], "graveyard": [], "hand": [], "library": []}
    state = GameState(
        game_id="test_p2_sb_252",
        config=GameConfig(seed=252),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "deck1", "p2": "deck2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    state.active_player = "p1"
    state.stack = []
    state.events = []
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    zone: str,
    owner: str,
    type_line: str,
    mana_value: int = 0,
    controller: str | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={"type_line": type_line, "mana_value": mana_value},
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )
    state.cards[object_id] = card
    state.players[card.controller if zone == "battlefield" else owner].zones.setdefault(
        zone, []
    ).append(object_id)
    return card


class TestP2Sb252(unittest.TestCase):
    def test_wire_spec_loads_and_matches_constraints_p2_sb_252(self) -> None:
        raw = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(len(raw["handlers"]), 2)
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        loaded = load_p2_wire_spec_handlers(SPEC_PATH.parent)
        alania = [h for h in loaded if ALANIA_NAME in h.face_names]
        twilight = [h for h in loaded if BLACK_SUNS_TWILIGHT_NAME in h.face_names]
        self.assertEqual(len(alania), 1)
        self.assertEqual(len(twilight), 1)

    def test_choice_registry_has_all_operations_p2_sb_252(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (
            ALANIA_OP,
            ALANIA_NEW_TARGETS_OP,
            BLACK_SUNS_TWILIGHT_OP,
            BLACK_SUNS_TWILIGHT_REANIMATE_OP,
        ):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

    def test_alania_tracks_first_instant_sorcery_and_other_otter_p2_sb_252(self) -> None:
        state = _make_state(turn_sequence=1)
        sink = _TestSink(state)

        trig, cats = record_spell_cast_for_alania(
            sink, "p1", "Lightning Bolt", type_line="Instant", spell_ref="spell:1"
        )
        self.assertTrue(trig)
        self.assertEqual(cats, ("instant",))

        trig2, cats2 = record_spell_cast_for_alania(
            sink, "p1", "Opt", type_line="Instant", spell_ref="spell:2"
        )
        self.assertFalse(trig2)
        self.assertEqual(cats2, ())

        trig3, cats3 = record_spell_cast_for_alania(
            sink, "p1", "Divination", type_line="Sorcery", spell_ref="spell:3"
        )
        self.assertTrue(trig3)
        self.assertEqual(cats3, ("sorcery",))

        # Alania herself must NOT trigger "other than Alania"
        trig_self, cats_self = record_spell_cast_for_alania(
            sink,
            "p1",
            ALANIA_NAME,
            type_line="Legendary Creature — Otter Wizard",
            spell_ref="spell:alania",
        )
        self.assertFalse(trig_self)
        self.assertEqual(cats_self, ())

        trig_otter, cats_otter = record_spell_cast_for_alania(
            sink,
            "p1",
            "Otter Token",
            type_line="Creature — Otter",
            spell_ref="spell:otter1",
        )
        self.assertTrue(trig_otter)
        self.assertEqual(cats_otter, ("otter_other",))

        trig_otter2, _ = record_spell_cast_for_alania(
            sink,
            "p1",
            "Another Otter",
            type_line="Creature — Otter",
            spell_ref="spell:otter2",
        )
        self.assertFalse(trig_otter2)

        # Next turn resets tracking
        state.turn_sequence = 2
        trig_next, cats_next = record_spell_cast_for_alania(
            sink, "p1", "Opt", type_line="Instant", spell_ref="spell:4"
        )
        self.assertTrue(trig_next)
        self.assertEqual(cats_next, ("instant",))

    def test_alania_decline_does_not_draw_or_copy_p2_sb_252(self) -> None:
        state = _make_state()
        _add_card(
            state,
            object_id="lib_p2_1",
            ref="card:lib_p2_1",
            oracle_id=FIXTURE_INSTANT_OID,
            name="Opt",
            zone="library",
            owner="p2",
            type_line="Instant",
        )
        sink = _TestSink(state)
        item = StackItem(
            ref="trig:alania_1",
            stack_id="alania_trig_1",
            label=ALANIA_NAME,
            kind="triggered_ability",
            controller="p1",
            source_object_id="alania_obj",
            card_object_id=None,
            context={"effects": [{"op": ALANIA_OP}], "original_spell_ref": "stack:bolt_1"},
        )
        handler = default_semantic_choice_registry().handler_for_operation(ALANIA_OP)
        effect = {"op": ALANIA_OP, "controller": "p1", "source_ref": "card:alania", "original_spell_ref": "stack:bolt_1"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, (ALANIA_OPTION_DECLINE, "p2"))

        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, ALANIA_OPTION_DECLINE)
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["declined"])
        self.assertFalse(details["copied"])
        self.assertEqual(len(state.players["p2"].zones["hand"]), 0)
        self.assertEqual(len(state.stack), 0)

    def test_alania_gift_draw_copies_and_retargets_p2_sb_252(self) -> None:
        state = _make_state()
        _add_card(
            state,
            object_id="lib_p2_1",
            ref="card:lib_p2_1",
            oracle_id=FIXTURE_INSTANT_OID,
            name="Opt",
            zone="library",
            owner="p2",
            type_line="Instant",
        )
        orig_spell = StackItem(
            ref="stack:bolt_1",
            stack_id="bolt_1",
            label="Lightning Bolt",
            kind="spell",
            controller="p1",
            source_object_id="bolt_obj",
            context={"target_ref": "card:target_a"},
        )
        state.stack.append(orig_spell)
        sink = _TestSink(state)

        item = StackItem(
            ref="trig:alania_1",
            stack_id="alania_trig_1",
            label=ALANIA_NAME,
            kind="triggered_ability",
            controller="p1",
            source_object_id="alania_obj",
            card_object_id=None,
            context={"effects": [{"op": ALANIA_OP}], "original_spell_ref": "stack:bolt_1"},
        )
        registry = default_semantic_choice_registry()
        h1 = registry.handler_for_operation(ALANIA_OP)
        effect = {
            "op": ALANIA_OP,
            "controller": "p1",
            "source_ref": "card:alania",
            "original_spell_ref": "stack:bolt_1",
            "original_spell_label": "Lightning Bolt",
            "legal_new_targets": ("card:target_a", "card:target_b"),
        }
        prep1 = h1.prepare(sink, item, effect)
        comp1 = h1.complete(sink, item, prep1.continuation_effect, prep1.request, "p2")
        self.assertEqual(len(comp1.prepend_effects), 1)
        next_eff = comp1.prepend_effects[0]
        self.assertEqual(next_eff["op"], ALANIA_NEW_TARGETS_OP)

        h2 = registry.handler_for_operation(ALANIA_NEW_TARGETS_OP)
        prep2 = h2.prepare(sink, item, next_eff)
        self.assertIn(ALANIA_OPTION_KEEP, prep2.request.choice.legal_values)
        comp2 = h2.complete(sink, item, prep2.continuation_effect, prep2.request, "card:target_b")
        actor, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["drew_card"])
        self.assertTrue(details["copied"])
        self.assertEqual(details["new_target_ref"], "card:target_b")
        self.assertEqual(len(state.players["p2"].zones["hand"]), 1)
        self.assertEqual(len(state.stack), 2)
        copy_item = state.stack[-1]
        self.assertTrue(copy_item.context["is_copy"])
        self.assertEqual(copy_item.context["target_ref"], "card:target_b")
        self.assertEqual(state.events[-1].code, ALANIA_EVENT)

    def test_black_suns_twilight_below_5_applies_minus_x_only_p2_sb_252(self) -> None:
        state = _make_state()
        bear = _add_card(
            state,
            object_id="bear_1",
            ref="card:bear_1",
            oracle_id=FIXTURE_BEAR_OID,
            name="Runeclaw Bear",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
            mana_value=2,
        )
        _add_card(
            state,
            object_id="gy_bear",
            ref="card:gy_bear",
            oracle_id=FIXTURE_BEAR_OID,
            name="Grizzly Bears",
            zone="graveyard",
            owner="p1",
            type_line="Creature — Bear",
            mana_value=2,
        )
        sink = _TestSink(state)
        item = StackItem(
            ref="stack:bst_1",
            stack_id="bst_1",
            label=BLACK_SUNS_TWILIGHT_NAME,
            kind="spell",
            controller="p1",
            source_object_id="bst_obj",
            context={"x_value": 3},
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": BLACK_SUNS_TWILIGHT_OP}
        )
        self.assertEqual(bound["x_value"], 3)

        handler = default_semantic_choice_registry().handler_for_operation(
            BLACK_SUNS_TWILIGHT_OP
        )
        prep = handler.prepare(sink, item, bound)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)
        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, "card:bear_1")
        self.assertEqual(len(comp.prepend_effects), 0)
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["power_delta"], -3)
        self.assertEqual(details["toughness_delta"], -3)
        self.assertEqual(effective_black_suns_twilight_delta(sink, bear), -3)
        self.assertEqual(details["reanimated_card_ref"], "")
        self.assertEqual(state.cards["gy_bear"].zone, "graveyard")
        self.assertEqual(state.events[-1].code, BLACK_SUNS_TWILIGHT_EVENT)

    def test_black_suns_twilight_5_or_more_reanimates_tapped_p2_sb_252(self) -> None:
        state = _make_state()
        _add_card(
            state,
            object_id="bear_1",
            ref="card:bear_1",
            oracle_id=FIXTURE_BEAR_OID,
            name="Runeclaw Bear",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
            mana_value=2,
        )
        gy_ok = _add_card(
            state,
            object_id="gy_ok",
            ref="card:gy_ok",
            oracle_id=FIXTURE_OTTER_OID,
            name="Storm Otter",
            zone="graveyard",
            owner="p1",
            type_line="Creature — Otter",
            mana_value=5,
        )
        _add_card(
            state,
            object_id="gy_too_big",
            ref="card:gy_too_big",
            oracle_id=FIXTURE_TITAN_OID,
            name="Huge Titan",
            zone="graveyard",
            owner="p1",
            type_line="Creature — Giant",
            mana_value=6,
        )
        _add_card(
            state,
            object_id="gy_spell",
            ref="card:gy_spell",
            oracle_id=FIXTURE_SORCERY_OID,
            name="Divination",
            zone="graveyard",
            owner="p1",
            type_line="Sorcery",
            mana_value=3,
        )
        sink = _TestSink(state)
        item = StackItem(
            ref="stack:bst_2",
            stack_id="bst_2",
            label=BLACK_SUNS_TWILIGHT_NAME,
            kind="spell",
            controller="p1",
            source_object_id="bst_obj",
            context={"x_value": 5},
        )
        registry = default_semantic_choice_registry()
        h1 = registry.handler_for_operation(BLACK_SUNS_TWILIGHT_OP)
        effect = {"op": BLACK_SUNS_TWILIGHT_OP, "controller": "p1", "source_ref": "stack:bst_2", "x_value": 5}
        prep1 = h1.prepare(sink, item, effect)
        # Choosing 0 target creatures is legal ("Up to one target creature")
        comp1 = h1.complete(sink, item, prep1.continuation_effect, prep1.request, [])
        self.assertEqual(len(comp1.prepend_effects), 1)
        next_eff = comp1.prepend_effects[0]
        self.assertEqual(next_eff["op"], BLACK_SUNS_TWILIGHT_REANIMATE_OP)

        h2 = registry.handler_for_operation(BLACK_SUNS_TWILIGHT_REANIMATE_OP)
        prep2 = h2.prepare(sink, item, next_eff)
        self.assertEqual(prep2.request.choice.legal_refs, ("card:gy_ok",))
        with self.assertRaises(SemanticChoiceError):
            h2.complete(sink, item, prep2.continuation_effect, prep2.request, "card:gy_too_big")
        comp2 = h2.complete(sink, item, prep2.continuation_effect, prep2.request, "card:gy_ok")
        _, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(details["reanimated_card_ref"], "card:gy_ok")
        self.assertTrue(details["reanimated_tapped"])
        self.assertEqual(gy_ok.zone, "battlefield")
        self.assertTrue(gy_ok.tapped)

    def test_constants_and_capabilities_p2_sb_252(self) -> None:
        self.assertEqual(ALANIA_ORACLE_ID, "63d50d5e-56de-44c4-b906-b2a21a56e3f3")
        self.assertEqual(BLACK_SUNS_TWILIGHT_ORACLE_ID, "af105cda-1f7c-4868-9407-a97c46bd762d")
        self.assertTrue(ALANIA_CAPABILITY.startswith("triggered.alania_divergent_storm."))
        self.assertTrue(BLACK_SUNS_TWILIGHT_CAPABILITY.startswith("spell.black_suns_twilight."))
        self.assertIsInstance(AlaniaDivergentStormIntent("p1", "s", "p2", "sp"), AlaniaDivergentStormIntent)
        self.assertIsInstance(BlackSunsTwilightIntent("p1", "s", 5), BlackSunsTwilightIntent)


if __name__ == "__main__":
    unittest.main()
