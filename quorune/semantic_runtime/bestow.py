from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Mapping

from ..bestow import (
    BESTOW_CAPABILITY_ID, BESTOW_HANDLER_ID, BESTOW_RUNTIME_EVENT,
    VARIABLE_BESTOW_CAPABILITY_ID, VARIABLE_BESTOW_HANDLER_ID,
    BestowError, FixedManaBestowSpec, VariableManaBestowSpec,
)
from ..card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from ..rules.capabilities import load_default_capability_registry
from .component_registry import RuntimeComponentRegistry, exact_fields
from .context import SemanticNodeError


@dataclass(frozen=True, slots=True)
class FixedManaBestowHandler:
    handler_id: str = BESTOW_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.bestow.fixed_mana"
    event: str = BESTOW_RUNTIME_EVENT
    rule_references: tuple[str, ...] = ("601.2b", "601.2f", "702.103a", "702.103b")
    capability_dependencies: tuple[str, ...] = (BESTOW_CAPABILITY_ID,)

    def validate(self, descriptor: Mapping[str, Any]) -> FixedManaBestowSpec:
        exact_fields(descriptor, {"handler_id", "schema_version", "event", REQUIRES_COMPLETE_CARD_PROGRAM_FIELD, "bestow"}, field="fixed-mana Bestow handler")
        if descriptor["handler_id"] != self.handler_id or descriptor["schema_version"] != 1 or descriptor["event"] != self.event:
            raise SemanticNodeError("Bestow handler identity, version, or event changed")
        if descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD] is not True:
            raise SemanticNodeError("Bestow requires complete-card admission")
        try:
            return FixedManaBestowSpec.from_dict(descriptor["bestow"])
        except BestowError as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(self, descriptor: Mapping[str, Any], context: object) -> tuple[FixedManaBestowSpec, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class VariableManaBestowHandler:
    handler_id: str = VARIABLE_BESTOW_HANDLER_ID
    schema_version: int = 2
    family: str = "casting.bestow.variable_mana"
    event: str = BESTOW_RUNTIME_EVENT
    rule_references: tuple[str, ...] = ("107.3a", "601.2b", "601.2f", "702.103a", "702.103b")
    capability_dependencies: tuple[str, ...] = (VARIABLE_BESTOW_CAPABILITY_ID,)

    def validate(self, descriptor: Mapping[str, Any]) -> VariableManaBestowSpec:
        exact_fields(descriptor, {"handler_id", "schema_version", "event", REQUIRES_COMPLETE_CARD_PROGRAM_FIELD, "bestow"}, field="variable-mana Bestow handler")
        if descriptor["handler_id"] != self.handler_id or descriptor["schema_version"] != 2 or descriptor["event"] != self.event:
            raise SemanticNodeError("Variable Bestow handler identity, version, or event changed")
        if descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD] is not True:
            raise SemanticNodeError("Variable Bestow requires complete-card admission")
        try:
            return VariableManaBestowSpec.from_dict(descriptor["bestow"])
        except BestowError as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(self, descriptor: Mapping[str, Any], context: object) -> tuple[VariableManaBestowSpec, ...]:
        del context
        return (self.validate(descriptor),)


class FixedManaBestowRegistry(RuntimeComponentRegistry[object, FixedManaBestowSpec | VariableManaBestowSpec]):
    pass


def bestow_registry_for_capabilities(capabilities) -> FixedManaBestowRegistry:
    handlers: list[FixedManaBestowHandler | VariableManaBestowHandler] = [FixedManaBestowHandler()]
    if capabilities.capability(VARIABLE_BESTOW_CAPABILITY_ID) is not None:
        handlers.append(VariableManaBestowHandler())
    return FixedManaBestowRegistry(tuple(handlers)).freeze_with_capabilities(capabilities)


@lru_cache(maxsize=1)
def default_fixed_mana_bestow_registry() -> FixedManaBestowRegistry:
    return bestow_registry_for_capabilities(load_default_capability_registry())


__all__ = [
    "FixedManaBestowHandler", "FixedManaBestowRegistry",
    "VariableManaBestowHandler", "bestow_registry_for_capabilities",
    "default_fixed_mana_bestow_registry",
]
