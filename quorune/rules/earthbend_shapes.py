from __future__ import annotations

"""Adapt native terrain-animation validation to existing result owners."""

from ..native_rules import native as _native

from ..compiler.earthbend_templates import earthbend_tapped_basic_search, earthbend_target_schema, repeated_earthbend_target_schema
from ..earthbend_model import EARTHBEND_FINISH_OPERATION, EARTHBEND_MECHANIC, EARTHBEND_RETURN_OPERATION
from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY, PublicQueryAmountSpec
from ..replacement.immutable import thaw_value


def _fixed_life_node_capabilities(**scope):
    from .fixed_controller_effect_shapes import fixed_life_node_capabilities

    return fixed_life_node_capabilities(**scope)


def _fixed_library_search_node_capabilities(**scope):
    from .library_search_capability_shapes import fixed_library_search_node_capabilities

    return fixed_library_search_node_capabilities(**scope)


def _targeted_tap_state_node_capabilities(**scope):
    from .tap_state_capability_shapes import targeted_tap_state_node_capabilities

    return targeted_tap_state_node_capabilities(**scope)


def earthbend_descriptor_dependencies(effect):
    return _native.native_earthbend_descriptor(effect, globals())


def earthbend_node_capabilities(*, effects, target_schema, mechanic_ids):
    return _native.native_earthbend_capabilities(effects, target_schema, mechanic_ids, globals())


def is_closed_earthbend_program(program):
    return _native.native_closed_earthbend_program(program, globals())
