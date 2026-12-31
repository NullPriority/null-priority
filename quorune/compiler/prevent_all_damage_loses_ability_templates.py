"""Neutral compiler templates for static self-prevention removable until EOT."""

from __future__ import annotations

from typing import Any

from ..rules.prevent_all_damage_loses_ability import (
    ACTIVATED_BY_ANY_PLAYER,
    CORE_MECHANICS,
    DEPENDENCIES,
    DURATION,
    TEMPLATE,
    TEMPLATE_ACTIVATED,
    TEMPLATE_STATIC,
    remove_self_prevention_effect,
    static_self_prevention_descriptor,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_STATIC_LINE_PATTERN = re.compile(
    r"prevent all damage that would be dealt to this creature\.?",
    re.IGNORECASE,
)

_ACTIVATED_BODY_PATTERN = re.compile(
    r'until end of turn, this creature loses '
    r'"prevent all damage that would be dealt to this creature\."\s+'
    r"any player may activate this ability\.?",
    re.IGNORECASE,
)

_ACTIVATED_LINE_PATTERN = re.compile(
    r"\{(?P<generic>0|[1-9][0-9]*)\}:\s*"
    r'(?P<body>until end of turn, this creature loses '
    r'"prevent all damage that would be dealt to this creature\."\s+'
    r"any player may activate this ability\.?)",
    re.IGNORECASE,
)


def _normalize_text(text: str) -> str:
    return (
        " ".join(text.strip().split())
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )


def _compiled() -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (remove_self_prevention_effect(),),
        None,
        CORE_MECHANICS,
    )


def prevent_all_damage_loses_ability_static_line(
    text: str,
) -> dict[str, Any] | None:
    """Parse 'Prevent all damage that would be dealt to this creature.'"""
    if type(text) is not str:
        return None
    normalized = _normalize_text(text)
    if not normalized or _STATIC_LINE_PATTERN.fullmatch(normalized) is None:
        return None
    return {
        "template_id": TEMPLATE_STATIC,
        "descriptor": static_self_prevention_descriptor(),
        "capabilities": (DEPENDENCIES[0],),
    }


def prevent_all_damage_loses_ability_effect_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the activated body removing self-prevention until EOT.

    Strictly fails closed on non-permanent sources, altered durations,
    altered damage scopes, missing any-player permission, or trailing text.
    """
    if type(text) is not str or source_is_permanent is False:
        return None
    normalized = _normalize_text(text)
    if not normalized or _ACTIVATED_BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


def prevent_all_damage_loses_ability_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Alias matching hub dispatch naming for effect-body template lookup."""
    return prevent_all_damage_loses_ability_effect_template(
        text,
        source_is_permanent=source_is_permanent,
    )


def prevent_all_damage_loses_ability_binding(
    material_line: str,
) -> dict[str, Any] | None:
    """Return a binding spec dict for '{N}: Until end of turn, this creature loses ...'"""
    if type(material_line) is not str:
        return None
    normalized = _normalize_text(material_line)
    if not normalized:
        return None
    match = _ACTIVATED_LINE_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    generic_mana_cost = int(match.group("generic"))
    cost_text = f"{{{generic_mana_cost}}}"
    body = match.group("body").strip()
    return {
        "cost_text": cost_text,
        "generic_mana_cost": generic_mana_cost,
        "body": body,
        "template_id": TEMPLATE_ACTIVATED,
        "active_zone": "battlefield",
        "effects": (remove_self_prevention_effect(),),
        "target_schema": None,
        "any_player_may_activate": ACTIVATED_BY_ANY_PLAYER,
        "duration": DURATION,
        "mechanics": CORE_MECHANICS,
        "capabilities": DEPENDENCIES,
    }


def prevent_all_damage_loses_ability_pair_binding(
    oracle_text: str,
) -> dict[str, Any] | None:
    """Parse the full two-line static + activated pair for this neutral mechanic."""
    if type(oracle_text) is not str:
        return None
    lines = [line.strip() for line in oracle_text.splitlines() if line.strip()]
    if len(lines) != 2:
        return None
    static_part = prevent_all_damage_loses_ability_static_line(lines[0])
    activated_part = prevent_all_damage_loses_ability_binding(lines[1])
    if static_part is None or activated_part is None:
        return None
    return {
        "template_id": TEMPLATE,
        "static": static_part,
        "activated": activated_part,
        "generic_mana_cost": activated_part["generic_mana_cost"],
        "cost_text": activated_part["cost_text"],
        "any_player_may_activate": ACTIVATED_BY_ANY_PLAYER,
        "duration": DURATION,
        "effects": activated_part["effects"],
        "target_schema": None,
        "mechanics": CORE_MECHANICS,
        "capabilities": DEPENDENCIES,
    }


__all__ = [
    "prevent_all_damage_loses_ability_binding",
    "prevent_all_damage_loses_ability_effect_template",
    "prevent_all_damage_loses_ability_pair_binding",
    "prevent_all_damage_loses_ability_static_line",
    "prevent_all_damage_loses_ability_template",
]
