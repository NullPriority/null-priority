"""Unit tests for Galvanoth (upkeep look at top library card and optional free
instant/sorcery cast) and Izzet Guildmage (copy target instant/sorcery spell
you control with mana value 2 or less, optional new targets).
"""
from __future__ import annotations

import unittest

from dataclasses import dataclass, field
from typing import Any

import pytest

from quorune.characteristic_evaluation import type_parts
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.upkeep_top_spell_cast_and_guildmage_spell_copy import (
    GalvanothUpkeepTopSpellChoiceHandler,
    IzzetGuildmageCopySpellChoiceHandler,
    UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_CHOICE_HANDLERS,
    register_upkeep_top_spell_cast_and_guildmage_spell_copy_choices,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.upkeep_top_spell_cast_and_guildmage_spell_copy import (
    GALVANOTH_CAPABILITY,
    GALVANOTH_OP,
    GALVANOTH_STATS_KEY,
    GalvanothUpkeepTopSpellIntent,
    IZZET_GUILDMAGE_CAPABILITY,
    IZZET_GUILDMAGE_OP,
    IZZET_GUILDMAGE_STATS_KEY,
    IzzetGuildmageCopySpellIntent,
    UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_INTENT_TYPES,
    UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_OPS,
    bind_upkeep_top_spell_cast_and_guildmage_spell_copy_effect,
    execute_upkeep_top_spell_cast_and_guildmage_spell_copy_intent,
    spell_mana_value,
)


@dataclass
class _StubCard:
    object_id: str
    ref: str
    owner: str
    controller: str
    printed_name: str
    type_line: str
    mana_cost: str = ""
    oracle_text: str = ""
    zone: str = "library"
    phased_out: bool = False
    tapped: bool = False
    marked_damage: int = 0
    entered_battlefield_turn_sequence: int = 0
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubStackItem:
    stack_id: str
    ref: str
    kind: str
    controller: str
    label: str
    card_object_id: str | None = None
    source_object_id: str | None = None
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: Any = None


@dataclass
class _StubPlayer:
    seat: str
    life: int = 20
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {"hand": [], "graveyard": [], "exile": [], "library": []}
    )
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubState:
    players: dict[str, _StubPlayer]
    cards: dict[str, _StubCard]
    stack: list[_StubStackItem] = field(default_factory=list)
    annotations: list[dict[str, Any]] = field(default_factory=list)
    next_stack_id: int = 1


class _StubHost:
    def __init__(self, state: _StubState) -> None:
        self.state = state
        self.logs: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logs.append((actor, code, summary, details))

    def _effective_card_data(self, card: _StubCard) -> dict[str, Any]:
        return {
            "name": card.printed_name,
            "type_line": card.type_line,
            "mana_cost": card.mana_cost,
            "oracle_text": card.oracle_text,
        }

    def _type_parts(self, type_line: str) -> tuple[Any, Any, Any]:
        return type_parts(type_line)


def _make_host(seats: tuple[str, ...] = ("p1", "p2")) -> _StubHost:
    return _StubHost(
        _StubState(
            players={seat: _StubPlayer(seat=seat) for seat in seats},
            cards={},
            stack=[],
        )
    )


def _add_to_library_top(host: _StubHost, seat: str, card: _StubCard) -> None:
    card.zone = "library"
    card.owner = seat
    card.controller = seat
    host.state.cards[card.object_id] = card
    host.state.players[seat].zones["library"].append(card.object_id)


def _case_test_upkeep_top_spell_and_guildmage_registry_and_exports() -> None:
    registry = SemanticChoiceRegistry(())
    register_upkeep_top_spell_cast_and_guildmage_spell_copy_choices(registry)
    assert registry.handler_for_operation(GALVANOTH_OP).capability == GALVANOTH_CAPABILITY
    assert registry.handler_for_operation(IZZET_GUILDMAGE_OP).capability == IZZET_GUILDMAGE_CAPABILITY
    assert len(UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_CHOICE_HANDLERS) == 2
    assert UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_OPS == frozenset(
        {GALVANOTH_OP, IZZET_GUILDMAGE_OP}
    )
    assert len(UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_INTENT_TYPES) == 2


