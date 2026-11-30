"""Global layer-five settings for physical cards, spells, and permanents."""

from dataclasses import dataclass

from ..continuous_effect_model import ContinuousEffect, ContinuousEffectOrigin, ContinuousOperation, Layer
from ..object_predicate import ObjectQuerySpec
from .component_registry import exact_fields
from .context import SemanticNodeError


GLOBAL_COLORLESS_CAPABILITY = "continuous.color.all_cards_spells_permanents_colorless"
GLOBAL_COLORLESS_HANDLER = "continuous.color.all-cards-spells-permanents-colorless.v1"
GLOBAL_COLORLESS_ZONES = ("battlefield", "command", "exile", "graveyard", "hand", "library", "stack")


@dataclass(frozen=True, slots=True)
class GlobalColorlessHandler:
    handler_id: str = GLOBAL_COLORLESS_HANDLER
    schema_version: int = 1
    family: str = GLOBAL_COLORLESS_CAPABILITY
    event: str = "characteristics.evaluate"
    source_component_layer: Layer = Layer.COLOR
    rule_references: tuple[str, ...] = ("109.2a", "109.2b", "111.6", "611.3b", "613.1e", "613.7", "707.2", "707.10")
    capability_dependencies: tuple[str, ...] = (GLOBAL_COLORLESS_CAPABILITY,)

    def validate(self, descriptor):
        exact_fields(descriptor, {"handler_id", "schema_version", "event"}, field="global color setting")
        if (descriptor["handler_id"] != self.handler_id or descriptor["event"] != self.event
                or type(descriptor["schema_version"]) is not int or descriptor["schema_version"] != self.schema_version):
            raise SemanticNodeError("Global color-setting component identity changed")

    def lower(self, descriptor, context):
        self.validate(descriptor)
        return (ContinuousEffect(
            effect_id=f"{context.source_object_id}:{context.component_id}:5",
            source_id=context.source_object_id,
            layer=Layer.COLOR,
            sublayer="5",
            timestamp=context.source_timestamp,
            operations=(ContinuousOperation("remove_all_colors"),),
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            applies=ObjectQuerySpec(zones=GLOBAL_COLORLESS_ZONES),
        ),)

    def descriptor(self):
        return {"handler_id": self.handler_id, "schema_version": self.schema_version, "event": self.event}
