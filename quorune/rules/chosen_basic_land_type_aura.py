from __future__ import annotations

"""Neutral runtime and capability owner for chosen-basic-land-type Auras.

CR 205.3i, 305.6, 305.7, 305.8, 400.7, 607.2d, 613.1d, 614.1c, 614.12, 616.1, 707.2:
- "As <this Aura> enters, choose a basic land type."
- "Enchanted land is the chosen type."

Semantic contract:
- Reuses existing trusted capabilities with zero new capabilities:
  - ``ENTRY_DESIGNATION_CAPABILITY`` (``zone.entry.public_designation``)
  - ``BASIC_TYPE_SETTING_CAPABILITY`` (``continuous.basic_land_type.fixed_setting``)
- Entry replacement captures one public basic land type choice on the entering
  Aura object (``entry_chosen_basic_land_type`` -> ``chosen_basic_land_type``)
  without mutating the Aura's own ``object_types``.
- Static continuous ability lowers a Layer 4 ``set_basic_land_types`` effect
  scoped via ``SOURCE_ATTACHED_TO_OBJECT`` to the enchanted land on the
  battlefield. Per CR 305.7, setting a land's subtype to a basic land type
  removes its existing land subtypes and rules-text abilities so it gains only
  the intrinsic mana ability for the chosen basic land type.
- Removing or detaching the Aura stops producing the continuous effect, so the
  land's original subtypes and abilities are immediately restored.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..basic_land_types import BASIC_LAND_MANA
from ..basic_type_setting_model import BASIC_TYPE_SETTING_CAPABILITY
from ..continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectOrigin,
    ContinuousEffectRelation,
    ContinuousOperation,
    Layer,
)
from ..entry_designations import (
    ENTRY_DESIGNATION_CAPABILITY,
    EntryDesignationKind,
    validate_designation,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement import ReplacementClass, ReplacementEffect, ReplacementEffectError, SetField
from ..semantic_runtime.component_registry import exact_fields
from ..semantic_runtime.context import SemanticNodeError


FIELD = "chosen_basic_land_type_aura_version"
VERSION = 1
MECHANIC = "chosen-basic-land-type-aura"

ENTRY_HANDLER_ID = "replacement.zone.entry-chosen-basic-land-type-aura.v1"
CONTINUOUS_HANDLER_ID = "continuous.characteristics.enchanted-chosen-basic-land-type.v1"
HANDLER_IDS = (ENTRY_HANDLER_ID, CONTINUOUS_HANDLER_ID)

ENTRY_TEMPLATE_ID = "intrinsic-entry-basic-land-type-aura-v1"
CONTINUOUS_TEMPLATE_ID = "static-enchanted-chosen-basic-land-type-v1"

BASIC_LAND_TYPE_OPTIONS: tuple[str, ...] = tuple(BASIC_LAND_MANA)

DEPENDENCIES: tuple[str, ...] = (
    BASIC_TYPE_SETTING_CAPABILITY,
    ENTRY_DESIGNATION_CAPABILITY,
)

RULE_REFERENCES: tuple[str, ...] = (
    "205.3i",
    "305.6",
    "305.7",
    "305.8",
    "400.7",
    "607.2d",
    "613.1d",
    "614.1c",
    "614.12",
    "616.1",
    "707.2",
)

_ENTRY_EVENT_FIELD = EntryDesignationKind.BASIC_LAND_TYPE.event_field
_ENTRY_FIELDS = frozenset(
    {
        "handler_id",
        "schema_version",
        "event",
        "designation",
        "requires_complete_card_program",
    }
)
_CONTINUOUS_FIELDS = frozenset(
    {
        "handler_id",
        "schema_version",
        "event",
        "requires_complete_card_program",
    }
)


@dataclass(frozen=True, slots=True)
class ChosenBasicLandTypeAuraEntryHandler:
    """Intrinsic entry choice capturing one public basic land type for an Aura."""

    handler_id: str = ENTRY_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.zone.entry_designation"
    event: str = "zone.change"
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    rule_references: tuple[str, ...] = RULE_REFERENCES

    def validate(self, descriptor: Mapping[str, Any]) -> EntryDesignationKind:
        exact_fields(
            descriptor,
            _ENTRY_FIELDS,
            field="chosen basic land type aura entry",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
            or descriptor["event"] != self.event
            or descriptor["designation"] != EntryDesignationKind.BASIC_LAND_TYPE.value
            or descriptor["requires_complete_card_program"] is not True
        ):
            raise SemanticNodeError(
                "Chosen basic land type aura entry requires its exact linked designation descriptor"
            )
        return EntryDesignationKind.BASIC_LAND_TYPE

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: Any,
    ) -> tuple[Any, ...]:
        self.validate(descriptor)
        return ()

    def subject_replacement_effects(
        self,
        descriptor: Mapping[str, Any],
        *,
        subject: Any,
        component_id: str,
        host: Any = None,
        simultaneous_departures: tuple[Any, ...] = (),
    ) -> tuple[ReplacementEffect, ...]:
        kind = self.validate(descriptor)
        if "enchantment" not in subject.object_types:
            return ()
        if subject.destination_controller is None or not component_id:
            raise SemanticNodeError(
                "Chosen basic land type aura entry requires a destination controller and component"
            )
        return tuple(
            ReplacementEffect(
                effect_id=f"{self.handler_id}:{subject.object_ref}:{component_id}:{value}",
                source_id=subject.object_ref,
                event_kind=self.event,
                replacement_class=ReplacementClass.OTHER,
                conditions={
                    "destination": {"eq": "battlefield"},
                    "object_ref": {"eq": subject.object_ref},
                    kind.event_field: {"eq": None},
                },
                operations=(SetField(kind.event_field, value),),
                label=f"{subject.object_ref}: choose basic land type {value}",
            )
            for value in kind.values
        )


@dataclass(frozen=True, slots=True)
class EnchantedChosenBasicLandTypeHandler:
    """Layer-4 continuous effect setting an enchanted land to the Aura's chosen basic type."""

    handler_id: str = CONTINUOUS_HANDLER_ID
    schema_version: int = 1
    family: str = BASIC_TYPE_SETTING_CAPABILITY
    event: str = "characteristics.evaluate"
    source_component_layer: Layer = Layer.TYPE
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    rule_references: tuple[str, ...] = RULE_REFERENCES

    def validate(self, descriptor: Mapping[str, Any]) -> None:
        exact_fields(
            descriptor,
            _CONTINUOUS_FIELDS,
            field="enchanted chosen basic land type setting",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
            or descriptor["event"] != self.event
            or descriptor["requires_complete_card_program"] is not True
        ):
            raise SemanticNodeError(
                "Enchanted chosen basic land type setting needs its exact linked aura descriptor"
            )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: Any,
    ) -> tuple[ContinuousEffect, ...]:
        self.validate(descriptor)
        if context.attached_object is None:
            return ()
        kind = EntryDesignationKind.BASIC_LAND_TYPE
        value = context.source_designations.get(kind.annotation)
        if value is None:
            return ()
        try:
            subtype = validate_designation(kind, value)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        return (
            ContinuousEffect(
                effect_id=f"{context.source_object_id}:{context.component_id}:4:enchanted-chosen-basic-type",
                source_id=context.source_object_id,
                layer=Layer.TYPE,
                sublayer="4",
                timestamp=context.source_timestamp,
                origin=ContinuousEffectOrigin.STATIC_ABILITY,
                operations=(ContinuousOperation("set_basic_land_types", (subtype,)),),
                applies=ObjectQuerySpec(zones=("battlefield",), types_all=("land",)),
                relation=ContinuousEffectRelation.SOURCE_ATTACHED_TO_OBJECT,
                related_object=context.attached_object,
            ),
        )