def _case_test_galvanoth_casts_top_instant_without_paying_mana_cost() -> None:
    host = _make_host()
    bolt = _StubCard(
        object_id="obj_bolt",
        ref="card:bolt",
        owner="p1",
        controller="p1",
        printed_name="Lightning Bolt",
        type_line="Instant",
        mana_cost="{R}",
    )
    _add_to_library_top(host, "p1", bolt)
    source = _StubStackItem("s1", "stack:s1", "ability", "p1", "Galvanoth")
    handler = GalvanothUpkeepTopSpellChoiceHandler()

    bound = bind_upkeep_top_spell_cast_and_guildmage_spell_copy_effect(
        host, source, {"op": GALVANOTH_OP}
    )
    assert bound is not None
    prep_look = handler.prepare(host, source, bound)
    assert prep_look.request is not None
    comp_look = handler.complete(host, prep_look.request, prep_look.continuation_effect, {"look": "yes"})
    assert comp_look.prepend_effects

    prep_cast = handler.prepare(host, source, comp_look.prepend_effects[0])
    assert prep_cast.request is not None
    assert "top_card_ref" not in prep_cast.request.public_context
    comp_cast = handler.complete(
        host,
        prep_cast.request,
        prep_cast.continuation_effect,
        {"cast": "yes", "targets": ["p2"]},
    )
    actor, details = execute_upkeep_top_spell_cast_and_guildmage_spell_copy_intent(
        host, comp_cast.intents[0]
    )
    assert actor == "p1"
    assert details["cast_spell"] is True
    assert details["revealed"] is True
    assert host.state.players["p1"].zones["library"] == []
    assert len(host.state.stack) == 1
    assert host.state.stack[0].context["cast_without_paying_mana_cost"] is True
    assert host.state.players["p1"].stats[GALVANOTH_STATS_KEY][-1]["cast_spell"] is True


def _case_test_galvanoth_non_instant_stays_on_top_unrevealed() -> None:
    host = _make_host()
    bear = _StubCard(
        object_id="obj_bear",
        ref="card:bear",
        owner="p1",
        controller="p1",
        printed_name="Grizzly Bears",
        type_line="Creature — Bear",
        mana_cost="{1}{G}",
    )
    _add_to_library_top(host, "p1", bear)
    source = _StubStackItem("s1", "stack:s1", "ability", "p1", "Galvanoth")
    handler = GalvanothUpkeepTopSpellChoiceHandler()

    prep_look = handler.prepare(host, source, {"op": GALVANOTH_OP, "controller": "p1"})
    comp_look = handler.complete(host, prep_look.request, prep_look.continuation_effect, {"look": "yes"})
    assert comp_look.intents
    _actor, details = execute_upkeep_top_spell_cast_and_guildmage_spell_copy_intent(
        host, comp_look.intents[0]
    )
    assert details["looked"] is True
    assert details["cast_spell"] is False
    assert details["revealed"] is False
    assert details["reason"] == "not_instant_or_sorcery"
    assert host.state.players["p1"].zones["library"] == ["obj_bear"]
    assert host.state.stack == []


