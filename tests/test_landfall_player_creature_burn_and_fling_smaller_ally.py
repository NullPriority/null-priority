"""Focused tests for Searing Blaze and Stone Giant semantic runtime, choice
handlers, and wire specifications.
"""
from __future__ import annotations

import unittest

from dataclasses import dataclass, field
from typing import Any

import pytest

from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.semantic_choices.landfall_player_creature_burn_and_fling_smaller_ally import (
    LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_CHOICE_HANDLERS,
    SearingBlazeChoiceHandler,
    StoneGiantChoiceHandler,
    StoneGiantDelayedDestroyChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.landfall_player_creature_burn_and_fling_smaller_ally import (
    SEARING_BLAZE_NAME,
    SEARING_BLAZE_OP,
    SEARING_BLAZE_STATS_KEY,
    STONE_GIANT_DELAYED_OP,
    STONE_GIANT_NAME,
    STONE_GIANT_OP,
    STONE_GIANT_STATS_KEY,
    SearingBlazeIntent,
    StoneGiantDelayedDestroyIntent,
    StoneGiantIntent,
    bind_landfall_player_creature_burn_and_fling_smaller_ally_effect,
    can_cast_searing_blaze,
    execute_landfall_player_creature_burn_and_fling_smaller_ally_intent,
    legal_creature_targets_for_primary,
    legal_stone_giant_targets,
    player_had_land_enter_this_turn,
    record_land_entered_this_turn,
    resolve_pending_stone_giant_delayed_destroys,
    stone_giant_flying_evasion_applies,
    stone_giant_target_has_flying_this_turn,
)


@dataclass
class _StubRecord:
    name: str
    type_line: str
    power: str | None = None
    toughness: str | None = None
    keywords: tuple[str, ...] = ()


@dataclass
class _StubCard:
    object_id: str
    ref: str
    printed_name: str
    owner: str
    controller: str
    zone: str = "battlefield"
    tapped: bool = False
    phased_out: bool = False
    marked_damage: int = 0
    counters: dict[str, int] = field(default_factory=dict)
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubPlayer:
    seat: str
    life: int = 20
    eliminated: bool = False
    lost: bool = False
    stats: dict[str, Any] = field(default_factory=dict)
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "hand": [],
            "graveyard": [],
            "exile": [],
            "library": [],
        }
    )


@dataclass
class _StubState:
    players: dict[str, _StubPlayer]
    cards: dict[str, _StubCard]
    turn_sequence: int = 1
    phase: str = "main1"
    step: str = "main1"
    annotations: list[dict[str, Any]] = field(default_factory=list)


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
    mana_spent_counts: Any = None


class _StubCardDb:
    def __init__(self, records: dict[str, _StubRecord]) -> None:
        self._records = records

    def lookup(self, name: str) -> _StubRecord | None:
        return self._records.get(name)


class _StubHost:
    def __init__(self, state: _StubState, records: dict[str, _StubRecord]) -> None:
        self.state = state
        self._records = records
        self.card_db = _StubCardDb(records)
        self.logs: list[dict[str, Any]] = []

    def _effective_card_data(self, card: _StubCard) -> dict[str, Any]:
        rec = self._records.get(card.printed_name)
        if rec is None:
            return {"name": card.printed_name, "type_line": card.annotations.get("type_line", "")}
        return {
            "name": rec.name,
            "type_line": rec.type_line,
            "power": rec.power,
            "toughness": rec.toughness,
            "keywords": rec.keywords,
        }

    def card_record(self, card: _StubCard) -> _StubRecord | None:
        return self._records.get(card.printed_name)

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logs.append(
            {"actor": actor, "code": code, "summary": summary, "details": dict(details)}
        )


def _base_records() -> dict[str, _StubRecord]:
    return {
        "Searing Blaze": _StubRecord("Searing Blaze", "Instant"),
        "Stone Giant": _StubRecord("Stone Giant", "Creature — Giant", "3", "4"),
        "Goblin": _StubRecord("Goblin", "Creature — Goblin", "1", "1"),
        "Hill Giant": _StubRecord("Hill Giant", "Creature — Giant", "3", "3"),
        "Bear": _StubRecord("Bear", "Creature — Bear", "2", "2"),
        "Wall": _StubRecord("Wall", "Creature — Wall", "0", "4"),
        "Jace": _StubRecord("Jace", "Legendary Planeswalker — Jace"),
        "Mountain": _StubRecord("Mountain", "Basic Land — Mountain"),
    }