def validate_entry_aura_replacement_field(
    event: Any,
    payload: Mapping[str, Any],
    operation: Any,
    effect_id: str,
) -> None:
    """Validate ``entry_chosen_basic_land_type`` writes emitted by the aura entry handler.

    Unlike the land-entry handler, an Aura does not rewrite its own
    ``object_types`` because the chosen subtype applies to the enchanted land
    via Layer 4 continuous evaluation.
    """
    field = operation.field
    if field != _ENTRY_EVENT_FIELD:
        return
    object_ref = payload.get("object_ref")
    if (
        event.kind != "zone.change"
        or payload.get("destination") != "battlefield"
        or payload.get("origin") == "battlefield"
        or payload.get(field) is not None
        or not object_ref
        or f"{ENTRY_HANDLER_ID}:{object_ref}:" not in effect_id
    ):
        raise ReplacementEffectError(
            "Chosen basic land type aura entry must belong to its original entering Aura"
        )
    try:
        validate_designation(EntryDesignationKind.BASIC_LAND_TYPE, operation.value)
    except ValueError as exc:
        raise ReplacementEffectError(str(exc)) from exc


def is_closed_chosen_basic_land_type_aura_handler(descriptor: Any) -> bool:
    """Return True iff ``descriptor`` is a valid entry or continuous aura handler descriptor."""
    if not isinstance(descriptor, Mapping):
        return False
    handler_id = descriptor.get("handler_id")
    try:
        if handler_id == ENTRY_HANDLER_ID:
            ChosenBasicLandTypeAuraEntryHandler().validate(descriptor)
            return True
        if handler_id == CONTINUOUS_HANDLER_ID:
            EnchantedChosenBasicLandTypeHandler().validate(descriptor)
            return True
    except SemanticNodeError:
        return False
    return False


def chosen_basic_land_type_aura_node_capabilities(
    handlers: Any,
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff every handler belongs to this closed slice."""
    if not isinstance(handlers, (list, tuple)) or not handlers:
        return ()
    if all(is_closed_chosen_basic_land_type_aura_handler(item) for item in handlers):
        return DEPENDENCIES
    return ()


__all__ = [
    "BASIC_LAND_TYPE_OPTIONS",
    "CONTINUOUS_HANDLER_ID",
    "CONTINUOUS_TEMPLATE_ID",
    "ChosenBasicLandTypeAuraEntryHandler",
    "DEPENDENCIES",
    "ENTRY_HANDLER_ID",
    "ENTRY_TEMPLATE_ID",
    "EnchantedChosenBasicLandTypeHandler",
    "FIELD",
    "HANDLER_IDS",
    "MECHANIC",
    "RULE_REFERENCES",
    "VERSION",
    "chosen_basic_land_type_aura_node_capabilities",
    "is_closed_chosen_basic_land_type_aura_handler",
    "validate_entry_aura_replacement_field",
]
