from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Mapping

from ..card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from ..flashback import (
    FixedManaFlashbackSpec,
    FixedSacrificeFlashbackSpec,
    FixedTapFlashbackSpec,
    SACRIFICE_FLASHBACK_CAPABILITY_ID,
    SACRIFICE_FLASHBACK_HANDLER_ID,
    TAP_FLASHBACK_CAPABILITIES,
    TAP_FLASHBACK_HANDLER_ID,
    FlashbackError,
    FLASHBACK_CAPABILITY_ID,
    COMMANDER_FLASHBACK_CAPABILITY_ID,
    COMMANDER_FLASHBACK_HANDLER_ID,
    FLASHBACK_HANDLER_ID,
    FLASHBACK_RUNTIME_EVENT,
)
from ..harmonize import (
    DEPENDENCIES, EVENT, FIXED_MANA_CAPABILITY, FIXED_MANA_DEPENDENCIES, FIXED_MANA_HANDLER_ID,
    HANDLER_ID, HarmonizeSpec, harmonize_handler_descriptor,
)
from ..rules.capabilities import load_default_capability_registry
from .component_registry import RuntimeComponentRegistry, exact_fields
from .context import SemanticNodeError


@dataclass(frozen=True, slots=True)
class FixedManaFlashbackHandler:
    handler_id: str = FLASHBACK_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.flashback.fixed_mana"
    event: str = FLASHBACK_RUNTIME_EVENT
    rule_references: tuple[str, ...] = (
        "601.2b",
        "601.2f",
        "702.34",
        "702.34a",
    )
    capability_dependencies: tuple[str, ...] = (FLASHBACK_CAPABILITY_ID,)

    def validate(
        self, descriptor: Mapping[str, Any],
    ) -> FixedManaFlashbackSpec | FixedSacrificeFlashbackSpec:
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
                "flashback",
            },
            field="fixed-mana Flashback handler",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
            or descriptor["event"] != self.event
        ):
            raise SemanticNodeError(
                "Flashback handler identity, version, or event changed"
            )
        if descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD] is not True:
            raise SemanticNodeError("Flashback requires complete-card admission")
        try:
            spec_type = (
                FixedSacrificeFlashbackSpec
                if self.handler_id == SACRIFICE_FLASHBACK_HANDLER_ID
                else FixedTapFlashbackSpec
                if self.handler_id == TAP_FLASHBACK_HANDLER_ID
                else FixedManaFlashbackSpec
            )
            spec = spec_type.from_dict(descriptor["flashback"])
            if isinstance(spec, FixedManaFlashbackSpec) and (
                spec.owned_commander_reduction != (self.handler_id == COMMANDER_FLASHBACK_HANDLER_ID)
            ):
                raise FlashbackError("Flashback price requires its own handler")
            return spec
        except FlashbackError as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[FixedManaFlashbackSpec | FixedSacrificeFlashbackSpec, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class HarmonizeCastHandler:
    handler_id: str = HANDLER_ID
    schema_version: int = 1
    family: str = "casting.harmonize.fixed_announced_x"
    event: str = EVENT
    rule_references: tuple[str, ...] = ("107.3a", "601.2b", "601.2f", "702.180a", "702.180b")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES

    def validate(self, descriptor):
        try:
            spec = HarmonizeSpec.from_dict(descriptor["harmonize"])
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if (dict(descriptor) != harmonize_handler_descriptor(spec)
                or descriptor["handler_id"] != self.handler_id
                or type(descriptor["schema_version"]) is not int
                or descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD] is not True):
            raise SemanticNodeError("Harmonize requires its exact current graveyard cast descriptor")
        return spec

    def lower(self, descriptor, context):
        return (self.validate(descriptor),)


class FixedManaFlashbackRegistry(
    RuntimeComponentRegistry[object, FixedManaFlashbackSpec | FixedSacrificeFlashbackSpec | HarmonizeSpec]
):
    pass


@lru_cache(maxsize=1)
def default_fixed_mana_flashback_registry() -> FixedManaFlashbackRegistry:
    registry = FixedManaFlashbackRegistry((
        FixedManaFlashbackHandler(),
        FixedManaFlashbackHandler(
            handler_id=COMMANDER_FLASHBACK_HANDLER_ID,
            family=COMMANDER_FLASHBACK_CAPABILITY_ID,
            rule_references=("601.2b", "601.2f", "601.2h", "702.34a", "903.3", "903.3b", "903.3c", "903.3d"),
            capability_dependencies=(COMMANDER_FLASHBACK_CAPABILITY_ID,),
        ),
        FixedManaFlashbackHandler(
            handler_id=SACRIFICE_FLASHBACK_HANDLER_ID,
            family=SACRIFICE_FLASHBACK_CAPABILITY_ID,
            capability_dependencies=(SACRIFICE_FLASHBACK_CAPABILITY_ID,),
        ),
        FixedManaFlashbackHandler(
            handler_id=TAP_FLASHBACK_HANDLER_ID,
            family=FLASHBACK_CAPABILITY_ID,
            capability_dependencies=TAP_FLASHBACK_CAPABILITIES,
        ),
        HarmonizeCastHandler(),
        HarmonizeCastHandler(
            handler_id=FIXED_MANA_HANDLER_ID,
            family=FIXED_MANA_CAPABILITY,
            rule_references=("601.2b", "601.2f", "702.180a", "702.180b"),
            capability_dependencies=FIXED_MANA_DEPENDENCIES,
        ),
    ))
    return registry.freeze_with_capabilities(load_default_capability_registry())


__all__ = [
    "default_fixed_mana_flashback_registry",
    "FixedManaFlashbackHandler",
    "FixedManaFlashbackRegistry",
]
