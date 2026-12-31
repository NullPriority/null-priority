"""Shared leaf builders for repeated event-condition dicts and target schemas."""

from __future__ import annotations

from typing import Any


def controller_step_condition(step: str) -> dict[str, Any]:
    """Return a controller-owned step condition dict."""
    return {
        "all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": step},
        ]
    }


def opponent_step_condition(step: str) -> dict[str, Any]:
    """Return an opponent-owned step condition dict (step clause first)."""
    return {
        "all": [
            {"field": "step", "op": "eq", "value": step},
            {"field": "player", "op": "ne", "value": "$source.controller"},
        ]
    }


def controller_main_phase_condition(phase: str) -> dict[str, Any]:
    """Return a controller main-phase condition dict for the given phase."""
    return {
        "all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "main"},
            {"field": "phase", "op": "eq", "value": phase},
        ]
    }


def controller_spell_number_condition(number: int) -> dict[str, Any]:
    """Return a controller cast-count condition dict."""
    return {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "caster_spell_number", "op": "eq", "value": number},
        ]
    }


def other_controlled_card_condition() -> dict[str, Any]:
    """Return a condition matching another card controlled by the source's controller."""
    return {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "card", "op": "ne", "value": "$source.ref"},
        ]
    }


def controller_contains_any_condition(field: str, values: list[str]) -> dict[str, Any]:
    """Return a controller condition requiring ``field`` to contain any of ``values``."""
    return {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": field, "op": "contains_any", "value": list(values)},
        ]
    }


def opponent_instant_or_sorcery_condition() -> dict[str, Any]:
    """Return a condition matching an opponent's instant or sorcery spell."""
    return {
        "all": [
            {"field": "controller", "op": "ne", "value": "$source.controller"},
            {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
        ]
    }


def combat_player_damage_condition(source_clause: dict[str, Any]) -> dict[str, Any]:
    """Return a combat-damage-to-player condition followed by ``source_clause``."""
    return {
        "all": [
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": True},
            dict(source_clause),
        ]
    }


def source_logical_id_combat_damage_condition() -> dict[str, Any]:
    """Return a combat-damage-to-player condition scoped to ``$source.logical_object_id``."""
    return combat_player_damage_condition(
        {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"}
    )


def opponent_player_target_schema() -> dict[str, Any]:
    """Return a fresh single-opponent-player target schema dict."""
    return {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": "opponent",
        "count": 1,
    }
