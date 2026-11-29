"""Check a source's named counters after placement, before reset and creation."""

from collections.abc import Mapping

from ..fixed_token_production import replicated_ring_token_effect
from ..replacement.immutable import FrozenMap, thaw_value
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec
from .effect_shape_walkers import nested_effects


OPERATION = "remove_source_named_counters_and_create_tokens"
CAPABILITY = "counter.resolution.source_night_threshold_token_release"
MECHANIC = "source-night-counter-threshold-token-release"
DEPENDENCIES = (
    CAPABILITY, SCALAR_AMOUNT_CAPABILITY,
    "trigger.effect.fixed_event", "trigger.placement.apnap",
    "counter.producer.fixed_effect", "counter.producer.fixed_event_trigger", "counter.placement.quantity_replacement",
    "counter.removal.all_named_source_effect", "token.creation.fixed_definition", "mana.activated.fixed_output",
)
UPKEEP_CONDITION = FrozenMap({"all": [
    {"field": "player", "op": "eq", "value": "$source.controller"},
    {"field": "step", "op": "eq", "value": "upkeep"},
]})


def release_effects():
    observed = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, counter_name="night", schema_version=2)
    return (
        {"op": "place_counters", "card": "$source.zone_object", "counter": "night",
         "amount": 1, "source": "$source"},
        {"op": OPERATION, "schema_version": 1, "player": "$controller",
         "source": "$source.zone_object", "counter": "night", "minimum": 8,
         "observed": observed.to_dict(), "token": replicated_ring_token_effect()},
    )


def uses_source_counter_token_release(effect):
    return isinstance(effect, Mapping) and effect.get("op") == OPERATION


def source_counter_token_release_node_dependencies(effects, target_schema, mechanics):
    if (target_schema is not None or MECHANIC not in mechanics
            or thaw_value(effects) != list(release_effects())):
        return ()
    if any(type(effects[1][field]) is not int for field in ("schema_version", "minimum")):
        return ()
    if type(effects[0]["amount"]) is not int or type(effects[1]["token"]["quantity"]) is not int:
        return ()
    return DEPENDENCIES


def source_counter_token_release_program_dependencies(program):
    if (MECHANIC not in program.coverage and not any(uses_source_counter_token_release(effect)
            for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = source_counter_token_release_node_dependencies(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != UPKEEP_CONDITION
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or "intervening_condition" in program.coverage):
        raise ValueError("Night-counter release requires its original controller upkeep and ordered placement")
    return required


def resolved_release_count(effect, *, actor, stack_controller):
    expected = release_effects()[1]
    if (not isinstance(effect, Mapping) or set(effect) != set(expected)
            or type(effect.get("schema_version")) is not int or type(effect.get("minimum")) is not int
            or type(effect.get("observed")) is not int or effect["observed"] < 0
            or effect.get("player") != actor or actor != stack_controller
            or effect["source"] is not None and (type(effect["source"]) is not str or not effect["source"])
            or thaw_value(effect) != {**expected, "player": actor, "source": effect["source"],
                "observed": effect["observed"], "token": replicated_ring_token_effect(controller=actor)}):
        raise ValueError("Night-counter release lost its source, actual count, or fixed token definition")
    return effect["observed"]
