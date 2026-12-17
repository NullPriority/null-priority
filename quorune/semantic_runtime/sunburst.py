from __future__ import annotations

"""Typed cast-payment entry-counter replacement for Sunburst."""

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement_effects import (
    CreateAffectedObjectCounter,
    ReplacementClass,
    ReplacementEffect,
)
from ..zone_trigger_events import ZoneTransitionKind
from .component_registry import validate_handler_envelope
from .context import SemanticNodeError
from .zone_replacement_model import (
    ZoneChangeReplacementContext,
    ZoneChangeSubjectSnapshot,
    ZoneDestinationIntent,
)


SUNBURST_MECHANIC_ID = "sunburst"
SUNBURST_LABEL = SUNBURST_MECHANIC_ID.title()
SUNBURST_HANDLER_ID = "replacement.zone.sunburst.v1"
SUNBURST_CREATURE_COUNTER = "+1/+1"
SUNBURST_NONCREATURE_COUNTER = "charge"


def spent_color_count(subject: ZoneChangeSubjectSnapshot) -> int:
    """Use only the sealed cast receipt, including additional and alternative costs.

    Casting normalizes repeated colors before publishing the stack item.
    Uncast spell copies have no receipt. A countered spell does not resolve,
    even when another effect redirects it to the battlefield.
    """
    if (
        subject.origin != "stack"
        or subject.destination != "battlefield"
        or subject.transition_kind is not ZoneTransitionKind.ORDINARY
    ):
        return 0
    return len(subject.mana_colors_spent)


class SunburstError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class SunburstSpec:
    """One printed CR 702.44a keyword instance."""

    counter_name: str

    def __post_init__(self) -> None:
        if self.counter_name not in {
            SUNBURST_CREATURE_COUNTER,
            SUNBURST_NONCREATURE_COUNTER,
        }:
            raise SunburstError(
                "Sunburst requires its printed creature or noncreature counter"
            )

    @classmethod
    def for_printed_types(cls, card_types: tuple[str, ...]) -> "SunburstSpec":
        if any(type(value) is not str or not value for value in card_types):
            raise SunburstError(
                "Sunburst printed card types must be canonical strings"
            )
        return cls(
            SUNBURST_CREATURE_COUNTER
            if "creature" in card_types
            else SUNBURST_NONCREATURE_COUNTER
        )

    def handler_descriptor(self) -> dict[str, Any]:
        return {
            "handler_id": SUNBURST_HANDLER_ID,
            "schema_version": 1,
            "event": "zone.change",
            "counter_name": self.counter_name,
            "rule_id": "702.44a",
        }


@dataclass(frozen=True, slots=True)
class SunburstValue:
    """CR 702.44c as a quantity in Modular, independent of card type."""

    @classmethod
    def validate_entry_program(cls, program: Any) -> None:
        """Keep Modular's variable entry paired with its own compiler template."""
        template = program.provenance.get("template_id") == "modular-sunburst-entry-counter-v1"
        variable = any(
            handler.get("handler_id") == SUNBURST_HANDLER_ID
            and handler.get("rule_id") == "702.44c"
            for handler in program.handlers
        )
        if not (template or variable):
            return
        if (
            not template
            or tuple(program.handlers) != (cls().entry_handler_descriptor(),)
            or (program.active_zone, program.event) != ("all", "zone.change")
            or program.effects
            or program.cost_schema is not None
            or program.target_schema is not None
            or program.event_condition is not None
            or program.trigger_limit is not None
        ):
            raise SemanticNodeError("Modular Sunburst requires its single variable entry component")

    def entry_handler_descriptor(self) -> dict[str, Any]:
        return {
            **SunburstSpec(SUNBURST_CREATURE_COUNTER).handler_descriptor(),
            "rule_id": "702.44c",
        }


@dataclass(frozen=True, slots=True)
class SunburstNode:
    counter_name: str
    rule_id: str

    def __post_init__(self) -> None:
        if type(self.counter_name) is not str or self.counter_name not in {
            SUNBURST_CREATURE_COUNTER,
            SUNBURST_NONCREATURE_COUNTER,
        }:
            raise SemanticNodeError(
                "Sunburst requires a typed +1/+1 or charge counter"
            )
        if type(self.rule_id) is not str or self.rule_id not in ("702.44a", "702.44c"):
            raise SemanticNodeError("Sunburst requires a known rule identity")
        if self.rule_id == "702.44c" and self.counter_name != SUNBURST_CREATURE_COUNTER:
            raise SemanticNodeError("Modular requires +1/+1 counters")


@dataclass(frozen=True, slots=True)
class SunburstEntryCounterHandler:
    handler_id: str = SUNBURST_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.zone.sunburst"
    event: str = "zone.change"
    rule_references: tuple[str, ...] = (
        "122.1a",
        "122.6",
        "614.1c",
        "614.12",
        "614.16",
        "616.1",
        "702.44a",
        "702.44b",
        "702.44c",
        "702.44d",
    )
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.sunburst",
    )

    def required_capabilities(self, descriptor: Mapping[str, Any]) -> tuple[str, ...]:
        """Infer the minimum closure from the persisted component, even on replay."""
        node = self.validate(descriptor)
        if node.rule_id == "702.44c":
            # Both forms place +1/+1 counters on creatures. The counter name
            # alone cannot distinguish the variable from ordinary Sunburst.
            return (
                *self.capability_dependencies,
                "counter.producer.modular",
                "counter.placement.quantity_replacement",
                "counter.producer.modular_sunburst",
            )
        return self.capability_dependencies

    def validate(self, descriptor: Mapping[str, Any]) -> SunburstNode:
        validate_handler_envelope(
            self,
            descriptor,
            {"counter_name", "rule_id"},
            require_integer_version=True,
        )
        return SunburstNode(
            counter_name=descriptor["counter_name"],
            rule_id=descriptor["rule_id"],
        )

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
        amount = spent_color_count(subject)
        if not amount:
            return None
        if subject.destination_controller is None:
            raise SemanticNodeError(
                "Sunburst battlefield entry requires a controller"
            )
        if not component_id:
            raise SemanticNodeError(
                "Sunburst requires stable component identity"
            )
        return ReplacementEffect(
            effect_id=f"{self.handler_id}:{subject.object_ref}:{component_id}",
            source_id=subject.object_ref,
            event_kind=self.event,
            replacement_class=ReplacementClass.OTHER,
            conditions={
                "origin": {"eq": "stack"},
                "destination": {"eq": "battlefield"},
                "object_ref": {"eq": subject.object_ref},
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
                f"{node.counter_name} counter(s) from Sunburst"
            ),
        )


__all__ = [
    "SUNBURST_CREATURE_COUNTER",
    "SUNBURST_HANDLER_ID",
    "SUNBURST_LABEL",
    "SUNBURST_MECHANIC_ID",
    "SUNBURST_NONCREATURE_COUNTER",
    "SunburstEntryCounterHandler",
    "SunburstError",
    "SunburstNode",
    "SunburstSpec",
    "SunburstValue",
    "spent_color_count",
]
