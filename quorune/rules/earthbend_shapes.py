from __future__ import annotations

from collections.abc import Mapping

from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
from ..compiler.earthbend_templates import (
    EARTHBEND_GROUP_TARGETS, earthbend_tapped_basic_search, earthbend_target_schema, repeated_earthbend_target_schema,
)
from ..earthbend_model import (
    EARTHBEND_CAPABILITY, EARTHBEND_FINISH_OPERATION, EARTHBEND_MECHANIC,
    EARTHBEND_OPERATION, EARTHBEND_RETURN_OPERATION,
)
from ..object_predicate import ObjectQuerySpec
from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY, PublicQueryAmountSpec
from ..replacement.immutable import thaw_value


_ADDITIVE_LAND_TYPE_HAND_COUNT = PublicQueryAmountSpec(
    CharacteristicQuantitySpec(CharacteristicQuantityScope.CONTROLLER_ZONE, ObjectQuerySpec(zones=("hand",))),
)


def _additive_land_type_amount_is_closed(amount: object) -> bool:
    if type(amount) is int:
        return True
    try:
        return PublicQueryAmountSpec.from_dict(amount) == _ADDITIVE_LAND_TYPE_HAND_COUNT
    except (TypeError, ValueError):
        return False


def earthbend_descriptor_dependencies(effect: Mapping) -> tuple[str, ...]:
    if not isinstance(effect, Mapping):
        raise ValueError("Earthbend instructions must be objects")
    operation = effect.get("op")
    if operation in (EARTHBEND_FINISH_OPERATION, EARTHBEND_RETURN_OPERATION):
        raise ValueError("Earthbend continuations require committed game events")
    if operation != EARTHBEND_OPERATION:
        return ()
    if set(effect) != {"op", "target", "amount"} or effect["target"] not in ("$target.0", *EARTHBEND_GROUP_TARGETS):
        raise ValueError("Earthbend requires its one announced land target")
    amount = effect["amount"]
    if type(amount) is int and amount >= 0:
        return (EARTHBEND_CAPABILITY,)
    from .controller_public_counter_amount import (
        CONTROLLER_PUBLIC_COUNTER_COUNT_CAPABILITY, ControllerPublicCounterCount, uses_controller_public_counter_count,
    )

    if uses_controller_public_counter_count(amount):
        if effect["target"] != "$target.0":
            raise ValueError("The controller counter amount requires one ordinary Earthbend target")
        ControllerPublicCounterCount.from_dict(amount)
        return EARTHBEND_CAPABILITY, CONTROLLER_PUBLIC_COUNTER_COUNT_CAPABILITY
    spec = PublicQueryAmountSpec.from_dict(amount)
    if spec.schema_version != 1 or spec.coefficient not in (1, 2):
        raise ValueError("Earthbend requires an independently resolved nonnegative quantity")
    return EARTHBEND_CAPABILITY, PUBLIC_QUERY_AMOUNT_CAPABILITY


def _repeated_earthbend_capabilities(effects, mechanic_ids):
    if len(effects) not in (2, 3):
        return ()
    required = {"target.revalidate_resolution"}
    for effect, target in zip(effects[:2], EARTHBEND_GROUP_TARGETS, strict=True):
        if effect.get("target") != target or type(effect.get("amount")) is not int:
            return ()
        dependencies = earthbend_descriptor_dependencies(effect)
        if not dependencies:
            return ()
        required.update(dependencies)
    if len(effects) == 3:
        from .fixed_controller_effect_shapes import fixed_life_node_capabilities

        life = fixed_life_node_capabilities(
            effects=effects[2:], target_schema=None, mechanic_ids=mechanic_ids,
        )
        if not life or effects[2].get("op") != "life" or effects[2].get("player") != "$controller":
            return ()
        required.update(life)
    return tuple(sorted(required))


def earthbend_node_capabilities(*, effects, target_schema, mechanic_ids):
    if EARTHBEND_MECHANIC not in mechanic_ids or not effects or not isinstance(target_schema, Mapping):
        return ()
    if any(not isinstance(effect, Mapping) for effect in effects):
        return ()
    schema = thaw_value(target_schema)
    try:
        if schema == repeated_earthbend_target_schema():
            if any(type(group["count"]) is not int for group in schema["groups"]):
                return ()
            return _repeated_earthbend_capabilities(effects, mechanic_ids)
        if schema != earthbend_target_schema() or type(schema.get("count")) is not int:
            return ()
        if effects[0].get("target") != "$target.0":
            return ()
        required = earthbend_descriptor_dependencies(effects[0])
    except (TypeError, ValueError):
        return ()
    if not required:
        return ()
    if len(effects) == 1:
        return (*required, "target.revalidate_resolution")
    from .controller_public_counter_amount import CONTROLLER_PUBLIC_COUNTER_COUNT_CAPABILITY

    if CONTROLLER_PUBLIC_COUNTER_COUNT_CAPABILITY in required or len(effects) != 2:
        return ()
    if effects[1].get("op") == "search":
        return _earthbend_search_dependencies(effects, mechanic_ids, required)
    if effects[1].get("op") == "apply_source_characteristics_until_end_of_turn":
        from .resolution_characteristic_shapes import fixed_resolution_characteristic_capabilities

        characteristics = effects[1].get("characteristics")
        if (
            not _additive_land_type_amount_is_closed(effects[0].get("amount"))
            or not isinstance(characteristics, Mapping)
            or characteristics.get("duration") != "zone_object"
            or characteristics.get("retain_other_land_types") is not True
        ):
            return ()
        additive = fixed_resolution_characteristic_capabilities(
            effects=effects[1:], target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
        return tuple(sorted({*required, *additive})) if additive else ()
    if effects[1] != {"op": "untap", "card": "$target.0"}:
        return ()
    from .tap_state_capability_shapes import targeted_tap_state_node_capabilities

    untap = targeted_tap_state_node_capabilities(
        effects=effects[1:], target_schema=target_schema, mechanic_ids=mechanic_ids,
    )
    return tuple(sorted({*required, *untap})) if untap else ()


def _earthbend_search_dependencies(effects, mechanic_ids, required):
    from .library_search_capability_shapes import fixed_library_search_node_capabilities

    search = earthbend_tapped_basic_search()
    if search is None or type(effects[0].get("amount")) is not int or thaw_value(effects[1:]) != thaw_value(search[1]):
        return ()
    owned = fixed_library_search_node_capabilities(effects=effects[1:], target_schema=None, mechanic_ids=mechanic_ids)
    return tuple(sorted({*required, "target.revalidate_resolution", *owned})) if owned else ()


def is_closed_earthbend_program(program):
    required = earthbend_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(required) and set(required).issubset(program.capability_dependencies)
