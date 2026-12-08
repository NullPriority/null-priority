from __future__ import annotations

"""Resolve a legendary permanent search against the original activator's power."""

from ..library_search_model import (
    FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,
    EMPTY_SOURCE_POWER_SEARCH_FIELD, FixedCountedLibrarySearchTemplate, TARGET_NAME_PERMANENT_TYPES,
)
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec
from .effect_shape_walkers import contains_nested_key


FIELD = "legendary_permanent_source_power_search"
CAPABILITY = "library.search.legendary_permanent_below_source_power"
MECHANIC = "legendary-permanent-search-below-live-source-power"
TEMPLATE = "untargeted-legendary-permanent-search-source-power-v1"
DEPENDENCIES = (CAPABILITY, FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, SCALAR_AMOUNT_CAPABILITY)
POWER = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, "power")


def _fixed_search(maximum):
    selector = (
        {EMPTY_SOURCE_POWER_SEARCH_FIELD: True}
        if maximum is None else
        {"types_any": list(TARGET_NAME_PERMANENT_TYPES), "supertypes": ["legendary"], "mana_value": {"maximum": maximum}}
    )
    return FixedCountedLibrarySearchTemplate(1, False, FrozenMap(selector), "battlefield", False).effect()


def source_power_search_template():
    return (
        TEMPLATE, ({**_fixed_search(0), FIELD: POWER.to_dict()},), None,
        (MECHANIC, FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID),
    )


def is_source_power_search_shape(effects, target_schema, active_zone):
    return (active_zone == "battlefield" and target_schema is None and len(effects) == 1
            and FrozenMap(effects[0]) == FrozenMap(source_power_search_template()[1][0]))


def _validate_source_power_activation(program):
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    if (program.event != "activate" or program.event_condition is not None or program.trigger_limit is not None
            or len(program.handlers) != 1
            or program.provenance.get("template_id") != TEMPLATE or MECHANIC not in program.coverage
            or not is_source_power_search_shape(program.effects, program.target_schema, program.active_zone)):
        raise ValueError("A legendary power search requires its exact original untargeted activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key
            or FrozenMap(activated_ability_cost(ability)) != FrozenMap(program.cost_schema or {})):
        raise ValueError("A legendary power search lost its original catalog price")
    return DEPENDENCIES


def is_closed_source_power_legendary_search_program(program):
    if CAPABILITY not in program.capability_dependencies:
        return False
    try:
        return set(_validate_source_power_activation(program)) <= set(program.capability_dependencies)
    except (TypeError, ValueError, KeyError):
        return False


def source_power_legendary_search_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    if program.requires_arbiter:
        raise ValueError("A legendary power search requires its original trusted activation")
    return _validate_source_power_activation(program)


def bind_source_power_legendary_search(host, item, effect, *, instruction_pointer):
    from ..scalar_effect_amounts import resolve_scalar_effect_amount

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (not native.source_power_search_instruction_pointer(instruction_pointer)
            or not native.source_power_legendary_search_frame(item)
            or program is None or not host.semantic_program_is_current_trusted(program)
            or CAPABILITY not in program.capability_dependencies
            or not source_power_legendary_search_dependencies(program)
            or FrozenMap(effect) != FrozenMap(program.effects[0])):
        raise ValueError("A legendary power search must retain its original resolving activation")
    power = resolve_scalar_effect_amount(host, effect[FIELD], item, use_phased_source_lki=True)
    return _fixed_search(native.source_power_legendary_search_maximum(power))
