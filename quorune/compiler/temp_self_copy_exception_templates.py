"""Neutral compiler template for optional beginning-of-combat temporary self-copy with fixed P/T and unblockable."""

from __future__ import annotations

from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.source_references import SourceReferenceSpec
from ..rules.temp_self_copy_exception import (
    CORE_MECHANICS,
    TEMP_SELF_COPY_EXCEPTION_ACTIVE_ZONE,
    TEMP_SELF_COPY_EXCEPTION_EVENT,
    TEMP_SELF_COPY_EXCEPTION_TEMPLATE,
    temp_self_copy_exception_condition,
    temp_self_copy_exception_effect,
    temp_self_copy_exception_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_PATTERN = re.compile(
    r"you may have (?P<source>.+?) become a copy of another target creature "
    r"until end of turn, except it's (?P<power>\d+)/(?P<toughness>\d+) and "
    r'has "this creature can\'t be blocked\."',
    re.IGNORECASE,
)

_FULL_PATTERN = re.compile(
    r"at the beginning of combat on your turn, (?P<body>.+)",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return (
        " ".join(text.strip().split())
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )


def _matches_self_source(candidate: str, card_name: str | None) -> bool:
    lowered = candidate.strip().casefold()
    if lowered == "this creature":
        return True
    if card_name is None:
        return False
    return SourceReferenceSpec(card_name).matches(candidate)


def temp_self_copy_exception_body(
    body: str,
    *,
    card_name: str | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body iff it matches the exact fixed-P/T unblockable temporary copy clause."""
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    if not _matches_self_source(match["source"], card_name):
        return None
    power = int(match["power"])
    toughness = int(match["toughness"])
    return (
        TEMP_SELF_COPY_EXCEPTION_TEMPLATE,
        (temp_self_copy_exception_effect(power, toughness),),
        temp_self_copy_exception_target_schema(),
        CORE_MECHANICS,
    )


def temp_self_copy_exception_template(
    text: str,
    *,
    card_name: str | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'At the beginning of combat on your turn, you may have this creature become a copy
    of another target creature until end of turn, except it's P/T and has "This creature can't be blocked."'

    Fails closed on altered pronouns, missing 'you may'/'another'/'until end of turn',
    negative or star P/T, altered exception abilities, or trailing clauses.
    """
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    full = _FULL_PATTERN.fullmatch(normalized)
    if full is None:
        return None
    return temp_self_copy_exception_body(full["body"], card_name=card_name)


def temp_self_copy_exception_result(
    binding: Any,
    body: str,
    *,
    card_name: str | None = None,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``trigger_result_templates.py``'s ``(compiled, requires_fragment)`` contract."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    if (
        (event_value, getattr(binding, "active_zone", None))
        != (TEMP_SELF_COPY_EXCEPTION_EVENT, TEMP_SELF_COPY_EXCEPTION_ACTIVE_ZONE)
        or getattr(binding, "body", None) != body
        or FrozenMap(thaw_value(getattr(binding, "event_condition", None)) or {})
        != FrozenMap(temp_self_copy_exception_condition())
    ):
        return None
    compiled = temp_self_copy_exception_body(body, card_name=card_name)
    if compiled is None:
        return None
    return compiled, False


__all__ = [
    "temp_self_copy_exception_body",
    "temp_self_copy_exception_result",
    "temp_self_copy_exception_template",
]
