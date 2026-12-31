"""Bind an announced X to closed mana-value target domains."""

from __future__ import annotations

from ..native_rules import native
AnnouncedManaValueTargets = native.AnnouncedManaValueTargets

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import replace
from typing import Any

from ..activation_x import (
    ANNOUNCED_ACTIVATION_X_CAPABILITY, CONTROLLED_LAND_RETURN_X_COST, controlled_land_return_x_choice,
)
from .announced_energy_reanimation import (
    CAPABILITY as ENERGY_REANIMATION_CAPABILITY, ENERGY_REANIMATION_X_EQUAL,
    energy_reanimation_target_scope, exact_energy_reanimation_price,
)
from ..replacement.immutable import thaw_value
from ..target_cardinality import ANY_NUMBER_TARGET_CAPABILITY, selected_target_count_descriptor, validate_selected_target_count
from ..targets import target_plan


ANNOUNCED_MANA_VALUE_LIMIT = "announced_mana_value_limit"
ANNOUNCED_MANA_VALUE_TARGET_CAPABILITY = "target.mana_value.announced_cast_x"
CAST_X_EQUALITY_CAPABILITY = "target.mana_value.announced_cast_x_equal"
OWN_GRAVEYARD_MANA_VALUE_CAPABILITY = "target.mana_value.announced_own_graveyard_x"
DISTINCT_GRAVEYARD_MANA_VALUE_CAPABILITY = "target.mana_value.announced_distinct_own_graveyard_x"
DISTINCT_REANIMATION_RESULT_VERSION = 2
ACTIVATION_GRAVEYARD_MANA_VALUE_CAPABILITY = "target.mana_value.announced_activation_own_graveyard_x"
_CAST_X_LIMIT = {"schema_version": 1, "parameter": "x", "comparison": "at_most"}
_CAST_X_RETURN_EQUAL = {"schema_version": 5, "parameter": "x", "comparison": "equal", "scope": "nonland_permanent"}
_CAST_X_CREATURE_RETURN_EQUAL = {
    "schema_version": 7, "parameter": "x", "comparison": "equal", "scope": "battlefield_creature",
}
_CAST_X_SPELL_EQUAL = {"schema_version": 8, "parameter": "x", "comparison": "equal", "scope": "stack_spell"}
_OWN_GRAVEYARD_X_LIMIT = {"schema_version": 2, "parameter": "x", "comparison": "at_most",
                          "scope": "own_graveyard_creature"}
_ACTIVATION_X_EQUAL = {"schema_version": 3, "parameter": "x", "comparison": "equal",
                       "scope": "noncreature_artifact"}
_ACTIVATION_ARTIFACT_OR_CREATURE_X_EQUAL = {
    "schema_version": 9, "parameter": "x", "comparison": "equal",
    "scope": "artifact_or_creature",
}
_ACTIVATION_NONBLACK_CREATURE_X_EQUAL = {
    "schema_version": 10, "parameter": "x", "comparison": "equal",
    "scope": "nonblack_creature",
}
_DISTINCT_OWN_GRAVEYARD_X_LIMIT = {
    "schema_version": 4, "parameter": "x", "comparison": "at_most",
    "scope": "distinct_own_graveyard_creatures",
}
_OWN_GRAVEYARD_CREATURE_GROUP = {
    "zones": ["graveyard"], "categories": ["card"], "owner_relation": "you", "types_any": ["creature"],
}
_ACTIVATION_GRAVEYARD_X_LIMIT = {"schema_version": 4, "parameter": "x", "comparison": "at_most",
                                 "scope": "own_graveyard_artifact_or_enchantment"}
_ACTIVATION_SAGA_X_EQUAL = {"schema_version": 5, "parameter": "x", "comparison": "equal",
                            "scope": "own_graveyard_saga"}
_NAMED_COUNTER_CREATURE_LIMIT = {"schema_version": 6, "parameter": "x", "comparison": "at_most",
                                "scope": "battlefield_creature_paid_named_counters"}
