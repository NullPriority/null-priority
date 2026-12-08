from __future__ import annotations

"""Registration metadata and adapters for native destruction lowering."""

from dataclasses import dataclass
from typing import Any, Mapping

from ..native_rules import native
from .context import ReadOnlyHandlerContext
from .intents import IntentPlan


_rules = native.DestructionIntents


@dataclass(frozen=True, slots=True)
class DestroyPermanentHandler:
    handler_id: str = "generic.destroy-permanent.v1"
    schema_version: int = 1
    family: str = "effect.permanent-destruction"
    operation: str = "destroy"
    rule_references: tuple[str, ...] = (
        "122.1c",
        "701.8",
        "701.8a",
        "701.8b",
        "701.8c",
        "702.12b",
    )
    capability_dependencies: tuple[str, ...] = (
        "permanent.destroy.effect",
    )

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        return _rules.lower_target(self, effect, context)


@dataclass(frozen=True, slots=True)
class DestroyPermanentSetHandler:
    handler_id: str = "generic.destroy-permanent-set.v1"
    schema_version: int = 1
    family: str = "effect.permanent-destruction-set"
    operation: str = "destroy_all"
    rule_references: tuple[str, ...] = (
        "608.2c",
        "701.8",
        "701.8a",
        "701.8b",
        "701.8c",
        "702.12b",
    )
    capability_dependencies: tuple[str, ...] = (
        "permanent.destroy.fixed_set",
    )

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        return _rules.lower_set(self, effect, context)


DESTRUCTION_HANDLERS = (
    DestroyPermanentHandler(),
    DestroyPermanentSetHandler(),
)


__all__ = [
    "DESTRUCTION_HANDLERS",
    "DestroyPermanentHandler",
    "DestroyPermanentSetHandler",
]