def _make_host(
    *,
    seats: tuple[str, ...] = ("p1", "p2"),
    cards: list[_StubCard] | None = None,
    turn_sequence: int = 1,
    step: str = "main1",
) -> _StubHost:
    players = {seat: _StubPlayer(seat=seat) for seat in seats}
    card_map = {c.object_id: c for c in (cards or [])}
    return _StubHost(
        _StubState(players=players, cards=card_map, turn_sequence=turn_sequence, step=step),
        _base_records(),
    )


def _case_test_landfall_burn_and_fling_smaller_ally_wire_specs_and_registry() -> None:
    handlers = load_p2_wire_spec_handlers()
    face_names = {face for h in handlers for face in h.face_names}
    assert SEARING_BLAZE_NAME in face_names
    assert STONE_GIANT_NAME in face_names

    reg = SemanticChoiceRegistry(())
    for handler in LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_CHOICE_HANDLERS:
        reg.register(handler)

    assert isinstance(reg.handler_for_operation(SEARING_BLAZE_OP), SearingBlazeChoiceHandler)
    assert isinstance(reg.handler_for_operation(STONE_GIANT_OP), StoneGiantChoiceHandler)
    assert isinstance(
        reg.handler_for_operation(STONE_GIANT_DELAYED_OP),
        StoneGiantDelayedDestroyChoiceHandler,
    )


def _case_test_searing_blaze_base_damage_and_landfall_replacement_at_resolution() -> None:
    bear = _StubCard("c1", "obj:c1", "Bear", "p2", "p2")
    host = _make_host(cards=[bear])

    # No land entered this turn: deals 1 to player and 1 to creature.
    res_base = execute_landfall_player_creature_burn_and_fling_smaller_ally_intent(
        host,
        SearingBlazeIntent(
            controller="p1",
            source_ref="stack:1",
            primary_target_ref="p2",
            primary_target_kind="player",
            primary_controller_seat="p2",
            creature_target_ref="obj:c1",
        ),
    )
    assert res_base is not None
    assert res_base["landfall"] is False
    assert res_base["damage_amount"] == 1
    assert host.state.players["p2"].life == 19
    assert bear.marked_damage == 1

    # Land entered earlier this turn and left the battlefield: still counts (ruling 2024-11-08).
    mountain = _StubCard("m1", "obj:m1", "Mountain", "p1", "p1", zone="graveyard")
    host.state.cards["m1"] = mountain
    record_land_entered_this_turn(host, "p1", land_ref="obj:m1")
    # Second land provides no additional benefit.
    record_land_entered_this_turn(host, "p1", land_ref="obj:m2")
    assert player_had_land_enter_this_turn(host, "p1") is True

    res_lf = execute_landfall_player_creature_burn_and_fling_smaller_ally_intent(
        host,
        SearingBlazeIntent(
            controller="p1",
            source_ref="stack:2",
            primary_target_ref="p2",
            primary_target_kind="player",
            primary_controller_seat="p2",
            creature_target_ref="obj:c1",
        ),
    )
    assert res_lf is not None
    assert res_lf["landfall"] is True
    assert res_lf["damage_amount"] == 3
    assert host.state.players["p2"].life == 16  # 19 - 3, NOT 19 - 4
    assert bear.marked_damage == 4  # 1 + 3


