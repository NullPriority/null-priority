from __future__ import annotations

"""One live command provider grants a typed Storm instance to controlled spells."""

from dataclasses import dataclass

from ..ability_fragments import SpellCastKeywordTriggerKind, SpellCastKeywordTriggerSpec, ability_fragment_to_dict
from ..continuous_effect_model import ContinuousEffect, ContinuousEffectOrigin, ContinuousOperation, Layer
from ..native_rules import native
from ..object_predicate import ObjectQuerySpec
from .context import SemanticNodeError


COMMAND_STORM_CAPABILITY = "object.emblem.controlled_instant_sorcery_storm"
COMMAND_STORM_HANDLER = "continuous.command_spell_storm.v1"
COMMAND_STORM_COVERAGE = "command-emblem-controlled-instant-sorcery-storm"
COMMAND_STORM_EVENT = "characteristics.evaluate"


def command_storm_descriptor():
    return {"handler_id": COMMAND_STORM_HANDLER, "schema_version": 1, "event": COMMAND_STORM_EVENT}


def command_storm_fragment():
    return SpellCastKeywordTriggerSpec(SpellCastKeywordTriggerKind.STORM)


@dataclass(frozen=True, slots=True)
class CommandStormGrantHandler:
    handler_id: str = COMMAND_STORM_HANDLER
    schema_version: int = 1
    family: str = "continuous.command_spell_storm"
    event: str = COMMAND_STORM_EVENT
    rule_references: tuple[str, ...] = ("113.4", "611.3a", "611.3b", "613.1f", "702.40a", "707.10")
    capability_dependencies: tuple[str, ...] = (COMMAND_STORM_CAPABILITY,)

    def validate(self, descriptor):
        if not native.valid_command_storm_handler(descriptor, self.handler_id):
            raise SemanticNodeError("A command Storm grant requires its exact registered instant and sorcery scope")
        return command_storm_fragment()

    def lower(self, descriptor, context):
        fragment = self.validate(descriptor)
        return (ContinuousEffect(
            effect_id=f"{context.source_object_id}:{context.component_id}", source_id=context.source_object_id,
            layer=Layer.ABILITY, sublayer="6", timestamp=context.source_timestamp,
            operations=(ContinuousOperation("add_ability", "Storm"),
                        ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(fragment))),
            applies=ObjectQuerySpec(zones=("stack",), controller=context.source_controller, types_any=("instant", "sorcery")),
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
        ),)
