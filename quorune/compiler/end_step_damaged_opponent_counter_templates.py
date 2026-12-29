"""Neutral compiler template for end-step self-counter intervening-if triggers."""

from __future__ import annotations

from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
from ..counter_names import normalized_counter_name
from ..rules.end_step_damaged_opponent_counter import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    DEPENDENCIES,
    EVENT,
    TEMPLATE,
    VARIANT,
    end_step_damaged_opponent_counter_effect,
    event_condition,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .fixed_numbers import fixed_number
from .gated_node import build_gated_triggered_node


_BODY_TAIL = (
    r"if this creature dealt (?P<combat>combat )?damage to an opponent this turn, "
    r"put (?P<amount>a|an|[A-Za-z]+|[1-9][0-9]*) "
    r"(?P<counter>[+-][0-9]+/[+-][0-9]+|[A-Za-z0-9+/ -]+?) "
    r"(?P<noun>counters?) on (?P<subject>it|this creature)\."
)

_FULL_PATTERN = re.compile(
    rf"At the beginning of each end step, {_BODY_TAIL}",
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


def _parse_amount(raw: str) -> int | None:
    token = raw.strip().casefold()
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
    amount = _parse_amount(match["amount"])
    if amount is None:
        return None
    noun = match["noun"].strip().casefold()
    if (amount == 1 and noun != "counter") or (amount > 1 and noun != "counters"):
        return None
    raw_counter = match["counter"].strip()
    if not raw_counter or " " in raw_counter:
        return None
    try:
        counter_name = normalized_counter_name(raw_counter)
    except Exception:
        return None
    if not counter_name:
        return None
    require_combat = bool(match["combat"])
    try:
        effect = end_step_damaged_opponent_counter_effect(
            controller="$controller",
            counter_name=counter_name,
            amount=amount,
            require_combat=require_combat,
        )
    except ValueError:
        return None
    return (
        TEMPLATE,
        (effect,),
        None,
        CORE_MECHANICS,
    )


def end_step_damaged_opponent_counter_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'At the beginning of each end step, if this creature dealt [combat ]damage
    to an opponent this turn, put <N> <counter> counter(s) on it.'

    Fails closed when ``source_is_permanent`` is not True, grammar mismatches,
    or extra clauses are present.
    """
    if source_is_permanent is not True or type(text) is not str:
        return None
    match = _FULL_PATTERN.fullmatch(_normalize(text))
    if match is None:
        return None
    return _compile_match(match)


def end_step_damaged_opponent_counter_body_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the intervening-if body following 'At the beginning of each end step, '."""
    if source_is_permanent is not True or type(text) is not str:
        return None
    match = _BODY_PATTERN.fullmatch(_normalize(text))
    if match is None:
        return None
    return _compile_match(match)


def end_step_damaged_opponent_counter_trigger_template(
    binding: Any,
    body: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield ``step.begin`` binding for ``each end step``."""
    if source_is_permanent is not True or binding is None or type(body) is not str:
        return None
    event = getattr(getattr(binding, "event", None), "value", None)
    active_zone = getattr(binding, "active_zone", None)
    variant = getattr(binding, "variant", None)
    if (event, active_zone, variant) != (EVENT, ACTIVE_ZONE, VARIANT):
        return None
    return end_step_damaged_opponent_counter_body_template(
        body,
        source_is_permanent=source_is_permanent,
    )


def end_step_damaged_opponent_counter_node(
    *,
    node_id,
    line,
    material_line,
    span,
    capability_registry,
    capability_profile,
    residuals,
):
    """Lower a matching end-step damaged-opponent counter trigger line into a gated node."""
    compiled = end_step_damaged_opponent_counter_template(
        material_line,
        source_is_permanent=True,
    )
    if compiled is None:
        return None
    template_id, effects, _target_schema, mechanics = compiled
    require_combat = bool(effects[0]["end_step_damaged_opponent_counter"]["require_combat"])
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event=EVENT,
        reason="End-step damaged-opponent intervening-if counter trigger requires current-turn damage history and counter placement",
        template_id=template_id,
        event_condition=event_condition(require_combat=require_combat),
        effects=effects,
        runtime_coverage=(
            CURRENT_ABILITY_FRAGMENT_COVERAGE,
            "intervening_condition",
            FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
        ),
        mechanics=mechanics,
    )


__all__ = [
    "end_step_damaged_opponent_counter_body_template",
    "end_step_damaged_opponent_counter_node",
    "end_step_damaged_opponent_counter_template",
    "end_step_damaged_opponent_counter_trigger_template",
]
