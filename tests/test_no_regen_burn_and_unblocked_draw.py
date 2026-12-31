"""Unit tests for Incinerate and Ophidian semantic runtime & choice handlers."""
from __future__ import annotations

import unittest
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.no_regen_burn_and_unblocked_draw import (
    IncinerateChoiceHandler,
    OphidianChoiceHandler,
    register_no_regen_burn_and_unblocked_draw_choices,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.no_regen_burn_and_unblocked_draw import (
    INCINERATE_OP,
    INCINERATE_STATS_KEY,
    OPHIDIAN_OP,
    OPHIDIAN_STATS_KEY,
    IncinerateIntent,
    OphidianIntent,
    assigns_no_combat_damage_this_turn,
    bind_no_regen_burn_and_unblocked_draw_effect,
    can_regenerate_creature,
    execute_no_regen_burn_and_unblocked_draw_intent,
    is_regeneration_prohibited_this_turn,
    should_trigger_unblocked,
)
from stub_state_support import StubFiveZonePlayer


@dataclass
class _FakeCard:
    ref: str
    name: str
    type_line: str
    zone: str = "battlefield"
    controller: str = "p1"
    logical_object_id: str = ""
    damage: int = 0
    regeneration_shields: int = 0
    counters: dict[str, int] = field(default_factory=dict)
    attacking: bool = False
    phased_out: bool = False
    blocked_by: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.logical_object_id:
            self.logical_object_id = f"lid:{self.ref}"


_FakePlayer = StubFiveZonePlayer


@dataclass
class _FakeCombat:
    no_combat_damage_attackers: list[str] = field(default_factory=list)


@dataclass
class _FakeState:
    cards: dict[str, _FakeCard] = field(default_factory=dict)
    players: dict[str, _FakePlayer] = field(default_factory=dict)
    libraries: dict[str, list[str]] = field(default_factory=dict)
    hands: dict[str, list[str]] = field(default_factory=dict)
    annotations: dict[str, Any] = field(default_factory=dict)
    stats: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    combat: _FakeCombat = field(default_factory=_FakeCombat)
    turn_sequence: int = 1

    def _effective_card_data(self, card: _FakeCard) -> dict[str, Any]:
        return {"name": card.name, "type_line": card.type_line}

    def _type_parts(self, type_line: str):
        from quorune.characteristic_evaluation import type_parts

        return type_parts(type_line)


def _make_state() -> _FakeState:
    return _FakeState(
        cards={
            "c1": _FakeCard(
                ref="c1",
                name="Troll Ascetic",
                type_line="Creature — Troll Shaman",
                controller="p2",
                regeneration_shields=1,
            ),
            "pw1": _FakeCard(
                ref="pw1",
                name="Jace Beleren",
                type_line="Legendary Planeswalker — Jace",
                controller="p2",
                counters={"loyalty": 5},
            ),
            "snk1": _FakeCard(
                ref="snk1",
                name="Ophidian",
                type_line="Creature — Snake",
                controller="p1",
                attacking=True,
                blocked_by=(),
            ),
            "d1": _FakeCard(
                ref="d1",
                name="Island",
                type_line="Basic Land — Island",
                zone="library",
                controller="p1",
            ),
        },
        players={
            "p1": _FakePlayer(seat="p1", life=40),
            "p2": _FakePlayer(seat="p2", life=40),
            "p3": _FakePlayer(seat="p3", life=40),
        },
        libraries={"p1": ["d1"], "p2": []},
        hands={"p1": [], "p2": []},
    )


class NoRegenBurnAndUnblockedDrawTests(unittest.TestCase):
    def test_registry_registers_both_handlers(self) -> None:
        reg = SemanticChoiceRegistry(())
        register_no_regen_burn_and_unblocked_draw_choices(reg)
        self.assertIsInstance(reg.handler_for_operation(INCINERATE_OP), IncinerateChoiceHandler)
        self.assertIsInstance(reg.handler_for_operation(OPHIDIAN_OP), OphidianChoiceHandler)

    def test_incinerate_creature_blocks_regen_even_with_shield(self) -> None:
        state = _make_state()
        handler = IncinerateChoiceHandler()
        item = SimpleNamespace(ref="spell1", controller="p1", targets=(), context={})
        prep = handler.prepare(state, item, {"op": INCINERATE_OP, "controller": "p1", "source_ref": "spell1"})
        self.assertIsNotNone(prep.request)
        comp = handler.complete(state, prep.request, prep.continuation_effect, {"target_ref": "c1"})
        result = execute_no_regen_burn_and_unblocked_draw_intent(state, comp.intents[0])
        self.assertEqual(result["damage_dealt"], 3)
        self.assertTrue(result["regeneration_prohibited"])
        self.assertEqual(state.cards["c1"].damage, 3)
        # 2007-07-15 ruling: shield remains, but regeneration is prohibited this turn.
        self.assertEqual(state.cards["c1"].regeneration_shields, 1)
        self.assertTrue(is_regeneration_prohibited_this_turn(state, "c1", turn_sequence=1))
        self.assertFalse(can_regenerate_creature(state, "c1", turn_sequence=1))
        # Next turn regeneration is allowed again.
        self.assertTrue(can_regenerate_creature(state, "c1", turn_sequence=2))

    def test_incinerate_player_target_reduces_life_only(self) -> None:
        state = _make_state()
        intent = IncinerateIntent(
            controller="p1",
            source_ref="spell1",
            target_ref="p2",
            target_kind="player",
            turn_sequence=1,
        )
        result = execute_no_regen_burn_and_unblocked_draw_intent(state, intent)
        self.assertEqual(result["damage_dealt"], 3)
        self.assertFalse(result["regeneration_prohibited"])
        self.assertEqual(state.players["p2"].life, 37)

    def test_incinerate_prevented_damage_does_not_prohibit_regen(self) -> None:
        state = _make_state()
        intent = IncinerateIntent(
            controller="p1",
            source_ref="spell1",
            target_ref="c1",
            target_kind="creature",
            prevented_damage=3,
            turn_sequence=1,
        )
        result = execute_no_regen_burn_and_unblocked_draw_intent(state, intent)
        self.assertEqual(result["damage_dealt"], 0)
        self.assertFalse(result["regeneration_prohibited"])
        self.assertTrue(can_regenerate_creature(state, "c1", turn_sequence=1))

    def test_incinerate_fizzles_on_illegal_target_and_rejects_bad_choice(self) -> None:
        state = _make_state()
        handler = IncinerateChoiceHandler()
        item = SimpleNamespace(ref="spell1", controller="p1", targets=(), context={})
        prep = handler.prepare(state, item, {"op": INCINERATE_OP, "controller": "p1", "source_ref": "spell1"})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(state, prep.request, prep.continuation_effect, {"target_ref": "missing"})
        fizzle = execute_no_regen_burn_and_unblocked_draw_intent(
            state,
            IncinerateIntent(controller="p1", source_ref="spell1", target_ref="missing", target_illegal=True),
        )
        self.assertTrue(fizzle["fizzled"])
        self.assertEqual(fizzle["damage_dealt"], 0)

    def test_incinerate_public_context_exposes_no_private_data(self) -> None:
        state = _make_state()
        handler = IncinerateChoiceHandler()
        item = SimpleNamespace(ref="spell1", controller="p1", targets=(), context={})
        prep = handler.prepare(state, item, {"op": INCINERATE_OP, "controller": "p1", "source_ref": "spell1"})
        self.assertEqual(set(prep.request.public_context.keys()), {"controller", "source_ref", "phase"})

    def test_incinerate_replay_deterministic_records(self) -> None:
        def run_once() -> list[dict[str, Any]]:
            s = _make_state()
            execute_no_regen_burn_and_unblocked_draw_intent(
                s,
                IncinerateIntent(
                    controller="p1",
                    source_ref="spell1",
                    target_ref="c1",
                    target_kind="creature",
                    turn_sequence=1,
                ),
            )
            return list(s.stats.get(INCINERATE_STATS_KEY, []))

        self.assertEqual(run_once(), run_once())

    def test_ophidian_draw_suppresses_combat_damage_this_turn(self) -> None:
        state = _make_state()
        handler = OphidianChoiceHandler()
        item = SimpleNamespace(ref="snk1", controller="p1", targets=(), context={})
        prep = handler.prepare(state, item, {"op": OPHIDIAN_OP, "controller": "p1", "source_ref": "snk1"})
        comp = handler.complete(state, prep.request, prep.continuation_effect, {"draw_card": "yes"})
        result = execute_no_regen_burn_and_unblocked_draw_intent(state, comp.intents[0])
        self.assertTrue(result["drew_card"])
        self.assertTrue(result["combat_damage_suppressed"])
        self.assertEqual(state.hands["p1"], ["d1"])
        self.assertTrue(assigns_no_combat_damage_this_turn(state, "snk1", turn_sequence=1))
        self.assertFalse(assigns_no_combat_damage_this_turn(state, "snk1", turn_sequence=2))
        self.assertIn("lid:snk1", state.combat.no_combat_damage_attackers)

    def test_ophidian_decline_keeps_combat_damage(self) -> None:
        state = _make_state()
        result = execute_no_regen_burn_and_unblocked_draw_intent(
            state,
            OphidianIntent(controller="p1", source_ref="snk1", draw_card=False, turn_sequence=1),
        )
        self.assertFalse(result["drew_card"])
        self.assertFalse(result["combat_damage_suppressed"])
        self.assertEqual(state.libraries["p1"], ["d1"])
        self.assertFalse(assigns_no_combat_damage_this_turn(state, "snk1", turn_sequence=1))

    def test_ophidian_empty_library_does_not_suppress_damage(self) -> None:
        state = _make_state()
        state.libraries["p1"] = []
        result = execute_no_regen_burn_and_unblocked_draw_intent(
            state,
            OphidianIntent(controller="p1", source_ref="snk1", draw_card=True, turn_sequence=1),
        )
        self.assertFalse(result["drew_card"])
        self.assertFalse(result["combat_damage_suppressed"])
        self.assertFalse(assigns_no_combat_damage_this_turn(state, "snk1", turn_sequence=1))

    def test_ophidian_unblocked_trigger_accepts_put_into_battlefield_attacking(self) -> None:
        state = _make_state()
        self.assertTrue(
            should_trigger_unblocked(state, "snk1", is_attacking=True, blockers=())
        )
        self.assertFalse(
            should_trigger_unblocked(state, "snk1", is_attacking=True, blockers=("blocker1",))
        )

    def test_ophidian_rejects_invalid_choice_value(self) -> None:
        state = _make_state()
        handler = OphidianChoiceHandler()
        item = SimpleNamespace(ref="snk1", controller="p1", targets=(), context={})
        prep = handler.prepare(state, item, {"op": OPHIDIAN_OP, "controller": "p1", "source_ref": "snk1"})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(state, prep.request, prep.continuation_effect, {"draw_card": "maybe"})

    def test_ophidian_public_context_exposes_no_private_card_names(self) -> None:
        state = _make_state()
        handler = OphidianChoiceHandler()
        item = SimpleNamespace(ref="snk1", controller="p1", targets=(), context={})
        prep = handler.prepare(state, item, {"op": OPHIDIAN_OP, "controller": "p1", "source_ref": "snk1"})
        self.assertEqual(set(prep.request.public_context.keys()), {"controller", "source_ref", "phase"})

    def test_ophidian_replay_deterministic_records(self) -> None:
        def run_once() -> list[dict[str, Any]]:
            s = _make_state()
            execute_no_regen_burn_and_unblocked_draw_intent(
                s,
                OphidianIntent(controller="p1", source_ref="snk1", draw_card=True, turn_sequence=1),
            )
            return list(s.stats.get(OPHIDIAN_STATS_KEY, []))

        self.assertEqual(run_once(), run_once())

    def test_bind_effect_maps_stack_item_targets_and_context(self) -> None:
        inc_item = SimpleNamespace(ref="spell1", controller="p1", targets=("c1",), context={})
        bound_inc = bind_no_regen_burn_and_unblocked_draw_effect(inc_item, {"op": INCINERATE_OP})
        self.assertIsNotNone(bound_inc)
        self.assertEqual(bound_inc["target_ref"], "c1")

        oph_item = SimpleNamespace(ref="snk1", controller="p1", targets=(), context={"draw_card": True})
        bound_oph = bind_no_regen_burn_and_unblocked_draw_effect(oph_item, {"op": OPHIDIAN_OP})
        self.assertIsNotNone(bound_oph)
        self.assertTrue(bound_oph["draw_card"])


if __name__ == "__main__":
    unittest.main()