def _case_test_galvanoth_x_spell_must_choose_zero_and_mandatory_cost_required() -> None:
    host = _make_host()
    fireball = _StubCard(
        object_id="obj_fb",
        ref="card:fb",
        owner="p1",
        controller="p1",
        printed_name="Fireball",
        type_line="Sorcery",
        mana_cost="{X}{R}",
    )
    _add_to_library_top(host, "p1", fireball)
    handler = GalvanothUpkeepTopSpellChoiceHandler()
    source = _StubStackItem("s1", "stack:s1", "ability", "p1", "Galvanoth")
    prep = handler.prepare(host, source, {"op": GALVANOTH_OP, "controller": "p1", "looked": True})
    with pytest.raises(SemanticChoiceError, match="X must be 0"):
        handler.complete(host, prep.request, prep.continuation_effect, {"cast": "yes", "x_value": 3})

    rebirth = _StubCard(
        object_id="obj_reb",
        ref="card:reb",
        owner="p1",
        controller="p1",
        printed_name="Kuldotha Rebirth",
        type_line="Sorcery",
        mana_cost="{R}",
        oracle_text="As an additional cost to cast this spell, sacrifice an artifact.",
    )
    host.state.players["p1"].zones["library"].clear()
    _add_to_library_top(host, "p1", rebirth)
    prep_reb = handler.prepare(host, source, {"op": GALVANOTH_OP, "controller": "p1", "looked": True})
    with pytest.raises(SemanticChoiceError, match="mandatory additional cost"):
        handler.complete(host, prep_reb.request, prep_reb.continuation_effect, {"cast": "yes"})
    comp_ok = handler.complete(
        host,
        prep_reb.request,
        prep_reb.continuation_effect,
        {"cast": "yes", "additional_costs_paid": ["sacrifice an artifact"]},
    )
    _actor, details = execute_upkeep_top_spell_cast_and_guildmage_spell_copy_intent(
        host, comp_ok.intents[0]
    )
    assert details["cast_spell"] is True
    assert host.state.stack[-1].context["additional_costs_paid"] == ["sacrifice an artifact"]


def _case_test_galvanoth_optional_additional_cost_allowed_and_empty_library_autocontinues() -> None:
    host = _make_host()
    handler = GalvanothUpkeepTopSpellChoiceHandler()
    source = _StubStackItem("s1", "stack:s1", "ability", "p1", "Galvanoth")
    prep_empty = handler.prepare(host, source, {"op": GALVANOTH_OP, "controller": "p1"})
    assert prep_empty.auto_continue is not None
    assert prep_empty.request is None

    kicker_spell = _StubCard(
        object_id="obj_kick",
        ref="card:kick",
        owner="p1",
        controller="p1",
        printed_name="Burst Lightning",
        type_line="Instant",
        mana_cost="{R}",
        oracle_text="Kicker {4}\nBurst Lightning deals 2 damage to any target.",
    )
    _add_to_library_top(host, "p1", kicker_spell)
    intent = GalvanothUpkeepTopSpellIntent(
        controller="p1",
        source_ref="stack:s1",
        looked=True,
        top_card_ref="card:kick",
        cast_spell=True,
        targets=("p2",),
        additional_costs_paid=("kicker",),
    )
    _actor, details = execute_upkeep_top_spell_cast_and_guildmage_spell_copy_intent(host, intent)
    assert details["cast_spell"] is True
    assert host.state.stack[-1].context["additional_costs_paid"] == ["kicker"]


def _case_test_galvanoth_declining_look_or_cast_preserves_top_card_and_privacy() -> None:
    host = _make_host()
    bolt = _StubCard(
        object_id="obj_bolt",
        ref="card:bolt",
        owner="p1",
        controller="p1",
        printed_name="Lightning Bolt",
        type_line="Instant",
        mana_cost="{R}",
    )
    _add_to_library_top(host, "p1", bolt)
    source = _StubStackItem("s1", "stack:s1", "ability", "p1", "Galvanoth")
    handler = GalvanothUpkeepTopSpellChoiceHandler()

    prep_look = handler.prepare(host, source, {"op": GALVANOTH_OP, "controller": "p1"})
    assert "top_card_ref" not in prep_look.request.public_context
    comp_no_look = handler.complete(host, prep_look.request, prep_look.continuation_effect, {"look": "no"})
    _actor, d1 = execute_upkeep_top_spell_cast_and_guildmage_spell_copy_intent(
        host, comp_no_look.intents[0]
    )
    assert d1["reason"] == "declined_to_look"
    assert host.state.players["p1"].zones["library"] == ["obj_bolt"]

    prep_cast = handler.prepare(host, source, {"op": GALVANOTH_OP, "controller": "p1", "looked": True})
    comp_no_cast = handler.complete(host, prep_cast.request, prep_cast.continuation_effect, {"cast": "no"})
    _actor, d2 = execute_upkeep_top_spell_cast_and_guildmage_spell_copy_intent(
        host, comp_no_cast.intents[0]
    )
    assert d2["reason"] == "declined_to_cast"
    assert d2["revealed"] is False
    assert host.state.players["p1"].zones["library"] == ["obj_bolt"]


