"""Tests for P2 Stage B batch ``p2-sb-239`` (bundle ``p2-b5-59``).

Cards covered:
1. Joraga Invocation (``216d3eed-cb07-40c5-869a-962e074e757d``, Sorcery)
2. Fiery Annihilation (``d44f3724-17b7-48f0-885d-75292669f971``, Instant)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.replacement.immutable import FrozenMap
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.static_control_joraga_fiery_runtime import (
    FIERY_ANNIHILATION_DAMAGE,
    FIERY_ANNIHILATION_EQUIPMENT_OP,
    FIERY_ANNIHILATION_EVENT,
    FIERY_ANNIHILATION_NAME,
    FIERY_ANNIHILATION_OP,
    FIERY_ANNIHILATION_ORACLE_ID,
    FIERY_ANNIHILATION_REPLACEMENT_EVENT,
    FIERY_OPTION_DECLINE,
    JORAGA_INVOCATION_EVENT,
    JORAGA_INVOCATION_NAME,
    JORAGA_INVOCATION_OP,
    JORAGA_INVOCATION_ORACLE_ID,
    FieryAnnihilationIntent,
    JoragaInvocationIntent,
    apply_fiery_annihilation_die_replacement,
    joraga_invocation_pump_delta,
    legal_attached_equipment,
    legal_battlefield_creatures,
    must_be_blocked_this_turn,
    should_exile_instead_of_dying,
)
from quorune.semantic_runtime.static_control_joraga_fiery_runtime import bind_p2_b5_59_effect

SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_59.json"


class _FakeSink:
    def __init__(self, state: GameState, turn_sequence: int = 1) -> None:
        self.state = state
        self.turn_sequence = turn_sequence
        self.events: list[Event] = state.events
        self._event_counter = 0

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self._event_counter += 1
        self.events.append(
            Event(
                event_id=f"ev-{self._event_counter}",
                revision=self._event_counter,
                turn_sequence=self.turn_sequence,
                active_player=actor,
                phase="main",
                step="precombat_main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(turn_sequence: int = 1) -> tuple[GameState, _FakeSink]:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    state = GameState(
        game_id="test-p2-sb-239",
        config=GameConfig(seed=239),
        turn_order=["p1", "p2"],
        players={"p1": p1, "p2": p2},
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    return state, _FakeSink(state, turn_sequence=turn_sequence)


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str,
    zone: str,
    type_line: str,
    attached_to: str | None = None,
) -> CardInstance:
    annotations: dict = {"type_line": type_line}
    if attached_to is not None:
        annotations["attached_to"] = attached_to
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=annotations,
        zone=zone,
        owner=owner,
        controller=controller,
    )
    state.cards[object_id] = card
    state.players[controller].zones.setdefault(zone, []).append(object_id)
    return card


def _make_continuation(handler_id: str, effect: dict, stack_ref: str = "s-1", controller: str = "p1") -> SemanticChoiceContinuation:
    frame = SemanticChoiceFrame(
        semantic_program_id="prog-1",
        semantic_program_version=1,
        stack_object=stack_ref,
        instruction_pointer=0,
        controller=controller,
    )
    return SemanticChoiceContinuation(
        handler_id=handler_id,
        handler_version=1,
        stack_ref=stack_ref,
        effect=FrozenMap(effect),
        remaining=(),
        destination=None,
        note="test",
        semantic_frame=frame,
    )


class TestP2Sb239(unittest.TestCase):
    def test_wire_spec_matches_registry_p2_sb_239(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(JORAGA_INVOCATION_NAME, by_name)
        self.assertIn(FIERY_ANNIHILATION_NAME, by_name)

        registry = default_semantic_choice_registry()
        for op in (JORAGA_INVOCATION_OP, FIERY_ANNIHILATION_OP, FIERY_ANNIHILATION_EQUIPMENT_OP):
            self.assertIn(op, registry.operations)
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler)

        # Ensure no oracle_id / oracle_text_hash inside wire spec handlers
        raw_handlers = json.dumps(spec["handlers"])
        self.assertNotIn("oracle_id", raw_handlers)
        self.assertNotIn("oracle_text_hash", raw_handlers)

        # Verify binder accepts all 3 ops
        item = StackItem(
            ref="stack-1",
            stack_id="1",
            label="test",
            kind="spell",
            controller="p1",
            source_object_id="src-1",
            context={"effects": []},
        )
        for op in (JORAGA_INVOCATION_OP, FIERY_ANNIHILATION_OP, FIERY_ANNIHILATION_EQUIPMENT_OP):
            bound = bind_p2_b5_59_effect(SimpleNamespace(), item, {"op": op})
            self.assertIsNotNone(bound)
            self.assertEqual(bound["controller"], "p1")
            self.assertEqual(bound["source_ref"], "stack-1")

    def test_joraga_invocation_locks_in_creatures_and_expires_p2_sb_239(self) -> None:
        state, sink = _make_state(turn_sequence=3)
        own_a = _add_card(
            state,
            object_id="c1",
            ref="own-a",
            oracle_id="00000000-0000-0000-0000-000000000001",
            printed_name="Elvish Mystic",
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Creature — Elf Druid",
        )
        own_noncreature = _add_card(
            state,
            object_id="c2",
            ref="own-art",
            oracle_id="00000000-0000-0000-0000-000000000002",
            printed_name="Sol Ring",
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Artifact",
        )
        opp_creature = _add_card(
            state,
            object_id="c3",
            ref="opp-b",
            oracle_id="00000000-0000-0000-0000-000000000003",
            printed_name="Grizzly Bears",
            owner="p2",
            controller="p2",
            zone="battlefield",
            type_line="Creature — Bear",
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(JORAGA_INVOCATION_OP)
        prep = handler.prepare(
            {"op": JORAGA_INVOCATION_OP, "controller": "p1", "source_ref": "joraga-1"},
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)

        actor, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["affected_refs"], ["own-a"])
        self.assertEqual(joraga_invocation_pump_delta(sink, own_a), (3, 3))
        self.assertTrue(must_be_blocked_this_turn(sink, own_a))
        self.assertEqual(joraga_invocation_pump_delta(sink, own_noncreature), (0, 0))
        self.assertFalse(must_be_blocked_this_turn(sink, own_noncreature))
        self.assertEqual(joraga_invocation_pump_delta(sink, opp_creature), (0, 0))
        self.assertFalse(must_be_blocked_this_turn(sink, opp_creature))
        self.assertEqual(sink.events[-1].code, JORAGA_INVOCATION_EVENT)

        # CR 611.2c: creature entering later this turn is NOT affected
        late = _add_card(
            state,
            object_id="c4",
            ref="own-late",
            oracle_id="00000000-0000-0000-0000-000000000004",
            printed_name="Llanowar Elves",
            owner="p1",
            controller="p1",
            zone="battlefield",
            type_line="Creature — Elf Druid",
        )
        self.assertEqual(joraga_invocation_pump_delta(sink, late), (0, 0))
        self.assertFalse(must_be_blocked_this_turn(sink, late))

        # Effect expires on next turn
        sink.turn_sequence = 4
        state.turn_sequence = 4
        self.assertEqual(joraga_invocation_pump_delta(sink, own_a), (0, 0))
        self.assertFalse(must_be_blocked_this_turn(sink, own_a))

    def test_fiery_annihilation_damage_exile_equipment_and_replacement_p2_sb_239(self) -> None:
        state, sink = _make_state(turn_sequence=2)
        target = _add_card(
            state,
            object_id="c10",
            ref="opp-creature",
            oracle_id="00000000-0000-0000-0000-000000000010",
            printed_name="Hill Giant",
            owner="p2",
            controller="p2",
            zone="battlefield",
            type_line="Creature — Giant",
        )
        attached_eq = _add_card(
            state,
            object_id="c11",
            ref="eq-attached",
            oracle_id="00000000-0000-0000-0000-000000000011",
            printed_name="Bonesplitter",
            owner="p2",
            controller="p2",
            zone="battlefield",
            type_line="Artifact — Equipment",
            attached_to="c10",
        )
        unattached_eq = _add_card(
            state,
            object_id="c12",
            ref="eq-other",
            oracle_id="00000000-0000-0000-0000-000000000012",
            printed_name="Lightning Greaves",
            owner="p2",
            controller="p2",
            zone="battlefield",
            type_line="Artifact — Equipment",
            attached_to=None,
        )
        self.assertEqual(legal_battlefield_creatures(sink), ("opp-creature",))
        self.assertEqual(legal_attached_equipment(sink, "opp-creature"), ("eq-attached",))

        registry = default_semantic_choice_registry()
        h1 = registry.handler_for_operation(FIERY_ANNIHILATION_OP)
        effect1 = {"op": FIERY_ANNIHILATION_OP, "controller": "p1", "source_ref": "fiery-1"}
        prep1 = h1.prepare(effect1, sink)
        self.assertIsNotNone(prep1.request)
        comp1 = h1.complete(
            _make_continuation(h1.handler_id, effect1, "fiery-1", "p1"),
            {"creature_ref": "opp-creature"},
            sink,
        )
        self.assertEqual(len(comp1.prepend_effects), 1)
        followup = dict(comp1.prepend_effects[0])
        self.assertEqual(followup["op"], FIERY_ANNIHILATION_EQUIPMENT_OP)

        h2 = registry.handler_for_operation(FIERY_ANNIHILATION_EQUIPMENT_OP)
        prep2 = h2.prepare(followup, sink)
        self.assertIsNotNone(prep2.request)
        self.assertIn(FIERY_OPTION_DECLINE, prep2.request.choice.legal_values)
        self.assertIn("eq-attached", prep2.request.choice.legal_values)
        self.assertNotIn("eq-other", prep2.request.choice.legal_values)

        with self.assertRaises(SemanticChoiceError):
            h2.complete(
                _make_continuation(h2.handler_id, followup, "fiery-1", "p1"),
                {"equipment_ref": "eq-other"},
                sink,
            )

        comp2 = h2.complete(
            _make_continuation(h2.handler_id, followup, "fiery-1", "p1"),
            {"equipment_ref": "eq-attached"},
            sink,
        )
        self.assertEqual(len(comp2.intents), 1)
        actor, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["damage_dealt"], FIERY_ANNIHILATION_DAMAGE)
        self.assertTrue(details["equipment_exiled"])
        self.assertTrue(details["rider_installed"])
        self.assertEqual(target.marked_damage, 5)
        self.assertEqual(attached_eq.zone, "exile")
        self.assertEqual(unattached_eq.zone, "battlefield")
        self.assertEqual(sink.events[-1].code, FIERY_ANNIHILATION_EVENT)

        # CR 614.1a: replacement exiles the creature instead of dying this turn
        self.assertTrue(should_exile_instead_of_dying(sink, target))
        replaced = apply_fiery_annihilation_die_replacement(sink, target, actor="p1")
        self.assertTrue(replaced)
        self.assertEqual(target.zone, "exile")
        self.assertEqual(sink.events[-1].code, FIERY_ANNIHILATION_REPLACEMENT_EVENT)

    def test_fiery_annihilation_decline_and_cr400_7_new_object_p2_sb_239(self) -> None:
        state, sink = _make_state(turn_sequence=5)
        target = _add_card(
            state,
            object_id="c20",
            ref="opp-c",
            oracle_id="00000000-0000-0000-0000-000000000020",
            printed_name="Runeclaw Bear",
            owner="p2",
            controller="p2",
            zone="battlefield",
            type_line="Creature — Bear",
        )
        eq = _add_card(
            state,
            object_id="c21",
            ref="eq-1",
            oracle_id="00000000-0000-0000-0000-000000000021",
            printed_name="Short Sword",
            owner="p2",
            controller="p2",
            zone="battlefield",
            type_line="Artifact — Equipment",
            attached_to="c20",
        )

        # Decline equipment exile
        intent = FieryAnnihilationIntent(
            controller="p1",
            source_ref="fiery-2",
            creature_ref="opp-c",
            equipment_ref="",
            turn_sequence=5,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["equipment_exiled"])
        self.assertEqual(eq.zone, "battlefield")
        self.assertEqual(target.marked_damage, 5)
        self.assertTrue(should_exile_instead_of_dying(sink, target))

        # CR 400.7: a new object with the same ref but different object_id does NOT inherit the rider
        new_obj = CardInstance(
            object_id="c20-blinked",
            ref="opp-c",
            oracle_id="00000000-0000-0000-0000-000000000020",
            printed_name="Runeclaw Bear",
            marked_damage=0,
            annotations={"type_line": "Creature — Bear"},
            zone="battlefield",
            owner="p2",
            controller="p2",
        )
        self.assertFalse(should_exile_instead_of_dying(sink, new_obj))

        # Fizzles when creature has left the battlefield
        target.zone = "graveyard"
        fizzle_intent = FieryAnnihilationIntent(
            controller="p1",
            source_ref="fiery-3",
            creature_ref="opp-c",
            equipment_ref="eq-1",
            turn_sequence=5,
        )
        _, fdetails = execute_creation_intent(sink, fizzle_intent)
        self.assertTrue(fdetails["fizzled"])
        self.assertEqual(fdetails["damage_dealt"], 0)
        self.assertFalse(fdetails["equipment_exiled"])
        self.assertEqual(eq.zone, "battlefield")

    def test_joraga_and_fiery_oracle_ids_p2_sb_239(self) -> None:
        self.assertEqual(JORAGA_INVOCATION_ORACLE_ID, "216d3eed-cb07-40c5-869a-962e074e757d")
        self.assertEqual(FIERY_ANNIHILATION_ORACLE_ID, "d44f3724-17b7-48f0-885d-75292669f971")
        intent = JoragaInvocationIntent(controller="p1", source_ref="j-1", turn_sequence=1)
        self.assertEqual(intent.controller, "p1")


if __name__ == "__main__":
    unittest.main()
