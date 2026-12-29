"""Neutral compiler template for end-step counter placement with a counter-bound death reward grant."""

from __future__ import annotations

from typing import Any

from ..counter_names import normalized_counter_name
from ..replacement.immutable import FrozenMap
from ..rules.bounty_counter_death_reward import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EVENT,
    TEMPLATE,
    VARIANT,
    counter_bound_death_reward_effect,
    end_step_condition,
    opponent_creature_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .fixed_numbers import fixed_number


_BODY_TAIL = (
    r"put a (?P<counter_put>[A-Za-z0-9+/ -]+?) counter on target creature an opponent controls\. "
    r"For as long as that creature has a (?P<counter_check>[A-Za-z0-9+/ -]+?) counter on it, "
    r"it has \"When this creature dies, each opponent draws (?P<draw>a|an|[A-Za-z]+|[1-9][0-9]*) "
    r"cards? and gains (?P<life>[1-9][0-9]*) life\.\""
)

_FULL_PATTERN = re.compile(
    rf"At the beginning of your end step, {_BODY_TAIL}",
    re.IGNORECASE,
)

_BODY_PATTERN = re.compile(_BODY_TAIL, re.IGNORECASE)


def _normalize(text: str) -> str:
    return (
        " ".join(text.strip().split())
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )


def _parse_draw_count(raw_draw: str) -> int | None:
    token = raw_draw.strip().casefold()
    if token in {"a", "an"}:
        return 1
    if token.isdigit():
        value = int(token)
        return value if value >= 1 else None
    try:
        value = fixed_number(token)
    except Exception:
        return None
    return value if type(value) is int and value >= 1 else None


def _compile_match(match: Any) -> CompiledEffectTemplate | None:
    raw_put = match["counter_put"].strip()
    raw_check = match["counter_check"].strip()
    if not raw_put or not raw_check:
        return None
    if raw_put.casefold() != raw_check.casefold():
        return None
    if " " in raw_put:
        return None
    counter_name = normalized_counter_name(raw_put)
    if not counter_name:
        return None

    draw_count = _parse_draw_count(match["draw"])
    if draw_count is None:
        return None
    life_raw = match["life"]
    if not life_raw.isdigit():
        return None
    life_gain = int(life_raw)
    if life_gain < 1:
        return None

    # Enforce singular/plural grammar for draw clause to reject malformed wording.
    tail_lower = match.group(0).casefold()
    if draw_count == 1 and "draws a card " not in tail_lower and "draws one card " not in tail_lower and "draws 1 card " not in tail_lower:
        return None
    if draw_count > 1 and f" {match['draw'].casefold()} cards " not in tail_lower:
        return None

    try:
        effect = counter_bound_death_reward_effect(
            controller="$controller",
            counter_name=counter_name,
            draw_count=draw_count,
            life_gain=life_gain,
        )
    except ValueError:
        return None
    return (
        TEMPLATE,
        (effect,),
        opponent_creature_target_schema(),
        CORE_MECHANICS,
    )


def counter_bound_death_reward_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'At the beginning of your end step, put a <counter> counter on target creature
    an opponent controls. For as long as that creature has a <counter> counter on it, it has
    "When this creature dies, each opponent draws <N> card(s) and gains <M> life."'

    Strictly fails closed when ``source_is_permanent`` is not True, counter names differ,
    wording targets non-creatures or own creatures, omits the counter-bound duration, or
    carries extra clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def counter_bound_death_reward_body_template(
    body: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body after the 'At the beginning of your end step, ' prefix."""
    if type(body) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def counter_bound_death_reward_trigger_template(
    binding: Any,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield step.begin trigger whose condition is the controller's end step."""
    if (
        binding is None
        or (
            getattr(getattr(binding, "event", None), "value", None),
            getattr(binding, "active_zone", None),
            getattr(binding, "variant", None),
        )
        != (EVENT, ACTIVE_ZONE, VARIANT)
    ):
        return None
    if FrozenMap(getattr(binding, "event_condition", None) or {}) != FrozenMap(end_step_condition()):
        return None
    return counter_bound_death_reward_body_template(body, source_is_permanent=True)


__all__ = [
    "counter_bound_death_reward_body_template",
    "counter_bound_death_reward_template",
    "counter_bound_death_reward_trigger_template",
]