def _case_test_guildmage_copies_instant_and_preserves_modes_divisions_and_paid_costs() -> None:
    host = _make_host()
    bolt = _StubStackItem(
        stack_id="sp1",
        ref="stack:sp1",
        kind="spell",
        controller="p1",
        label="Forked Bolt",
        targets=("creature_a", "creature_b"),
        context={
            "type_line": "Instant",
            "mana_cost": "{R}",
            "mana_value": 1,
            "modes": ["mode_one"],
            "damage_division": {"creature_a": 1, "creature_b": 1},
            "additional_costs_paid": ["kicker"],
            "resolution_choice": "should_not_copy",
        },
    )
    host.state.stack.append(bolt)
    handler = IzzetGuildmageCopySpellChoiceHandler()
    ability = _StubStackItem("ab1", "stack:ab1", "ability", "p1", "Izzet Guildmage")
    prep = handler.prepare(
        host,
        ability,
        {
            "op": IZZET_GUILDMAGE_OP,
            "controller": "p1",
            "required_spell_type": "instant",
            "max_mana_value": 2,
            "legal_new_targets": ["creature_c", "creature_d"],
        },
    )
    assert prep.request is not None
    comp1 = handler.complete(host, prep.request, prep.continuation_effect, {"target_stack_ref": "stack:sp1"})
    prep2 = handler.prepare(host, ability, comp1.prepend_effects[0])
    comp2 = handler.complete(
        host,
        prep2.request,
        prep2.continuation_effect,
        {"new_targets": ["creature_c", "creature_b"]},
    )
    actor, details = execute_upkeep_top_spell_cast_and_guildmage_spell_copy_intent(
        host, comp2.intents[0]
    )
    assert actor == "p1"
    assert details["copied"] is True
    assert len(host.state.stack) == 2
    copy_item = host.state.stack[-1]
    assert copy_item.controller == "p1"
    assert copy_item.targets == ("creature_c", "creature_b")
    assert copy_item.context["is_copy"] is True
    assert copy_item.context["was_cast"] is False
    assert copy_item.context["modes"] == ["mode_one"]
    assert copy_item.context["damage_division"] == {"creature_a": 1, "creature_b": 1}
    assert copy_item.context["additional_costs_paid"] == ["kicker"]
    assert "resolution_choice" not in copy_item.context
    assert copy_item.context["resolution_choices_pending"] is True
    assert host.state.players["p1"].stats[IZZET_GUILDMAGE_STATS_KEY][-1]["copied"] is True


