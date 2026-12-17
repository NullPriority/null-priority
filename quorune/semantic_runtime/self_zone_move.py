from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Mapping

from ..card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from ..rules.capabilities import load_default_capability_registry
from ..self_zone_move import (
    SelfZoneMoveError,
    SelfZoneMoveIntent,
    SelfZoneMoveSpec,
    SELF_ZONE_MOVE_ABILITY_HANDLER_ID,
    SELF_ZONE_MOVE_CAPABILITY_ID,
    SELF_ZONE_MOVE_EFFECT_HANDLER_ID,
    SELF_ZONE_MOVE_OPERATION,
)
from .component_registry import RuntimeComponentRegistry, exact_fields
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan


@dataclass(frozen=True, slots=True)
class SelfZoneMoveAbilityHandler:
    handler_id: str = SELF_ZONE_MOVE_ABILITY_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.activated.self_zone_move"
    event: str = "activate"
    rule_references: tuple[str, ...] = ("400.7", "602.1", "602.2", "701.23")
    capability_dependencies: tuple[str, ...] = (SELF_ZONE_MOVE_CAPABILITY_ID,)

    def validate(self, descriptor: Mapping[str, Any]) -> SelfZoneMoveSpec:
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
                "move",
            },
            field="self-zone-move ability handler",
        )
        if descriptor["handler_id"] != self.handler_id or descriptor["event"] != self.event:
            raise SemanticNodeError("Self-zone-move handler identity changed")
        if descriptor["schema_version"] != self.schema_version:
            raise SemanticNodeError("Unsupported self-zone-move handler schema")
        value = descriptor["move"]
        if not isinstance(value, Mapping):
            raise SemanticNodeError("Self-zone-move descriptor must be an object")
        try:
            spec = SelfZoneMoveSpec.from_dict(value)
        except SelfZoneMoveError as exc:
            raise SemanticNodeError(str(exc)) from exc
        if descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD] is not spec.requires_complete_card_program:
            raise SemanticNodeError("Self-zone complete-card policy changed")
        return spec

    def lower(self, descriptor: Mapping[str, Any], context: object) -> tuple[SelfZoneMoveSpec, ...]:
        del context
        return (self.validate(descriptor),)


class SelfZoneMoveAbilityRegistry(RuntimeComponentRegistry[object, SelfZoneMoveSpec]):
    pass


@lru_cache(maxsize=1)
def default_self_zone_move_ability_registry() -> SelfZoneMoveAbilityRegistry:
    registry = SelfZoneMoveAbilityRegistry((SelfZoneMoveAbilityHandler(),))
    return registry.freeze_with_capabilities(load_default_capability_registry())


