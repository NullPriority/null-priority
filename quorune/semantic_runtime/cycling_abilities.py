from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Mapping

from ..cycling_abilities import (
    CYCLING_HANDLER_ID,
    TYPECYCLING_HANDLER_ID,
    VARIABLE_CYCLING_CAPABILITY,
    VARIABLE_CYCLING_HANDLER_ID,
    CyclingAbilityError,
    OrdinaryCyclingAbilitySpec,
    TypecyclingAbilitySpec,
)
from ..rules.capabilities import load_default_capability_registry
from .component_registry import RuntimeComponentRegistry, validate_handler_envelope
from .context import SemanticNodeError


@dataclass(frozen=True, slots=True)
class OrdinaryCyclingAbilityHandler:
    handler_id: str = CYCLING_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.activated.cycling"
    event: str = "activate"
    rule_references: tuple[str, ...] = (
        "602.1",
        "602.2",
        "702.29",
        "702.29a",
        "702.29b",
    )
    capability_dependencies: tuple[str, ...] = (
        "activation.cycling.hand",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> OrdinaryCyclingAbilitySpec:
        validate_handler_envelope(self, descriptor, {"ability"}, require_integer_version=True)
        ability = descriptor["ability"]
        if not isinstance(ability, Mapping):
            raise SemanticNodeError("Cycling ability must be an object")
        try:
            spec = OrdinaryCyclingAbilitySpec.from_dict(ability)
            if (spec.announced_x_symbols is not None) != (self.schema_version == 2):
                raise CyclingAbilityError("Cycling descriptor and retained X versions do not match")
            return spec
        except CyclingAbilityError as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[OrdinaryCyclingAbilitySpec, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class VariableCyclingAbilityHandler(OrdinaryCyclingAbilityHandler):
    handler_id: str = VARIABLE_CYCLING_HANDLER_ID
    schema_version: int = 2
    capability_dependencies: tuple[str, ...] = (VARIABLE_CYCLING_CAPABILITY,)


@dataclass(frozen=True, slots=True)
class TypecyclingAbilityHandler:
    handler_id: str = TYPECYCLING_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.activated.cycling"
    event: str = "activate"
    rule_references: tuple[str, ...] = (
        "602.1",
        "602.2",
        "701.23",
        "702.29",
        "702.29c",
        "702.29d",
        "702.29e",
        "702.29f",
    )
    capability_dependencies: tuple[str, ...] = (
        "activation.typecycling.hand",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> TypecyclingAbilitySpec:
        validate_handler_envelope(self, descriptor, {"ability"}, require_integer_version=True)
        ability = descriptor["ability"]
        if not isinstance(ability, Mapping):
            raise SemanticNodeError("Typecycling ability must be an object")
        try:
            return TypecyclingAbilitySpec.from_dict(ability)
        except CyclingAbilityError as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[TypecyclingAbilitySpec, ...]:
        del context
        return (self.validate(descriptor),)


class CyclingAbilityRegistry(
    RuntimeComponentRegistry[
        object, OrdinaryCyclingAbilitySpec | TypecyclingAbilitySpec
    ]
):
    pass


@lru_cache(maxsize=1)
def default_cycling_ability_registry() -> CyclingAbilityRegistry:
    registry = CyclingAbilityRegistry(
        (OrdinaryCyclingAbilityHandler(), VariableCyclingAbilityHandler(), TypecyclingAbilityHandler())
    )
    return registry.freeze_with_capabilities(load_default_capability_registry())


OrdinaryCyclingAbilityRegistry = CyclingAbilityRegistry


def default_ordinary_cycling_ability_registry() -> CyclingAbilityRegistry:
    """Compatibility alias for the registry now shared with Typecycling."""

    return default_cycling_ability_registry()


def ordinary_cycling_specs_from_descriptors(
    descriptors: tuple[Mapping[str, Any], ...] | list[Mapping[str, Any]],
) -> tuple[OrdinaryCyclingAbilitySpec, ...]:
    return tuple(
        spec for spec in cycling_specs_from_descriptors(descriptors)
        if isinstance(spec, OrdinaryCyclingAbilitySpec)
    )


def cycling_specs_from_descriptors(
    descriptors: tuple[Mapping[str, Any], ...] | list[Mapping[str, Any]],
) -> tuple[OrdinaryCyclingAbilitySpec | TypecyclingAbilitySpec, ...]:
    registry = default_cycling_ability_registry()
    result: list[OrdinaryCyclingAbilitySpec | TypecyclingAbilitySpec] = []
    seen: set[str] = set()
    indexed_lines: dict[int, bool] = {}
    for descriptor in descriptors:
        if not isinstance(descriptor, Mapping):
            raise SemanticNodeError("Cycling catalog descriptors must be objects")
        handler_id = str(descriptor.get("handler_id") or "")
        if registry.describe(handler_id) is None:
            # Never let a future or malformed cycling version appear to be
            # an untyped, legacy activation at the commit boundary.
            if handler_id.startswith(("ability.activated.cycling.", "ability.activated.typecycling.")):
                raise SemanticNodeError("Unsupported cycling activation handler")
            continue
        for spec in registry.lower(descriptor, None):
            if spec.ability_id in seen:
                raise SemanticNodeError("Duplicate cycling activation identity")
            indexed = ":" in spec.ability_id
            if indexed_lines.setdefault(spec.line_index, indexed) != indexed:
                raise SemanticNodeError("Cycling line mixes indexed and unindexed activations")
            seen.add(spec.ability_id)
            result.append(spec)
    return tuple(result)


__all__ = [
    "CyclingAbilityRegistry",
    "OrdinaryCyclingAbilityHandler",
    "OrdinaryCyclingAbilityRegistry",
    "TypecyclingAbilityHandler",
    "cycling_specs_from_descriptors",
    "default_cycling_ability_registry",
    "default_ordinary_cycling_ability_registry",
    "ordinary_cycling_specs_from_descriptors",
]