def _case_test_searing_blaze_planeswalker_and_partial_illegal_target_resolution() -> None:
    pw = _StubCard("pw1", "obj:pw1", "Jace", "p2", "p2", counters={"loyalty": 4})
    goblin = _StubCard("g1", "obj:g1", "Goblin", "p2", "p2")
    host = _make_host(seats=("p1", "p2", "p3"), cards=[pw, goblin])
    record_land_entered_this_turn(host, "p1")

    # Creature becomes illegal (leaves battlefield): planeswalker still takes 3 damage.
    goblin.zone = "graveyard"
    res = execute_landfall_player_creature_burn_and_fling_smaller_ally_intent(
        host,
        SearingBlazeIntent(
            controller="p1",
            source_ref="stack:pw",
            primary_target_ref="obj:pw1",
            primary_target_kind="planeswalker",
            primary_controller_seat="p2",
            creature_target_ref="obj:g1",
        ),
    )
    assert res is not None
    assert res["fizzled"] is False
    assert res["primary_legal"] is True
    assert res["creature_legal"] is False
    assert res["primary_damage_dealt"] == 3
    assert pw.counters["loyalty"] == 1

    # Player becomes illegal (hexproof), creature is still legal: creature still takes 3.
    goblin.zone = "battlefield"
    goblin.marked_damage = 0
    host.state.players["p2"].stats["hexproof"] = True
    res2 = execute_landfall_player_creature_burn_and_fling_smaller_ally_intent(
        host,
        SearingBlazeIntent(
            controller="p1",
            source_ref="stack:pl",
            primary_target_ref="p2",
            primary_target_kind="player",
            primary_controller_seat="p2",
            creature_target_ref="obj:g1",
        ),
    )
    assert res2 is not None
    assert res2["fizzled"] is False
    assert res2["primary_legal"] is False
    assert res2["creature_legal"] is True
    assert res2["creature_damage_dealt"] == 3
    assert host.state.players["p2"].life == 20
    assert goblin.marked_damage == 3


def _case_test_searing_blaze_requires_two_targets_and_rejects_illegal_choices() -> None:
    empty_host = _make_host(cards=[])
    assert can_cast_searing_blaze(empty_host, "p1") is False

    seat_two_bear = _StubCard("c2", "obj:c2", "Bear", "p2", "p2")
    seat_three_goblin = _StubCard("c3", "obj:c3", "Goblin", "p3", "p3")
    host = _make_host(seats=("p1", "p2", "p3"), cards=[seat_two_bear, seat_three_goblin])
    assert can_cast_searing_blaze(host, "p1") is True
    assert legal_creature_targets_for_primary(host, "p1", "p2") == ("obj:c2",)

    handler = SearingBlazeChoiceHandler()
    item = _StubStackItem("s1", "stack:s1", "p1", SEARING_BLAZE_NAME)
    prep = handler.prepare(host, item, {"op": SEARING_BLAZE_OP, "controller": "p1", "source_ref": "stack:s1"})
    assert prep.request is not None
    comp = handler.complete(host, prep.request, prep.continuation_effect, {"primary_target_ref": "p2"})
    assert len(comp.prepend_effects) == 1

    prep2 = handler.prepare(host, item, dict(comp.prepend_effects[0]))
    assert prep2.request is not None
    with pytest.raises(SemanticChoiceError):
        handler.complete(host, prep2.request, prep2.continuation_effect, {"creature_target_ref": "obj:c3"})

    comp2 = handler.complete(host, prep2.request, prep2.continuation_effect, {"creature_target_ref": "obj:c2"})
    assert len(comp2.intents) == 1
    assert isinstance(comp2.intents[0], SearingBlazeIntent)
    assert comp2.intents[0].creature_target_ref == "obj:c2"


def _case_test_searing_blaze_all_targets_illegal_fizzles_and_replay_privacy() -> None:
    bear = _StubCard("c1", "obj:c1", "Bear", "p2", "p2")
    host = _make_host(cards=[bear])
    host.state.players["p2"].stats["hexproof"] = True
    bear.zone = "graveyard"

    res = execute_landfall_player_creature_burn_and_fling_smaller_ally_intent(
        host,
        SearingBlazeIntent(
            controller="p1",
            source_ref="stack:fizzle",
            primary_target_ref="p2",
            primary_target_kind="player",
            primary_controller_seat="p2",
            creature_target_ref="obj:c1",
        ),
    )
    assert res is not None
    assert res["fizzled"] is True
    assert res["reason"] == "all_targets_illegal"
    assert len(host.state.players["p1"].stats[SEARING_BLAZE_STATS_KEY]) == 1

    # Binding preserves stack item targets.
    item = _StubStackItem("s9", "stack:s9", "p1", SEARING_BLAZE_NAME, targets=("p2", "obj:c1"))
    bound = bind_landfall_player_creature_burn_and_fling_smaller_ally_effect(
        host, item, {"op": SEARING_BLAZE_OP}
    )
    assert bound is not None
    assert bound["primary_target_ref"] == "p2"
    assert bound["creature_target_ref"] == "obj:c1"


