from __future__ import annotations

"""Typed conditional affected-object entry-counter replacements."""

from dataclasses import dataclass, field
from typing import Any, Literal, Mapping

from ..bloodthirst import (
    BLOODTHIRST_HANDLER_ID,
    BLOODTHIRST_X_HANDLER_ID,
    BloodthirstError,
    BloodthirstSpec,
)
from ..replacement_effects import (
    CreateAffectedObjectCounter,
    ReplacementClass,
    ReplacementEffect,
)
from .component_registry import exact_fields
from .context import SemanticNodeError
from .zone_replacement_model import (
    ZoneChangeReplacementContext,
    ZoneChangeSubjectSnapshot,
    ZoneDestinationIntent,
)


@dataclass(frozen=True, slots=True)
class ConditionalSelfEntryCounterNode:
    condition: str
    counter_name: str
    amount: int | Literal["X"]
    rule_id: str
    spec: BloodthirstSpec = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        try:
            spec = BloodthirstSpec(self.amount)
            expected = spec.handler_descriptor()
        except BloodthirstError as exc:
            raise SemanticNodeError(str(exc)) from exc
        for field in ("condition", "counter_name", "rule_id"):
            value = getattr(self, field)
            if type(value) is not str or value != expected[field]:
                raise SemanticNodeError(
                    f"Conditional entry counter has invalid {field}"
                )
        object.__setattr__(self, "spec", spec)


@dataclass(frozen=True, slots=True)
class ConditionalSelfEntryCounterHandler:
    handler_id: str = BLOODTHIRST_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.zone.conditional-self-entry-counter"
    event: str = "zone.change"
    rule_references: tuple[str, ...] = (
        "122.1",
        "122.6",
        "614.1c",
        "614.12",
        "614.16",
        "616.1",
        "702.54a",
        "702.54c",
    )
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.bloodthirst",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> ConditionalSelfEntryCounterNode:
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                "condition",
                "counter_name",
                "amount",
                "rule_id",
            },
            field="conditional self-entry counter handler",
        )
        if descriptor["handler_id"] != self.handler_id:
            raise SemanticNodeError(
                "Conditional entry counter handler identity changed"
            )
        version = descriptor["schema_version"]
        if type(version) is not int or version != self.schema_version:
            raise SemanticNodeError(
                "Unsupported conditional entry counter schema version"
            )
        if descriptor["event"] != self.event:
            raise SemanticNodeError(
                "Conditional entry counter must handle zone changes"
            )
        node = ConditionalSelfEntryCounterNode(
            condition=descriptor["condition"],
            counter_name=descriptor["counter_name"],
            amount=descriptor["amount"],
            rule_id=descriptor["rule_id"],
        )
        if node.spec.handler_id != self.handler_id:
            raise SemanticNodeError("Bloodthirst value requires its matching handler")
        return node

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: ZoneChangeReplacementContext,
    ) -> tuple[ZoneDestinationIntent, ...]:
        self.validate(descriptor)
        return ()

    def subject_replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        *,
        subject: ZoneChangeSubjectSnapshot,
        component_id: str,
    ) -> ReplacementEffect | None:
        node = self.validate(descriptor)
        if subject.destination_controller is None:
            raise SemanticNodeError(
                "Battlefield conditional entry counters require a controller"
            )
        if not component_id:
            raise SemanticNodeError(
                "Conditional entry counters require stable component identity"
            )
        try:
            amount = node.spec.entry_amount(subject.opponent_damage_total_this_turn)
        except BloodthirstError as exc:
            raise SemanticNodeError(str(exc)) from exc
        if not amount:
            return None
        return ReplacementEffect(
            effect_id=f"{self.handler_id}:{subject.object_ref}:{component_id}",
            source_id=subject.object_ref,
            event_kind=self.event,
            replacement_class=ReplacementClass.OTHER,
            conditions={
                "destination": {"eq": "battlefield"},
                "object_ref": {"eq": subject.object_ref},
                node.condition: {"eq": True},
            },
            operations=(
                CreateAffectedObjectCounter(
                    counter_name=node.counter_name,
                    amount=amount,
                    placing_player=subject.destination_controller,
                    source_ref=subject.object_ref,
                    sequence=0,
                ),
            ),
            label=(
                f"{subject.object_ref}: enter with {amount} "
                f"{node.counter_name} counter(s)"
            ),
        )


@dataclass(frozen=True, slots=True)
class VariableBloodthirstHandler(ConditionalSelfEntryCounterHandler):
    """Keep X distinct from the registered, fixed-only v1 capability."""

    handler_id: str = BLOODTHIRST_X_HANDLER_ID
    family: str = "replacement.zone.bloodthirst-x"
    rule_references: tuple[str, ...] = (
        "122.1", "122.6", "614.1c", "614.12", "614.16", "616.1", "702.54b", "702.54c",
    )
    capability_dependencies: tuple[str, ...] = BloodthirstSpec("X").capabilities


__all__ = [
    "ConditionalSelfEntryCounterHandler",
    "ConditionalSelfEntryCounterNode",
    "VariableBloodthirstHandler",
]
