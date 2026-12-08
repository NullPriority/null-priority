from __future__ import annotations

"""Adapt native terrain-animation grammar to existing query and effect owners."""

import _quorune_rules_native as _native

from ..earthbend_model import EARTHBEND_MECHANIC
from ..query_effect_amount_model import PublicQueryAmountSpec
from . import regex_working_set as re
from .direct_target import direct_permanent_target_spec
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .live_battlefield_quantities import resolution_quantity


EARTHBEND_GROUP_TARGETS = _native.EARTHBEND_GROUP_TARGETS


def _regex_compile(pattern, flags):
    return re.compile(pattern, flags)


def _regex_escape(text):
    return re.escape(text)


def _fixed_library_search_effect_template(text):
    from .library_search_templates import fixed_library_search_effect_template

    return fixed_library_search_effect_template(text)


def earthbend_target_schema() -> dict:
    return _native.native_earthbend_schema(globals())


def repeated_earthbend_target_schema() -> dict:
    return _native.native_grouped_earthbend_schema(globals())


def earthbend_tapped_basic_search():
    return _native.native_earthbend_search(globals())


def earthbend_effect_template(text, *, source_name):
    return _native.native_earthbend_template(text, source_name, globals())


def controller_counter_earthbend_result(binding, body):
    return _native.native_controller_attack_earthbend(binding, body, globals())
