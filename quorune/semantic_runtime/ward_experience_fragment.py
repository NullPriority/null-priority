"""Typed printed Ward fragment for a controller's live experience count."""

from dataclasses import dataclass

from ..ability_fragments import ability_fragment_to_dict
from ..continuous_effect_model import (
    ContinuousEffect, ContinuousEffectOrigin, ContinuousEffectRelation, ContinuousObjectIdentity,
    ContinuousOperation, Layer,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap

from ..trigger_participation import WARD_EXPERIENCE_CAPABILITY, WARD_EXPERIENCE_HANDLER_ID, WardSpec
from .ability_fragments import WardAbilityFragmentHandler, _fragment
from .context import SemanticNodeError


@dataclass(frozen=True, slots=True)
class WardExperienceAbilityFragmentHandler(WardAbilityFragmentHandler):
    handler_id: str = WARD_EXPERIENCE_HANDLER_ID
    capability_dependencies: tuple[str, ...] = (WARD_EXPERIENCE_CAPABILITY,)

    def validate(self, descriptor) -> WardSpec:
        spec = _fragment(descriptor, handler_id=self.handler_id, event=self.event, expected_type=WardSpec)
        if not spec.experience_cost:
            raise SemanticNodeError("Experience Ward requires its closed controller-experience payment.")
        return spec


WARD_EXPERIENCE_STATIC_DESCRIPTOR = FrozenMap({
    "handler_id": "continuous.ability.self-experience-ward.v1",
    "event": "characteristics.evaluate",
    "schema_version": 1,
})


@dataclass(frozen=True, slots=True)
class WardExperienceStaticGrantHandler:
    handler_id: str = "continuous.ability.self-experience-ward.v1"
    schema_version: int = 1
    event: str = "characteristics.evaluate"
    family: str = "continuous.fixed_query_ability_grant"
    source_component_layer: Layer = Layer.ABILITY
    rule_references: tuple[str, ...] = ("611.3a", "613.1f", "702.21a")
    capability_dependencies: tuple[str, ...] = (
        WARD_EXPERIENCE_CAPABILITY, "continuous.ability.fixed_query_grant",
    )

    def validate(self, descriptor):
        if type(descriptor.get("schema_version")) is not int or FrozenMap(descriptor) != WARD_EXPERIENCE_STATIC_DESCRIPTOR:
            raise SemanticNodeError("Self-granted experience Ward requires its exact static descriptor.")
        return WARD_EXPERIENCE_STATIC_DESCRIPTOR

    def lower(self, descriptor, context):
        self.validate(descriptor)
        source = ContinuousObjectIdentity(context.source_object_id, context.source_logical_object_id)
        fragment = ability_fragment_to_dict(WardSpec(experience_cost=True))
        return (ContinuousEffect(
            effect_id=f"{context.source_object_id}:{context.component_id}", source_id=source.object_id,
            layer=Layer.ABILITY, sublayer="6", timestamp=context.source_timestamp,
            operations=(ContinuousOperation("add_ability_fragment", fragment),),
            origin=ContinuousEffectOrigin.STATIC_ABILITY, applies=ObjectQuerySpec(zones=("battlefield",)),
            relation=ContinuousEffectRelation.SOURCE_OBJECT, related_object=source,
        ),)



def ward_fragment_handlers():
    from .ability_fragments import (
        WardManaAndLifeAbilityFragmentHandler, WardNonmanaAbilityFragmentHandler,
        WardSacrificeAbilityFragmentHandler,
    )
    from .ward_blight_fragment import WardBlightAbilityFragmentHandler
    from ..rules.ward_waterbend import WardWaterbendAbilityFragmentHandler

    return (
        WardAbilityFragmentHandler(),
        WardManaAndLifeAbilityFragmentHandler(),
        WardExperienceAbilityFragmentHandler(),
        WardNonmanaAbilityFragmentHandler(),
        WardSacrificeAbilityFragmentHandler(),
        WardBlightAbilityFragmentHandler(),
        WardWaterbendAbilityFragmentHandler(),
    )
