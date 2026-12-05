"""One original opponent can pay a fixed resolution cost before a controller result."""
from __future__ import annotations

from _quorune_rules_native import OpponentEventManaPayment

from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec


OPPONENT_EVENT_MANA_PAYMENT_FIELD = "opponent_event_mana_payment_version"
OPPONENT_EVENT_MANA_PAYMENT_CAPABILITY = "effect.choice.opponent_event_fixed_mana_payment"
OPPONENT_SOURCE_POWER_MANA_CAPABILITY = "effect.choice.opponent_source_power_mana_payment"
SOURCE_POWER_PRICE = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, "power")


def uses_opponent_event_mana_payment(effect):
    return OpponentEventManaPayment.marks(effect)


def opponent_event_payment_conditions_match(event, condition, child):
    return OpponentEventManaPayment.condition(event, condition, child)


def opponent_event_mana_payment_effect(amount, child, *, attacker=False):
    return OpponentEventManaPayment.effect(amount, child, attacker)


def uses_opponent_source_power_payment(effect):
    return OpponentEventManaPayment.source_power(effect)


def opponent_source_power_payment_condition():
    return OpponentEventManaPayment.power_condition()


def opponent_source_power_mana_effect():
    return OpponentEventManaPayment.power_effect()


def materialize_opponent_source_power_payment(host, effect, item):
    return OpponentEventManaPayment.materialize(host, effect, item)


def opponent_event_mana_payment_capabilities(effect):
    return OpponentEventManaPayment.capabilities(effect)


def opponent_event_mana_payment_program_dependencies(program, effect):
    return OpponentEventManaPayment.dependencies(program, effect)


def resolved_opponent_event_mana_payment(effect, actor, beneficiary, *, continuation=False):
    return OpponentEventManaPayment.resolved(effect, actor, beneficiary, continuation)


def bind_event_player_payment_choice(item, effect, *, resuming_actor=None):
    OpponentEventManaPayment.bind(item, effect, resuming_actor)
