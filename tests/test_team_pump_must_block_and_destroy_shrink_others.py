"""Tests for Predatory Rampage and Public Execution."""
from __future__ import annotations

import unittest

from dataclasses import dataclass, field
from typing import Any

import pytest

from quorune.characteristic_evaluation import type_parts
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.team_pump_must_block_and_destroy_shrink_others import (
    PredatoryRampageChoiceHandler,
    PublicExecutionChoiceHandler,
    TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_CHOICE_HANDLERS,
)
from quorune.semantic_runtime.team_pump_must_block_and_destroy_shrink_others import (
    PREDATORY_RAMPAGE_CAPABILITY,
    PREDATORY_RAMPAGE_OP,
    PREDATORY_RAMPAGE_ORACLE_ID,
    PREDATORY_RAMPAGE_STATS_KEY,
    PUBLIC_EXECUTION_CAPABILITY,
    PUBLIC_EXECUTION_OP,
    PUBLIC_EXECUTION_ORACLE_ID,
    PUBLIC_EXECUTION_STATS_KEY,
    PredatoryRampageIntent,
    PublicExecutionIntent,
    bind_team_pump_must_block_and_destroy_shrink_others_effect,
    creature_must_block_this_turn,
    execute_team_pump_must_block_and_destroy_shrink_others_intent,
    is_under_predatory_rampage_must_block,
    opponent_chooses_blocker_assignment,
    predatory_rampage_forces_attack,
    predatory_rampage_pump_for_turn,
    public_execution_shrink_for_turn,
    validate_block_declaration,
)


# ---------------------------------------------------------------------------
# Lightweight fake state matching real engine attribute contracts
# ---------------------------------------------------------------------------


@dataclass
class _StubCard:
    ref: str
    object_id: str
    owner: str
    controller: str
    printed_name: str
    type_line: str
    zone: str = "battlefield"
    tapped: bool = False
    phased_out: bool = False
    marked_damage: int = 0
    keywords: tuple[str, ...] = ()
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubPlayer:
    seat: str
    life: int = 20
    in_game: bool = True
    eliminated: bool = False
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "hand": [],
            "graveyard": [],
            "exile": [],
            "library": [],
        }
    )
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubStackItem:
    stack_id: str
    ref: str
    controller: str
    label: str
    kind: str = "spell"
    card_object_id: str = ""
    source_object_id: str = ""
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: dict[str, int] | None = None


class _StubState:
    def __init__(self, seats: tuple[str, ...] = ("p1", "p2"), turn_sequence: int = 1) -> None:
        self.players: dict[str, _StubPlayer] = {s: _StubPlayer(seat=s) for s in seats}
        self.cards: dict[str, _StubCard] = {}
        self.turn_order: tuple[str, ...] = seats
        self.turn_sequence: int = turn_sequence
        self.annotations: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []

    def add_card(self, card: _StubCard) -> _StubCard:
        self.cards[card.object_id] = card
        if card.zone in self.players[card.owner].zones:
            self.players[card.owner].zones[card.zone].append(card.object_id)
        return card


