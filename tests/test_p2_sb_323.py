from __future__ import annotations

import json
from pathlib import Path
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
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_draconic_riddle_runtime import (
    DRACONIC_ROAR_CAPABILITY,
    DRACONIC_ROAR_EVENT,
    DRACONIC_ROAR_OP,
    DRACONIC_ROAR_REVEAL_CAPABILITY,
    DRACONIC_ROAR_REVEAL_OP,
    DRACONIC_ROAR_RIDER_KEY,
    DRACONIC_ROAR_STATS_KEY,
    RIDDLE_OF_LIGHTNING_CAPABILITY,
    RIDDLE_OF_LIGHTNING_EVENT,
    RIDDLE_OF_LIGHTNING_OP,
    RIDDLE_OF_LIGHTNING_STATS_KEY,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

OID_DRACONIC_ROAR = "843af5d3-447e-40e4-a562-f5a7ed09ca3e"
OID_RIDDLE = "ea480035-9f1b-40c9-a3a5-ce7cd093dfcf"
OID_SHIVAN_DRAGON = "711eea87-0fa3-46e0-a42b-fa5a86455f04"
OID_GRIZZLY_BEARS = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
OID_MOUNTAIN = "a3fb7228-e76b-4e96-a40e-20b5fed75685"
OID_SOL_RING = "6ad8011d-3471-4369-9d68-b264cc027487"
OID_JACE_BELEREN = "cc2b6e58-2d6f-495e-95f3-9496105c4cba"
OID_FIREBALL = "aa7714b0-2bfb-458a-8ebf-37ec2c53383e"

WIRE_SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_23.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        event = Event(
            event_id=len(self.state.events) + 1,
            revision=self.state.revision,
            turn_sequence=self.state.turn_sequence,
            active_player="p1",
            phase=self.state.phase,
            step=self.state.step,
            actor=actor,
            code=code,
            summary=summary,
            details=details,
            visibility=list(self.state.turn_order),
        )
        self.state.events.append(event)


def _make_card(
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict | None = None,
    counters: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations) if annotations is not None else {},
        zone=zone,
        owner=owner,
        controller=controller if controller is not None else owner,
    )
    if counters is not None:
        card.counters = dict(counters)
    return card


def _make_state() -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    p1.life = 40
    p2.life = 40
    for seat_state in (p1, p2):
        for zone_name in ("library", "hand", "battlefield", "graveyard", "exile", "stack", "command"):
            seat_state.zones.setdefault(zone_name, [])
    return GameState(
        game_id="test-p2-sb-323",
        config=GameConfig(),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "D1", "p2": "D2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _make_item(stack_id: str, ref: str, label: str, controller: str, op: str, context: dict | None = None) -> StackItem:
    ctx = {"effects": [{"op": op, "controller": controller, "source_ref": ref}]}
    if context:
        ctx.update(context)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=ref,
        context=ctx,
    )