def _case_test_guildmage_respects_x_mana_value_type_and_controller_restrictions() -> None:
    host = _make_host(("p1", "p2"))
    x_legal = _StubStackItem(
        stack_id="sp_x1",
        ref="stack:sp_x1",
        kind="spell",
        controller="p1",
        label="Blaze X=1",
        context={"type_line": "Sorcery", "mana_cost": "{X}{R}", "x_value": 1},
    )
    x_too_big = _StubStackItem(
        stack_id="sp_x2",
        ref="stack:sp_x2",
        kind="spell",
        controller="p1",
        label="Blaze X=2",
        context={"type_line": "Sorcery", "mana_cost": "{X}{R}", "x_value": 2},
    )
    opp_sorcery = _StubStackItem(
        stack_id="sp_opp",
        ref="stack:sp_opp",
        kind="spell",
        controller="p2",
        label="Opp Sorcery",
        context={"type_line": "Sorcery", "mana_cost": "{R}"},
    )
    p1_instant = _StubStackItem(
        stack_id="sp_inst",
        ref="stack:sp_inst",
        kind="spell",
        controller="p1",
        label="Instant",
        context={"type_line": "Instant", "mana_cost": "{U}"},
    )
    host.state.stack.extend([x_legal, x_too_big, opp_sorcery, p1_instant])
    assert spell_mana_value(host, x_legal) == 2
    assert spell_mana_value(host, x_too_big) == 3

    handler = IzzetGuildmageCopySpellChoiceHandler()
    ability = _StubStackItem("ab1", "stack:ab1", "ability", "p1", "Izzet Guildmage")
    prep = handler.prepare(
        host,
        ability,
        {"op": IZZET_GUILDMAGE_OP, "controller": "p1", "required_spell_type": "sorcery", "max_mana_value": 2},
    )
    assert prep.request is not None
    assert prep.request.choice.legal_refs == ("stack:sp_x1",)
    with pytest.raises(SemanticChoiceError, match="illegal copy target"):
        handler.complete(host, prep.request, prep.continuation_effect, {"target_stack_ref": "stack:sp_x2"})
    with pytest.raises(SemanticChoiceError, match="illegal copy target"):
        handler.complete(host, prep.request, prep.continuation_effect, {"target_stack_ref": "stack:sp_opp"})
    with pytest.raises(SemanticChoiceError, match="illegal copy target"):
        handler.complete(host, prep.request, prep.continuation_effect, {"target_stack_ref": "stack:sp_inst"})


def _case_test_guildmage_targetless_spell_and_illegal_target_keep_and_fizzle() -> None:
    host = _make_host()
    targetless = _StubStackItem(
        stack_id="sp_opt",
        ref="stack:sp_opt",
        kind="spell",
        controller="p1",
        label="Opt",
        targets=(),
        context={"type_line": "Instant", "mana_cost": "{U}"},
    )
    host.state.stack.append(targetless)
    handler = IzzetGuildmageCopySpellChoiceHandler()
    ability = _StubStackItem("ab1", "stack:ab1", "ability", "p1", "Izzet Guildmage")
    prep = handler.prepare(
        host,
        ability,
        {
            "op": IZZET_GUILDMAGE_OP,
            "controller": "p1",
            "required_spell_type": "instant",
            "target_stack_ref": "stack:sp_opt",
        },
    )
    assert prep.auto_continue is not None
    comp = handler.complete(host, prep.request, prep.continuation_effect, None)
    _actor, details = execute_upkeep_top_spell_cast_and_guildmage_spell_copy_intent(
        host, comp.intents[0]
    )
    assert details["copied"] is True
    assert details["targets"] == []

    # Illegal unchanged target is allowed; illegal new target is rejected.
    targeted = _StubStackItem(
        stack_id="sp_t",
        ref="stack:sp_t",
        kind="spell",
        controller="p1",
        label="Shock",
        targets=("dead_creature",),
        context={"type_line": "Instant", "mana_cost": "{R}"},
    )
    host.state.stack.append(targeted)
    prep_t = handler.prepare(
        host,
        ability,
        {
            "op": IZZET_GUILDMAGE_OP,
            "controller": "p1",
            "required_spell_type": "instant",
            "target_stack_ref": "stack:sp_t",
            "legal_new_targets": ["live_creature"],
        },
    )
    comp_keep = handler.complete(
        host,
        prep_t.request,
        prep_t.continuation_effect,
        {"new_targets": ["dead_creature"]},
    )
    assert comp_keep.intents[0].new_targets == ("dead_creature",)
    with pytest.raises(SemanticChoiceError, match="illegal new target"):
        handler.complete(
            host,
            prep_t.request,
            prep_t.continuation_effect,
            {"new_targets": ["hexproof_creature"]},
        )

    # Fizzle if target left stack before resolution.
    fizzle_intent = IzzetGuildmageCopySpellIntent(
        controller="p1",
        source_ref="stack:ab1",
        required_spell_type="instant",
        target_stack_ref="stack:gone",
        had_target=True,
    )
    _actor, f_details = execute_upkeep_top_spell_cast_and_guildmage_spell_copy_intent(
        host, fizzle_intent
    )
    assert f_details["copied"] is False
    assert f_details["reason"] == "fizzled_target_left_stack"


