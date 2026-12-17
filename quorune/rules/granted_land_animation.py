"""An original land becomes a creature with a live, granted base-stat ability."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE, StaticComponentSpec, ability_fragment_to_dict
from ..characteristic_fragments import (
    CharacteristicQuantityScope, CharacteristicQuantitySpec, characteristic_quantity_capabilities,
)
from ..class_levels import CLASS_LIFECYCLE_CAPABILITY_ID
from ..continuous_effect_model import (
    ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin, ContinuousEffectRelation,
    ContinuousObjectIdentity, ContinuousOperation, Layer,
)
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..resolution_characteristic_model import GRANTED_LAND_ANIMATION_VERSION as VERSION
from ..static_component_scope import GRANTED_STATIC_CHARACTERISTIC_CAPABILITY, GRANTED_STATIC_CHARACTERISTIC_EVENT


CAPABILITY = "continuous.resolution.land_animation_granted_live_base_stats"
HANDLER = "continuous.characteristics.granted-land-count-base.v1"
LAND_COUNT_TEXT = "This creature's power and toughness are each equal to the number of lands you control."
MECHANIC = "land-animation-granted-live-base-stats"
PARENT_TEMPLATE = "class-level-land-animation-grant-v1"
GRANT_TEMPLATE = "granted-controller-land-count-base-v1"
LEVEL_EVENT = "permanent.class_level_changed.self"
LEVEL_CONDITION = FrozenMap({"field": "level", "op": "eq", "value": 3})
LAND_COUNT = CharacteristicQuantitySpec(
    CharacteristicQuantityScope.CONTROLLER_ZONE,
    query=ObjectQuerySpec(zones=("battlefield",), types_all=("land",)),
    schema_version=2,
)
GRANT_DEPENDENCIES = (CAPABILITY, GRANTED_STATIC_CHARACTERISTIC_CAPABILITY, *characteristic_quantity_capabilities(LAND_COUNT))
PARENT_DEPENDENCIES = (*GRANT_DEPENDENCIES, CLASS_LIFECYCLE_CAPABILITY_ID, "target.revalidate_resolution",
                       "trigger.placement.apnap", *FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Haste"])


def animation_target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
            "types_any": ["land"], "controller_relation": "you"}


def land_count_descriptor():
    return {"handler_id": HANDLER, "schema_version": 1, "event": GRANTED_STATIC_CHARACTERISTIC_EVENT,
            "quantity": LAND_COUNT.to_dict()}


@dataclass(frozen=True, slots=True)
class GrantedLandAnimation:
    grant_key: str
    duration = ContinuousEffectDuration.ZONE_OBJECT
    capability_dependencies = PARENT_DEPENDENCIES

    def __post_init__(self):
        if (type(self.grant_key) is not str or self.grant_key.strip() != self.grant_key
                or ":static:granted:" not in self.grant_key
                or not self.grant_key.partition(":static:granted:")[2]):
            raise ValueError("The land form needs its original granted-only characteristic program")

    def effect(self):
        from ..resolution_characteristic_model import CHARACTERISTIC_OPERATION

        return {"op": CHARACTERISTIC_OPERATION, "schema_version": VERSION,
                "card": "$target.0", "characteristics": {"grant_key": self.grant_key}}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"grant_key"}:
            raise ValueError("The retaining land form has a closed grant")
        return cls(value["grant_key"])

    def layer_operations(self):
        fragment = StaticComponentSpec(self.grant_key, 3, GRANTED_STATIC_CHARACTERISTIC_EVENT)
        return (
            (Layer.TYPE, "4", (ContinuousOperation("add_types", ("Creature",), field="card_types"),)),
            (Layer.ABILITY, "6", (ContinuousOperation("add_ability", "Haste"),
                                 ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(fragment)),
                                 ContinuousOperation("add_rules_text", LAND_COUNT_TEXT))),
        )


def uses_granted_land_animation(effect):
    from ..resolution_characteristic_model import CHARACTERISTIC_OPERATION

    return (isinstance(effect, Mapping) and effect.get("op") == CHARACTERISTIC_OPERATION
            and effect.get("schema_version") == VERSION)


def granted_land_program_dependencies(program):
    parent = any(uses_granted_land_animation(effect) for effect in program.effects)
    child = any(handler.get("handler_id") == HANDLER for handler in program.handlers)
    if not (parent or child or CAPABILITY in program.capability_dependencies):
        return ()
    # Paid forms inherit their quoted child's dependencies. Validate the paid
    # source shape here, leaving the linked descriptor check to validate_child.
    from .temporary_land_forms import COUNT, FORMS, TEMPLATE, dependencies, grave_dependencies
    if program.provenance.get("template_id") == TEMPLATE:
        count_form = next(form for form in FORMS if form.quote == COUNT)
        handlers = tuple(handler.get("handler_id") for handler in program.handlers)
        if (parent or handlers not in ((), ("activation.catalog.pinned.v1",))
                or program.event != "activate" or program.active_zone != "battlefield"
                or program.trigger_limit is not None or program.requires_arbiter
                or not program.cost_schema or program.cost_schema.get("text") != count_form.cost
                or not dependencies(program.effects, program.target_schema, program.coverage, program.cost_schema)):
            raise ValueError("Invalid paid retaining land count grant")
        return grave_dependencies()
    if (program.active_zone != "battlefield" or program.cost_schema is not None
            or program.trigger_limit is not None or program.requires_arbiter):
        raise ValueError("Land animation requires its exact ordinary battlefield scope")
    if parent:
        from ..resolution_characteristic_model import fixed_resolution_characteristic_instruction

        if ((program.event, FrozenMap(program.event_condition or {})) != (LEVEL_EVENT, LEVEL_CONDITION)
                or len(program.effects) != 1 or program.handlers
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or MECHANIC not in program.coverage or not program.ability_id.startswith("trigger:")
                or program.provenance.get("template_id") != PARENT_TEMPLATE
                or FrozenMap(program.target_schema or {}) != FrozenMap(animation_target_schema())):
            raise ValueError("Land animation requires its exact current level-three trigger and controlled target")
        spec, _ = fixed_resolution_characteristic_instruction(program.effects[0])
        if not spec.grant_key.startswith(f"{program.oracle_id}:static:granted:"):
            raise ValueError("Land animation cannot substitute an unrelated grant")
        return PARENT_DEPENDENCIES
    from .temporary_land_forms import COUNT_TEMPLATE, grave_descriptor, grave_dependencies
    grave = program.provenance.get("template_id") == COUNT_TEMPLATE
    if (not child or program.event != GRANTED_STATIC_CHARACTERISTIC_EVENT or program.effects
            or program.target_schema is not None or program.event_condition is not None
            or program.provenance.get("granted_only") is not True
            or not program.ability_id.startswith("static:granted:")
            or program.provenance.get("template_id") != (COUNT_TEMPLATE if grave else GRANT_TEMPLATE)
            or tuple(map(FrozenMap, program.handlers)) != (
                FrozenMap(grave_descriptor() if grave else land_count_descriptor()),)):
        raise ValueError("The live base setting belongs only to the granted land ability")
    return grave_dependencies() if grave else GRANT_DEPENDENCIES


def validate_animation_grant(host, spec):
    child = host.semantics.get(spec.grant_key)
    if (child is None or granted_land_program_dependencies(child) != GRANT_DEPENDENCIES
            or not host.semantic_program_is_current_trusted(child)):
        raise ValueError("The land's original granted characteristic is unavailable")


@dataclass(frozen=True, slots=True)
class GrantedLandCountBaseHandler:
    handler_id: str = HANDLER
    schema_version: int = 1
    event: str = GRANTED_STATIC_CHARACTERISTIC_EVENT
    family: str = CAPABILITY
    rule_references: tuple[str, ...] = ("109.5", "604.3a", "613.4b", "613.7a")
    capability_dependencies: tuple[str, ...] = GRANT_DEPENDENCIES

    def validate(self, descriptor):
        from .temporary_land_forms import GRAVE_COUNT, grave_descriptor
        if (isinstance(descriptor, Mapping) and type(descriptor.get("schema_version")) is int
                and FrozenMap(descriptor) == FrozenMap(grave_descriptor())):
            return GRAVE_COUNT
        if (not isinstance(descriptor, Mapping) or type(descriptor.get("schema_version")) is not int
                or FrozenMap(descriptor) != FrozenMap(land_count_descriptor())):
            raise ValueError("Granted base stats require the recipient controller's exact land count")
        return LAND_COUNT

    def may_affect_static_components(self, descriptor):
        return False

    def lower(self, descriptor, context):
        self.validate(descriptor)
        count = context.resolved_quantity
        if count is None:
            return ()
        if type(count) is not int or count < 0 or not context.source_logical_object_id:
            raise ValueError("Granted land stats require a nonnegative current count and original recipient")
        target = ContinuousObjectIdentity(context.source_object_id, context.source_logical_object_id)
        return (ContinuousEffect(
            effect_id=f"{context.source_object_id}:{context.component_id}:7b",
            source_id=context.source_object_id,
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            layer=Layer.POWER_TOUGHNESS, sublayer="7b", timestamp=context.source_timestamp,
            relation=ContinuousEffectRelation.SOURCE_OBJECT, related_object=target,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            operations=(ContinuousOperation("set_power_toughness", (count, count)),),
        ),)
