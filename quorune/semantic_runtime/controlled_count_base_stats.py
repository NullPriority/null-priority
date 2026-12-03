"""Current public creature counts supplying a static layer-7b setting."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
from ..continuous_effect_model import ContinuousEffect, ContinuousEffectOrigin, ContinuousOperation, Layer
from ..creature_subtypes import canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec
from .component_registry import exact_fields
from .context import SemanticNodeError
from .continuous_components import ContinuousEffectSourceContext, _fixed_query_effect_predicate


HANDLER = "continuous.characteristics.controlled-count-base-stats.v1"
CAPABILITY = "continuous.characteristics.controlled_count_base_stats"


def _is_creature_cohort(query: ObjectQuerySpec | None) -> bool:
    return (
        query is not None
        and len(query.subtypes_all) <= 1
        and all(canonical_creature_subtype(subtype) == subtype for subtype in query.subtypes_all)
        and query == ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), subtypes_all=query.subtypes_all,
        )
    )


@dataclass(frozen=True, slots=True)
class ControlledCountBaseStatsHandler:
    handler_id: str = HANDLER
    schema_version: int = 1
    family: str = CAPABILITY
    event: str = "characteristics.evaluate"
    source_component_layer: Layer = Layer.POWER_TOUGHNESS
    rule_references: tuple[str, ...] = ("109.5", "611.3a", "611.3b", "613.1d", "613.4b", "613.7a")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]):
        exact_fields(
            descriptor, {"handler_id", "schema_version", "event", "predicate", "quantity"},
            field="controlled count base stats",
        )
        version = descriptor["schema_version"]
        if (descriptor["handler_id"] != self.handler_id or type(version) is not int
                or version != self.schema_version or descriptor["event"] != self.event):
            raise SemanticNodeError("Controlled count base stats require their original static identity")
        try:
            predicate = ObjectQuerySpec.from_dict(descriptor["predicate"])
            quantity = CharacteristicQuantitySpec.from_dict(descriptor["quantity"])
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if (not _is_creature_cohort(predicate) or not _is_creature_cohort(quantity.query)
                or quantity != CharacteristicQuantitySpec(CharacteristicQuantityScope.CONTROLLER_ZONE, query=quantity.query)):
            raise SemanticNodeError("Controlled count base stats require ordinary public creature cohorts")
        return predicate, quantity

    def may_affect_static_components(self, descriptor: Mapping[str, Any]) -> bool:
        return False

    def lower(self, descriptor: Mapping[str, Any], context: ContinuousEffectSourceContext) -> tuple[ContinuousEffect, ...]:
        predicate, _ = self.validate(descriptor)
        count = context.resolved_quantity
        if type(count) is not int or count < 0 or not context.source_logical_object_id:
            raise SemanticNodeError("Controlled count base stats require the current source and creature count")
        applies = _fixed_query_effect_predicate(
            predicate, target_controller="source_controller", exclude_source=False, context=context,
        )
        return (ContinuousEffect(
            effect_id=f"{context.source_object_id}:{context.component_id}:7b",
            source_id=context.source_object_id, origin=ContinuousEffectOrigin.STATIC_ABILITY,
            layer=Layer.POWER_TOUGHNESS, sublayer="7b", timestamp=context.source_timestamp,
            applies=applies, operations=(ContinuousOperation("set_power_toughness", (count, count)),),
        ),)