def _case_test_stone_giant_targeting_and_self_target_when_pumped() -> None:
    giant = _StubCard("sg", "obj:sg", "Stone Giant", "p1", "p1")
    goblin = _StubCard("g1", "obj:g1", "Goblin", "p1", "p1")
    bear = _StubCard("b1", "obj:b1", "Bear", "p1", "p1")
    hill = _StubCard("h1", "obj:h1", "Hill Giant", "p1", "p1")
    opp_goblin = _StubCard("og", "obj:og", "Goblin", "p2", "p2")
    host = _make_host(cards=[giant, goblin, bear, hill, opp_goblin])

    # Base Stone Giant is 3/4: can target Goblin (1/1) and Bear (2/2), NOT Hill Giant (3/3), NOT self, NOT opponent's Goblin.
    legal = legal_stone_giant_targets(host, "p1", "obj:sg")
    assert set(legal) == {"obj:g1", "obj:b1"}

    # Ruling 2008-08-01: pump power above toughness (+2/+0 -> 5/4) -> can target itself!
    giant.annotations["temp_power_mod"] = 2
    legal_pumped = legal_stone_giant_targets(host, "p1", "obj:sg")
    assert "obj:sg" in legal_pumped
    assert "obj:h1" in legal_pumped


def _case_test_stone_giant_flying_evasion_and_end_step_delayed_destroy_rulings() -> None:
    giant = _StubCard("sg", "obj:sg", "Stone Giant", "p1", "p1")
    goblin = _StubCard("g1", "obj:g1", "Goblin", "p1", "p1")
    host = _make_host(cards=[giant, goblin], turn_sequence=2, step="main1")

    res = execute_landfall_player_creature_burn_and_fling_smaller_ally_intent(
        host,
        StoneGiantIntent(controller="p1", source_ref="obj:sg", target_ref="obj:g1"),
    )
    assert res is not None
    assert res["fizzled"] is False
    assert res["flying_granted"] is True
    assert res["delayed_destroy_turn"] == 2
    assert giant.tapped is True
    assert stone_giant_target_has_flying_this_turn(host, "obj:g1", 2) is True
    # Ruling 2009-10-01: flying does not retroactively evade an already-blocked attacker.
    assert stone_giant_flying_evasion_applies(host, "obj:g1", already_blocked=False, turn_sequence=2) is True
    assert stone_giant_flying_evasion_applies(host, "obj:g1", already_blocked=True, turn_sequence=2) is False

    # Ruling 2009-10-01: delayed destroy still destroys even if no longer a creature,
    # no longer controlled by p1, or toughness increased above Giant's power.
    goblin.annotations["type_line"] = "Artifact"
    goblin.controller = "p2"
    goblin.annotations["toughness_override"] = 10
    outcomes = resolve_pending_stone_giant_delayed_destroys(host, turn_sequence=2)
    assert len(outcomes) == 1
    assert outcomes[0]["outcome"] == "destroyed"
    assert goblin.zone == "graveyard"


def _case_test_stone_giant_activated_during_end_step_schedules_next_turn_and_respects_indestructible() -> None:
    giant = _StubCard("sg", "obj:sg", "Stone Giant", "p1", "p1")
    bear = _StubCard("b1", "obj:b1", "Bear", "p1", "p1", annotations={"indestructible": True})
    host = _make_host(cards=[giant, bear], turn_sequence=3, step="end_step")

    res = execute_landfall_player_creature_burn_and_fling_smaller_ally_intent(
        host,
        StoneGiantIntent(
            controller="p1",
            source_ref="obj:sg",
            target_ref="obj:b1",
            activated_during_end_step=True,
        ),
    )
    assert res is not None
    assert res["delayed_destroy_turn"] == 4

    # Not destroyed on turn 3 end step.
    assert resolve_pending_stone_giant_delayed_destroys(host, turn_sequence=3) == []
    assert bear.zone == "battlefield"

    # Fires on turn 4 end step, but indestructible saves it.
    outcomes = resolve_pending_stone_giant_delayed_destroys(host, turn_sequence=4)
    assert len(outcomes) == 1
    assert outcomes[0]["outcome"] == "indestructible"
    assert bear.zone == "battlefield"
    assert len(host.state.players["p1"].stats[STONE_GIANT_STATS_KEY]) >= 2


