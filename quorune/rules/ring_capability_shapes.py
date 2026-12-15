"""Capability gate for the exact source-bound Ring instruction shape."""
from __future__ import annotations

from ..native_rules import native
from ..replacement.immutable import FrozenMap

from ..ring_model import RING_MECHANIC, RING_TEMPTATION_CAPABILITY, RING_TEMPTATION_OPERATION


RING_LEGENDARY_COLOR_SEARCH_CAPABILITY = "library.search.legendary_creature_shared_color_after_ring"
RING_COLOR_SEARCH_FIELD = "ring_legendary_color_search_version"
RING_COLOR_SEARCH_MECHANIC = "fixed-ring-then-legendary-creature-color-search"


def _counted_color_search(colors):
    from ..library_search_model import EMPTY_SHARED_COLOR_SEARCH_FIELD, FixedCountedLibrarySearchTemplate

    selector = {"colors_any": tuple(colors)} if colors else {EMPTY_SHARED_COLOR_SEARCH_FIELD: True}
    return FixedCountedLibrarySearchTemplate(1, False, FrozenMap(selector), "hand", True).effect()


def ring_legendary_color_search_effects():
    return ({"op": RING_TEMPTATION_OPERATION, "player": "$controller"},
            {**_counted_color_search(()), RING_COLOR_SEARCH_FIELD: 1})


def ring_legendary_color_search_dependencies(effects, target_schema, mechanics):
    from ..library_search_model import FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID

    if (target_schema is not None or RING_COLOR_SEARCH_MECHANIC not in mechanics or len(effects) != 2
            or not native.owned_ring_instruction(effects[0], RING_TEMPTATION_OPERATION)
            or not native.declared_ring_color_search_version(effects[1], RING_COLOR_SEARCH_FIELD)
            or FrozenMap(effects[1]) != FrozenMap(ring_legendary_color_search_effects()[1])):
        return ()
    return RING_TEMPTATION_CAPABILITY, RING_LEGENDARY_COLOR_SEARCH_CAPABILITY, FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID


def ring_color_search_runtime_dependencies(program):
    from .effect_shape_walkers import contains_nested_key

    if (RING_LEGENDARY_COLOR_SEARCH_CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers, program.target_schema), RING_COLOR_SEARCH_FIELD)):
        return ()
    if program.requires_arbiter or not native.original_ring_color_search_program(program):
        raise ValueError("The legendary-color search requires its original resolving Ring spell")
    required = ring_legendary_color_search_dependencies(program.effects, program.target_schema, program.coverage)
    if not required:
        raise ValueError("The Ring spell requires the exact ordered Ring choice and private shared-color search")
    return required


def is_closed_graveyard_ring_activation(program):
    if (program.event != "activate" or program.active_zone != "graveyard"
            or RING_MECHANIC not in program.coverage or program.event_condition is not None
            or program.trigger_limit is not None or len(program.handlers) != 1):
        return False
    from ..compiler.activated_costs import activated_ability_cost, activated_ability_cost_capabilities
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1:
        return False
    ability, = abilities
    if (not ability.exile_source or not ability.sorcery_speed or ability.mana_ability
            or ability.zones != ("graveyard",) or ability.target_schema is not None
            or not ability.compiled_cost or ability.builtin_semantic_key != program.key
            or FrozenMap(activated_ability_cost(ability)) != FrozenMap(program.cost_schema or {})):
        return False
    required = ring_temptation_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return required == (RING_TEMPTATION_CAPABILITY,) and {
        *required, "activation.source_zone_change.fixed", *activated_ability_cost_capabilities(ability),
    }.issubset(program.capability_dependencies)


def is_closed_ring_color_search_program(program):
    if RING_LEGENDARY_COLOR_SEARCH_CAPABILITY not in program.capability_dependencies:
        return False
    if not native.original_ring_color_search_program(program):
        return False
    required = ring_legendary_color_search_dependencies(program.effects, program.target_schema, program.coverage)
    return bool(required) and set(required).issubset(program.capability_dependencies)


def bind_ring_legendary_color_search(host, item, effect):
    from ..object_predicate import ObjectQuerySpec
    from ..object_query import object_matches_query

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not native.original_ring_color_search_item(item) or not ring_color_search_runtime_dependencies(program)
            or RING_LEGENDARY_COLOR_SEARCH_CAPABILITY not in program.capability_dependencies
            or FrozenMap(effect) != FrozenMap(program.effects[1])):
        raise ValueError("The legendary-color search lost its original Ring spell authority")
    actor = item.controller
    subjects = ObjectQuerySpec(zones=("battlefield",), controller=actor, types_all=("creature",), supertypes_all=("legendary",))
    rows = tuple(row for row in host.affected_permanent_object_rows(actor) if object_matches_query(row, subjects))
    return _counted_color_search(native.legendary_color_search_union(rows))


def ring_temptation_node_capabilities(*, effects, target_schema, mechanic_ids):
    if RING_COLOR_SEARCH_MECHANIC in mechanic_ids:
        return ring_legendary_color_search_dependencies(effects, target_schema, mechanic_ids)
    if target_schema is not None or RING_MECHANIC not in mechanic_ids or len(effects) != 1:
        return ()
    return (RING_TEMPTATION_CAPABILITY,) if native.owned_ring_instruction(effects[0], RING_TEMPTATION_OPERATION) else ()
