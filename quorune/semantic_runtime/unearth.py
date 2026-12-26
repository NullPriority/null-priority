from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, ClassVar, Mapping

from ..card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from ..rules.capabilities import load_default_capability_registry
from ..unearth import (
    ENERGY_UNEARTH_CAPABILITY, ENERGY_UNEARTH_DEPENDENCIES, ENERGY_UNEARTH_HANDLER_ID,
    ENERGY_UNEARTH_PRICE, ENERGY_UNEARTH_TEMPLATE, EnergyUnearthAbilitySpec,
    OrdinaryUnearthAbilitySpec,
    UNEARTH_ABILITY_HANDLER_ID,
    UNEARTH_CAPABILITY_ID,
    UNEARTH_EFFECT_HANDLER_ID,
    UNEARTH_EFFECT_OPERATION,
    UnearthError,
    UnearthIntent,
)
from .component_registry import RuntimeComponentRegistry, exact_fields
from .context import ReadOnlyHandlerContext, SemanticNodeError, shared_validate_descriptor_fields
from .intents import IntentPlan


@dataclass(frozen=True, slots=True)
class OrdinaryUnearthAbilityHandler:
    handler_id: str = UNEARTH_ABILITY_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.activated.unearth"
    event: str = "activate"
    rule_references: tuple[str, ...] = (
        "602.1",
        "602.2",
        "702.84",
        "702.84a",
    )
    capability_dependencies: tuple[str, ...] = (UNEARTH_CAPABILITY_ID,)

    spec_class: ClassVar = OrdinaryUnearthAbilitySpec

    def validate(
        self,
        descriptor: Mapping[str, Any],
    ) -> OrdinaryUnearthAbilitySpec | EnergyUnearthAbilitySpec:
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
                "ability",
            },
            field="ordinary Unearth handler",
        )
        if type(descriptor.get("schema_version")) is not int:
            raise SemanticNodeError("Unearth schema versions must be integers")
        shared_validate_descriptor_fields(
            descriptor,
            handler_id=self.handler_id,
            handler_id_msg="Unearth handler ID mismatch",
            schema_version=self.schema_version,
            schema_version_msg="Unsupported Unearth handler schema version",
            event=self.event,
            event_msg="Unearth ability handler must use activate",
            complete_card_field=REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            complete_card_msg="Unearth requires complete-card program admission",
        )
        ability = descriptor["ability"]
        if not isinstance(ability, Mapping):
            raise SemanticNodeError("Unearth ability must be an object")
        try:
            return self.spec_class.from_dict(ability)
        except UnearthError as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[OrdinaryUnearthAbilitySpec | EnergyUnearthAbilitySpec, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class EnergyUnearthAbilityHandler(OrdinaryUnearthAbilityHandler):
    handler_id: str = ENERGY_UNEARTH_HANDLER_ID
    schema_version: int = 2
    rule_references: tuple[str, ...] = ("107.14", "118.3", "602.1", "602.2", "702.84", "702.84a")
    capability_dependencies: tuple[str, ...] = ENERGY_UNEARTH_DEPENDENCIES
    spec_class: ClassVar = EnergyUnearthAbilitySpec


class OrdinaryUnearthAbilityRegistry(
    RuntimeComponentRegistry[object, OrdinaryUnearthAbilitySpec | EnergyUnearthAbilitySpec]
):
    pass


@lru_cache(maxsize=1)
def default_ordinary_unearth_ability_registry(
) -> OrdinaryUnearthAbilityRegistry:
    registry = OrdinaryUnearthAbilityRegistry((OrdinaryUnearthAbilityHandler(), EnergyUnearthAbilityHandler()))
    return registry.freeze_with_capabilities(load_default_capability_registry())


def ordinary_unearth_specs_from_descriptors(
    descriptors: tuple[Mapping[str, Any], ...] | list[Mapping[str, Any]],
) -> tuple[OrdinaryUnearthAbilitySpec | EnergyUnearthAbilitySpec, ...]:
    registry = default_ordinary_unearth_ability_registry()
    result: list[OrdinaryUnearthAbilitySpec | EnergyUnearthAbilitySpec] = []
    for descriptor in descriptors:
        if registry.describe(str(descriptor.get("handler_id") or "")) is None:
            continue
        result.extend(registry.lower(descriptor, None))
    if len(result) > 1 and any(isinstance(spec, EnergyUnearthAbilitySpec) for spec in result):
        raise SemanticNodeError("An energy Unearth activation must have one price")
    return tuple(result)


def energy_unearth_program_dependencies(program):
    """Reject mismatched prices even when a parent independently claims the ability."""
    provenance = getattr(program, "provenance", None) or {}
    cost = getattr(program, "cost_schema", None) or {}
    handlers = getattr(program, "handlers", ())
    if (ENERGY_UNEARTH_CAPABILITY not in getattr(program, "capability_dependencies", ())
            and provenance.get("template_id") != ENERGY_UNEARTH_TEMPLATE
            and not any(row.get("handler_id") == ENERGY_UNEARTH_HANDLER_ID for row in handlers)
            and not ((cost.get("energy_payment") or cost.get("text") == ENERGY_UNEARTH_PRICE)
                     and any(effect.get("op") == UNEARTH_EFFECT_OPERATION for effect in program.effects))):
        return ()
    from dataclasses import replace
    from ..card_programs.admission import program_has_complete_card_program_admission
    from ..compiler.activated_costs import activated_ability_cost
    from ..replacement.immutable import immutable_fingerprint
    from .activated_abilities import activated_ability_catalog_descriptor

    if (provenance.get("template_id") != ENERGY_UNEARTH_TEMPLATE or provenance.get("granted_only")
            or not {"graveyard_activation", "zone_object_haste", "unearth_leave_replacement",
                    "delayed_end_step_exile", "unearth"}.issubset(program.coverage)
            or not program_has_complete_card_program_admission(program)
            or (program.event, program.active_zone) != ("activate", "graveyard") or program.trigger_limit is not None
            or program.target_schema is not None or program.event_condition is not None
            or len(program.handlers) != 2
            or tuple(program.effects) != ({"op": UNEARTH_EFFECT_OPERATION, "action": "return"},)
            or not set(ENERGY_UNEARTH_DEPENDENCIES).issubset(program.capability_dependencies)):
        raise ValueError("Energy Unearth requires one printed graveyard activation and return")
    spec = EnergyUnearthAbilityHandler().validate(program.handlers[0])
    ability = spec.to_activated_ability()
    catalog = activated_ability_catalog_descriptor(replace(ability, builtin_semantic_key=program.key))
    span = provenance.get("source_span") if isinstance(provenance.get("source_span"), Mapping) else {}
    if (program.ability_id != "ability:" + spec.ability_id or type(span.get("line")) is not int
            or program.key != f"{program.oracle_id}:{program.ability_id}"
            or span["line"] != spec.line_index + 1
            or immutable_fingerprint(cost) != immutable_fingerprint(activated_ability_cost(ability))
            or immutable_fingerprint(program.handlers[1]) != immutable_fingerprint(catalog)):
        raise ValueError("The Unearth activation must pay the original eight energy counters")
    return ENERGY_UNEARTH_DEPENDENCIES


@dataclass(frozen=True, slots=True)
class UnearthEffectHandler:
    operation: str = UNEARTH_EFFECT_OPERATION
    handler_id: str = UNEARTH_EFFECT_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.unearth"
    rule_references: tuple[str, ...] = ("702.84", "702.84a")
    capability_dependencies: tuple[str, ...] = (UNEARTH_CAPABILITY_ID,)

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        allowed = {"op", "action", "_replacement_selections"}
        unknown = sorted(set(effect) - allowed)
        missing = sorted({"op", "action"} - set(effect))
        if missing or unknown:
            raise SemanticNodeError(
                "Unearth effect has an invalid shape"
            )
        if effect["op"] != self.operation:
            raise SemanticNodeError("Unearth effect operation mismatch")
        action = str(effect["action"] or "")
        if action not in {"return", "exile"}:
            raise SemanticNodeError("Unearth effect action is unsupported")
        source = context.source
        if source is None or not all(
            (source.stack_ref, source.object_id, source.logical_object_id, source.card_ref)
        ):
            raise SemanticNodeError("Unearth effect requires typed source identity")
        selections = effect.get("_replacement_selections") or ()
        if not isinstance(selections, (list, tuple)):
            raise SemanticNodeError(
                "Unearth replacement selections must be an array"
            )
        try:
            intent = UnearthIntent(
                action=action,
                actor=context.actor,
                stack_ref=source.stack_ref,
                object_id=str(source.object_id),
                card_ref=str(source.card_ref),
                logical_object_id=str(source.logical_object_id),
                replacement_selections=tuple(selections),
            )
        except UnearthError as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(intent,),
        )


UNEARTH_EFFECT_HANDLERS = (UnearthEffectHandler(),)


__all__ = [
    "default_ordinary_unearth_ability_registry",
    "OrdinaryUnearthAbilityHandler",
    "OrdinaryUnearthAbilityRegistry",
    "EnergyUnearthAbilityHandler",
    "energy_unearth_program_dependencies",
    "ordinary_unearth_specs_from_descriptors",
    "UNEARTH_EFFECT_HANDLERS",
    "UnearthEffectHandler",
]
