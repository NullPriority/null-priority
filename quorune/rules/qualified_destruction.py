"""Stable subtype identity and host adapters for native destruction rules."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any

from ..affected_permanents import AffectedPermanentSetSpec
from ..native_rules import native
from ..object_predicate import ObjectQuerySpec
from ..object_query import ObjectQueryResult
from ..query_effect_amount_model import CastXAmountSpec


QUALIFIED_DESTRUCTION_CAPABILITY = "permanent.destroy.qualified_fixed_set"
COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_KIND = "combat_damaged_controller_mana_value_destruction"
COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_CAPABILITY = "permanent.destroy.combat_damaged_controller_mana_value"
COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_TEMPLATE = "combat-damaged-controller-mana-value-destruction-v1"
TARGET_RELATIVE_POWER_DESTRUCTION_KIND = "target_relative_power_destruction"
TARGET_RELATIVE_POWER_DESTRUCTION_CAPABILITY = "permanent.destroy.target_relative_power_set"
TARGET_RELATIVE_POWER_DESTRUCTION_DEPENDENCIES = (
    TARGET_RELATIVE_POWER_DESTRUCTION_CAPABILITY, "permanent.destroy.fixed_set", "target.revalidate_resolution",
)
SAME_NAME_ANCHORED_DESTRUCTION_KIND = "same_name_anchored_destruction"
SAME_NAME_ANCHORED_DESTRUCTION_CAPABILITY = "permanent.destroy.same_name_anchored_set"
SAME_NAME_ANCHORED_DESTRUCTION_TEMPLATE = "same-name-anchored-destruction-v1"
SAME_NAME_ANCHORED_DESTRUCTION_DEPENDENCIES = (
    SAME_NAME_ANCHORED_DESTRUCTION_CAPABILITY, "permanent.destroy.fixed_set", "target.revalidate_resolution",
)
SOURCE_INCARNATION_EXCLUSION_FIELD = "source_incarnation_exclusion_version"
SOURCE_INCARNATION_EXCLUDING_SET = AffectedPermanentSetSpec(query=ObjectQuerySpec(zones=("battlefield",)), exclude_source=True)
OTHER_CREATURES_SET = AffectedPermanentSetSpec(
    query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)), exclude_source=True
)

_rules = native.QualifiedDestruction


@dataclass(frozen=True, slots=True, init=False)
class CombatDamagedControllerDestructionSpec(AffectedPermanentSetSpec):
    controllers: tuple[str, ...] | None

    def __init__(self, value: int | CastXAmountSpec, controllers: tuple[str, ...] | None = None):
        _rules.init_combat(self, value, controllers)

    def to_dict(self) -> dict[str, Any]:
        return _rules.set_to_dict(self, COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_KIND)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> CombatDamagedControllerDestructionSpec:
        return _rules.set_from_dict(cls, value, COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_KIND)


class RelativePowerDestructionScope(str, Enum):
    GREATER = "greater"
    LESS_THAN_CONTROLLED = "less_than_controlled"


@dataclass(frozen=True, slots=True, init=False)
class RelativePowerDestructionSetSpec(AffectedPermanentSetSpec):
    scope: RelativePowerDestructionScope
    target_ref: str

    def __init__(self, scope: RelativePowerDestructionScope, target_ref: str):
        _rules.init_targeted(self, TARGET_RELATIVE_POWER_DESTRUCTION_KIND, scope, target_ref)

    @property
    def target_must_be_controlled(self) -> bool:
        return self.scope is RelativePowerDestructionScope.LESS_THAN_CONTROLLED

    def target_schema(self) -> dict[str, Any]:
        return _rules.target_schema(TARGET_RELATIVE_POWER_DESTRUCTION_KIND, self.target_must_be_controlled)

    def to_dict(self) -> dict[str, Any]:
        return _rules.set_to_dict(self, TARGET_RELATIVE_POWER_DESTRUCTION_KIND)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> RelativePowerDestructionSetSpec:
        return _rules.set_from_dict(cls, value, TARGET_RELATIVE_POWER_DESTRUCTION_KIND)


@dataclass(frozen=True, slots=True, init=False)
class SameNameAnchoredDestructionSetSpec(AffectedPermanentSetSpec):
    target_ref: str
    stack_ref: str
    permanent_type: str | None

    def __init__(self, target_ref: str, stack_ref: str, permanent_type: str | None = None):
        _rules.init_targeted(self, SAME_NAME_ANCHORED_DESTRUCTION_KIND, target_ref, stack_ref, permanent_type)

    def to_dict(self) -> dict[str, Any]:
        return _rules.set_to_dict(self, SAME_NAME_ANCHORED_DESTRUCTION_KIND)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> SameNameAnchoredDestructionSetSpec:
        return _rules.set_from_dict(cls, value, SAME_NAME_ANCHORED_DESTRUCTION_KIND)


def is_combat_damaged_controller_destruction_set(value: object) -> bool:
    return _rules.kind_is(value, COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_KIND)


def combat_damaged_controller_destruction_effect():
    return _rules.exact_effect(COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_KIND)


def combat_damaged_controller_destruction_node_capabilities(effects, target_schema):
    return _rules.combat_damaged_controller_destruction_node_capabilities(effects, target_schema)


def combat_damaged_controller_destruction_price(cost) -> bool:
    return _rules.combat_price(cost)


def combat_damaged_controller_destruction_runtime_dependencies(program):
    return _rules.program_dependencies(program, COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_KIND)


def is_closed_combat_damaged_controller_destruction_program(program) -> bool:
    return _rules.combat_program_is_closed(program)


def bind_combat_damaged_controller_destruction(host, item, effect):
    return _rules.bind_combat(host, item, effect)


def is_relative_power_destruction_set(value: object) -> bool:
    return _rules.kind_is(value, TARGET_RELATIVE_POWER_DESTRUCTION_KIND)


def relative_power_destruction_instruction(effect, *, resolved=False):
    return _rules.exact_instruction(effect, resolved, TARGET_RELATIVE_POWER_DESTRUCTION_KIND)


def select_relative_power_destruction_rows(rows: tuple[ObjectQueryResult, ...], spec, *, actor):
    return _rules.select_relative_rows(rows, spec, actor)


def is_same_name_anchored_destruction_set(value: object) -> bool:
    return _rules.kind_is(value, SAME_NAME_ANCHORED_DESTRUCTION_KIND)


def same_name_anchored_destruction_target_schema():
    return _rules.target_schema(SAME_NAME_ANCHORED_DESTRUCTION_KIND, False)


def same_name_anchored_destruction_effect():
    return _rules.exact_effect(SAME_NAME_ANCHORED_DESTRUCTION_KIND)


def same_name_anchored_destruction_instruction(effect, *, resolved=False):
    return _rules.exact_instruction(effect, resolved, SAME_NAME_ANCHORED_DESTRUCTION_KIND)


def same_name_anchored_destruction_node_capabilities(effects, target_schema, mechanics):
    return _rules.same_name_anchored_destruction_node_capabilities(effects, target_schema, mechanics)


def same_name_anchored_destruction_runtime_dependencies(program):
    return _rules.program_dependencies(program, SAME_NAME_ANCHORED_DESTRUCTION_KIND)


def select_same_name_anchored_destruction_rows(query, rows, spec, *, actor):
    return _rules.select_same_name_rows(query, rows, spec, actor)


def source_incarnation_excluding_destruction(value, *, resolved=False):
    return _rules.source_exclusion(value, resolved)


def qualified_destruction_capabilities(query):
    return _rules.qualified_destruction_capabilities(query)


def qualified_destruction_payload_dependencies(value):
    return _rules.qualified_destruction_payload_dependencies(value)
