"""Unit tests for Warriors' Lesson and Into the Wilds semantics."""
from __future__ import annotations

import unittest
from dataclasses import dataclass, field
from typing import Any

from quorune.characteristic_evaluation import type_parts
from quorune.semantic_choices.combat_damage_draw_and_upkeep_top_land import (
    COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_CHOICE_HANDLERS,
    IntoTheWildsChoiceHandler,
    WarriorsLessonChoiceHandler,
    register_combat_damage_draw_and_upkeep_top_land_choices,
)
from quorune.semantic_choices.model import ObjectChoice, ScalarChoice, SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.combat_damage_draw_and_upkeep_top_land import (
    COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_INTENT_TYPES,
    COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_OPS,
    INTO_THE_WILDS_CAPABILITY,
    INTO_THE_WILDS_EVENT,
    INTO_THE_WILDS_OP,
    INTO_THE_WILDS_STATS_KEY,
    WARRIORS_LESSON_CAPABILITY,
    WARRIORS_LESSON_EVENT,
    WARRIORS_LESSON_OP,
    WARRIORS_LESSON_STATS_KEY,
    WARRIORS_LESSON_TRIGGER_EVENT,
    IntoTheWildsIntent,
    WarriorsLessonIntent,
    bind_combat_damage_draw_and_upkeep_top_land_effect,
    execute_combat_damage_draw_and_upkeep_top_land_intent,
    has_warriors_lesson_combat_damage_draw,
    resolve_warriors_lesson_combat_damage_draw,
    top_library_card_for,
    warriors_lesson_grant_count_for_turn,
)


@dataclass
class _StubCard:
    object_id: str
    ref: str
    owner: str
    controller: str
    zone: str
    type_line: str
    name: str = ""
    phased_out: bool = False
    shroud: bool = False
    keywords: tuple[str, ...] = ()
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubPlayer:
    seat: str
    life: int = 20
    lands_played_this_turn: int = 0
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
        }
    )
    stats: dict[str, Any] = field(default_factory=dict)


class _StubState:
    def __init__(
        self,
        players: dict[str, _StubPlayer],
        cards: dict[str, _StubCard],
        *,
        active_player: str = "p1",
        turn_sequence: int = 1,
    ) -> None:
        self.players = players
        self.cards = cards
        self.active_player = active_player
        self.turn_sequence = turn_sequence
        self.turn_order = tuple(players.keys())
        self.battlefield: list[str] = [
            cid for cid, c in cards.items() if c.zone == "battlefield"
        ]
        self.log: list[dict[str, Any]] = []

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.log.append(
            {
                "actor": actor,
                "code": code,
                "summary": summary,
                "details": dict(details or {}),
            }
        )

    def _effective_card_data(self, card: _StubCard) -> dict[str, Any]:
        return {
            "name": card.name or card.ref,
            "type_line": card.type_line,
            "oracle_text": "",
        }

    def _type_parts(self, type_line: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
        return type_parts(type_line)


@dataclass
class _StubItem:
    controller: str
    ref: str
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)


def _make_world() -> _StubState:
    p1 = _StubPlayer("p1")
    p2 = _StubPlayer("p2")
    p3 = _StubPlayer("p3")
    cards = {
        "c1": _StubCard("c1", "ref:p1:bear", "p1", "p1", "battlefield", "Creature — Bear", "Grizzly Bears"),
        "c2": _StubCard("c2", "ref:p1:elf", "p1", "p1", "battlefield", "Creature — Elf", "Elvish Mystic"),
        "c3": _StubCard("c3", "ref:p1:hawk", "p1", "p1", "battlefield", "Creature — Bird", "Storm Crow"),
        "c4": _StubCard("c4", "ref:p2:gob", "p2", "p2", "battlefield", "Creature — Goblin", "Raging Goblin"),
        "shroud": _StubCard(
            "shroud",
            "ref:p1:shroud",
            "p1",
            "p1",
            "battlefield",
            "Creature — Illusion",
            "Shroud Illusion",
            shroud=True,
        ),
        "hex": _StubCard(
            "hex",
            "ref:p1:hex",
            "p1",
            "p1",
            "battlefield",
            "Creature — Elf",
            "Hexproof Elf",
            keywords=("Hexproof",),
        ),
        "lib1": _StubCard("lib1", "ref:p1:draw1", "p1", "p1", "library", "Instant", "Giant Growth"),
        "lib2": _StubCard("lib2", "ref:p1:draw2", "p1", "p1", "library", "Land — Forest", "Forest"),
        "lib3": _StubCard("lib3", "ref:p1:draw3", "p1", "p1", "library", "Basic Land — Forest", "Forest"),
    }
    # Top of library is index -1 (lib3 is on top).
    p1.zones["library"] = ["lib1", "lib2", "lib3"]
    p1.zones["battlefield"] = ["c1", "c2", "c3", "shroud", "hex"]
    p2.zones["battlefield"] = ["c4"]
    return _StubState({"p1": p1, "p2": p2, "p3": p3}, cards, active_player="p1", turn_sequence=2)


