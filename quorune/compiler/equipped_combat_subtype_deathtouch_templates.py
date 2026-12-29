"""Neutral compiler templates for equipped-creature subtype deathtouch and
combat-damage dynamic creature token triggers.

Compiles two exact trigger shapes (body-only, full-line, and binding adapters):

1. ``Whenever equipped creature attacks or blocks, it and <Subtypes> you
   control gain deathtouch until end of turn.``
2. ``Whenever equipped creature deals combat damage to a player, create that
   many [tapped] <P>/<T> <color(s)> <Subtype(s)> creature tokens.``

Strictly validates creature subtypes against the pinned CR 205.3m vocabulary
and fails closed on altered actors, durations, keywords, optionality,
non-permanent sources, or trailing clauses.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..creature_subtypes import (
    canonical_creature_subtype,
    canonical_creature_subtype_surface,
)
from ..replacement.immutable import thaw_value
from ..rules.equipped_combat_subtype_deathtouch import (
    ACTIVE_ZONE,
    ATTACK_BLOCK_CORE_MECHANICS,
    ATTACK_BLOCK_EVENT,
    ATTACK_BLOCK_TEMPLATE,
    ATTACK_BLOCK_VARIANT,
    COMBAT_DAMAGE_EVENT,
    COMBAT_DAMAGE_TOKEN_CORE_MECHANICS,
    COMBAT_DAMAGE_TOKEN_TEMPLATE,
    COMBAT_DAMAGE_VARIANT,
    equipped_attack_block_condition,
    equipped_combat_damage_token_effect,
    equipped_player_combat_damage_condition,
    equipped_subtype_deathtouch_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_COLOR_CODES = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}

_ATTACK_BLOCK_BODY = re.compile(
    r"it and (?P<subtypes>[A-Za-z][A-Za-z'\-]*) you control "
    r"gain deathtouch until end of turn\.?",
    re.IGNORECASE,
)

_ATTACK_BLOCK_FULL = re.compile(
    r"whenever equipped creature attacks or blocks, "
    r"it and (?P<subtypes>[A-Za-z][A-Za-z'\-]*) you control "
    r"gain deathtouch until end of turn\.?",
    re.IGNORECASE,
)

_COMBAT_DAMAGE_TOKENS_BODY = re.compile(
    r"create that many "
    r"(?P<tapped>tapped )?"
    r"(?P<power>\d+)/(?P<toughness>\d+) "
    r"(?:(?P<color>white|blue|black|red|green|colorless)"
    r"(?: and (?P<second_color>white|blue|black|red|green))? )?"
    r"(?P<subtypes>[A-Za-z][A-Za-z' -]*?) "
    r"creature tokens\.?",
    re.IGNORECASE,
)

_COMBAT_DAMAGE_TOKENS_FULL = re.compile(
    r"whenever equipped creature deals combat damage to a player, "
    r"create that many "
    r"(?P<tapped>tapped )?"
    r"(?P<power>\d+)/(?P<toughness>\d+) "
    r"(?:(?P<color>white|blue|black|red|green|colorless)"
    r"(?: and (?P<second_color>white|blue|black|red|green))? )?"
    r"(?P<subtypes>[A-Za-z][A-Za-z' -]*?) "
    r"creature tokens\.?",
    re.IGNORECASE,
)

_EQUIPPED_ATTACK_BLOCK_LINE = re.compile(
    r"^Whenever equipped creature attacks or blocks, (?P<body>.+)$",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _resolve_plural_subtype(surface: str) -> str | None:
    canonical = canonical_creature_subtype_surface(surface)
    if canonical is None:
        return None
    # Require plural surface when grammar uses "gain deathtouch" with "it and X you control"
    if surface.casefold() == canonical.casefold():
        return None
    return canonical


def _parse_colors(first: str | None, second: str | None) -> tuple[str, ...] | None:
    if first is None:
        return None
    first_key = first.casefold()
    if first_key == "colorless":
        return () if second is None else None
    code = _COLOR_CODES.get(first_key)
    if code is None:
        return None
    if second is None:
        return (code,)
    second_code = _COLOR_CODES.get(second.casefold())
    if second_code is None or second_code == code:
        return None
    return (code, second_code)


def _compile_attack_block_match(match: Any) -> CompiledEffectTemplate | None:
    subtype = _resolve_plural_subtype(match["subtypes"])
    if subtype is None:
        return None
    return (
        ATTACK_BLOCK_TEMPLATE,
        (equipped_subtype_deathtouch_effect(subtype),),
        None,
        ATTACK_BLOCK_CORE_MECHANICS,
    )


def _compile_combat_damage_token_match(match: Any) -> CompiledEffectTemplate | None:
    colors = _parse_colors(match["color"], match["second_color"])
    if colors is None:
        return None
    raw_subtypes = match["subtypes"].strip()
    parts = raw_subtypes.split()
    if not parts:
        return None
    canonical_parts: list[str] = []
    for part in parts:
        canonical = canonical_creature_subtype(part)
        if canonical is None:
            return None
        canonical_parts.append(canonical.title())
    try:
        effect = equipped_combat_damage_token_effect(
            power=match["power"],
            toughness=match["toughness"],
            colors=colors,
            subtypes=" ".join(canonical_parts),
            tapped=bool(match["tapped"]),
        )
    except ValueError:
        return None
    return (
        COMBAT_DAMAGE_TOKEN_TEMPLATE,
        (effect,),
        None,
        COMBAT_DAMAGE_TOKEN_CORE_MECHANICS,
    )


def equipped_subtype_deathtouch_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the trigger body iff it grants deathtouch EOT to it and controlled subtypes."""
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _ATTACK_BLOCK_BODY.fullmatch(normalized)
    if match is None:
        return None
    return _compile_attack_block_match(match)