class _StubSink:
    def __init__(self, state: _StubState) -> None:
        self.state = state

    def _effective_card_data(self, card: _StubCard) -> Any:
        return type("_Rec", (), {"type_line": card.type_line, "name": card.printed_name})()

    def _type_parts(self, type_line: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
        return type_parts(type_line)

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.state.events.append(
            {"actor": actor, "code": code, "summary": summary, "details": dict(details)}
        )


def _registry() -> SemanticChoiceRegistry:
    reg = SemanticChoiceRegistry(())
    for handler in TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_CHOICE_HANDLERS:
        reg.register(handler)
    return reg


# ---------------------------------------------------------------------------
# Registration & wire-spec tests
# ---------------------------------------------------------------------------


def _case_test_team_pump_must_block_and_execution_wire_specs_and_registry() -> None:
    handlers = load_p2_wire_spec_handlers()
    by_face = {
        face: h
        for h in handlers
        for face in h.face_names
        if face in {"Predatory Rampage", "Public Execution"}
    }
    assert set(by_face.keys()) == {"Predatory Rampage", "Public Execution"}
    assert PREDATORY_RAMPAGE_CAPABILITY in by_face["Predatory Rampage"].required_capabilities
    assert PUBLIC_EXECUTION_CAPABILITY in by_face["Public Execution"].required_capabilities
    import json
    from pathlib import Path
    spec_doc = json.loads(
        (Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "team_pump_must_block_and_destroy_shrink_others.json").read_text(encoding="utf-8")
    )
    spec_by_face = {h["face_name"]: h for h in spec_doc["handlers"]}
    assert spec_by_face["Predatory Rampage"]["nodes"][0]["effects"][0]["op"] == PREDATORY_RAMPAGE_OP
    assert spec_by_face["Public Execution"]["nodes"][0]["effects"][0]["op"] == PUBLIC_EXECUTION_OP
    assert PREDATORY_RAMPAGE_CAPABILITY in spec_by_face["Predatory Rampage"]["nodes"][0]["capability_deps"]
    assert PUBLIC_EXECUTION_CAPABILITY in spec_by_face["Public Execution"]["nodes"][0]["capability_deps"]
    assert PREDATORY_RAMPAGE_ORACLE_ID == "ee6d271c-0728-4080-85bb-a6af05f8b213"
    assert PUBLIC_EXECUTION_ORACLE_ID == "6125f993-970c-469a-b557-23d4dc6684f4"

    reg = _registry()
    assert isinstance(reg.handler_for_operation(PREDATORY_RAMPAGE_OP), PredatoryRampageChoiceHandler)
    assert isinstance(reg.handler_for_operation(PUBLIC_EXECUTION_OP), PublicExecutionChoiceHandler)


# ---------------------------------------------------------------------------
# Predatory Rampage tests (rulings 1-5)
# ---------------------------------------------------------------------------


def _case_test_predatory_rampage_locks_team_pump_and_ignores_later_creatures() -> None:
    state = _StubState(("p1", "p2"), turn_sequence=3)
    sink = _StubSink(state)
    c_early = state.add_card(_StubCard("c1", "o1", "p1", "p1", "Bear", "Creature — Bear"))
    c_opp = state.add_card(_StubCard("c2", "o2", "p2", "p2", "Goblin", "Creature — Goblin"))
    c_phased = state.add_card(
        _StubCard("c3", "o3", "p1", "p1", "Ghost", "Creature — Spirit", phased_out=True)
    )

    handler = PredatoryRampageChoiceHandler()
    item = _StubStackItem("s1", "src1", "p1", "Predatory Rampage")
    bound = bind_team_pump_must_block_and_destroy_shrink_others_effect(
        sink, item, {"op": PREDATORY_RAMPAGE_OP, "version": 1, "player": "$controller"}
    )
    assert bound is not None
    prep = handler.prepare(sink, item, bound)
    assert prep.request is None
    assert prep.auto_continue is not None
    assert len(prep.preparation_intents) == 1

    actor, details = execute_team_pump_must_block_and_destroy_shrink_others_intent(
        sink, prep.preparation_intents[0]
    )
    assert actor == "p1"
    assert details["pumped_refs"] == ["c1"]
    assert predatory_rampage_pump_for_turn(sink, c_early, 3) == (3, 3)
    assert predatory_rampage_pump_for_turn(sink, c_opp, 3) == (0, 0)
    assert predatory_rampage_pump_for_turn(sink, c_phased, 3) == (0, 0)
    assert predatory_rampage_pump_for_turn(sink, c_early, 4) == (0, 0)

    # Ruling 3 (2012-07-01): creatures entering later or gained control of later do not get +3/+3.
    c_late = state.add_card(_StubCard("c4", "o4", "p1", "p1", "Elf", "Creature — Elf"))
    c_opp.controller = "p1"
    assert predatory_rampage_pump_for_turn(sink, c_late, 3) == (0, 0)
    assert predatory_rampage_pump_for_turn(sink, c_opp, 3) == (0, 0)
    assert len(state.players["p1"].stats[PREDATORY_RAMPAGE_STATS_KEY]) == 1


def _case_test_predatory_rampage_must_block_dynamic_and_blocking_ability_exceptions() -> None:
    state = _StubState(("p1", "p2", "p3"), turn_sequence=2)
    sink = _StubSink(state)
    opp_untapped = state.add_card(_StubCard("b1", "ob1", "p2", "p2", "Soldier", "Creature — Soldier"))
    opp_tapped = state.add_card(
        _StubCard("b2", "ob2", "p2", "p2", "Tapped Guard", "Creature — Guard", tapped=True)
    )
    opp_cant = state.add_card(
        _StubCard(
            "b3",
            "ob3",
            "p2",
            "p2",
            "Pacified",
            "Creature — Human",
            annotations={"cant_block": True},
        )
    )
    opp_cost = state.add_card(_StubCard("b4", "ob4", "p2", "p2", "Taxed", "Creature — Wizard"))

    execute_team_pump_must_block_and_destroy_shrink_others_intent(
        sink, PredatoryRampageIntent(controller="p1", source_ref="src1", turn_sequence=2)
    )

    # Rulings 1 & 2: doesn't force attack; opponent chooses which attacker is blocked.
    assert predatory_rampage_forces_attack(sink, opp_untapped.ref) is False
    assert opponent_chooses_blocker_assignment() is True
    assert is_under_predatory_rampage_must_block(sink, "p1", 2) is False
    assert is_under_predatory_rampage_must_block(sink, "p2", 2) is True
    assert is_under_predatory_rampage_must_block(sink, "p3", 2) is True
    assert is_under_predatory_rampage_must_block(sink, "p2", 3) is False

    # Ruling 4: creature entering later under opponent's control MUST also block if able.
    opp_late = state.add_card(_StubCard("b5", "ob5", "p2", "p2", "Flash Wolf", "Creature — Wolf"))
    assert creature_must_block_this_turn(sink, opp_late.ref, 2, has_attackers=True) is True

    # Ruling 5: tapped, cant_block, cost-gated, or no attackers -> NOT forced to block.
    assert creature_must_block_this_turn(sink, opp_untapped.ref, 2, has_attackers=True) is True
    assert creature_must_block_this_turn(sink, opp_tapped.ref, 2, has_attackers=True) is False
    assert creature_must_block_this_turn(sink, opp_cant.ref, 2, has_attackers=True) is False
    assert (
        creature_must_block_this_turn(
            sink, opp_cost.ref, 2, has_attackers=True, blocking_cost_required=True
        )
        is False
    )
    assert creature_must_block_this_turn(sink, opp_untapped.ref, 2, has_attackers=False) is False

    # Validate opponent block assignment: both legal attackers allowed; missing required blocker fails.
    bad = validate_block_declaration(
        sink,
        "p2",
        {opp_untapped.ref: "atk1"},
        attacking_refs=("atk1", "atk2"),
        turn_sequence=2,
        blocking_cost_refs=(opp_cost.ref,),
    )
    assert bad["valid"] is False
    assert {v["blocker_ref"] for v in bad["violations"]} == {opp_late.ref}

    good = validate_block_declaration(
        sink,
        "p2",
        {opp_untapped.ref: "atk2", opp_late.ref: "atk1"},
        attacking_refs=("atk1", "atk2"),
        turn_sequence=2,
        blocking_cost_refs=(opp_cost.ref,),
    )
    assert good["valid"] is True
    assert set(good["required_blocker_refs"]) == {opp_untapped.ref, opp_late.ref}


# ---------------------------------------------------------------------------
# Public Execution tests (rulings 1-3)
# ---------------------------------------------------------------------------


def _case_test_public_execution_destroys_target_and_shrinks_only_locked_others() -> None:
    state = _StubState(("p1", "p2", "p3"), turn_sequence=5)
    sink = _StubSink(state)
    target = state.add_card(_StubCard("t1", "ot1", "p2", "p2", "Giant", "Creature — Giant"))
    other_a = state.add_card(_StubCard("a1", "oa1", "p2", "p2", "Elf A", "Creature — Elf"))
    other_b = state.add_card(_StubCard("a2", "oa2", "p2", "p2", "Elf B", "Creature — Elf"))
    third_creature = state.add_card(_StubCard("z1", "oz1", "p3", "p3", "Third", "Creature — Human"))

    handler = PublicExecutionChoiceHandler()
    item = _StubStackItem("s2", "src2", "p1", "Public Execution")
    bound = bind_team_pump_must_block_and_destroy_shrink_others_effect(
        sink, item, {"op": PUBLIC_EXECUTION_OP, "version": 1, "player": "$controller"}
    )
    assert bound is not None
    prep = handler.prepare(sink, item, bound)
    assert prep.request is not None
    with pytest.raises(SemanticChoiceError):
        handler.complete(sink, prep.request, prep.continuation_effect, {"target_ref": "illegal"})
    comp = handler.complete(sink, prep.request, prep.continuation_effect, {"target_ref": "t1"})
    assert len(comp.intents) == 1

    actor, details = execute_team_pump_must_block_and_destroy_shrink_others_intent(
        sink, comp.intents[0]
    )
    assert actor == "p1"
    assert details["fizzled"] is False
    assert details["destroyed"] is True
    assert target.zone == "graveyard"
    assert "ot1" in state.players["p2"].zones["graveyard"]
    assert public_execution_shrink_for_turn(sink, target, 5) == (0, 0)
    assert public_execution_shrink_for_turn(sink, other_a, 5) == (-2, 0)
    assert public_execution_shrink_for_turn(sink, other_b, 5) == (-2, 0)
    assert public_execution_shrink_for_turn(sink, third_creature, 5) == (0, 0)

    # Ruling 2 (2012-07-01): creature entering or gained control of later is unaffected.
    late = state.add_card(_StubCard("l1", "ol1", "p2", "p2", "Late", "Creature — Elf"))
    third_creature.controller = "p2"
    assert public_execution_shrink_for_turn(sink, late, 5) == (0, 0)
    assert public_execution_shrink_for_turn(sink, third_creature, 5) == (0, 0)
    assert len(state.players["p1"].stats[PUBLIC_EXECUTION_STATS_KEY]) == 1


def _case_test_public_execution_fizzles_on_illegal_target_with_no_shrink() -> None:
    state = _StubState(("p1", "p2"), turn_sequence=2)
    sink = _StubSink(state)
    target = state.add_card(
        _StubCard("t1", "ot1", "p2", "p2", "Hexproof", "Creature — Elf", keywords=("hexproof",))
    )
    other = state.add_card(_StubCard("a1", "oa1", "p2", "p2", "Ally", "Creature — Elf"))

    # Ruling 1 (2012-07-01): illegal target -> fizzles, NO creature gets -2/-0.
    _actor, details = execute_team_pump_must_block_and_destroy_shrink_others_intent(
        sink,
        PublicExecutionIntent(controller="p1", source_ref="src2", target_ref=target.ref, turn_sequence=2),
    )
    assert details["fizzled"] is True
    assert details["destroyed"] is False
    assert details["shrunk_refs"] == []
    assert target.zone == "battlefield"
    assert public_execution_shrink_for_turn(sink, other, 2) == (0, 0)


def _case_test_public_execution_indestructible_and_regeneration_still_shrink_others() -> None:
    state = _StubState(("p1", "p2"), turn_sequence=6)
    sink = _StubSink(state)
    indestr = state.add_card(
        _StubCard(
            "i1",
            "oi1",
            "p2",
            "p2",
            "God",
            "Creature — God",
            keywords=("indestructible",),
        )
    )
    regen = state.add_card(
        _StubCard(
            "r1",
            "or1",
            "p2",
            "p2",
            "Troll",
            "Creature — Troll",
            marked_damage=2,
            annotations={"regeneration_shield": 1},
        )
    )
    bystander = state.add_card(_StubCard("b1", "ob1", "p2", "p2", "Bear", "Creature — Bear"))

    # Ruling 3 (2013-07-01): indestructible target survives, others still get -2/-0.
    _a1, d1 = execute_team_pump_must_block_and_destroy_shrink_others_intent(
        sink, PublicExecutionIntent(controller="p1", source_ref="s1", target_ref=indestr.ref, turn_sequence=6)
    )
    assert d1["fizzled"] is False
    assert d1["destroyed"] is False
    assert d1["indestructible"] is True
    assert indestr.zone == "battlefield"
    assert public_execution_shrink_for_turn(sink, indestr, 6) == (0, 0)
    assert public_execution_shrink_for_turn(sink, bystander, 6) == (-2, 0)
    assert public_execution_shrink_for_turn(sink, regen, 6) == (-2, 0)

    # Ruling 3 (2013-07-01): regenerated target taps, clears damage, survives, others still get -2/-0.
    _a2, d2 = execute_team_pump_must_block_and_destroy_shrink_others_intent(
        sink, PublicExecutionIntent(controller="p1", source_ref="s2", target_ref=regen.ref, turn_sequence=6)
    )
    assert d2["fizzled"] is False
    assert d2["destroyed"] is False
    assert d2["regenerated"] is True
    assert regen.zone == "battlefield"
    assert regen.tapped is True
    assert regen.marked_damage == 0
    assert regen.annotations["regeneration_shield"] == 0
    assert public_execution_shrink_for_turn(sink, bystander, 6) == (-4, 0)
    assert public_execution_shrink_for_turn(sink, indestr, 6) == (-2, 0)


def _case_test_public_execution_replay_and_privacy_invariants() -> None:
    def _run_once() -> tuple[dict[str, Any], list[dict[str, Any]]]:
        state = _StubState(("p1", "p2"), turn_sequence=4)
        sink = _StubSink(state)
        state.add_card(_StubCard("t1", "ot1", "p2", "p2", "Target", "Creature — Ogre"))
        state.add_card(_StubCard("o1", "oo1", "p2", "p2", "Other", "Creature — Goblin"))
        state.add_card(_StubCard("h1", "oh1", "p2", "p2", "Secret", "Instant", zone="hand"))
        _actor, details = execute_team_pump_must_block_and_destroy_shrink_others_intent(
            sink, PublicExecutionIntent(controller="p1", source_ref="src", target_ref="t1", turn_sequence=4)
        )
        return details, state.events

    d1, e1 = _run_once()
    d2, e2 = _run_once()
    assert d1 == d2
    assert e1 == e2
    assert "Secret" not in str(d1)
    assert "oh1" not in str(d1)


class TestTeamPumpMustBlockAndDestroyShrinkOthersTests(unittest.TestCase):
    def test_team_pump_must_block_and_execution_wire_specs_and_registry(self) -> None:
        _case_test_team_pump_must_block_and_execution_wire_specs_and_registry()
    def test_predatory_rampage_locks_team_pump_and_ignores_later_creatures(self) -> None:
        _case_test_predatory_rampage_locks_team_pump_and_ignores_later_creatures()
    def test_predatory_rampage_must_block_dynamic_and_blocking_ability_exceptions(self) -> None:
        _case_test_predatory_rampage_must_block_dynamic_and_blocking_ability_exceptions()
    def test_public_execution_destroys_target_and_shrinks_only_locked_others(self) -> None:
        _case_test_public_execution_destroys_target_and_shrinks_only_locked_others()
    def test_public_execution_fizzles_on_illegal_target_with_no_shrink(self) -> None:
        _case_test_public_execution_fizzles_on_illegal_target_with_no_shrink()
    def test_public_execution_indestructible_and_regeneration_still_shrink_others(self) -> None:
        _case_test_public_execution_indestructible_and_regeneration_still_shrink_others()
    def test_public_execution_replay_and_privacy_invariants(self) -> None:
        _case_test_public_execution_replay_and_privacy_invariants()
