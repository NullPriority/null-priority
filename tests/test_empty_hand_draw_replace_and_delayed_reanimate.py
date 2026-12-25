"""Unit tests for Blood Scrivener and Rescue from the Underworld semantic
runtime & choice handlers.
"""
from __future__ import annotations

import unittest
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from quorune.characteristic_evaluation import type_parts
from quorune.semantic_choices.empty_hand_draw_replace_and_delayed_reanimate import (
    BloodScrivenerChoiceHandler,
    RescueFromTheUnderworldChoiceHandler,
    register_empty_hand_draw_replace_and_delayed_reanimate_choices,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.empty_hand_draw_replace_and_delayed_reanimate import (
    BLOOD_SCRIVENER_OP,
    BLOOD_SCRIVENER_STATS_KEY,
    RESCUE_UNDERWORLD_DELAYED_KEY,
    RESCUE_UNDERWORLD_OP,
    RESCUE_UNDERWORLD_STATS_KEY,
    BloodScrivenerDrawIntent,
    RescueFromTheUnderworldIntent,
    RescueFromTheUnderworldUpkeepIntent,
    bind_empty_hand_draw_replace_and_delayed_reanimate_effect,
    execute_empty_hand_draw_replace_and_delayed_reanimate_intent,
    legal_graveyard_creature_targets,
    resolve_empty_hand_draw_sequence,
    resolve_rescue_upkeep_trigger,
)
from stub_state_support import StubFiveZonePlayer


@dataclass
class _FakeCard:
    ref: str
    name: str
    type_line: str
    zone: str = "battlefield"
    controller: str = "seat_a"
    owner: str = "seat_a"
    logical_object_id: str = ""
    is_token: bool = False
    phased_out: bool = False

    def __post_init__(self) -> None:
        if not self.logical_object_id:
            self.logical_object_id = f"lid:{self.ref}"


@dataclass
class _FakePlayer:
    seat: str
    life: int = 40


@dataclass
class _FakeState:
    cards: dict[str, _FakeCard] = field(default_factory=dict)
    players: dict[str, _FakePlayer] = field(default_factory=dict)
    libraries: dict[str, list[str]] = field(default_factory=dict)
    hands: dict[str, list[str]] = field(default_factory=dict)
    graveyards: dict[str, list[str]] = field(default_factory=dict)
    exiles: dict[str, list[str]] = field(default_factory=dict)
    command_zones: dict[str, list[str]] = field(default_factory=dict)
    battlefield: dict[str, list[str]] = field(default_factory=dict)
    stack: list[str] = field(default_factory=list)
    annotations: dict[str, Any] = field(default_factory=dict)
    stats: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    turn_sequence: int = 1

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.events.append({"actor": actor, "code": code, "summary": summary, "details": dict(details)})

    def _effective_card_data(self, card: _FakeCard) -> dict[str, Any]:
        return {"name": card.name, "type_line": card.type_line}

    def _type_parts(self, type_line: str):
        return type_parts(type_line)


def _make_base_state() -> _FakeState:
    return _FakeState(
        players={
            "seat_a": _FakePlayer(seat="seat_a", life=40),
            "seat_b": _FakePlayer(seat="seat_b", life=40),
        },
        libraries={
            "seat_a": ["lib1", "lib2", "lib3", "lib4", "lib5"],
            "seat_b": ["b_lib1", "b_lib2", "b_lib3"],
        },
        hands={"seat_a": [], "seat_b": []},
        graveyards={"seat_a": [], "seat_b": []},
        exiles={"seat_a": [], "seat_b": []},
        command_zones={"seat_a": [], "seat_b": []},
        battlefield={"seat_a": [], "seat_b": []},
    )


class BloodScrivenerTests(unittest.TestCase):
    def test_blood_scrivener_single_draw_empty_hand(self) -> None:
        state = _make_base_state()
        state.cards["bs1"] = _FakeCard("bs1", "Blood Scrivener", "Creature — Zombie Wizard")
        res = resolve_empty_hand_draw_sequence(state, "seat_a", draw_count=1)
        self.assertEqual(res["cards_drawn"], 2)
        self.assertEqual(res["life_lost"], 1)
        self.assertEqual(state.players["seat_a"].life, 39)
        self.assertEqual(len(state.hands["seat_a"]), 2)
        self.assertEqual(res["event_order"], ["draw:lib1", "draw:lib2", "lose_life:1"])

    def test_blood_scrivener_multi_draw_two_empty_hand_draws_three_loses_one(self) -> None:
        state = _make_base_state()
        state.cards["bs1"] = _FakeCard("bs1", "Blood Scrivener", "Creature — Zombie Wizard")
        res = resolve_empty_hand_draw_sequence(state, "seat_a", draw_count=2)
        self.assertEqual(res["cards_drawn"], 3)
        self.assertEqual(res["life_lost"], 1)
        self.assertEqual(state.players["seat_a"].life, 39)
        self.assertEqual(res["event_order"], ["draw:lib1", "draw:lib2", "lose_life:1", "draw:lib3"])

    def test_blood_scrivener_two_scriveners_single_draw_matches_ruling(self) -> None:
        state = _make_base_state()
        state.cards["bs1"] = _FakeCard("bs1", "Blood Scrivener", "Creature — Zombie Wizard")
        state.cards["bs2"] = _FakeCard("bs2", "Blood Scrivener", "Creature — Zombie Wizard")
        res = resolve_empty_hand_draw_sequence(state, "seat_a", draw_count=1)
        self.assertEqual(res["cards_drawn"], 3)
        self.assertEqual(res["life_lost"], 2)
        self.assertEqual(state.players["seat_a"].life, 38)
        self.assertEqual(
            res["event_order"],
            ["draw:lib1", "draw:lib2", "lose_life:1", "draw:lib3", "lose_life:1"],
        )

    def test_blood_scrivener_non_empty_hand_draws_normally(self) -> None:
        state = _make_base_state()
        state.cards["bs1"] = _FakeCard("bs1", "Blood Scrivener", "Creature — Zombie Wizard")
        state.hands["seat_a"] = ["existing_card"]
        res = resolve_empty_hand_draw_sequence(state, "seat_a", draw_count=1)
        self.assertEqual(res["cards_drawn"], 1)
        self.assertEqual(res["life_lost"], 0)
        self.assertEqual(state.players["seat_a"].life, 40)

    def test_blood_scrivener_opponent_controller_does_not_replace(self) -> None:
        state = _make_base_state()
        state.cards["bs_opp"] = _FakeCard(
            "bs_opp",
            "Blood Scrivener",
            "Creature — Zombie Wizard",
            controller="seat_b",
            owner="seat_b",
        )
        res = resolve_empty_hand_draw_sequence(state, "seat_a", draw_count=1)
        self.assertEqual(res["cards_drawn"], 1)
        self.assertEqual(res["life_lost"], 0)
        self.assertEqual(res["active_scriveners"], [])

    def test_blood_scrivener_rejects_illegal_order_and_ignores_inactive_sources(self) -> None:
        state = _make_base_state()
        state.cards["bs_phased"] = _FakeCard(
            "bs_phased",
            "Blood Scrivener",
            "Creature — Zombie Wizard",
            phased_out=True,
        )
        state.cards["bs_gy"] = _FakeCard(
            "bs_gy",
            "Blood Scrivener",
            "Creature — Zombie Wizard",
            zone="graveyard",
        )
        res = resolve_empty_hand_draw_sequence(state, "seat_a", draw_count=1)
        self.assertEqual(res["cards_drawn"], 1)
        self.assertEqual(res["life_lost"], 0)

        state.cards["bs1"] = _FakeCard("bs1", "Blood Scrivener", "Creature — Zombie Wizard")
        state.cards["bs2"] = _FakeCard("bs2", "Blood Scrivener", "Creature — Zombie Wizard")
        handler = BloodScrivenerChoiceHandler()
        item = SimpleNamespace(ref="draw_src", controller="seat_a")
        prep = handler.prepare(state, item, {"controller": "seat_a", "source_ref": "draw_src"})
        self.assertIsNotNone(prep.request)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(state, item, prep.continuation_effect, {"first_scrivener": "illegal"})

    def test_blood_scrivener_empty_library_does_not_crash(self) -> None:
        state = _make_base_state()
        state.libraries["seat_a"] = []
        state.cards["bs1"] = _FakeCard("bs1", "Blood Scrivener", "Creature — Zombie Wizard")
        res = resolve_empty_hand_draw_sequence(state, "seat_a", draw_count=1)
        self.assertEqual(res["cards_drawn"], 0)
        self.assertEqual(res["empty_library_attempts"], 2)
        self.assertEqual(res["life_lost"], 1)

    def test_blood_scrivener_choice_handler_roundtrip_and_public_context(self) -> None:
        state = _make_base_state()
        state.cards["bs1"] = _FakeCard("bs1", "Blood Scrivener", "Creature — Zombie Wizard")
        state.cards["bs2"] = _FakeCard("bs2", "Blood Scrivener", "Creature — Zombie Wizard")
        reg = SemanticChoiceRegistry(())
        register_empty_hand_draw_replace_and_delayed_reanimate_choices(reg)
        handler = reg.handler_for_operation(BLOOD_SCRIVENER_OP)
        self.assertIsNotNone(handler)
        item = SimpleNamespace(ref="draw_src", controller="seat_a")
        bound = bind_empty_hand_draw_replace_and_delayed_reanimate_effect(
            {"op": BLOOD_SCRIVENER_OP, "draw_count": 1},
            controller="seat_a",
            source_ref="draw_src",
        )
        prep = handler.prepare(state, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(tuple(prep.request.public_context["active_scriveners"]), ("bs1", "bs2"))
        comp = handler.complete(state, item, prep.continuation_effect, {"first_scrivener": "bs2"})
        self.assertEqual(len(comp.intents), 1)
        out = execute_empty_hand_draw_replace_and_delayed_reanimate_intent(state, comp.intents[0])
        self.assertEqual(out["replacements_applied"], ["bs2", "bs1"])
        self.assertEqual(out["cards_drawn"], 3)

    def test_blood_scrivener_deterministic_order_and_event_log(self) -> None:
        state = _make_base_state()
        state.cards["bs1"] = _FakeCard("bs1", "Blood Scrivener", "Creature — Zombie Wizard")
        out = execute_empty_hand_draw_replace_and_delayed_reanimate_intent(
            state,
            BloodScrivenerDrawIntent(controller="seat_a", source_ref="bs1", draw_count=1),
        )
        self.assertEqual(len(state.stats[BLOOD_SCRIVENER_STATS_KEY]), 1)
        self.assertEqual(len(state.events), 1)
        self.assertEqual(state.events[0]["details"]["cards_drawn"], out["cards_drawn"])


class RescueFromTheUnderworldTests(unittest.TestCase):
    def _setup_rescue(self) -> _FakeState:
        state = _make_base_state()
        state.cards["rescue_spell"] = _FakeCard(
            "rescue_spell",
            "Rescue from the Underworld",
            "Instant",
            zone="stack",
        )
        state.stack.append("rescue_spell")
        state.cards["sac_creature"] = _FakeCard(
            "sac_creature",
            "Gray Merchant",
            "Creature — Zombie",
            zone="graveyard",
        )
        state.graveyards["seat_a"].append("sac_creature")
        state.cards["gy_target"] = _FakeCard(
            "gy_target",
            "Rune-Scarred Demon",
            "Creature — Demon",
            zone="graveyard",
        )
        state.graveyards["seat_a"].append("gy_target")
        return state

    def test_rescue_exiles_self_on_resolution_and_schedules_upkeep(self) -> None:
        state = self._setup_rescue()
        out = execute_empty_hand_draw_replace_and_delayed_reanimate_intent(
            state,
            RescueFromTheUnderworldIntent(
                controller="seat_a",
                source_ref="rescue_spell",
                sacrificed_ref="sac_creature",
                sacrificed_zone="graveyard",
                target_ref="gy_target",
                cast_turn_sequence=1,
            ),
        )
        self.assertTrue(out["resolved"])
        self.assertTrue(out["exiled_self"])
        self.assertTrue(out["delayed_trigger_created"])
        self.assertEqual(state.cards["rescue_spell"].zone, "exile")
        self.assertIn("rescue_spell", state.exiles["seat_a"])
        self.assertEqual(len(state.annotations[RESCUE_UNDERWORLD_DELAYED_KEY]), 1)

    def test_rescue_returns_both_under_caster_control_next_upkeep(self) -> None:
        state = self._setup_rescue()
        execute_empty_hand_draw_replace_and_delayed_reanimate_intent(
            state,
            RescueFromTheUnderworldIntent(
                controller="seat_a",
                source_ref="rescue_spell",
                sacrificed_ref="sac_creature",
                sacrificed_zone="graveyard",
                target_ref="gy_target",
                cast_turn_sequence=1,
            ),
        )
        # Same turn does not fire delayed trigger.
        same_turn = resolve_rescue_upkeep_trigger(state, "seat_a", turn_sequence=1)
        self.assertEqual(same_turn["returned_refs"], [])

        next_upkeep = execute_empty_hand_draw_replace_and_delayed_reanimate_intent(
            state,
            RescueFromTheUnderworldUpkeepIntent(controller="seat_a", turn_sequence=2),
        )
        self.assertEqual(set(next_upkeep["returned_refs"]), {"gy_target", "sac_creature"})
        self.assertEqual(state.cards["gy_target"].zone, "battlefield")
        self.assertEqual(state.cards["sac_creature"].zone, "battlefield")
        self.assertEqual(state.cards["gy_target"].controller, "seat_a")
        self.assertEqual(state.cards["sac_creature"].controller, "seat_a")

    def test_rescue_sacrificed_redirected_to_command_zone_returns(self) -> None:
        state = self._setup_rescue()
        state.cards["sac_creature"].zone = "command"
        state.graveyards["seat_a"].remove("sac_creature")
        state.command_zones["seat_a"].append("sac_creature")
        execute_empty_hand_draw_replace_and_delayed_reanimate_intent(
            state,
            RescueFromTheUnderworldIntent(
                controller="seat_a",
                source_ref="rescue_spell",
                sacrificed_ref="sac_creature",
                sacrificed_zone="command",
                target_ref="gy_target",
                cast_turn_sequence=1,
            ),
        )
        out = resolve_rescue_upkeep_trigger(state, "seat_a", turn_sequence=2)
        self.assertEqual(set(out["returned_refs"]), {"gy_target", "sac_creature"})
        self.assertEqual(state.cards["sac_creature"].zone, "battlefield")

    def test_rescue_token_sacrificed_does_not_return_token(self) -> None:
        state = self._setup_rescue()
        state.cards["sac_token"] = _FakeCard(
            "sac_token",
            "Zombie",
            "Token Creature — Zombie",
            zone="graveyard",
            is_token=True,
        )
        execute_empty_hand_draw_replace_and_delayed_reanimate_intent(
            state,
            RescueFromTheUnderworldIntent(
                controller="seat_a",
                source_ref="rescue_spell",
                sacrificed_ref="sac_token",
                sacrificed_zone="graveyard",
                sacrificed_is_token=True,
                target_ref="gy_target",
                cast_turn_sequence=1,
            ),
        )
        out = resolve_rescue_upkeep_trigger(state, "seat_a", turn_sequence=2)
        self.assertEqual(out["returned_refs"], ["gy_target"])
        self.assertEqual(state.cards["sac_token"].zone, "graveyard")

    def test_rescue_left_graveyard_or_stale_incarnation_does_not_return(self) -> None:
        state = self._setup_rescue()
        execute_empty_hand_draw_replace_and_delayed_reanimate_intent(
            state,
            RescueFromTheUnderworldIntent(
                controller="seat_a",
                source_ref="rescue_spell",
                sacrificed_ref="sac_creature",
                sacrificed_zone="graveyard",
                target_ref="gy_target",
                cast_turn_sequence=1,
            ),
        )
        # Target left graveyard to exile before upkeep.
        state.cards["gy_target"].zone = "exile"
        # Sacrificed card returned with a new logical_object_id (stale incarnation).
        state.cards["sac_creature"].logical_object_id = "lid:new_incarnation"
        out = resolve_rescue_upkeep_trigger(state, "seat_a", turn_sequence=2)
        self.assertEqual(out["returned_refs"], [])
        reasons = {row["ref"]: row["reason"] for row in out["skipped"]}
        self.assertEqual(reasons["gy_target"], "left_graveyard")
        self.assertEqual(reasons["sac_creature"], "incarnation_changed")

    def test_rescue_target_sacrificed_card_itself_returns_once(self) -> None:
        state = self._setup_rescue()
        execute_empty_hand_draw_replace_and_delayed_reanimate_intent(
            state,
            RescueFromTheUnderworldIntent(
                controller="seat_a",
                source_ref="rescue_spell",
                sacrificed_ref="sac_creature",
                sacrificed_zone="graveyard",
                target_ref="sac_creature",
                cast_turn_sequence=1,
            ),
        )
        out = resolve_rescue_upkeep_trigger(state, "seat_a", turn_sequence=2)
        self.assertEqual(out["returned_refs"], ["sac_creature"])

    def test_rescue_illegal_target_fails_closed(self) -> None:
        state = self._setup_rescue()
        out = execute_empty_hand_draw_replace_and_delayed_reanimate_intent(
            state,
            RescueFromTheUnderworldIntent(
                controller="seat_a",
                source_ref="rescue_spell",
                sacrificed_ref="sac_creature",
                target_ref="nonexistent",
                had_target=True,
                target_illegal=True,
                cast_turn_sequence=1,
            ),
        )
        self.assertFalse(out["resolved"])
        self.assertFalse(out["delayed_trigger_created"])
        self.assertFalse(out["exiled_self"])
        self.assertEqual(state.cards["rescue_spell"].zone, "stack")

    def test_rescue_choice_handler_limits_targets_to_own_graveyard(self) -> None:
        state = self._setup_rescue()
        state.cards["opp_gy"] = _FakeCard(
            "opp_gy",
            "Opponent Creature",
            "Creature — Elf",
            zone="graveyard",
            controller="seat_b",
            owner="seat_b",
        )
        legal = legal_graveyard_creature_targets(state, "seat_a")
        self.assertNotIn("opp_gy", legal)
        self.assertEqual(set(legal), {"gy_target", "sac_creature"})

    def test_rescue_choice_handler_prepare_complete_roundtrip(self) -> None:
        state = self._setup_rescue()
        handler = RescueFromTheUnderworldChoiceHandler()
        item = SimpleNamespace(ref="rescue_spell", controller="seat_a")
        bound = bind_empty_hand_draw_replace_and_delayed_reanimate_effect(
            {
                "op": RESCUE_UNDERWORLD_OP,
                "sacrificed_ref": "sac_creature",
                "sacrificed_zone": "graveyard",
            },
            controller="seat_a",
            source_ref="rescue_spell",
        )
        prep = handler.prepare(state, item, bound)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(state, item, prep.continuation_effect, {"target_ref": "gy_target"})
        self.assertEqual(len(comp.intents), 1)
        out = execute_empty_hand_draw_replace_and_delayed_reanimate_intent(state, comp.intents[0])
        self.assertTrue(out["resolved"])
        self.assertTrue(out["exiled_self"])

    def test_rescue_upkeep_trigger_consumes_once_and_logs_events(self) -> None:
        state = self._setup_rescue()
        execute_empty_hand_draw_replace_and_delayed_reanimate_intent(
            state,
            RescueFromTheUnderworldIntent(
                controller="seat_a",
                source_ref="rescue_spell",
                sacrificed_ref="sac_creature",
                sacrificed_zone="graveyard",
                target_ref="gy_target",
                cast_turn_sequence=1,
            ),
        )
        first = resolve_rescue_upkeep_trigger(state, "seat_a", turn_sequence=2)
        second = resolve_rescue_upkeep_trigger(state, "seat_a", turn_sequence=3)
        self.assertEqual(len(first["returned_refs"]), 2)
        self.assertEqual(second["returned_refs"], [])
        self.assertEqual(len(state.stats[RESCUE_UNDERWORLD_STATS_KEY]), 3)
        self.assertGreaterEqual(len(state.events), 3)


if __name__ == "__main__":
    unittest.main()