def self_zone_move_specs_from_descriptors(
    descriptors: tuple[Mapping[str, Any], ...] | list[Mapping[str, Any]],
) -> tuple[SelfZoneMoveSpec, ...]:
    registry = default_self_zone_move_ability_registry()
    result: list[SelfZoneMoveSpec] = []
    for descriptor in descriptors:
        if registry.describe(str(descriptor.get("handler_id") or "")) is None:
            continue
        result.extend(registry.lower(descriptor, None))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class SelfZoneMoveEffectHandler:
    operation: str = SELF_ZONE_MOVE_OPERATION
    handler_id: str = SELF_ZONE_MOVE_EFFECT_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.self_move"
    rule_references: tuple[str, ...] = ("400.7", "608.2c", "701.23")
    capability_dependencies: tuple[str, ...] = (SELF_ZONE_MOVE_CAPABILITY_ID,)

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        from ..source_sacrifice_model import SOURCE_SACRIFICE_FIELD
        if SOURCE_SACRIFICE_FIELD in effect:
            from .source_sacrifice import lower_fixed_source_sacrifice
            return lower_fixed_source_sacrifice(effect, context, handler_id=self.handler_id)
        from ..rules.graveyard_self_return import GRAVEYARD_SELF_RETURN_VERSION,GRAVEYARD_SELF_ENTRY_VERSION,graveyard_self_return_dependencies
        try:graveyard_self_return_dependencies(effect)
        except ValueError as exc:raise SemanticNodeError(str(exc)) from exc
        from ..self_zone_move_followups import FIELD, decode_self_entry_followup
        if FIELD in effect:
            try:decode_self_entry_followup(effect)
            except (ValueError, TypeError, KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
        from ..rules.revealed_hand_zone_move import FIELD as HAND_ENTRY_FIELD, revealed_hand_entry_payload_dependencies

        try:
            revealed_hand_entry_payload_dependencies(effect, runtime=True)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        allowed = {"op", "origin", "destination", "tapped", "source_form", "_replacement_selections", HAND_ENTRY_FIELD}
        allowed.add(FIELD)
        from ..source_self_entry_counter_model import FIELD as COUNTER_FIELD, source_self_entry_counter_from_effect
        entry_counter = None
        if COUNTER_FIELD in effect:
            try:entry_counter = source_self_entry_counter_from_effect(effect)
            except (ValueError, TypeError, KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
        allowed.add(COUNTER_FIELD)
        allowed.add(GRAVEYARD_SELF_RETURN_VERSION)
        allowed.add(GRAVEYARD_SELF_ENTRY_VERSION)
        if "entry_face" in effect:
            if GRAVEYARD_SELF_ENTRY_VERSION not in effect or effect["entry_face"] not in ("up", "down"):
                raise SemanticNodeError("A graveyard return needs a resolved face")
            allowed.add("entry_face")
        allowed.add('_aura_target_ref')
        from ..rules.graveyard_aura_entry import GRAVEYARD_AURA_ENTRY_FIELD, validate_bound_graveyard_aura_entry

        aura_reference, aura_identity = effect.get('_aura_target_ref'), None
        if GRAVEYARD_AURA_ENTRY_FIELD in effect:
            allowed.add(GRAVEYARD_AURA_ENTRY_FIELD)
            try:
                aura_reference, aura_identity = validate_bound_graveyard_aura_entry(effect)
            except ValueError as exc:
                raise SemanticNodeError(str(exc)) from exc
        if set(effect) - allowed or not {"op", "origin", "destination", "tapped", "source_form"}.issubset(effect):
            raise SemanticNodeError("Self-zone-move effect has an invalid shape")
        if effect["op"] != self.operation:
            raise SemanticNodeError("Self-zone-move effect operation changed")
        source = context.source
        if source is None or not all((source.stack_ref, source.object_id, source.logical_object_id, source.card_ref)):
            raise SemanticNodeError("Self-zone movement requires source identity")
        selections = effect.get("_replacement_selections") or ()
        if not isinstance(selections, (list, tuple)):
            raise SemanticNodeError("Self-zone replacement selections must be an array")
        try:
            intent = SelfZoneMoveIntent(
                actor=context.actor,
                stack_ref=str(source.stack_ref),
                object_id=str(source.object_id),
                card_ref=str(source.card_ref),
                logical_object_id=str(source.logical_object_id),
                origin=effect["origin"],
                destination=effect["destination"],
                tapped=effect["tapped"],
                source_form=effect["source_form"],
                replacement_selections=tuple(selections),
                effect_face_down=effect.get("entry_face") == "down",
                aura_target_ref=aura_reference,
                effect_entry_counters=((entry_counter.materialize(actor=context.actor, source=source.stack_ref),)
                                       if entry_counter is not None else ()),
                aura_target_logical_object_id=aura_identity,
            )
        except SelfZoneMoveError as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


SELF_ZONE_MOVE_EFFECT_HANDLERS = (SelfZoneMoveEffectHandler(),)


__all__ = [
    "default_self_zone_move_ability_registry",
    "SelfZoneMoveAbilityHandler",
    "SelfZoneMoveAbilityRegistry",
    "self_zone_move_specs_from_descriptors",
    "SELF_ZONE_MOVE_EFFECT_HANDLERS",
    "SelfZoneMoveEffectHandler",
]
