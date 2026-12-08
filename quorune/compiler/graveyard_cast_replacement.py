from __future__ import annotations

"""Adapt native cast-condition composition to the typed compiler callbacks."""

from copy import deepcopy
from functools import partial

import _quorune_rules_native as _native

from ..cast_origin_replacement import (
    BONUS_EXILE_REF, CAST_ORIGIN_BY_VERSION, CAST_ORIGIN_REFERENCE, EXILE_CAST_ADDITIVE_PREVENTION_VERSION,
    EXILE_CAST_REPLACEMENT_VERSION, EXILE_MECHANICS, GRAVEYARD_CAST_COPY_REPLACEMENT_VERSION,
    GRAVEYARD_CAST_REPLACEMENT_VERSION, MAIN_PHASE_CAST_ADDITIVE_VERSION, MAIN_PHASE_CAST_DISCARD_VERSION,
    MAIN_PHASE_CAST_PREPARATION_VERSION, MAIN_PHASE_CAST_REFERENCE, MAIN_PHASE_CAST_REPLACEMENT_VERSION,
    MAIN_PHASE_CAST_UNTAP_VERSION, MAIN_PHASE_OPTIONAL_EXILE_TEMPLATE, MAIN_PHASE_OPTIONAL_EXILE_VERSION,
    OPTIONAL_EXILE_MECHANICS, PRIMARY_EXILE_REF, CastOriginCondition, MainPhaseCastCondition,
    artifact_or_enchantment_exile_schema, main_phase_exile_instruction, main_phase_optional_exile_target_schema,
    optional_exile_instruction, validate_cast_origin_replacement, validate_main_phase_cast_replacement,
)
from ..graveyard_cast_reanimation_copy import (
    GRAVEYARD_REANIMATION_COPY_CLAUSE, GRAVEYARD_REANIMATION_COPY_VERSION,
    is_graveyard_reanimation_copy_target, optional_resolving_source_copy,
)
from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC, RESOLUTION_CONDITION_OPERATION
from . import regex_working_set as re
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .library_search_templates import fixed_counted_library_search_effect_template


MAIN_PHASE_CAST_TEMPLATE = "fixed-main-phase-cast-replacement-v1"
MAIN_PHASE_CAST_ADDITIVE_TEMPLATE = "fixed-main-phase-cast-addendum-v1"
MAIN_PHASE_CAST_PREPARATION_TEMPLATE = "fixed-main-phase-cast-preparation-v1"
MAIN_PHASE_CAST_UNTAP_TEMPLATE = "fixed-main-phase-cast-target-untap-v1"
MAIN_PHASE_CAST_DISCARD_TEMPLATE = "fixed-main-phase-cast-target-discard-v1"


def _regex_compile(pattern, flags):
    return re.compile(pattern, flags)


def _regex_escape(text):
    return re.escape(text)


def _creature_cohort_addendum_template(default_text, tail):
    from .creature_cohort_addendum import creature_cohort_addendum_template

    return creature_cohort_addendum_template(default_text, tail)


def cast_origin_replacement_template(text, *, source_name, compile_component):
    return _native.cast_origin_spell_template(text, source_name, compile_component, globals())


def cast_origin_spell_compiler(compile_effect, *, source_name):
    def compile_spell_effect(text, **context):
        return _native.cast_origin_compiler_call(text, source_name, compile_effect, context, globals())

    return compile_spell_effect


def cast_main_phase_replacement_template(text, *, source_name, compile_component):
    return _native.main_phase_spell_template(text, source_name, compile_component, globals())
