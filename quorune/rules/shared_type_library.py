"""Closed shared-type library instruction and canonical source-information facts."""
from collections.abc import Mapping

from .shared_type_library_model import (
    LAND_COUNT_MECHANIC, LAND_COUNT_TRIGGER_CAPABILITY, LAND_COUNT_RESULT_CAPABILITY,
    uses_land_count_reveal,
    SHARED_TYPE_LIBRARY_OPERATION,
    SHARED_TYPE_LIBRARY_MECHANIC,
    SharedTypeLibraryResult,
    SHARED_TYPE_REVEAL_CAST_CAPABILITY,
    uses_mandatory_shared_type_reveal,
)
from ..shared_creature_type_model import SharedCreatureTypeObject, canonical_creature_types
from ..continuous_effect_model import ContinuousObjectIdentity
from .rdup_5_common import controller_upkeep_condition, is_closed_node_capabilities_program


def shared_type_library_payload_dependencies(value):
    if not isinstance(value, Mapping) or value.get("op") != SHARED_TYPE_LIBRARY_OPERATION:
        return ()
    if set(value) != {"op", "player", "result"} or value["player"] != "$controller":
        raise ValueError("Shared-type library instruction must use its resolving controller")
    spec = SharedTypeLibraryResult.from_dict(value["result"])
    if spec.mandatory_reveal:
        return spec.capability_dependencies
    return tuple(sorted({*spec.capability_dependencies, "target.ability_source.current_or_lki"}))


def shared_type_library_node_capabilities(*, effects, target_schema, mechanic_ids):
    if len(effects) != 1 or target_schema is not None:
        return ()
    required = LAND_COUNT_MECHANIC if uses_land_count_reveal(effects[0]) else SHARED_TYPE_LIBRARY_MECHANIC
    if required not in mechanic_ids:
        return ()
    try:
        return shared_type_library_payload_dependencies(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()


def materialize_shared_type_library_source(host, item, effect):
    if (effect.get("op") != SHARED_TYPE_LIBRARY_OPERATION or uses_mandatory_shared_type_reveal(effect)
            or uses_land_count_reveal(effect)):
        return None
    return materialize_shared_type_source(host, item)


def materialize_shared_type_source(host, item):
    if item is None or item.kind not in {"activated_ability", "triggered_ability"}:
        raise ValueError("Shared-type inspection requires its original ability source")
    from ..target_source import stack_targeting_source, TargetingSourceBinding, TARGETING_SOURCE_CONTEXT
    raw = item.context.get(TARGETING_SOURCE_CONTEXT)
    binding = TargetingSourceBinding.from_dict(raw) if raw is not None else None
    source_id = item.source_object_id
    logical = item.context.get("source_logical_object_id")
    if binding is None or binding.object_id != source_id or binding.logical_object_id != logical or binding.zone != "battlefield":
        raise ValueError("Shared-type library source incarnation is not captured")
    facts = stack_targeting_source(host, item)
    if facts.subtypes is None:
        raise ValueError("Shared-type library source characteristics are unavailable")
    return SharedCreatureTypeObject(ContinuousObjectIdentity(source_id, logical),
        canonical_creature_types(facts.subtypes))


def land_count_reveal_program_dependencies(program):
    """Trust only both self subscriptions, with no copied upkeep or land-play permission."""
    from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition
    from ..replacement.immutable import FrozenMap

    source = {"field": "card", "op": "eq", "value": "$source.ref"}
    condition = fixed_event_subscription_condition((
        FixedEventSubscription("permanent.enter", source),
        FixedEventSubscription("creature.attacks", source),
    ))
    if ((program.event, program.active_zone) != ("permanent.enter", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition)
            or not {"current_ability_fragment_required", "fixed_multi_event_subscription"} <= set(program.coverage)
            or len(program.effects) != 1 or not uses_land_count_reveal(program.effects[0])
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None):
        raise ValueError("Revealed-top casting requires the complete enter-or-attack subscription")
    return shared_type_library_payload_dependencies(program.effects[0])


def mandatory_shared_type_cast_program_dependencies(program):
    from .effect_shape_walkers import nested_effects
    from ..replacement.immutable import thaw_value

    if ({LAND_COUNT_TRIGGER_CAPABILITY, LAND_COUNT_RESULT_CAPABILITY}.intersection(program.capability_dependencies)
            or any(uses_land_count_reveal(effect) for effect in nested_effects(program.effects))):
        return land_count_reveal_program_dependencies(program)
    if (SHARED_TYPE_REVEAL_CAST_CAPABILITY not in program.capability_dependencies
            and not any(uses_mandatory_shared_type_reveal(effect) for effect in nested_effects(program.effects))):
        return ()
    condition = controller_upkeep_condition()
    if ((program.event, program.active_zone) != ("step.begin", "battlefield")
            or thaw_value(program.event_condition) != condition or len(program.effects) != 1
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None
            or not uses_mandatory_shared_type_reveal(program.effects[0])):
        raise ValueError("The mandatory shared-type reveal requires its exact controller upkeep trigger")
    return shared_type_library_payload_dependencies(program.effects[0])


def is_closed_shared_type_library_program(program):
    if len(program.effects) == 1 and uses_land_count_reveal(program.effects[0]):
        from .rdup_5_common import is_closed_typed_program
        return is_closed_typed_program(land_count_reveal_program_dependencies, program)
    return is_closed_node_capabilities_program(shared_type_library_node_capabilities, program)
