from __future__ import annotations

"""Python callback and descriptor boundary for the native scalar compiler."""

from typing import Any, Callable

from ..native_rules import native
from ..public_history_query_model import current_own_graveyard_creature_death_query
from ..scalar_effect_amount_model import ScalarEffectAmountSpec
from . import regex_working_set as re  # Shared compiler policy and mutation-test seam.


_compiler = native.ScalarEffectAmountCompiler
_HISTORY = _compiler.history_terms()
_AMOUNT_EVENTS = _compiler.amount_events()
_CONTROLLER_NONCREATURE_CAST = _compiler.controller_noncreature_cast_condition()


def _characteristic(value: str, *, source_name: str, body: str, schema: Any,
                    event: str | None, source_event: bool) -> ScalarEffectAmountSpec | None:
    return _compiler.characteristic(value, source_name, body, schema, event, source_event)


def _matches_other_cast_mana_damage(quantity: str, body: str, source_name: str) -> bool:
    return _compiler.matches_other_cast_mana_damage(quantity, body, source_name)


def _compiler_bindings():
    # Read on every call so the established compiler policy and mutation-test
    # seams stay live. These are compiler inputs, never CardProgram data.
    return {
        "history": _HISTORY,
        "amount_events": _AMOUNT_EVENTS,
        "cast_condition": _CONTROLLER_NONCREATURE_CAST,
        "characteristic": _characteristic,
        "other_damage": _matches_other_cast_mana_damage,
        "own_death_query": current_own_graveyard_creature_death_query,
    }


def scalar_effect_amount_template(text: str, *, source_name: str, compile_fixed: Callable,
                                  event: str | None = None, source_event: bool = False):
    return _compiler.scalar_effect_amount_template(
        text, source_name, compile_fixed, event, source_event, scalar_effect_amount_template,
        _compiler_bindings(),
    )


def trigger_scalar_effect_amount_template(text: str, *, binding, source_name: str, compile_fixed: Callable):
    return _compiler.trigger_scalar_effect_amount_template(
        text, binding, source_name, compile_fixed, scalar_effect_amount_template, _compiler_bindings(),
    )


def source_scalar_effect_amount_template(text, *, source_name, event, compile_fixed):
    return _compiler.source_scalar_effect_amount_template(
        text, source_name, event, compile_fixed, scalar_effect_amount_template,
    )


def cast_mana_value_haste_amount():
    return _compiler.cast_mana_value_haste_amount()


def is_scoped_cast_mana_value_haste_amount(value, *, face_id=None):
    return _compiler.is_scoped_cast_mana_value_haste_amount(value, face_id)


def scalar_amount_shape_context(effects, mechanics):
    return _compiler.scalar_amount_shape_context(effects, mechanics)
