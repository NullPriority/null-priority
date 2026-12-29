"""Neutral compiler template for ETB each-kind counter increment-or-remove effects."""

from __future__ import annotations

from typing import Any

from ..rules.etb_each_kind_counter_adjust import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EVENT,
    TEMPLATE_ID,
    VARIANT,
    etb_each_kind_counter_adjust_effect,
    etb_each_kind_counter_adjust_target_schema,
)
from .effect_template_result import CompiledEffectTemplate


_CLAUSE_BODY = (
    "for each kind of counter on target permanent, "
    "put another counter of that kind on it or remove one from it."
)

_FULL_TEXT = f"When this creature enters, {_CLAUSE_BODY}"


def _normalize(text: str) -> str:
    return (
        " ".join(text.strip().split())
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .casefold()
    )


def etb_each_kind_counter_adjust_clause_matches(body: str) -> bool:
    """Return True iff ``body`` exactly matches the neutral each-kind adjust clause."""
    if type(body) is not str:
        return False
    return _normalize(body) == _CLAUSE_BODY


def etb_each_kind_counter_adjust_template(text: str) -> CompiledEffectTemplate | None:
    """Match the full ETB triggered ability sentence strictly and fail closed."""
    if type(text) is not str:
        return None
    if _normalize(text) != _normalize(_FULL_TEXT):
        return None
    return (
        TEMPLATE_ID,
        (etb_each_kind_counter_adjust_effect(),),
        etb_each_kind_counter_adjust_target_schema(),
        CORE_MECHANICS,
    )


def etb_each_kind_counter_adjust_result(
    binding: Any,
    body: str,
) -> tuple[str, tuple[dict[str, Any], ...], dict[str, Any], tuple[str, ...]] | None:
    """Adapter matching trigger result hook contract for bound ETB triggers."""
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        != (EVENT, VARIANT, ACTIVE_ZONE)
        or body != binding.body
        or not etb_each_kind_counter_adjust_clause_matches(body)
    ):
        return None
    return (
        TEMPLATE_ID,
        (etb_each_kind_counter_adjust_effect(),),
        etb_each_kind_counter_adjust_target_schema(),
        CORE_MECHANICS,
    )


__all__ = [
    "etb_each_kind_counter_adjust_clause_matches",
    "etb_each_kind_counter_adjust_result",
    "etb_each_kind_counter_adjust_template",
]