def equipped_subtype_deathtouch_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'Whenever equipped creature attacks or blocks, it and <Subtypes>
    you control gain deathtouch until end of turn.'
    """
    if type(text) is not str or source_is_permanent is False:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _ATTACK_BLOCK_FULL.fullmatch(normalized)
    if match is None:
        return None
    return _compile_attack_block_match(match)


def equipped_subtype_deathtouch_result(
    binding: Any,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``trigger_result_templates.py``'s ``(compiled, requires_current)`` contract."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    if (
        (event_value, getattr(binding, "active_zone", None), getattr(binding, "variant", None))
        != (ATTACK_BLOCK_EVENT, ACTIVE_ZONE, ATTACK_BLOCK_VARIANT)
        or getattr(binding, "public_state_condition", None) is not None
        or getattr(binding, "body", None) != body
    ):
        return None
    event_condition = getattr(binding, "event_condition", None)
    if not isinstance(event_condition, Mapping):
        return None
    try:
        if thaw_value(event_condition) != equipped_attack_block_condition():
            return None
    except (TypeError, ValueError):
        return None
    compiled = equipped_subtype_deathtouch_body(body)
    if compiled is None:
        return None
    return compiled, True


def equipped_combat_damage_token_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the body iff it creates 'that many' fixed-characteristic creature tokens."""
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _COMBAT_DAMAGE_TOKENS_BODY.fullmatch(normalized)
    if match is None:
        return None
    return _compile_combat_damage_token_match(match)


def equipped_combat_damage_token_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'Whenever equipped creature deals combat damage to a player,
    create that many [tapped] <P>/<T> <color(s)> <Subtype(s)> creature tokens.'
    """
    if type(text) is not str or source_is_permanent is False:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _COMBAT_DAMAGE_TOKENS_FULL.fullmatch(normalized)
    if match is None:
        return None
    return _compile_combat_damage_token_match(match)


def equipped_combat_damage_token_result(
    binding: Any,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``trigger_result_templates.py``'s ``(compiled, requires_current)`` contract."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    if (
        (event_value, getattr(binding, "active_zone", None), getattr(binding, "variant", None))
        != (COMBAT_DAMAGE_EVENT, ACTIVE_ZONE, COMBAT_DAMAGE_VARIANT)
        or getattr(binding, "public_state_condition", None) is not None
        or getattr(binding, "body", None) != body
    ):
        return None
    event_condition = getattr(binding, "event_condition", None)
    if not isinstance(event_condition, Mapping):
        return None
    try:
        if thaw_value(event_condition) != equipped_player_combat_damage_condition():
            return None
    except (TypeError, ValueError):
        return None
    compiled = equipped_combat_damage_token_body(body)
    if compiled is None:
        return None
    return compiled, True


def equipped_creature_attacks_or_blocks_body(material_line: str) -> str | None:
    """Extract the trigger body for ``fixed_public_multi_event_bindings.py``."""
    if type(material_line) is not str:
        return None
    match = _EQUIPPED_ATTACK_BLOCK_LINE.fullmatch(_normalize(material_line))
    if match is None:
        return None
    body = match.group("body")
    if equipped_subtype_deathtouch_body(body) is None:
        return None
    return body


__all__ = [
    "equipped_combat_damage_token_body",
    "equipped_combat_damage_token_result",
    "equipped_combat_damage_token_template",
    "equipped_creature_attacks_or_blocks_body",
    "equipped_subtype_deathtouch_body",
    "equipped_subtype_deathtouch_result",
    "equipped_subtype_deathtouch_template",
]
