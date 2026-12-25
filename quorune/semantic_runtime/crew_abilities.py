from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Mapping

from ..ability_fragment_primitives import (
    CREW_SADDLE_TOUGHNESS_CAPABILITY, CREW_SADDLE_TOUGHNESS_HANDLER,
    CREW_TOUGHNESS_CAPABILITY, CREW_TOUGHNESS_HANDLER, CrewToughnessSpec,
)
from ..crew import (
    CREW_CAPABILITY_ID,
    CREW_HANDLER_ID,
    CrewAbilityError,
    OrdinaryCrewAbilitySpec,
)
from ..rules.capabilities import load_default_capability_registry
from .component_registry import RuntimeComponentRegistry, exact_fields
from .context import SemanticNodeError
from .semantic_runtime_helpers_12 import shared_validate_descriptor_fields


@dataclass(frozen=True, slots=True)
class OrdinaryCrewAbilityHandler:
    handler_id: str = CREW_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.activated.crew"
    event: str = "activate"
    rule_references: tuple[str, ...] = (
        "205.1a",
        "205.1b",
        "302.6",
        "602.1",
        "602.2",
        "702.122",
        "702.122a",
        "702.122b",
        "702.122c",
    )
    capability_dependencies: tuple[str, ...] = (CREW_CAPABILITY_ID,)

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> OrdinaryCrewAbilitySpec:
        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "ability"},
            field="ordinary Crew handler",
        )
        shared_validate_descriptor_fields(
            descriptor,
            handler_id=self.handler_id,
            handler_id_msg="Crew handler ID mismatch",
            schema_version=self.schema_version,
            schema_version_msg="Unsupported ordinary Crew handler schema version",
            event=self.event,
            event_msg="Ordinary Crew handler must use the activate event",
        )
        ability = descriptor["ability"]
        if not isinstance(ability, Mapping):
            raise SemanticNodeError("Crew ability must be an object")
        try:
            return OrdinaryCrewAbilitySpec.from_dict(ability)
        except CrewAbilityError as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[OrdinaryCrewAbilitySpec, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class CrewToughnessHandler:
    handler_id: str = CREW_TOUGHNESS_HANDLER
    family: str = "ability.static.crew_toughness_contribution"
    schema_version: int = 1
    event: str = "characteristics.evaluate"
    rule_references: tuple[str, ...] = ("611.3b", "702.122a", "702.122b")
    capability_dependencies: tuple[str, ...] = (CREW_TOUGHNESS_CAPABILITY,)
    saddle_mounts: bool = False

    def validate(self, descriptor):
        from .ability_fragments import _fragment

        fragment = _fragment(descriptor, handler_id=self.handler_id, event=self.event,
                             expected_type=CrewToughnessSpec)
        if fragment.saddle_mounts is not self.saddle_mounts:
            raise SemanticNodeError("Crew toughness contribution has the wrong cost scope")
        return fragment

    def lower(self, descriptor, context):
        del context
        return (self.validate(descriptor),)


def crew_toughness_fragment_handlers():
    return (
        CrewToughnessHandler(),
        CrewToughnessHandler(
            handler_id=CREW_SADDLE_TOUGHNESS_HANDLER,
            rule_references=("611.3b", "702.122a", "702.122b", "702.171a", "702.171c"),
            capability_dependencies=(CREW_SADDLE_TOUGHNESS_CAPABILITY,), saddle_mounts=True,
        ),
    )


class OrdinaryCrewAbilityRegistry(
    RuntimeComponentRegistry[object, OrdinaryCrewAbilitySpec]
):
    pass


@lru_cache(maxsize=1)
def default_ordinary_crew_ability_registry() -> OrdinaryCrewAbilityRegistry:
    registry = OrdinaryCrewAbilityRegistry((OrdinaryCrewAbilityHandler(),))
    return registry.freeze_with_capabilities(load_default_capability_registry())


def ordinary_crew_specs_from_descriptors(
    descriptors: tuple[Mapping[str, Any], ...] | list[Mapping[str, Any]],
) -> tuple[OrdinaryCrewAbilitySpec, ...]:
    registry = default_ordinary_crew_ability_registry()
    result: list[OrdinaryCrewAbilitySpec] = []
    for descriptor in descriptors:
        if registry.describe(str(descriptor.get("handler_id") or "")) is None:
            continue
        result.extend(registry.lower(descriptor, None))
    return tuple(result)


__all__ = [
    "OrdinaryCrewAbilityHandler",
    "OrdinaryCrewAbilityRegistry",
    "default_ordinary_crew_ability_registry",
    "ordinary_crew_specs_from_descriptors",
]
