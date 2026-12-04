"""Current-controller experience modifiers through ordinary Layer 7c."""

from dataclasses import dataclass

from ..characteristic_fragments import DEFINING_EXPERIENCE_COUNT_CAPABILITY
from ..continuous_effect_model import (
    ContinuousEffect, ContinuousEffectOrigin, ContinuousEffectRelation, ContinuousObjectIdentity, ContinuousOperation, Layer,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..rules.experience_results import current_experience_counters
from .context import SemanticNodeError


HANDLER = "continuous.characteristics.controller-experience.v1"
CAPABILITY = "continuous.characteristics.controller_experience_stats"
SELF = "source_power_toughness"
TEAM = "controlled_creature_power"
_WEIGHTS = {SELF: (1, 1), TEAM: (1, 0)}


def experience_static_descriptor(scope):
    if scope not in _WEIGHTS:
        raise ValueError("Unknown experience characteristic scope")
    return {"handler_id": HANDLER, "schema_version": 1, "event": "characteristics.evaluate", "scope": scope}


def experience_static_quantity(state, source, descriptor, fallback):
    if descriptor.get("handler_id") != HANDLER:
        return fallback
    return current_experience_counters(state, source.controller)


@dataclass(frozen=True, slots=True)
class ExperienceCharacteristicsHandler:
    handler_id: str = HANDLER
    event: str = "characteristics.evaluate"
    schema_version: int = 1
    family: str = CAPABILITY
    source_component_layer: Layer = Layer.POWER_TOUGHNESS
    capability_dependencies: tuple[str, ...] = (
        CAPABILITY, "continuous.power_toughness.fixed_anthem", DEFINING_EXPERIENCE_COUNT_CAPABILITY,
    )
    rule_references: tuple[str, ...] = ("109.5", "122.1", "604.1", "611.3a", "611.3b", "613.4c")

    def validate(self, descriptor):
        scope = descriptor.get("scope")
        if (type(scope) is not str or scope not in _WEIGHTS or type(descriptor.get("schema_version")) is not int
                or FrozenMap(descriptor) != FrozenMap(experience_static_descriptor(scope))):
            raise SemanticNodeError("Experience stat modifiers require one exact public scope")
        return scope

    def lower(self, descriptor, context):
        from _quorune_rules_native import experience_stat_delta

        scope = self.validate(descriptor)
        count = context.resolved_quantity
        if type(count) is not int:
            raise SemanticNodeError("The source controller's experience snapshot is missing")
        try:
            stats = experience_stat_delta(count, *_WEIGHTS[scope])
        except OverflowError as exc:
            raise SemanticNodeError("Experience exceeds the supported characteristic range") from exc
        if stats is None:
            raise SemanticNodeError("The source controller's experience snapshot is malformed")
        if stats == (0, 0):
            return ()
        self_only = scope == SELF
        predicate = ObjectQuerySpec(zones=("battlefield",)) if self_only else ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), controller=context.source_controller,
        )
        return (ContinuousEffect(
            effect_id=f"{context.source_object_id}:{context.component_id}", source_id=context.source_object_id,
            layer=Layer.POWER_TOUGHNESS, sublayer="7c", timestamp=context.source_timestamp,
            operations=(ContinuousOperation("modify_power_toughness", stats),),
            origin=ContinuousEffectOrigin.STATIC_ABILITY, applies=predicate,
            relation=ContinuousEffectRelation.SOURCE_OBJECT if self_only else ContinuousEffectRelation.NONE,
            related_object=ContinuousObjectIdentity(context.source_object_id, context.source_logical_object_id) if self_only else None,
        ),)