_FIXED_LIMIT_FIELDS = {"mana_value", "mana_value_min", "mana_value_max", "mana_value_equal"}
_ARTIFACT_DESTROY_PRICE = {
    "text": "{X}{X}{1}", "mana": {"GENERIC": 1, **dict.fromkeys("WUBRGC", 0)},
    "complex_symbols": [], "tap_source": False, "untap_source": False,
    "discard_source": False, "sacrifice_source": False, "exile_source": False,
    "life_payment": 0, "energy_payment": 0, "loyalty_delta": None,
    "source_counter_removal_cost": None, "choices": [], "uncompiled_costs": [],
    "announced_x_symbols": 2,
}
_NONBLACK_CREATURE_DESTROY_PRICE = {
    **_ARTIFACT_DESTROY_PRICE,
    "text": "{X}{X}{B}",
    "mana": {**_ARTIFACT_DESTROY_PRICE["mana"], "GENERIC": 0, "B": 1},
}


def exact_artifact_destruction_price(cost_schema) -> bool:
    return AnnouncedManaValueTargets.exact_price(cost_schema, "artifact")


def exact_nonblack_creature_destruction_price(cost_schema) -> bool:
    return AnnouncedManaValueTargets.exact_price(cost_schema, "nonblack_creature")


def exact_land_return_x_activation_price(cost_schema) -> bool:
    return AnnouncedManaValueTargets.exact_price(cost_schema, "land")


def exact_saga_return_x_activation_price(cost_schema) -> bool:
    return AnnouncedManaValueTargets.exact_price(cost_schema, "saga")


def has_activation_graveyard_mana_value_limit(schema) -> bool:
    return AnnouncedManaValueTargets.is_scope(schema, "_ACTIVATION_GRAVEYARD_X_LIMIT")


def has_activation_saga_graveyard_mana_value_equality(schema) -> bool:
    return AnnouncedManaValueTargets.is_scope(schema, "_ACTIVATION_SAGA_X_EQUAL")


def saga_activation_graveyard_schema():
    return AnnouncedManaValueTargets.saga_schema()


def has_activation_mana_value_target(schema) -> bool:
    return AnnouncedManaValueTargets.activation(schema)


def has_named_counter_creature_limit(schema):
    return AnnouncedManaValueTargets.is_scope(schema, "_NAMED_COUNTER_CREATURE_LIMIT")


def named_counter_creature_bounce_schema():
    return AnnouncedManaValueTargets.named_schema()


def has_energy_reanimation_target(schema) -> bool:
    return AnnouncedManaValueTargets.is_scope(schema, "ENERGY_REANIMATION_X_EQUAL")


def has_activation_mana_value_equality(schema) -> bool:
    return (AnnouncedManaValueTargets.is_scope(schema, "_ACTIVATION_X_EQUAL")
            or AnnouncedManaValueTargets.is_scope(schema, "_ACTIVATION_ARTIFACT_OR_CREATURE_X_EQUAL")
            or AnnouncedManaValueTargets.is_scope(schema, "_ACTIVATION_NONBLACK_CREATURE_X_EQUAL")
            or AnnouncedManaValueTargets.is_scope(schema, "ENERGY_REANIMATION_X_EQUAL"))


def has_cast_x_equality(schema) -> bool:
    return (AnnouncedManaValueTargets.is_scope(schema, "_CAST_X_RETURN_EQUAL")
            or AnnouncedManaValueTargets.is_scope(schema, "_CAST_X_SPELL_EQUAL")
            or AnnouncedManaValueTargets.is_scope(schema, "_CAST_X_CREATURE_RETURN_EQUAL"))


def declare_cast_x_equality(fixed_schema):
    return AnnouncedManaValueTargets.declare(fixed_schema, "_CAST_X_RETURN_EQUAL")


def declare_cast_x_creature_equality(fixed_schema):
    return AnnouncedManaValueTargets.declare(fixed_schema, "_CAST_X_CREATURE_RETURN_EQUAL")


def declare_cast_x_spell_equality(fixed_schema):
    return AnnouncedManaValueTargets.declare(fixed_schema, "_CAST_X_SPELL_EQUAL")


