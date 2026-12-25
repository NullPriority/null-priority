"""Connect native library procedures to the existing typed compiler adapters."""

from copy import deepcopy
from dataclasses import dataclass

from ..native_rules import native as _native

from ..resolution_conditions import (
    RESOLUTION_CONDITION_MECHANIC, cast_fact_result_is_fixed, resolution_condition_is_closed,
)
from . import regex_working_set as re
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .public_state_queries import fixed_public_state_condition


@dataclass(frozen=True, slots=True)
class LiteralProcedureVariant:
    normal: str
    alternative: str
    condition: str

    def expanded(self):
        return _native.expand_library_procedure(self)


def _regex_compile(pattern, flags):
    return re.compile(pattern, flags)


def _regex_sub(pattern, replacement, body, *, flags):
    return re.sub(pattern, replacement, body, flags=flags)


def literal_procedure_variant(text):
    return _native.literal_library_procedure(text, globals())


def compiled_procedure_branches(variant, compile_component):
    return _native.compile_library_procedure_branches(variant, compile_component, globals())


def public_procedure_variant(text, *, source_name, compile_component):
    return _native.public_library_procedure(text, source_name, compile_component, globals())