def _case_test_guildmage_wrong_intent_type_and_galvanoth_bad_x_execution() -> None:
    host = _make_host()
    with pytest.raises(TypeError, match="Unsupported upkeep_top_spell_cast_and_guildmage_spell_copy intent"):
        execute_upkeep_top_spell_cast_and_guildmage_spell_copy_intent(host, object())

    fb = _StubCard(
        object_id="obj_fb",
        ref="card:fb",
        owner="p1",
        controller="p1",
        printed_name="Fireball",
        type_line="Sorcery",
        mana_cost="{X}{R}",
    )
    _add_to_library_top(host, "p1", fb)
    bad_intent = GalvanothUpkeepTopSpellIntent(
        controller="p1",
        source_ref="stack:s1",
        looked=True,
        top_card_ref="card:fb",
        cast_spell=True,
        x_value=2,
    )
    with pytest.raises(SemanticNodeError, match="X must be 0"):
        execute_upkeep_top_spell_cast_and_guildmage_spell_copy_intent(host, bad_intent)


class TestUpkeepTopSpellCastAndGuildmageSpellCopyTests(unittest.TestCase):
    def test_upkeep_top_spell_and_guildmage_registry_and_exports(self) -> None:
        _case_test_upkeep_top_spell_and_guildmage_registry_and_exports()
    def test_galvanoth_casts_top_instant_without_paying_mana_cost(self) -> None:
        _case_test_galvanoth_casts_top_instant_without_paying_mana_cost()
    def test_galvanoth_non_instant_stays_on_top_unrevealed(self) -> None:
        _case_test_galvanoth_non_instant_stays_on_top_unrevealed()
    def test_galvanoth_x_spell_must_choose_zero_and_mandatory_cost_required(self) -> None:
        _case_test_galvanoth_x_spell_must_choose_zero_and_mandatory_cost_required()
    def test_galvanoth_optional_additional_cost_allowed_and_empty_library_autocontinues(self) -> None:
        _case_test_galvanoth_optional_additional_cost_allowed_and_empty_library_autocontinues()
    def test_galvanoth_declining_look_or_cast_preserves_top_card_and_privacy(self) -> None:
        _case_test_galvanoth_declining_look_or_cast_preserves_top_card_and_privacy()
    def test_guildmage_copies_instant_and_preserves_modes_divisions_and_paid_costs(self) -> None:
        _case_test_guildmage_copies_instant_and_preserves_modes_divisions_and_paid_costs()
    def test_guildmage_respects_x_mana_value_type_and_controller_restrictions(self) -> None:
        _case_test_guildmage_respects_x_mana_value_type_and_controller_restrictions()
    def test_guildmage_targetless_spell_and_illegal_target_keep_and_fizzle(self) -> None:
        _case_test_guildmage_targetless_spell_and_illegal_target_keep_and_fizzle()
    def test_guildmage_wrong_intent_type_and_galvanoth_bad_x_execution(self) -> None:
        _case_test_guildmage_wrong_intent_type_and_galvanoth_bad_x_execution()