def distinct_own_graveyard_mana_value_schema() -> dict[str, Any]:
    return AnnouncedManaValueTargets.distinct_schema()


def has_distinct_own_graveyard_mana_value_limit(schema: Mapping[str, Any]) -> bool:
    return AnnouncedManaValueTargets.is_scope(schema, "_DISTINCT_OWN_GRAVEYARD_X_LIMIT")


def bind_announced_mana_value_limit(
    schema: Mapping[str, Any], announced_x: int, *, activation: bool = False,
) -> dict[str, Any]:
    return AnnouncedManaValueTargets.bind(schema, announced_x, activation)


def declare_announced_mana_value_limit(fixed_schema: Mapping[str, Any]) -> dict[str, Any]:
    return AnnouncedManaValueTargets.declare(fixed_schema, "_CAST_X_LIMIT")


def declare_own_graveyard_mana_value_limit(fixed_schema: Mapping[str, Any]):
    return AnnouncedManaValueTargets.declare(fixed_schema, "_OWN_GRAVEYARD_X_LIMIT")


def declare_activation_graveyard_mana_value_limit(fixed_schema: Mapping[str, Any]) -> dict[str, Any]:
    return AnnouncedManaValueTargets.declare(fixed_schema, "_ACTIVATION_GRAVEYARD_X_LIMIT")


def declare_activation_mana_value_equality(fixed_schema: Mapping[str, Any]) -> dict[str, Any]:
    return AnnouncedManaValueTargets.declare(fixed_schema, "_ACTIVATION_X_EQUAL")


def declare_activation_artifact_or_creature_mana_value_equality(fixed_schema: Mapping[str, Any]) -> dict[str, Any]:
    return AnnouncedManaValueTargets.declare(fixed_schema, "_ACTIVATION_ARTIFACT_OR_CREATURE_X_EQUAL")


def declare_activation_nonblack_creature_mana_value_equality(fixed_schema: Mapping[str, Any]) -> dict[str, Any]:
    return AnnouncedManaValueTargets.declare(fixed_schema, "_ACTIVATION_NONBLACK_CREATURE_X_EQUAL")


def has_announced_mana_value_limit(schema: Any) -> bool:
    if isinstance(schema, Mapping):
        limit = schema.get(ANNOUNCED_MANA_VALUE_LIMIT)
        if isinstance(limit, Mapping) and limit.get("scope") == "public_graveyard_creature":
            from .variable_mv_gy_exile_token import MANA_VALUE_EQUAL_X_PREDICATE

            if thaw_value(limit) == MANA_VALUE_EQUAL_X_PREDICATE:
                return False
    return AnnouncedManaValueTargets.has(schema)


def announced_mana_value_capability(schema: Mapping[str, Any]) -> str:
    return AnnouncedManaValueTargets.capability(schema)


def distinct_graveyard_reanimation_effect() -> dict[str, Any]:
    return AnnouncedManaValueTargets.distinct_effect()


def uses_distinct_graveyard_reanimation(effect: Mapping[str, Any]) -> bool:
    from ..query_effect_amount_model import CastXAmountSpec

    if (
        effect.get("op") == "reanimate_targets"
        and type(effect.get("schema_version")) is int
        and effect.get("schema_version") == 2
        and effect.get("announced_target_count") is True
        and effect.get("battlefield_controller") == "actor"
        and effect.get("battlefield_tapped") is False
        and isinstance(effect.get("maximum_targets"), Mapping)
        and dict(effect["maximum_targets"]) == CastXAmountSpec().to_dict()
    ):
        return False
    return AnnouncedManaValueTargets.uses_distinct(effect)


def project_announced_mana_value_target(effects, schema, mechanics):
    return AnnouncedManaValueTargets.project_target(effects, schema, mechanics)


def project_announced_target_program(program):
    return AnnouncedManaValueTargets.project_program(program)


def announced_mana_value_node_capabilities(*, effects, target_schema, mechanics, cost_schema):
    return AnnouncedManaValueTargets.node(effects, target_schema, mechanics, cost_schema)