class CombatDamageDrawAndUpkeepTopLandTests(unittest.TestCase):
    def test_choice_handlers_register_and_exports_match(self) -> None:
        registry = SemanticChoiceRegistry(())
        register_combat_damage_draw_and_upkeep_top_land_choices(registry)
        self.assertEqual(len(COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_CHOICE_HANDLERS), 2)
        self.assertEqual(
            COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_OPS,
            frozenset({WARRIORS_LESSON_OP, INTO_THE_WILDS_OP}),
        )
        self.assertEqual(
            COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_INTENT_TYPES,
            (WarriorsLessonIntent, IntoTheWildsIntent),
        )
        self.assertEqual(
            registry.handler_for_operation(WARRIORS_LESSON_OP).handler_id,
            WarriorsLessonChoiceHandler().handler_id,
        )
        self.assertEqual(
            registry.handler_for_operation(INTO_THE_WILDS_OP).handler_id,
            IntoTheWildsChoiceHandler().handler_id,
        )

    def test_warriors_lesson_grants_two_creatures_and_draws_on_combat_damage(self) -> None:
        state = _make_world()
        handler = WarriorsLessonChoiceHandler()
        item = _StubItem("p1", "ref:spell:wl")
        bound = bind_combat_damage_draw_and_upkeep_top_land_effect(
            state, item, {"op": WARRIORS_LESSON_OP, "player": "$controller"}
        )
        assert bound is not None
        prep = handler.prepare(state, item, bound)
        self.assertIsNotNone(prep.request)
        assert prep.request is not None
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 2)
        self.assertNotIn("ref:p2:gob", prep.request.choice.legal_refs)
        self.assertNotIn("ref:p1:shroud", prep.request.choice.legal_refs)
        self.assertIn("ref:p1:hex", prep.request.choice.legal_refs)

        comp = handler.complete(
            state,
            prep.request,
            prep.continuation_effect,
            {"target_refs": ("ref:p1:bear", "ref:p1:elf")},
        )
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_combat_damage_draw_and_upkeep_top_land_intent(
            state, comp.intents[0]
        )
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["granted_refs"], ["ref:p1:bear", "ref:p1:elf"])
        self.assertTrue(has_warriors_lesson_combat_damage_draw(state, state.cards["c1"], turn_sequence=2))
        self.assertTrue(has_warriors_lesson_combat_damage_draw(state, state.cards["c2"], turn_sequence=2))
        self.assertFalse(has_warriors_lesson_combat_damage_draw(state, state.cards["c3"], turn_sequence=2))
        # Expires on next turn.
        self.assertFalse(has_warriors_lesson_combat_damage_draw(state, state.cards["c1"], turn_sequence=3))

        # Both creatures deal combat damage to p2 -> draw 2 cards total.
        r1 = resolve_warriors_lesson_combat_damage_draw(
            state, "ref:p1:bear", "p2", 2, is_combat_damage=True, turn_sequence=2
        )
        r2 = resolve_warriors_lesson_combat_damage_draw(
            state, "ref:p1:elf", "p3", 1, is_combat_damage=True, turn_sequence=2
        )
        self.assertTrue(r1["triggered"])
        self.assertEqual(r1["cards_drawn"], 1)
        self.assertTrue(r2["triggered"])
        self.assertEqual(r2["cards_drawn"], 1)
        self.assertEqual(len(state.players["p1"].zones["hand"]), 2)
        self.assertEqual(state.players["p1"].zones["library"], ["lib1"])
        self.assertEqual(state.log[0]["code"], WARRIORS_LESSON_EVENT)
        self.assertEqual(state.log[1]["code"], WARRIORS_LESSON_TRIGGER_EVENT)
        self.assertEqual(len(state.players["p1"].stats[WARRIORS_LESSON_STATS_KEY]), 1)

    def test_warriors_lesson_zero_targets_and_fizzle_and_noncombat_boundary(self) -> None:
        state = _make_world()
        handler = WarriorsLessonChoiceHandler()
        item = _StubItem("p1", "ref:spell:wl")

        # Choosing 0 targets resolves normally (not fizzled).
        prep0 = handler.prepare(
            state, item, {"op": WARRIORS_LESSON_OP, "controller": "p1", "target_refs": ()}
        )
        self.assertIsNotNone(prep0.auto_continue)
        _a, det0 = execute_combat_damage_draw_and_upkeep_top_land_intent(
            state, prep0.preparation_intents[0]
        )
        self.assertFalse(det0["fizzled"])
        self.assertEqual(det0["granted_refs"], [])

        # Choosing a target that becomes illegal before resolution fizzles (CR 608.2b).
        fizz_intent = WarriorsLessonIntent(
            controller="p1",
            source_ref="ref:spell:wl2",
            target_refs=("ref:p1:bear",),
            had_targets=True,
            turn_sequence=2,
        )
        state.cards["c1"].zone = "graveyard"
        _a, det_f = execute_combat_damage_draw_and_upkeep_top_land_intent(state, fizz_intent)
        self.assertTrue(det_f["fizzled"])
        self.assertEqual(det_f["granted_refs"], [])

        # Illegal target choices rejected by complete().
        prep_req = handler.prepare(
            state, item, {"op": WARRIORS_LESSON_OP, "controller": "p1", "source_ref": "ref:wl3"}
        )
        assert prep_req.request is not None
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                state,
                prep_req.request,
                prep_req.continuation_effect,
                {"target_refs": ("ref:p2:gob",)},
            )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                state,
                prep_req.request,
                prep_req.continuation_effect,
                {"target_refs": ("ref:p1:elf", "ref:p1:elf")},
            )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                state,
                prep_req.request,
                prep_req.continuation_effect,
                {"target_refs": ("ref:p1:elf", "ref:p1:hawk", "ref:p1:hex")},
            )

        # Grant twice on same creature stacks twice -> draws 2 cards on combat damage to player.
        execute_combat_damage_draw_and_upkeep_top_land_intent(
            state,
            WarriorsLessonIntent("p1", "ref:wl4", ("ref:p1:elf",), True, 2),
        )
        execute_combat_damage_draw_and_upkeep_top_land_intent(
            state,
            WarriorsLessonIntent("p1", "ref:wl5", ("ref:p1:elf",), True, 2),
        )
        self.assertEqual(
            warriors_lesson_grant_count_for_turn(state, state.cards["c2"], turn_sequence=2),
            2,
        )
        # Non-combat damage does not trigger.
        nc = resolve_warriors_lesson_combat_damage_draw(
            state, "ref:p1:elf", "p2", 2, is_combat_damage=False, turn_sequence=2
        )
        self.assertFalse(nc["triggered"])
        # Damage to non-player (empty damaged_player) does not trigger.
        np = resolve_warriors_lesson_combat_damage_draw(
            state, "ref:p1:elf", "", 2, is_combat_damage=True, turn_sequence=2
        )
        self.assertFalse(np["triggered"])
        # Zero damage does not trigger.
        zd = resolve_warriors_lesson_combat_damage_draw(
            state, "ref:p1:elf", "p2", 0, is_combat_damage=True, turn_sequence=2
        )
        self.assertFalse(zd["triggered"])
        # Real combat damage draws 2 cards.
        cd = resolve_warriors_lesson_combat_damage_draw(
            state, "ref:p1:elf", "p2", 1, is_combat_damage=True, turn_sequence=2
        )
        self.assertTrue(cd["triggered"])
        self.assertEqual(cd["cards_drawn"], 2)

    def test_into_the_wilds_puts_top_land_without_land_play_count(self) -> None:
        state = _make_world()
        handler = IntoTheWildsChoiceHandler()
        item = _StubItem("p1", "ref:enchant:itw")
        bound = bind_combat_damage_draw_and_upkeep_top_land_effect(
            state, item, {"op": INTO_THE_WILDS_OP, "player": "$controller"}
        )
        assert bound is not None
        prep = handler.prepare(state, item, bound)
        self.assertIsNotNone(prep.request)
        assert prep.request is not None
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        # Privacy: public_context does not reveal top_card_ref.
        self.assertNotIn("top_card_ref", prep.request.public_context)
        self.assertTrue(prep.request.public_context.get("hidden_info"))

        comp = handler.complete(
            state, prep.request, prep.continuation_effect, {"put_onto_battlefield": "yes"}
        )
        actor, details = execute_combat_damage_draw_and_upkeep_top_land_intent(
            state, comp.intents[0]
        )
        self.assertEqual(actor, "p1")
        self.assertTrue(details["is_land"])
        self.assertTrue(details["put_onto_battlefield"])
        self.assertFalse(details["counts_as_land_play"])
        self.assertFalse(details["revealed_to_opponents"])
        self.assertEqual(state.cards["lib3"].zone, "battlefield")
        self.assertEqual(state.cards["lib3"].controller, "p1")
        self.assertEqual(state.players["p1"].lands_played_this_turn, 0)
        self.assertEqual(state.players["p1"].zones["library"], ["lib1", "lib2"])
        self.assertEqual(state.log[0]["code"], INTO_THE_WILDS_EVENT)
        self.assertNotIn("ref:p1:draw3", state.log[0]["summary"])
        self.assertEqual(len(state.players["p1"].stats[INTO_THE_WILDS_STATS_KEY]), 1)

    def test_into_the_wilds_decline_and_nonland_and_wrong_turn_and_empty(self) -> None:
        state = _make_world()
        handler = IntoTheWildsChoiceHandler()
        item = _StubItem("p1", "ref:enchant:itw")

        # Decline putting top land onto battlefield -> stays on top untouched.
        prep = handler.prepare(
            state, item, {"op": INTO_THE_WILDS_OP, "controller": "p1", "active_player": "p1"}
        )
        assert prep.request is not None
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                state, prep.request, prep.continuation_effect, {"put_onto_battlefield": "maybe"}
            )
        comp_no = handler.complete(
            state, prep.request, prep.continuation_effect, {"put_onto_battlefield": "no"}
        )
        _a, det_no = execute_combat_damage_draw_and_upkeep_top_land_intent(
            state, comp_no.intents[0]
        )
        self.assertTrue(det_no["is_land"])
        self.assertFalse(det_no["put_onto_battlefield"])
        self.assertTrue(det_no["stayed_on_top"])
        self.assertEqual(top_library_card_for(state, "p1").object_id, "lib3")

        # Non-land on top -> auto-continues and stays on top.
        state.players["p1"].zones["library"] = ["lib2", "lib1"]
        prep_nl = handler.prepare(
            state, item, {"op": INTO_THE_WILDS_OP, "controller": "p1", "active_player": "p1"}
        )
        self.assertIsNotNone(prep_nl.auto_continue)
        _a, det_nl = execute_combat_damage_draw_and_upkeep_top_land_intent(
            state, prep_nl.preparation_intents[0]
        )
        self.assertFalse(det_nl["is_land"])
        self.assertFalse(det_nl["put_onto_battlefield"])
        self.assertTrue(det_nl["stayed_on_top"])
        self.assertEqual(top_library_card_for(state, "p1").object_id, "lib1")

        # Opponent's upkeep -> ignored.
        prep_wt = handler.prepare(
            state, item, {"op": INTO_THE_WILDS_OP, "controller": "p1", "active_player": "p2"}
        )
        self.assertIsNotNone(prep_wt.auto_continue)
        _a, det_wt = execute_combat_damage_draw_and_upkeep_top_land_intent(
            state, prep_wt.preparation_intents[0]
        )
        self.assertTrue(det_wt["wrong_turn"])
        self.assertFalse(det_wt["put_onto_battlefield"])

        # Empty library -> auto-continues safely.
        state.players["p1"].zones["library"] = []
        prep_e = handler.prepare(
            state, item, {"op": INTO_THE_WILDS_OP, "controller": "p1", "active_player": "p1"}
        )
        self.assertIsNotNone(prep_e.auto_continue)
        _a, det_e = execute_combat_damage_draw_and_upkeep_top_land_intent(
            state, prep_e.preparation_intents[0]
        )
        self.assertFalse(det_e["top_card_found"])
        self.assertFalse(det_e["put_onto_battlefield"])

    def test_capability_ids_and_unsupported_intent_error(self) -> None:
        self.assertEqual(
            WARRIORS_LESSON_CAPABILITY,
            "spell.grant_up_to_two_creatures_combat_damage_draw_eot",
        )
        self.assertEqual(
            INTO_THE_WILDS_CAPABILITY,
            "trigger.upkeep_look_top_may_put_land_onto_battlefield",
        )
        state = _make_world()
        with self.assertRaises(TypeError):
            execute_combat_damage_draw_and_upkeep_top_land_intent(state, object())


if __name__ == "__main__":
    unittest.main()
