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
    if (source_event and event == "creature.attacks" and schema is None
            and body.casefold() == "it gets +x/+x until end of turn"):
        from .public_characteristic_aggregates import other_creature_growth_amount

        if amount := other_creature_growth_amount(value):
            return amount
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


def _first_x_source_counters(text, binding, source_name):
    """Use the X captured at the cast, not the trigger's own X or the spell's mana value."""
    if not source_name or not text.casefold().startswith("put x +1/+1 counters on "):
        return None
    from ..rules.source_references import SourceReferenceSpec
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC, ScalarAmountOrigin
    from .counter_placement_templates import CounterPlacementSubject, FixedCounterPlacementTemplate
    from .spell_cast_predicates import FixedSpellCastController, FixedSpellCastQuality, FixedSpellCastSubject

    subject = FixedSpellCastSubject(
        controller=FixedSpellCastController.SOURCE, quality=FixedSpellCastQuality.ANY,
        requires_x_cost=True, x_cost_spell_number=1,
    )
    if (getattr(binding, "spell_subject", None) != subject or binding.active_zone != "battlefield"
            or binding.event.value != "spell.cast" or binding.event_condition != subject.event_condition
            or text != binding.body):
        return None
    match = re.fullmatch(r"put X \+1/\+1 counters on (?P<subject>.+?)\.", text, re.I)
    if match is None or not SourceReferenceSpec(source_name).matches(match["subject"]):
        return None

    placement = FixedCounterPlacementTemplate(
        count=1, counter_name="+1/+1", subject=CounterPlacementSubject.SOURCE,
    )
    amount = ScalarEffectAmountSpec(ScalarAmountOrigin.CAST_SPELL_X_VALUE).to_dict()
    return (
        "first-x-spell-source-counters-v1", ({**placement.effects[0], "amount": amount},), None,
        (*placement.mechanics, "fixed-public-event-source-counter", SCALAR_AMOUNT_MECHANIC),
    )


def trigger_scalar_effect_amount_template(text: str, *, binding, source_name: str, compile_fixed: Callable):
    if counters := _first_x_source_counters(text, binding, source_name):
        return counters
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
