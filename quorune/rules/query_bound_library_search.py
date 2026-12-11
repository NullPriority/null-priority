from __future__ import annotations

"""Seal one public query maximum in the existing stack amount cache."""

from collections.abc import Mapping
from ..library_search_model import (
    QueryBoundLibrarySearchSpec,QUERY_BOUND_SEARCH_RESOLVED,
)
from ..query_effect_amount_model import freeze_query_bound_search_amount
from ..scalar_effect_amount_model import ScalarEffectAmountSpec
from ..scalar_effect_amounts import resolve_scalar_effect_amount
from ..semantic_runtime.query_effect_amounts import resolve_public_query_amount
from ..errors import GameRuleError


from ..query_effect_amount_model import SOURCE_DEATH_POWER_SEARCH_CAPABILITY
SOURCE_DEATH_POWER_SEARCH_TEMPLATE = "source-death-power-basic-land-search-v1"


def source_death_power_search_spec():
    from ..query_effect_amount_model import source_death_power_search_amount

    return QueryBoundLibrarySearchSpec(source_death_power_search_amount(), "battlefield", False, False)


def source_death_power_search_dependencies():
    return (*source_death_power_search_spec().capabilities(), "trigger.event.normalized_zone_change",
            "trigger.effect.fixed_event", "trigger.placement.apnap")


def source_death_power_search_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import FrozenMap
    from .effect_shape_walkers import nested_effects

    expected = source_death_power_search_spec().effect()
    if (SOURCE_DEATH_POWER_SEARCH_CAPABILITY not in program.capability_dependencies
            and program.provenance.get("template_id") != SOURCE_DEATH_POWER_SEARCH_TEMPLATE
            and not any(effect.get("op") == "search" and FrozenMap(effect.get("bound") or {})
                        == FrozenMap(expected["bound"]) for effect in nested_effects((program.effects, program.target_schema)))):
        return ()
    if ((program.event, program.active_zone) != ("creature.dies.self", "battlefield")
            or not program.ability_id.startswith("trigger:") or len(program.effects) != 1
            or FrozenMap(program.effects[0]) != FrozenMap(expected)
            or program.event_condition is not None or program.target_schema is not None
            or program.cost_schema is not None or program.trigger_limit is not None or program.handlers
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("The basic-land search requires its original untargeted source-death event")
    return source_death_power_search_dependencies()


def materialize_query_bound_search(host,item,effect,instruction_pointer):
    try:
        spec=QueryBoundLibrarySearchSpec.from_effect(effect,allow_resolved=True)
        if type(instruction_pointer) is not int or instruction_pointer<0:
            raise ValueError('Search quantity requires its exact instruction pointer')
        binding='query-search:'+str(instruction_pointer)
        frozen = freeze_query_bound_search_amount(spec.amount, binding)
        if isinstance(frozen, ScalarEffectAmountSpec):
            cache_key = 'declared_scalar_amounts'
            resolve_amount = resolve_scalar_effect_amount
        else:
            cache_key = 'declared_public_amounts'
            resolve_amount = resolve_public_query_amount
        if QUERY_BOUND_SEARCH_RESOLVED in effect:
            cache = item.context.get(cache_key)
            if (effect[QUERY_BOUND_SEARCH_RESOLVED] != frozen.to_dict()
                    or not isinstance(cache, Mapping) or binding not in cache):
                raise ValueError('Saved search quantity has no matching frozen stack value')
        maximum = max(0, resolve_amount(host, frozen.to_dict(), item))
        if QUERY_BOUND_SEARCH_RESOLVED in effect:
            if effect['count']['maximum']!=maximum:
                raise ValueError('Saved search maximum differs from its frozen public value')
            return dict(effect)
        return spec.resolved_effect(maximum,frozen)
    except (ValueError,TypeError,KeyError) as exc:raise GameRuleError(str(exc)) from exc
