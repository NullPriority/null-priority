"""Independent attack-declaration and death occurrences with a shared reward."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_batch_model import (
    ATTACK_BATCH_CONDITION, QUALIFIED_ATTACK_BATCH_CAPABILITY, QualifiedAttackBatchSpec,
    attack_batch_conditions,
)
from ..creature_subtypes import canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .event_subscriptions import FixedEventSubscription, FixedEventSubscriptionSet, fixed_event_subscription_condition
from .experience_results import controller_experience_counter_effect


CAPABILITY = "trigger.result.subtype_attack_declaration_or_death_experience"
TEMPLATE = "subtype-attack-declaration-or-individual-death-experience-v1"
VARIANT = "subtype_attack_batch_or_death_experience"
ATTACK_EVENT = "creature.attacks"
DEATH_EVENT = "permanent.graveyard"
DEPENDENCIES = (
    CAPABILITY, QUALIFIED_ATTACK_BATCH_CAPABILITY, "trigger.subscription.fixed_multi_event",
    "trigger.event.normalized_public_action", "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "counter.producer.fixed_player_effect",
)


def subtype_attack_death_experience_condition(subtype):
    if not isinstance(subtype, str) or canonical_creature_subtype(subtype) != subtype:
        raise ValueError("Experience requires one canonical creature subtype")
    query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), subtypes_any=(subtype,))
    batch = QualifiedAttackBatchSpec(query)
    return fixed_event_subscription_condition((
        FixedEventSubscription(ATTACK_EVENT, {"all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": ATTACK_BATCH_CONDITION, "op": "gte", "value": 1, "attack_batch": batch.to_dict()},
        ]}),
        FixedEventSubscription(DEATH_EVENT, {"field": "subtypes", "op": "contains_any", "value": [subtype]}),
    ))


def is_single_experience_reward(effects, target_schema):
    return (target_schema is None and len(effects) == 1 and type(effects[0].get("amount")) is int
            and FrozenMap(effects[0]) == FrozenMap(controller_experience_counter_effect()))


def subtype_attack_death_experience_program_dependencies(program):
    declared = CAPABILITY in program.capability_dependencies
    if not declared and program.event != ATTACK_EVENT:
        return ()
    subscriptions = FixedEventSubscriptionSet.from_condition(program.event_condition)
    if not declared and (
        subscriptions is None or not all(subscriptions.subscription_for(event) for event in (ATTACK_EVENT, DEATH_EVENT))
        or not is_single_experience_reward(program.effects, program.target_schema)
    ):
        return ()
    try:
        (batch,) = attack_batch_conditions(program.event_condition)
        (subtype,) = batch.query.subtypes_any
        expected = subtype_attack_death_experience_condition(subtype)
    except (TypeError, ValueError) as exc:
        raise ValueError("Experience requires the original qualified attack and matching individual death") from exc
    if ((program.event, program.active_zone) != (ATTACK_EVENT, "battlefield")
            or not is_single_experience_reward(program.effects, program.target_schema)
            or FrozenMap(program.event_condition) != FrozenMap(expected)
            or not {"one_or_more_event_batch", "fixed_multi_event_subscription",
                    CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None):
        raise ValueError("Experience requires the original qualified attack and matching individual death")
    return DEPENDENCIES


def retains_individual_experience_death(program, event):
    return event == DEATH_EVENT and CAPABILITY in program.capability_dependencies
