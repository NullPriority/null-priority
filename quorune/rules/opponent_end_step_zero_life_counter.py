"""Close an optional source counter at a loss-free opposing end step."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
    FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
    FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec,
)
from ..counter_names import normalized_counter_name
from ..public_history_query_model import PublicHistoryQuerySpec
from ..replacement.immutable import immutable_fingerprint


CAPABILITY = "counter.producer.optional_opponent_end_step_zero_life_loss"
VARIANT = "opponent_end_step_zero_life_counter"
TEMPLATE = "opponent-end-step-zero-life-counter-v1"
OPTIONAL_TEMPLATE = "opponent-end-step-zero-life-counter-optional-v1"
LIFE_LOSS = PublicHistoryQuerySpec("player_lost_life", reduction="sum_amount")
CONDITION = FixedPublicStateConditionSpec(
    FixedPublicStateConditionKind.HISTORY_COUNT_AT_MOST,
    amount=0, schema_version=8, history_query=LIFE_LOSS,
)
DEPENDENCIES = (
    CAPABILITY, "counter.producer.optional_fixed_event_trigger", "counter.producer.fixed_effect",
    "trigger.condition.fixed_public_state", "trigger.effect.fixed_event", "trigger.placement.apnap",
    *LIFE_LOSS.capability_dependencies,
)


def opponent_end_step():
    return {"all": [
        {"field": "step", "op": "eq", "value": "end_step"},
        {"field": "player", "op": "ne", "value": "$source.controller"},
    ]}


def matches_occurrence(event, condition):
    return event == "step.begin" and immutable_fingerprint(condition) == _CONDITION_FINGERPRINT


_CONDITION_FINGERPRINT = immutable_fingerprint({"all": [
    opponent_end_step(),
    {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
     "op": "truthy", "value": True, "condition": CONDITION.to_dict()},
]})


def closes_counter(effects, target_schema):
    if target_schema is not None or len(effects) != 1:
        return False
    effect = effects[0]
    if (not isinstance(effect, Mapping) or set(effect) != {"op", "card", "counter", "amount", "source"}
            or (effect["op"], effect["card"], effect["source"]) != ("place_counters", "$source.zone_object", "$source")
            or type(effect["amount"]) is not int or effect["amount"] != 1):
        return False
    name = effect["counter"]
    return type(name) is str and bool(name.strip()) and name == normalized_counter_name(name)


def program_dependencies(program):
    occurrence = matches_occurrence(program.event, program.event_condition)
    template = program.provenance.get("template_id")
    if not (occurrence or CAPABILITY in program.capability_dependencies or template == OPTIONAL_TEMPLATE):
        return ()
    wrapper = program.effects[0] if len(program.effects) == 1 else {}
    if (not occurrence or template != OPTIONAL_TEMPLATE or program.active_zone != "battlefield"
            or program.cost_schema is not None or program.handlers or program.destination is not None
            or program.trigger_limit is not None or program.requires_arbiter
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
                    "intervening_condition"} <= set(program.coverage)
            or set(wrapper) != {"op", "player", "effect"}
            or (wrapper["op"], wrapper["player"]) != ("offer_optional_counter_placement", "$controller")
            or not closes_counter((wrapper["effect"],), program.target_schema)):
        raise ValueError("Loss-free opposing end step requires one optional original-source counter")
    return DEPENDENCIES
