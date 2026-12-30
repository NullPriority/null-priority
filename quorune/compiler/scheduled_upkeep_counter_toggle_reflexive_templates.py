"""Neutral compiler template for each-player upkeep counter-toggle reflexive triggers.

Matches strictly on printed text (zero card-name, set, or Oracle ID dispatch):
"At the beginning of each player's upkeep, that player may put a <counter>
counter on this <type> or remove a <counter> counter from it. Then if it has
<number> or more <counter> counters on it, sacrifice this <type>. When you do,
it deals <N> damage to each creature."
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.scheduled_upkeep_counter_toggle_reflexive import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EACH_PLAYER_UPKEEP_CONDITION,
    EVENT,
    TEMPLATE,
    VARIANT,
    upkeep_counter_toggle_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_WORD_NUMBERS = {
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

_BODY_PATTERN = re.compile(
    r"that player may put a (?P<c1>[a-z]+) counter on this (?P<t1>artifact|creature|enchantment|permanent) "
    r"or remove a (?P<c2>[a-z]+) counter from it\. "
    r"then if it has (?P<threshold>one|two|three|four|five|six|seven|eight|nine|ten|\d+) or more "
    r"(?P<c3>[a-z]+) counters on it, sacrifice this (?P<t2>artifact|creature|enchantment|permanent)\. "
    r"when you do, it deals (?P<damage>[1-9]\d*) damage to each creature\.",
    re.IGNORECASE,
)

_FULL_PATTERN = re.compile(
    r"at the beginning of each player's upkeep, (?P<body>" + _BODY_PATTERN.pattern + r")",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _parse_threshold(raw: str) -> int | None:
    low = raw.casefold()
    if low in _WORD_NUMBERS:
        return _WORD_NUMBERS[low]
    if low.isdigit():
        val = int(low)
        return val if val >= 1 else None
    return None


def _compile_match(match: Any) -> CompiledEffectTemplate | None:
    c1 = match.group("c1").casefold()
    c2 = match.group("c2").casefold()
    c3 = match.group("c3").casefold()
    t1 = match.group("t1").casefold()
    t2 = match.group("t2").casefold()
    if not (c1 == c2 == c3) or t1 != t2:
        return None
    threshold = _parse_threshold(match.group("threshold"))
    if threshold is None:
        return None
    damage = int(match.group("damage"))
    effect = upkeep_counter_toggle_effect(
        counter_name=c1,
        threshold=threshold,
        damage_amount=damage,
        source_type=t1,
    )
    return (TEMPLATE, (effect,), None, CORE_MECHANICS)


def scheduled_upkeep_counter_toggle_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the trigger body iff it matches the exact counter-toggle reflexive clause."""
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def scheduled_upkeep_counter_toggle_template(
    printed_text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the full printed trigger text; strictly fail closed on variants."""
    if type(printed_text) is not str or source_is_permanent is False:
        return None
    normalized = _normalize(printed_text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def scheduled_upkeep_counter_toggle_result(
    binding: Any,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``scheduled_player_triggers.py``'s ``(compiled, requires_current)`` contract."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    if (
        (event_value, getattr(binding, "active_zone", None), getattr(binding, "variant", None))
        != (EVENT, ACTIVE_ZONE, VARIANT)
        or getattr(binding, "public_state_condition", None) is not None
        or getattr(binding, "body", None) != body
    ):
        return None
    event_condition = getattr(binding, "event_condition", None)
    if event_condition is not None:
        if not isinstance(event_condition, Mapping):
            return None
        try:
            if FrozenMap(thaw_value(event_condition)) != EACH_PLAYER_UPKEEP_CONDITION:
                return None
        except (TypeError, ValueError):
            return None
    compiled = scheduled_upkeep_counter_toggle_body(body)
    if compiled is None:
        return None
    return compiled, True


__all__ = [
    "scheduled_upkeep_counter_toggle_body",
    "scheduled_upkeep_counter_toggle_result",
    "scheduled_upkeep_counter_toggle_template",
]