def _case_test_stone_giant_illegal_target_fizzles_and_choice_validation() -> None:
    giant = _StubCard("sg", "obj:sg", "Stone Giant", "p1", "p1")
    hill = _StubCard("h1", "obj:h1", "Hill Giant", "p1", "p1")
    host = _make_host(cards=[giant, hill])

    # Hill Giant (3/3) is not smaller than Stone Giant (3/4).
    res = execute_landfall_player_creature_burn_and_fling_smaller_ally_intent(
        host,
        StoneGiantIntent(controller="p1", source_ref="obj:sg", target_ref="obj:h1"),
    )
    assert res is not None
    assert res["fizzled"] is True
    assert res["flying_granted"] is False
    assert res["delayed_destroy_turn"] is None

    handler = StoneGiantChoiceHandler()
    goblin = _StubCard("g1", "obj:g1", "Goblin", "p1", "p1")
    host.state.cards["g1"] = goblin
    item = _StubStackItem("a1", "stack:a1", "p1", STONE_GIANT_NAME, kind="ability")
    prep = handler.prepare(host, item, {"op": STONE_GIANT_OP, "controller": "p1", "source_ref": "obj:sg"})
    assert prep.request is not None
    with pytest.raises(SemanticChoiceError):
        handler.complete(host, prep.request, prep.continuation_effect, {"target_ref": "obj:h1"})

    delayed_handler = StoneGiantDelayedDestroyChoiceHandler()
    dprep = delayed_handler.prepare(
        host,
        item,
        {"op": STONE_GIANT_DELAYED_OP, "controller": "p1", "source_ref": "obj:sg", "target_ref": "obj:g1"},
    )
    assert dprep.request is None
    assert isinstance(dprep.preparation_intents[0], StoneGiantDelayedDestroyIntent)


class TestLandfallPlayerCreatureBurnAndFlingSmallerAllyTests(unittest.TestCase):
    def test_landfall_burn_and_fling_smaller_ally_wire_specs_and_registry(self) -> None:
        _case_test_landfall_burn_and_fling_smaller_ally_wire_specs_and_registry()
    def test_searing_blaze_base_damage_and_landfall_replacement_at_resolution(self) -> None:
        _case_test_searing_blaze_base_damage_and_landfall_replacement_at_resolution()
    def test_searing_blaze_planeswalker_and_partial_illegal_target_resolution(self) -> None:
        _case_test_searing_blaze_planeswalker_and_partial_illegal_target_resolution()
    def test_searing_blaze_requires_two_targets_and_rejects_illegal_choices(self) -> None:
        _case_test_searing_blaze_requires_two_targets_and_rejects_illegal_choices()
    def test_searing_blaze_all_targets_illegal_fizzles_and_replay_privacy(self) -> None:
        _case_test_searing_blaze_all_targets_illegal_fizzles_and_replay_privacy()
    def test_stone_giant_targeting_and_self_target_when_pumped(self) -> None:
        _case_test_stone_giant_targeting_and_self_target_when_pumped()
    def test_stone_giant_flying_evasion_and_end_step_delayed_destroy_rulings(self) -> None:
        _case_test_stone_giant_flying_evasion_and_end_step_delayed_destroy_rulings()
    def test_stone_giant_activated_during_end_step_schedules_next_turn_and_respects_indestructible(self) -> None:
        _case_test_stone_giant_activated_during_end_step_schedules_next_turn_and_respects_indestructible()
    def test_stone_giant_illegal_target_fizzles_and_choice_validation(self) -> None:
        _case_test_stone_giant_illegal_target_fizzles_and_choice_validation()
