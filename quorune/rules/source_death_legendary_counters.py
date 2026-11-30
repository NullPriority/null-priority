"""A source's death counter count applied to its controller's current legendary creatures."""

from collections.abc import Mapping
from dataclasses import replace
import re

from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
from ..object_predicate import ObjectQuerySpec
from ..query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import thaw_value
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec
from .effect_shape_walkers import nested_effects


CAPABILITY = "counter.producer.source_death_legendary_counter_set"
MECHANIC = "source-death-legendary-counter-set"
DEPENDENCIES = (
    CAPABILITY, SCALAR_AMOUNT_CAPABILITY, DECLARED_AMOUNT_CAPABILITY,
    "counter.producer.fixed_permanent_set_effect", "counter.producer.fixed_event_trigger",
    "counter.placement.quantity_replacement", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
)
_AMOUNT = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, counter_name="+1/+1", schema_version=2)


def source_death_legendary_counter_projection(effect):
    if not isinstance(effect, Mapping) or set(effect) != {"op", "source", "set", "counter", "amount"}:
        return None
    if effect["op"] != "place_counters_on_set" or effect["source"] != "$source" or effect["counter"] != "+1/+1":
        return None
    cohort = AffectedPermanentSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), supertypes_all=("legendary",)),
        controller_relation=PermanentControllerRelation.ACTOR,
    )
    if thaw_value(effect["set"]) != cohort.to_dict():
        return None
    try:
        amount = ScalarEffectAmountSpec.from_dict(effect["amount"])
    except (TypeError, ValueError, KeyError):
        return None
    if (type(amount.binding_id) is not str
            or re.fullmatch(r"(?:.+:)?scalar:x:[0-9a-f]{24}", amount.binding_id) is None
            or replace(amount, binding_id=None) != _AMOUNT):
        return None
    return {**thaw_value(effect), "amount": 2}


def source_death_legendary_counter_node_dependencies(effects, target_schema, mechanics):
    if (target_schema is not None or MECHANIC not in mechanics or len(effects) != 1
            or source_death_legendary_counter_projection(effects[0]) is None):
        return ()
    return DEPENDENCIES


def source_death_legendary_counter_program_dependencies(program):
    if (MECHANIC not in program.coverage and CAPABILITY not in program.capability_dependencies
            and not any(source_death_legendary_counter_projection(effect) is not None
                        for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = source_death_legendary_counter_node_dependencies(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("creature.dies.self", "battlefield")
            or program.event_condition is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None or not program.ability_id.startswith("trigger:")):
        raise ValueError("Source-death legendary counters require the original unqualified self-death trigger")
    return required
