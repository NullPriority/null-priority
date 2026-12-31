"""Neutral compiler template for activated abilities removing a time counter from a controlled permanent or owned suspended card as a cost.

Matches strictly on printed text (zero card-name, set, or Oracle ID dispatch):
- "<mana cost>, Remove a time counter from a permanent you control or suspended
  card you own: This creature gets +<P>/+<T> until end of turn."
"""

from __future__ import annotations

from typing import Any

from ..rules.remove_time_counter_cost import (
    CORE_MECHANICS,
    TEMPLATE_ID,
    self_pump_effect,
    time_counter_cost_descriptor,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_COST_CLAUSE = re.compile(
    r"Remove a time counter from a permanent you control or suspended card you own",
    re.IGNORECASE,
)

_MANA_TOKEN = re.compile(r"^(?:\{[0-9WUBRGCSXYZ/]+\})+$")

_PUMP_BODY = re.compile(
    r"This creature gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) until end of turn\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def parse_time_counter_cost_clause(cost_text: str) -> dict[str, Any] | None:
    """Parse ``<mana>, Remove a time counter from a permanent you control or suspended card you own``."""
    if type(cost_text) is not str:
        return None
    parts = [part.strip() for part in _normalize(cost_text).split(",")]
    if len(parts) != 2:
        return None
    mana_part, remove_part = parts
    if _MANA_TOKEN.fullmatch(mana_part) is None:
        return None
    if _COST_CLAUSE.fullmatch(remove_part) is None:
        return None
    return {
        "text": _normalize(cost_text),
        "mana_cost": mana_part,
        "choices": [time_counter_cost_descriptor()],
    }


def remove_time_counter_cost_pump_template(
    line: str,
    *,
    source_is_permanent: bool | None = None,
) -> tuple[CompiledEffectTemplate, dict[str, Any]] | None:
    """Compile the full printed activated ability returning ``(template, cost_schema)``."""
    if type(line) is not str or source_is_permanent is False:
        return None
    normalized = _normalize(line)
    if ":" not in normalized:
        return None
    cost_text, body_text = (part.strip() for part in normalized.split(":", 1))
    cost_schema = parse_time_counter_cost_clause(cost_text)
    if cost_schema is None:
        return None
    pump = _PUMP_BODY.fullmatch(body_text)
    if pump is None:
        return None
    power = int(pump.group("power"))
    toughness = int(pump.group("toughness"))
    if power == 0 and toughness == 0:
        return None
    compiled: CompiledEffectTemplate = (
        TEMPLATE_ID,
        (self_pump_effect(power=power, toughness=toughness),),
        None,
        CORE_MECHANICS,
    )
    return compiled, cost_schema


__all__ = [
    "parse_time_counter_cost_clause",
    "remove_time_counter_cost_pump_template",
]
