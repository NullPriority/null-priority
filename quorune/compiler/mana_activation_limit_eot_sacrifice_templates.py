"""Neutral compiler template for mana abilities with activation-limit EOT sacrifice."""

from __future__ import annotations

from typing import Any

from ..rules.mana_activation_limit_eot_sacrifice import (
    CORE_MECHANICS,
    DEPENDENCIES,
    SUPPORTED_MANA_COLORS,
    TEMPLATE,
    mana_activation_limit_eot_sacrifice_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_WORD_COUNTS: dict[str, int] = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}

_GENERIC_SELF_REFERENCES: frozenset[str] = frozenset(
    {
        "~",
        "cardname",
        "this creature",
        "this permanent",
        "this artifact",
        "this land",
        "this enchantment",
    }
)

_BODY_PATTERN = re.compile(
    r"Add \{(?P<color>[WUBRGC])\}\.\s+"
    r"If this ability has been activated (?P<count>[A-Za-z]+|\d+) or more times this turn, "
    r"sacrifice (?P<subject>[^.]+?) at the beginning of the next end step\.?",
    re.IGNORECASE,
)

_ACTIVATED_LINE_PATTERN = re.compile(
    r"(?P<cost>[^:]+?):\s*"
    r"(?P<body>Add \{[WUBRGC]\}\.\s+"
    r"If this ability has been activated (?:[A-Za-z]+|\d+) or more times this turn, "
    r"sacrifice [^.]+? at the beginning of the next end step\.?)",
    re.IGNORECASE,
)


def _normalize_text(text: str) -> str:
    return (
        " ".join(text.strip().split())
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )


def _parse_threshold(raw_count: str) -> int | None:
    token = raw_count.strip().casefold()
    if token in _WORD_COUNTS:
        return _WORD_COUNTS[token]
    if token.isdigit():
        value = int(token)
        return value if value >= 1 else None
    return None


def _matches_self_reference(subject: str, source_name: str) -> bool:
    normalized_subject = " ".join(subject.strip().split()).casefold()
    if not normalized_subject:
        return False
    if normalized_subject in _GENERIC_SELF_REFERENCES:
        return True
    normalized_source = " ".join(source_name.strip().split()).casefold()
    if normalized_source and normalized_subject == normalized_source:
        return True
    return False


def _compiled(
    mana_color: str,
    threshold: int,
    *,
    cost_text: str = "{1}",
) -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (
            mana_activation_limit_eot_sacrifice_effect(
                mana_color,
                threshold,
                cost_text=cost_text,
            ),
        ),
        None,
        CORE_MECHANICS,
    )


def mana_activation_limit_eot_sacrifice_effect_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
    source_name: str = "",
) -> CompiledEffectTemplate | None:
    """Compile 'Add {<color>}. If this ability has been activated <N> or more times
    this turn, sacrifice <source> at the beginning of the next end step.'

    Fails closed on non-permanent sources, unsupported mana symbols, invalid
    counts, unrecognized or mismatched source references, altered timing,
    optionality, or trailing clauses.
    """
    if type(text) is not str or source_is_permanent is False:
        return None
    normalized = _normalize_text(text)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    color = match.group("color").upper()
    if color not in SUPPORTED_MANA_COLORS:
        return None
    threshold = _parse_threshold(match.group("count"))
    if threshold is None:
        return None
    if not _matches_self_reference(match.group("subject"), source_name):
        return None
    return _compiled(color, threshold)


def mana_activation_limit_eot_sacrifice_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
    source_name: str = "",
) -> CompiledEffectTemplate | None:
    """Alias matching hub dispatch naming for effect-body template lookup."""
    return mana_activation_limit_eot_sacrifice_effect_template(
        text,
        source_is_permanent=source_is_permanent,
        source_name=source_name,
    )


def mana_activation_limit_eot_sacrifice_binding(
    material_line: str,
    *,
    source_name: str = "",
) -> dict[str, Any] | None:
    """Return a binding spec dict for '<cost>: Add {<color>}. If this ability...'"""
    if type(material_line) is not str:
        return None
    normalized = _normalize_text(material_line)
    if not normalized:
        return None
    match = _ACTIVATED_LINE_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    cost_text = match.group("cost").strip()
    body = match.group("body").strip()
    if not cost_text or not body:
        return None
    compiled = mana_activation_limit_eot_sacrifice_effect_template(
        body,
        source_is_permanent=True,
        source_name=source_name,
    )
    if compiled is None:
        return None
    template_id, _, target_schema, mechanics = compiled
    body_match = _BODY_PATTERN.fullmatch(body)
    assert body_match is not None
    color = body_match.group("color").upper()
    threshold = _parse_threshold(body_match.group("count"))
    assert threshold is not None
    effect = mana_activation_limit_eot_sacrifice_effect(
        color,
        threshold,
        cost_text=cost_text,
    )
    return {
        "cost_text": cost_text,
        "body": body,
        "mana_color": color,
        "threshold": threshold,
        "template_id": template_id,
        "active_zone": "battlefield",
        "effects": (effect,),
        "target_schema": target_schema,
        "mechanics": mechanics,
        "capabilities": DEPENDENCIES,
    }


__all__ = [
    "mana_activation_limit_eot_sacrifice_binding",
    "mana_activation_limit_eot_sacrifice_effect_template",
    "mana_activation_limit_eot_sacrifice_template",
]
