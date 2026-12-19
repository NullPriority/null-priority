from __future__ import annotations

"""Closed CR 205.3g / 613.1d / 613.1f artifact-to-Equipment conversion grants."""

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Mapping

from ..ability_fragments import (
    GrantedActivatedAbilitySpec,
    StaticComponentSpec,
    ability_fragment_from_dict,
)
from ..object_predicate import ObjectQuerySpec
from .attached_continuous import _attached_characteristics_node
from .component_registry import exact_fields
from .context import SemanticNodeError
from .continuous_components import FixedQueryAbilityGrantHandler
from .fixed_characteristic_settings import FixedCharacteristicSettingsHandler


ARTIFACT_EQUIPMENT_CONVERSION_HANDLER = (
    "continuous.characteristics.artifact-equipment-conversion.v1"
)
ARTIFACT_EQUIPMENT_CONVERSION_CAPABILITY = (
    "continuous.ability.artifact_equipment_conversion_grant"
)
EQUIPMENT_SUBTYPE_OPERATION = (
    {"op": "add_types", "field": "subtypes", "values": ["Equipment"]},
)
CLOSED_ARTIFACT_EQUIPMENT_PREDICATES = (
    ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",), subtypes_all=("clue",)),
    ObjectQuerySpec(
        zones=("battlefield",),
        types_all=("artifact",),
        subtypes_all=("blood",),
        token=True,
    ),
    ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",), subtypes_all=("treasure",)),
    ObjectQuerySpec(
        zones=("battlefield",),
        types_all=("artifact",),
        excluded_types=("creature",),
        excluded_subtypes=("equipment",),
    ),
)


@dataclass(frozen=True, slots=True)
class ArtifactEquipmentConversionHandler(FixedCharacteristicSettingsHandler):
    handler_id: str = ARTIFACT_EQUIPMENT_CONVERSION_HANDLER
    schema_version: int = 1
    family: str = ARTIFACT_EQUIPMENT_CONVERSION_CAPABILITY
    event: str = "characteristics.evaluate"
    rule_references: tuple[str, ...] = (
        "205.1b",
        "205.3g",
        "301.5",
        "611.3a",
        "611.3b",
        "613.1d",
        "613.1f",
        "613.6",
        "702.6a",
    )
    capability_dependencies: tuple[str, ...] = (
        ARTIFACT_EQUIPMENT_CONVERSION_CAPABILITY,
        "continuous.characteristics.fixed_public_setting",
        "continuous.ability.fixed_query_grant",
        "continuous.attached.fixed_characteristics",
        "attachment.equip.fixed_mana",
    )

    def validate(self, descriptor: Mapping[str, Any]):
        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "target", "modifier"},
            field="artifact equipment conversion",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
            or descriptor["event"] != self.event
        ):
            raise SemanticNodeError("Artifact equipment conversion identity changed")
        target = descriptor["target"]
        exact_fields(
            target,
            {"kind", "controller", "predicate", "exclude_source"},
            field="artifact equipment conversion target",
        )
        if (
            target["kind"] != "fixed_query"
            or target["controller"] != "source_controller"
            or target["exclude_source"] is not False
        ):
            raise SemanticNodeError(
                "Artifact equipment conversions require controlled artifact queries"
            )
        predicate = ObjectQuerySpec.from_dict(target["predicate"])
        if predicate not in CLOSED_ARTIFACT_EQUIPMENT_PREDICATES:
            raise SemanticNodeError(
                "Artifact equipment conversion predicate is outside the reviewed closed scopes"
            )
        modifier = descriptor["modifier"]
        node = _attached_characteristics_node((), modifier)
        if (
            node.color_operations
            or node.power
            or node.toughness
            or node.base_power is not None
            or node.quantity is not None
            or node.quantity_power
            or node.quantity_toughness
            or node.remove_abilities
            or node.remove_all_abilities
            or node.add_rules_text
            or node.add_abilities
        ):
            raise SemanticNodeError(
                "Artifact equipment conversions reserve unrelated characteristic operations"
            )
        if modifier["type_operations"] != list(EQUIPMENT_SUBTYPE_OPERATION):
            raise SemanticNodeError(
                "Artifact equipment conversions must add exactly the Equipment subtype"
            )
        fragments = tuple(
            ability_fragment_from_dict(value) for value in node.add_ability_fragments
        )
        static_count = sum(
            isinstance(f, StaticComponentSpec) and f.schema_version in {2, 3}
            for f in fragments
        )
        activated_count = sum(
            isinstance(f, GrantedActivatedAbilitySpec) for f in fragments
        )
        if (
            not 2 <= len(fragments) <= 3
            or static_count != 1
            or activated_count != len(fragments) - 1
            or len({f.semantic_key for f in fragments}) != len(fragments)
        ):
            raise SemanticNodeError(
                "Artifact equipment conversions require one static bonus and one or two equip activations"
            )
        query = FixedQueryAbilityGrantHandler()
        query.validate(
            {
                "handler_id": query.handler_id,
                "schema_version": 1,
                "event": self.event,
                "condition": {
                    "target_controller": target["controller"],
                    "predicate": predicate.to_dict(),
                    "exclude_source": target["exclude_source"],
                },
                "modifier": {
                    "add_ability_fragments": deepcopy(list(node.add_ability_fragments))
                },
            }
        )
        return target, predicate, node

    def required_capabilities(self, descriptor: Mapping[str, Any]) -> tuple[str, ...]:
        self.validate(descriptor)
        return self.capability_dependencies
