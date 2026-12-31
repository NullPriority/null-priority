from dataclasses import dataclass

from ..continuous_effect_model import ContinuousEffect, ContinuousEffectOrigin, ContinuousEffectRelation
from ..continuous_effect_model import ContinuousObjectIdentity, ContinuousOperation, Layer
from ..linked_exile_characteristic_model import (
    CAPABILITY, EQUIPPED_POWER, HANDLER_ID, MODIFIER_CAPABILITY, MODIFIER_HANDLER, MODIFIER_OPERATION,
    STATS_OPERATION, TYPE_OPERATION,
)
from ..rules.linked_exile_characteristics import modifier_link
from ..object_predicate import ObjectQuerySpec
from ..rules.linked_exile_characteristics import characteristic_link_binding
from .context import SemanticNodeError


@dataclass(frozen=True, slots=True)
class LinkedExileCharacteristicsHandler:
    handler_id: str = HANDLER_ID
    schema_version: int = 1
    family: str = CAPABILITY
    event: str = "characteristics.evaluate"
    source_component_layer: Layer = Layer.TYPE
    rule_references: tuple[str, ...] = ("607.2a", "611.3a", "613.1d", "613.4b")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)

    def validate(self, descriptor):
        try:
            return characteristic_link_binding(descriptor)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def may_affect_static_components(self, descriptor):
        self.validate(descriptor)
        return True

    def lower(self, descriptor, context):
        self.validate(descriptor)
        if not context.linked_characteristic_cards:
            return ()
        if not context.source_logical_object_id:
            raise SemanticNodeError("The linked characteristic setting needs the original source incarnation")
        scope = dict(source_id=context.source_object_id, timestamp=context.source_timestamp,
                     origin=ContinuousEffectOrigin.STATIC_ABILITY, applies=ObjectQuerySpec(zones=("battlefield",)),
                     relation=ContinuousEffectRelation.SOURCE_OBJECT,
                     related_object=ContinuousObjectIdentity(context.source_object_id, context.source_logical_object_id))
        values = tuple(identity.to_dict() for identity in context.linked_characteristic_cards)
        return tuple(ContinuousEffect(
            effect_id=f"{context.source_object_id}:{context.component_id}:{sublayer}", layer=layer, sublayer=sublayer,
            operations=(ContinuousOperation(operation, values),), **scope,
        ) for layer, sublayer, operation in (
            (Layer.TYPE, "4", TYPE_OPERATION), (Layer.POWER_TOUGHNESS, "7b", STATS_OPERATION),
        ))


@dataclass(frozen=True, slots=True)
class LinkedExileModifierHandler:
    """A separate layer 7c sum, with an independent equipment ability in layer 6."""

    handler_id: str = MODIFIER_HANDLER
    schema_version: int = 1
    family: str = MODIFIER_CAPABILITY
    event: str = "characteristics.evaluate"
    rule_references: tuple[str, ...] = ("607.2a", "607.3", "611.3a", "613.1f", "613.4c", "702.111b")
    capability_dependencies: tuple[str, ...] = (MODIFIER_CAPABILITY,)

    def validate(self, descriptor):
        try:
            return modifier_link(descriptor)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def descriptor_source_component_layer(self, descriptor):
        _, scope = self.validate(descriptor)
        return Layer.ABILITY if scope == EQUIPPED_POWER else Layer.POWER_TOUGHNESS

    def may_affect_static_components(self, descriptor):
        self.validate(descriptor)
        return False

    def lower(self, descriptor, context):
        pair, scope = self.validate(descriptor)
        if not context.source_logical_object_id:
            raise SemanticNodeError("An exile adjustment requires the original source incarnation")
        source = ContinuousObjectIdentity(context.source_object_id, context.source_logical_object_id)
        attached = scope == EQUIPPED_POWER
        if attached and context.attached_object is None:
            return ()
        role = (ContinuousEffectRelation.SOURCE_ATTACHED_TO_OBJECT if attached
                else ContinuousEffectRelation.SOURCE_OBJECT)
        common = dict(source_id=source.object_id, timestamp=context.source_timestamp,
                      origin=ContinuousEffectOrigin.STATIC_ABILITY, relation=role,
                      related_object=context.attached_object if attached else source,
                      applies=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)))
        effects = []
        prefix = f"{source.object_id}:{context.component_id}"
        if attached:
            effects.append(ContinuousEffect(
                effect_id=f"{prefix}:6", layer=Layer.ABILITY, sublayer="6",
                operations=(ContinuousOperation("add_ability", "Menace"),), **common,
            ))
        if context.linked_characteristic_cards:
            value = {
                "binding_id": pair, "scope": scope, "source": source.to_dict(),
                "objects": [row.to_dict() for row in context.linked_characteristic_cards],
            }
            effects.append(ContinuousEffect(
                effect_id=f"{prefix}:7c", layer=Layer.POWER_TOUGHNESS, sublayer="7c",
                operations=(ContinuousOperation(MODIFIER_OPERATION, value),), **common,
            ))
        return tuple(effects)
