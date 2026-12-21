"""Dispatch extensions for additive semantic runtime modules.

Keeps oversized central dispatch functions (``stack_effect_binding``,
``creation_execution``, and ``semantic_choices.defaults``) at or below their
architecture-guard line budgets.
"""
from __future__ import annotations

from typing import Any, Mapping

from .protection_choice_and_phyrexian_cast_burn import (
    PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_INTENT_TYPES,
    PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_OPS,
    bind_protection_choice_and_phyrexian_cast_burn_effect,
    execute_protection_choice_and_phyrexian_cast_burn_intent,
)
from .tahngarth_first_mate import (
    TAHNGARTH_FIRST_MATE_INTENT_TYPES,
    TAHNGARTH_FIRST_MATE_OPS,
    bind_tahngarth_first_mate_effect,
    execute_tahngarth_first_mate_intent,
)

EXTENSION_INTENT_TYPES = (
    *PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_INTENT_TYPES,
    *TAHNGARTH_FIRST_MATE_INTENT_TYPES,
)


def bind_extension_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op in PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_OPS:
        return bind_protection_choice_and_phyrexian_cast_burn_effect(host, item, raw_effect)
    if op in TAHNGARTH_FIRST_MATE_OPS:
        return bind_tahngarth_first_mate_effect(host, item, raw_effect)
    return None


def execute_extension_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_INTENT_TYPES):
        return execute_protection_choice_and_phyrexian_cast_burn_intent(sink, intent)
    if isinstance(intent, TAHNGARTH_FIRST_MATE_INTENT_TYPES):
        return execute_tahngarth_first_mate_intent(sink, intent)
    raise TypeError(f"Unsupported extension intent: {type(intent).__name__}")