class TestP2Sb323(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_registry_and_wire_spec_p2_sb_323(self) -> None:
        raw = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(len(raw["handlers"]), 2)
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        h_rev = self.registry.handler_for_operation(DRACONIC_ROAR_REVEAL_OP)
        h_roar = self.registry.handler_for_operation(DRACONIC_ROAR_OP)
        h_riddle = self.registry.handler_for_operation(RIDDLE_OF_LIGHTNING_OP)

        self.assertEqual(h_rev.capability, DRACONIC_ROAR_REVEAL_CAPABILITY)
        self.assertEqual(h_roar.capability, DRACONIC_ROAR_CAPABILITY)
        self.assertEqual(h_riddle.capability, RIDDLE_OF_LIGHTNING_CAPABILITY)
        for handler in (h_rev, h_roar, h_riddle):
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability_dependencies)
            self.assertTrue(handler.rule_references)

    def test_draconic_roar_no_dragon_p2_sb_323(self) -> None:
        state = _make_state()
        bear = _make_card("1", "bear_1", OID_GRIZZLY_BEARS, "Grizzly Bears", "battlefield", "p2")
        state.cards["1"] = bear
        state.players["p2"].zones["battlefield"].append("1")
        sink = _FakeSink(state, self.card_db)

        item = _make_item("s1", "roar_1", "Draconic Roar", "p1", DRACONIC_ROAR_OP)
        handler = self.registry.handler_for_operation(DRACONIC_ROAR_OP)
        prep = handler.prepare(sink, item, {"op": DRACONIC_ROAR_OP, "controller": "p1", "source_ref": "roar_1"})
        self.assertIsNotNone(prep.request)
        self.assertIn("bear_1", prep.request.choice.legal_refs)

        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, {"target_ref": "bear_1"})
        for intent in comp.intents:
            execute_creation_intent(sink, intent)

        self.assertEqual(bear.marked_damage, 3)
        self.assertEqual(state.players["p2"].life, 40)
        self.assertEqual(state.players["p1"].stats[DRACONIC_ROAR_STATS_KEY][-1]["reason"], "dealt_damage_only")
        self.assertEqual(state.events[-1].code, DRACONIC_ROAR_EVENT)

    def test_draconic_roar_reveal_dragon_p2_sb_323(self) -> None:
        state = _make_state()
        dragon = _make_card("1", "dragon_hand", OID_SHIVAN_DRAGON, "Shivan Dragon", "hand", "p1")
        bear = _make_card("2", "bear_2", OID_GRIZZLY_BEARS, "Grizzly Bears", "battlefield", "p2")
        state.cards["1"] = dragon
        state.cards["2"] = bear
        state.players["p1"].zones["hand"].append("1")
        state.players["p2"].zones["battlefield"].append("2")
        sink = _FakeSink(state, self.card_db)

        item = _make_item("s2", "roar_2", "Draconic Roar", "p1", DRACONIC_ROAR_REVEAL_OP)
        h_rev = self.registry.handler_for_operation(DRACONIC_ROAR_REVEAL_OP)
        rev_prep = h_rev.prepare(sink, item, {"op": DRACONIC_ROAR_REVEAL_OP, "controller": "p1", "source_ref": "roar_2"})
        self.assertIsNotNone(rev_prep.request)
        self.assertEqual(rev_prep.request.choice.legal_refs, ("dragon_hand",))
        self.assertEqual(rev_prep.request.choice.minimum, 0)

        rev_comp = h_rev.complete(sink, item, rev_prep.continuation_effect, rev_prep.request, {"revealed_dragon_ref": "dragon_hand"})
        for intent in rev_comp.intents:
            execute_creation_intent(sink, intent)

        self.assertTrue(state.players["p1"].stats[DRACONIC_ROAR_RIDER_KEY]["roar_2"]["revealed_dragon"])

        h_roar = self.registry.handler_for_operation(DRACONIC_ROAR_OP)
        roar_prep = h_roar.prepare(
            sink,
            item,
            {"op": DRACONIC_ROAR_OP, "controller": "p1", "source_ref": "roar_2", "target_ref": "bear_2"},
        )
        self.assertIsNone(roar_prep.request)
        for intent in roar_prep.preparation_intents:
            execute_creation_intent(sink, intent)

        self.assertEqual(bear.marked_damage, 3)
        self.assertEqual(state.players["p2"].life, 37)
        self.assertNotIn("roar_2", state.players["p1"].stats.get(DRACONIC_ROAR_RIDER_KEY, {}))

    def test_draconic_roar_controlled_dragon_on_cast_p2_sb_323(self) -> None:
        state = _make_state()
        dragon = _make_card("1", "dragon_bf", OID_SHIVAN_DRAGON, "Shivan Dragon", "battlefield", "p1")
        bear = _make_card("2", "bear_3", OID_GRIZZLY_BEARS, "Grizzly Bears", "battlefield", "p2")
        state.cards["1"] = dragon
        state.cards["2"] = bear
        state.players["p1"].zones["battlefield"].append("1")
        state.players["p2"].zones["battlefield"].append("2")
        sink = _FakeSink(state, self.card_db)

        item = _make_item("s3", "roar_3", "Draconic Roar", "p1", DRACONIC_ROAR_REVEAL_OP)
        h_rev = self.registry.handler_for_operation(DRACONIC_ROAR_REVEAL_OP)
        rev_prep = h_rev.prepare(sink, item, {"op": DRACONIC_ROAR_REVEAL_OP, "controller": "p1", "source_ref": "roar_3"})
        self.assertIsNone(rev_prep.request)
        for intent in rev_prep.preparation_intents:
            execute_creation_intent(sink, intent)

        # Remove Dragon before resolution — cast-time control still grants bonus 3 damage.
        dragon.zone = "graveyard"
        state.players["p1"].zones["battlefield"].remove("1")
        state.players["p1"].zones["graveyard"].append("1")

        h_roar = self.registry.handler_for_operation(DRACONIC_ROAR_OP)
        roar_prep = h_roar.prepare(
            sink,
            item,
            {"op": DRACONIC_ROAR_OP, "controller": "p1", "source_ref": "roar_3", "target_ref": "bear_3"},
        )
        for intent in roar_prep.preparation_intents:
            execute_creation_intent(sink, intent)

        self.assertEqual(bear.marked_damage, 3)
        self.assertEqual(state.players["p2"].life, 37)

    def test_draconic_roar_fizzle_p2_sb_323(self) -> None:
        state = _make_state()
        bear = _make_card("1", "bear_gone", OID_GRIZZLY_BEARS, "Grizzly Bears", "graveyard", "p2")
        state.cards["1"] = bear
        state.players["p2"].zones["graveyard"].append("1")
        sink = _FakeSink(state, self.card_db)

        item = _make_item("s4", "roar_4", "Draconic Roar", "p1", DRACONIC_ROAR_OP)
        h_roar = self.registry.handler_for_operation(DRACONIC_ROAR_OP)
        prep = h_roar.prepare(
            sink,
            item,
            {
                "op": DRACONIC_ROAR_OP,
                "controller": "p1",
                "source_ref": "roar_4",
                "target_ref": "bear_gone",
                "revealed_dragon": True,
            },
        )
        for intent in prep.preparation_intents:
            execute_creation_intent(sink, intent)

        self.assertEqual(bear.marked_damage, 0)
        self.assertEqual(state.players["p2"].life, 40)
        self.assertEqual(state.players["p1"].stats[DRACONIC_ROAR_STATS_KEY][-1]["reason"], "target_illegal_or_missing")

    def test_draconic_roar_illegal_reveal_raises_p2_sb_323(self) -> None:
        state = _make_state()
        dragon = _make_card("1", "dragon_hand", OID_SHIVAN_DRAGON, "Shivan Dragon", "hand", "p1")
        state.cards["1"] = dragon
        state.players["p1"].zones["hand"].append("1")
        sink = _FakeSink(state, self.card_db)

        item = _make_item("s5", "roar_5", "Draconic Roar", "p1", DRACONIC_ROAR_REVEAL_OP)
        h_rev = self.registry.handler_for_operation(DRACONIC_ROAR_REVEAL_OP)
        prep = h_rev.prepare(sink, item, {"op": DRACONIC_ROAR_REVEAL_OP, "controller": "p1", "source_ref": "roar_5"})
        with self.assertRaises(SemanticChoiceError):
            h_rev.complete(sink, item, prep.continuation_effect, prep.request, {"revealed_dragon_ref": "fake_ref"})

    def test_riddle_of_lightning_scry_and_damage_player_p2_sb_323(self) -> None:
        state = _make_state()
        # Library bottom -> top: [mtn, sol_ring, dragon, bear] -> top 3 are bear, dragon, sol_ring
        mtn = _make_card("1", "mtn_1", OID_MOUNTAIN, "Mountain", "library", "p1")
        sol = _make_card("2", "sol_1", OID_SOL_RING, "Sol Ring", "library", "p1")
        dragon = _make_card("3", "dragon_1", OID_SHIVAN_DRAGON, "Shivan Dragon", "library", "p1")
        bear = _make_card("4", "bear_1", OID_GRIZZLY_BEARS, "Grizzly Bears", "library", "p1")
        for c in (mtn, sol, dragon, bear):
            state.cards[c.object_id] = c
            state.players["p1"].zones["library"].append(c.object_id)
        sink = _FakeSink(state, self.card_db)

        item = _make_item("r1", "riddle_1", "Riddle of Lightning", "p1", RIDDLE_OF_LIGHTNING_OP)
        handler = self.registry.handler_for_operation(RIDDLE_OF_LIGHTNING_OP)

        # Step 1: Choose player target p2
        prep1 = handler.prepare(sink, item, {"op": RIDDLE_OF_LIGHTNING_OP, "controller": "p1", "source_ref": "riddle_1"})
        self.assertIsNotNone(prep1.request)
        self.assertIn("player:p2", prep1.request.choice.legal_values)
        comp1 = handler.complete(sink, item, prep1.continuation_effect, prep1.request, {"target_token": "player:p2"})
        self.assertEqual(len(comp1.prepend_effects), 1)

        # Step 2: Scry 3 — bottom bear_1 and sol_1, keep dragon_1 (MV 6) on top
        prep2 = handler.prepare(sink, item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.legal_refs, ("bear_1", "dragon_1", "sol_1"))
        comp2 = handler.complete(
            sink,
            item,
            prep2.continuation_effect,
            prep2.request,
            {"bottom_refs": ["bear_1", "sol_1"]},
        )
        for intent in comp2.intents:
            execute_creation_intent(sink, intent)

        self.assertEqual(state.players["p2"].life, 34)
        self.assertEqual(state.players["p1"].zones["library"][-1], "3")
        ev = state.events[-1]
        self.assertEqual(ev.code, RIDDLE_OF_LIGHTNING_EVENT)
        self.assertEqual(ev.details["revealed_mana_value"], 6)
        self.assertEqual(ev.details["revealed_name"], "Shivan Dragon")
        self.assertNotIn("bottom_order", ev.details)
        self.assertNotIn("top_order", ev.details)
        self.assertEqual(state.players["p1"].stats[RIDDLE_OF_LIGHTNING_STATS_KEY][-1]["bottom_order"], ["bear_1", "sol_1"])

    def test_riddle_of_lightning_creature_zero_mv_p2_sb_323(self) -> None:
        state = _make_state()
        mtn = _make_card("1", "mtn_top", OID_MOUNTAIN, "Mountain", "library", "p1")
        target = _make_card("2", "target_bear", OID_GRIZZLY_BEARS, "Grizzly Bears", "battlefield", "p2")
        state.cards["1"] = mtn
        state.cards["2"] = target
        state.players["p1"].zones["library"].append("1")
        state.players["p2"].zones["battlefield"].append("2")
        sink = _FakeSink(state, self.card_db)

        item = _make_item("r2", "riddle_2", "Riddle of Lightning", "p1", RIDDLE_OF_LIGHTNING_OP)
        handler = self.registry.handler_for_operation(RIDDLE_OF_LIGHTNING_OP)
        prep = handler.prepare(
            sink,
            item,
            {"op": RIDDLE_OF_LIGHTNING_OP, "controller": "p1", "source_ref": "riddle_2", "target_ref": "target_bear"},
        )
        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, {"bottom_refs": []})
        for intent in comp.intents:
            execute_creation_intent(sink, intent)

        self.assertEqual(target.marked_damage, 0)
        self.assertEqual(state.events[-1].details["revealed_mana_value"], 0)

    def test_riddle_of_lightning_planeswalker_p2_sb_323(self) -> None:
        state = _make_state()
        fireball = _make_card("1", "fb_1", OID_FIREBALL, "Fireball", "library", "p1")
        jace = _make_card(
            "2",
            "jace_1",
            OID_JACE_BELEREN,
            "Jace Beleren",
            "battlefield",
            "p2",
            annotations={"loyalty": 3},
            counters={"loyalty": 3},
        )
        state.cards["1"] = fireball
        state.cards["2"] = jace
        state.players["p1"].zones["library"].append("1")
        state.players["p2"].zones["battlefield"].append("2")
        sink = _FakeSink(state, self.card_db)

        item = _make_item("r3", "riddle_3", "Riddle of Lightning", "p1", RIDDLE_OF_LIGHTNING_OP)
        handler = self.registry.handler_for_operation(RIDDLE_OF_LIGHTNING_OP)
        prep = handler.prepare(
            sink,
            item,
            {"op": RIDDLE_OF_LIGHTNING_OP, "controller": "p1", "source_ref": "riddle_3", "target_token": "card:jace_1"},
        )
        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, {"bottom_refs": []})
        for intent in comp.intents:
            execute_creation_intent(sink, intent)

        # Fireball ({X}{R}) has mana value 1 (X=0 off the stack).
        self.assertEqual(jace.counters["loyalty"], 2)
        self.assertEqual(jace.annotations["loyalty"], 2)
        self.assertEqual(state.events[-1].details["damage_dealt"], 1)

    def test_riddle_of_lightning_empty_library_p2_sb_323(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)

        item = _make_item("r4", "riddle_4", "Riddle of Lightning", "p1", RIDDLE_OF_LIGHTNING_OP)
        handler = self.registry.handler_for_operation(RIDDLE_OF_LIGHTNING_OP)
        prep = handler.prepare(
            sink,
            item,
            {"op": RIDDLE_OF_LIGHTNING_OP, "controller": "p1", "source_ref": "riddle_4", "target_seat": "p2"},
        )
        self.assertIsNone(prep.request)
        for intent in prep.preparation_intents:
            execute_creation_intent(sink, intent)

        self.assertEqual(state.players["p2"].life, 40)
        self.assertEqual(state.events[-1].details["reason"], "library_empty")

    def test_riddle_of_lightning_illegal_scry_raises_p2_sb_323(self) -> None:
        state = _make_state()
        bear = _make_card("1", "bear_lib", OID_GRIZZLY_BEARS, "Grizzly Bears", "library", "p1")
        state.cards["1"] = bear
        state.players["p1"].zones["library"].append("1")
        sink = _FakeSink(state, self.card_db)

        item = _make_item("r5", "riddle_5", "Riddle of Lightning", "p1", RIDDLE_OF_LIGHTNING_OP)
        handler = self.registry.handler_for_operation(RIDDLE_OF_LIGHTNING_OP)
        prep = handler.prepare(
            sink,
            item,
            {"op": RIDDLE_OF_LIGHTNING_OP, "controller": "p1", "source_ref": "riddle_5", "target_seat": "p2"},
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, {"bottom_refs": ["bear_lib", "bear_lib"]})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, {"bottom_refs": ["unknown_ref"]})

    def test_stack_effect_binding_p2_sb_323(self) -> None:
        state = _make_state()
        dragon = _make_card("1", "dragon_bf", OID_SHIVAN_DRAGON, "Shivan Dragon", "battlefield", "p1")
        state.cards["1"] = dragon
        state.players["p1"].zones["battlefield"].append("1")
        sink = _FakeSink(state, self.card_db)

        item_roar = _make_item("b1", "roar_b", "Draconic Roar", "p1", DRACONIC_ROAR_OP)
        _it, bound_roar = _bind_original_occurrence_result(
            sink,
            item_roar,
            {"op": DRACONIC_ROAR_OP, "controller": "p1", "source_ref": "roar_b"},
        )
        self.assertTrue(bound_roar["controlled_dragon_on_cast"])

        item_riddle = _make_item("b2", "riddle_b", "Riddle of Lightning", "p1", RIDDLE_OF_LIGHTNING_OP)
        _it2, bound_riddle = _bind_original_occurrence_result(
            sink,
            item_riddle,
            {"op": RIDDLE_OF_LIGHTNING_OP, "controller": "p1", "source_ref": "riddle_b"},
        )
        self.assertEqual(bound_riddle["op"], RIDDLE_OF_LIGHTNING_OP)


if __name__ == "__main__":
    unittest.main()
