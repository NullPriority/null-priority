"""Stage B tests for P2 Batch 4 ``p2-sb-160`` (``p2-b4-40``):

1. Cruel Entertainment (``7747804f-ca49-4a68-b508-b94b27c52b0f``)
2. Grab the Reins (``3ceda405-8175-416a-beda-9a95f5acc60c``)
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any
import unittest

from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.continuous_effect_model import ContinuousEffectDuration, Layer
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.p2_modal_spells_04_choices import (
    CruelEntertainmentChoiceHandler,
    GrabTheReinsChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_modal_spells_02_runtime import (
    CRUEL_ENTERTAINMENT_ACTIVE_KEY,
    CRUEL_ENTERTAINMENT_CAPABILITY,
    CRUEL_ENTERTAINMENT_EVENT,
    CRUEL_ENTERTAINMENT_NAME,
    CRUEL_ENTERTAINMENT_OP,
    CRUEL_ENTERTAINMENT_ORACLE_ID,
    CRUEL_ENTERTAINMENT_QUEUE_KEY,
    GRAB_THE_REINS_CAPABILITY,
    GRAB_THE_REINS_EVENT,
    GRAB_THE_REINS_NAME,
    GRAB_THE_REINS_OP,
    GRAB_THE_REINS_ORACLE_ID,
    CruelEntertainmentIntent,
    GrabTheReinsIntent,
    P2_B4_40_INTENT_TYPES,
    P2_B4_40_OPS,
    activate_cruel_entertainment_turn_control,
    bind_p2_b4_40_effect,
    clear_cruel_entertainment_turn_control,
)


# ---------------------------------------------------------------------------
# Lightweight fake state/sink for deterministic unit verification
# ---------------------------------------------------------------------------

@dataclass
class _FakeCard:
    object_id: str
    ref: str
    printed_name: str
    owner: str
    controller: str
    zone: str
    type_line: str
    oracle_id: str = ""
    power: int | None = None
    toughness: int | None = None
    marked_damage: int = 0
    phased_out: bool = False
    is_token: bool = False
    tapped: bool = False
    annotations: dict[str, Any] = field(default_factory=dict)
    logical_object_id: str = ""
    zone_change_counter: int = 0

    def __post_init__(self) -> None:
        if not self.logical_object_id:
            self.logical_object_id = self.object_id


@dataclass
class _FakePlayer:
    seat: str
    life: int = 40
    in_game: bool = True
    stats: dict[str, Any] = field(default_factory=dict)
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
        }
    )


@dataclass
class _FakeState:
    players: dict[str, _FakePlayer] = field(default_factory=dict)
    turn_order: list[str] = field(default_factory=list)
    cards: dict[str, _FakeCard] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    annotations: list[dict[str, Any]] = field(default_factory=list)
    continuous_effects: list[Any] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)
    turn_number: int = 3
    turn_sequence: int = 3
    next_effect_seq: int = 1
    next_timestamp: int = 1
    timestamp_sequence: int = 0

    def record_event(self, kind: str, *, actor: str = "", summary: str = "", data: Any = None) -> None:
        self.events.append({"kind": kind, "actor": actor, "summary": summary, "data": data})


class _FakeSink:
    def __init__(self, seats: tuple[str, ...] = ("P1", "P2", "P3")) -> None:
        self.state = _FakeState(
            players={s: _FakePlayer(seat=s) for s in seats},
            turn_order=list(seats),
        )
        self.damage_log: list[dict[str, Any]] = []
        self._ce_seq = 0

    def _next_ref(self, prefix: str) -> str:
        self._ce_seq += 1
        return f"{prefix}:{self._ce_seq}"

    def _next_zone_timestamp(self) -> int:
        self.state.timestamp_sequence += 1
        return self.state.timestamp_sequence

    def allocate_timestamp(self) -> int:
        ts = self.state.next_timestamp
        self.state.next_timestamp += 1
        return ts

    def register_continuous_effect(self, effect: Any) -> Any:
        self.state.continuous_effects.append(effect)
        return effect

    def add_card(self, card: _FakeCard) -> _FakeCard:
        self.state.cards[card.object_id] = card
        zone_list = self.state.players[card.owner].zones.setdefault(card.zone, [])
        if card.object_id not in zone_list:
            zone_list.append(card.object_id)
        return card

    def _effective_card_data(self, card: _FakeCard) -> dict[str, Any]:
        return {
            "name": card.printed_name,
            "type_line": card.type_line,
            "power": card.power,
            "toughness": card.toughness,
        }

    def move_card(self, object_id: str, destination: str, controller: str | None = None) -> None:
        card = self.state.cards[object_id]
        old_zone = self.state.players[card.owner].zones.get(card.zone, [])
        if object_id in old_zone:
            old_zone.remove(object_id)
        card.zone = destination
        if controller is not None:
            card.controller = controller
        self.state.players[card.owner].zones.setdefault(destination, []).append(object_id)

    def deal_damage(
        self,
        *,
        source: str,
        target: str,
        amount: int,
        combat: bool = False,
        reason: str = "",
    ) -> None:
        self.damage_log.append(
            {
                "source": source,
                "target": target,
                "amount": amount,
                "combat": combat,
                "reason": reason,
            }
        )
        if target in self.state.players:
            self.state.players[target].life -= amount
        elif target in self.state.cards:
            self.state.cards[target].marked_damage += amount


@dataclass
class _FakeContext:
    actor: str = "P1"


@dataclass
class _FakeStackItem:
    stack_id: str
    controller: str
    source_object_id: str
    context: dict[str, Any] = field(default_factory=dict)


class TestP2SB160WireAndRegistration(unittest.TestCase):
    def test_wire_spec_loads_and_matches_batch_p2_sb_160(self) -> None:
        spec_path = Path("quorune/compiler/p2_wire_specs/p2_b4_40.json")
        self.assertTrue(spec_path.is_file())
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        by_name = {h["card_name"]: h for h in raw["handlers"]}
        self.assertEqual(set(by_name), {CRUEL_ENTERTAINMENT_NAME, GRAB_THE_REINS_NAME})
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
        # Ensure reminder text is stripped from Entwine line.
        grab_nodes = by_name[GRAB_THE_REINS_NAME]["nodes"]
        self.assertEqual(grab_nodes[3]["match"]["exact_material"], "Entwine {2}{R}")

        discovered = load_p2_wire_spec_handlers()
        discovered_faces = {face for handler in discovered for face in handler.face_names}
        self.assertIn(CRUEL_ENTERTAINMENT_NAME, discovered_faces)
        self.assertIn(GRAB_THE_REINS_NAME, discovered_faces)

    def test_registry_and_creation_execution_registered_p2_sb_160(self) -> None:
        registry = default_semantic_choice_registry()
        ce_handler = registry.handler_for_operation(CRUEL_ENTERTAINMENT_OP)
        gr_handler = registry.handler_for_operation(GRAB_THE_REINS_OP)
        self.assertIsInstance(ce_handler, CruelEntertainmentChoiceHandler)
        self.assertIsInstance(gr_handler, GrabTheReinsChoiceHandler)
        self.assertEqual(ce_handler.capability_dependencies, (CRUEL_ENTERTAINMENT_CAPABILITY,))
        self.assertEqual(gr_handler.capability_dependencies, (GRAB_THE_REINS_CAPABILITY,))
        for intent_cls in P2_B4_40_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)
        self.assertEqual(P2_B4_40_OPS, frozenset({CRUEL_ENTERTAINMENT_OP, GRAB_THE_REINS_OP}))


class TestCruelEntertainmentP2SB160(unittest.TestCase):
    def test_choice_flow_and_mutual_next_turn_control_p2_sb_160(self) -> None:
        sink = _FakeSink(seats=("P1", "P2", "P3"))
        sink.add_card(
            _FakeCard(
                object_id="ce1",
                ref="card:ce1",
                printed_name=CRUEL_ENTERTAINMENT_NAME,
                owner="P1",
                controller="P1",
                zone="stack",
                type_line="Sorcery",
                oracle_id=CRUEL_ENTERTAINMENT_ORACLE_ID,
            )
        )
        handler = CruelEntertainmentChoiceHandler()
        ctx = _FakeContext(actor="P1")
        item = _FakeStackItem(stack_id="stk1", controller="P1", source_object_id="ce1")
        bound = bind_p2_b4_40_effect(sink, item, {"op": CRUEL_ENTERTAINMENT_OP, "p2_b4_40_version": 1})

        prep1 = handler.prepare(ctx, bound, sink)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.legal_values, ("P1", "P2", "P3"))
        comp1 = handler.complete(ctx, prep1.continuation_effect, {"first_player": "P2"}, sink)

        prep2 = handler.prepare(ctx, comp1.prepend_effects[0], sink)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.legal_values, ("P1", "P3"))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(ctx, prep2.continuation_effect, {"second_player": "P2"}, sink)

        comp2 = handler.complete(ctx, prep2.continuation_effect, {"second_player": "P3"}, sink)
        self.assertEqual(len(comp2.intents), 1)
        intent = comp2.intents[0]
        self.assertIsInstance(intent, CruelEntertainmentIntent)
        self.assertEqual((intent.first_player, intent.second_player), ("P2", "P3"))

        self.assertTrue(execute_creation_intent(sink, intent))
        self.assertTrue(any(e["kind"] == CRUEL_ENTERTAINMENT_EVENT for e in sink.state.events))
        self.assertEqual(len(sink.state.players["P2"].stats[CRUEL_ENTERTAINMENT_QUEUE_KEY]), 1)
        self.assertEqual(len(sink.state.players["P3"].stats[CRUEL_ENTERTAINMENT_QUEUE_KEY]), 1)

        # P2 controls P3 during P3's next turn, then it clears and does not repeat.
        self.assertEqual(activate_cruel_entertainment_turn_control(sink, "P3"), "P2")
        self.assertEqual(sink.state.players["P3"].stats[CRUEL_ENTERTAINMENT_ACTIVE_KEY], "P2")
        clear_cruel_entertainment_turn_control(sink, "P3")
        self.assertNotIn(CRUEL_ENTERTAINMENT_ACTIVE_KEY, sink.state.players["P3"].stats)
        self.assertIsNone(activate_cruel_entertainment_turn_control(sink, "P3"))

        # P3 controls P2 during P2's next turn.
        self.assertEqual(activate_cruel_entertainment_turn_control(sink, "P2"), "P3")
        clear_cruel_entertainment_turn_control(sink, "P2")
        self.assertIsNone(activate_cruel_entertainment_turn_control(sink, "P2"))

    def test_controller_left_game_and_timestamp_override_p2_sb_160(self) -> None:
        sink = _FakeSink(seats=("P1", "P2", "P3"))
        # Earlier effect: P2 controls P3.
        execute_creation_intent(
            sink,
            CruelEntertainmentIntent(
                actor="P1",
                source_ref="card:ce1",
                stack_ref="stk1",
                first_player="P2",
                second_player="P3",
            ),
        )
        # Later effect: P1 controls P3 (timestamp wins).
        execute_creation_intent(
            sink,
            CruelEntertainmentIntent(
                actor="P1",
                source_ref="card:ce2",
                stack_ref="stk2",
                first_player="P1",
                second_player="P3",
            ),
        )
        # If P1 leaves the game before P3's turn, fall back to P2 (still in game).
        sink.state.players["P1"].in_game = False
        self.assertEqual(activate_cruel_entertainment_turn_control(sink, "P3"), "P2")
        clear_cruel_entertainment_turn_control(sink, "P3")

        # If P3 left the game before P2's turn, P2 takes their turn normally.
        sink.state.players["P3"].in_game = False
        self.assertIsNone(activate_cruel_entertainment_turn_control(sink, "P2"))


class TestGrabTheReinsP2SB160(unittest.TestCase):
    def _make_sink(self) -> _FakeSink:
        sink = _FakeSink(seats=("P1", "P2"))
        sink.add_card(
            _FakeCard(
                object_id="gtr1",
                ref="card:gtr1",
                printed_name=GRAB_THE_REINS_NAME,
                owner="P1",
                controller="P1",
                zone="stack",
                type_line="Instant",
                oracle_id=GRAB_THE_REINS_ORACLE_ID,
            )
        )
        sink.add_card(
            _FakeCard(
                object_id="opp_c",
                ref="card:opp_c",
                printed_name="Hill Giant",
                owner="P2",
                controller="P2",
                zone="battlefield",
                type_line="Creature — Giant",
                power=4,
                toughness=3,
                tapped=True,
            )
        )
        return sink

    def test_mode_steal_gains_control_and_haste_without_untapping_p2_sb_160(self) -> None:
        sink = self._make_sink()
        handler = GrabTheReinsChoiceHandler()
        ctx = _FakeContext(actor="P1")
        item = _FakeStackItem(stack_id="stk1", controller="P1", source_object_id="gtr1")
        bound = bind_p2_b4_40_effect(sink, item, {"op": GRAB_THE_REINS_OP, "p2_b4_40_version": 1})

        prep1 = handler.prepare(ctx, bound, sink)
        self.assertEqual(prep1.request.choice.legal_values, ("steal", "fling", "both"))
        comp1 = handler.complete(ctx, prep1.continuation_effect, {"mode": "steal"}, sink)

        prep2 = handler.prepare(ctx, comp1.prepend_effects[0], sink)
        self.assertEqual(prep2.request.choice.legal_refs, ("card:opp_c",))
        comp2 = handler.complete(ctx, prep2.continuation_effect, {"target_creature_ref": ("card:opp_c",)}, sink)

        intent = comp2.intents[0]
        self.assertIsInstance(intent, GrabTheReinsIntent)
        self.assertTrue(execute_creation_intent(sink, intent))

        giant = sink.state.cards["opp_c"]
        self.assertEqual(giant.controller, "P1")
        self.assertTrue(giant.tapped)  # Grab the Reins does NOT untap it.
        layers = {(e.layer, e.operations[0].op, e.operations[0].value, e.duration) for e in sink.state.continuous_effects}
        self.assertIn((Layer.CONTROL, "set_controller", "P1", ContinuousEffectDuration.UNTIL_END_OF_TURN), layers)
        self.assertIn((Layer.ABILITY, "add_ability", "haste", ContinuousEffectDuration.UNTIL_END_OF_TURN), layers)
        self.assertTrue(any(e["kind"] == GRAB_THE_REINS_EVENT for e in sink.state.events))

    def test_entwined_steal_and_sacrifice_same_creature_p2_sb_160(self) -> None:
        sink = self._make_sink()
        handler = GrabTheReinsChoiceHandler()
        ctx = _FakeContext(actor="P1")
        item = _FakeStackItem(
            stack_id="stk2",
            controller="P1",
            source_object_id="gtr1",
            context={"entwined": True},
        )
        bound = bind_p2_b4_40_effect(sink, item, {"op": GRAB_THE_REINS_OP, "p2_b4_40_version": 1})

        # Entwined forces mode='both' so first prompt is steal target.
        prep1 = handler.prepare(ctx, bound, sink)
        self.assertEqual(prep1.request.choice.field_name, "target_creature_ref")
        comp1 = handler.complete(ctx, prep1.continuation_effect, {"target_creature_ref": ("card:opp_c",)}, sink)

        prep2 = handler.prepare(ctx, comp1.prepend_effects[0], sink)
        self.assertEqual(prep2.request.choice.field_name, "damage_target")
        self.assertIn("P2", prep2.request.choice.legal_values)
        comp2 = handler.complete(ctx, prep2.continuation_effect, {"damage_target": "P2"}, sink)

        # Sacrifice candidates must include the creature stolen in Mode 1.
        prep3 = handler.prepare(ctx, comp2.prepend_effects[0], sink)
        self.assertEqual(prep3.request.choice.field_name, "sacrifice_creature_ref")
        self.assertIn("card:opp_c", prep3.request.choice.legal_refs)
        comp3 = handler.complete(ctx, prep3.continuation_effect, {"sacrifice_creature_ref": ("card:opp_c",)}, sink)

        intent = comp3.intents[0]
        self.assertTrue(intent.entwined)
        self.assertEqual(intent.mode, "both")
        self.assertTrue(execute_creation_intent(sink, intent))

        self.assertEqual(sink.state.cards["opp_c"].zone, "graveyard")
        self.assertEqual(sink.state.players["P2"].life, 36)
        self.assertEqual(sink.damage_log[-1]["amount"], 4)
        self.assertEqual(sink.damage_log[-1]["target"], "P2")

    def test_fling_without_creatures_deals_no_damage_p2_sb_160(self) -> None:
        sink = self._make_sink()
        handler = GrabTheReinsChoiceHandler()
        ctx = _FakeContext(actor="P1")
        item = _FakeStackItem(
            stack_id="stk3",
            controller="P1",
            source_object_id="gtr1",
            context={"mode": "fling", "damage_target": "P2"},
        )
        bound = bind_p2_b4_40_effect(sink, item, {"op": GRAB_THE_REINS_OP, "p2_b4_40_version": 1})
        prep = handler.prepare(ctx, bound, sink)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        comp = handler.complete(ctx, prep.continuation_effect, {}, sink)
        intent = comp.intents[0]
        self.assertFalse(execute_creation_intent(sink, intent))
        self.assertEqual(sink.state.players["P2"].life, 40)
        self.assertEqual(sink.damage_log, [])


if __name__ == "__main__":
    unittest.main()
