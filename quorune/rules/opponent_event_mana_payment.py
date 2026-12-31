"""One original opponent can pay a fixed resolution cost before a controller result."""
from __future__ import annotations

from collections.abc import Mapping

from ..native_rules import native
OpponentEventManaPayment = native.OpponentEventManaPayment

from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec


OPPONENT_EVENT_MANA_PAYMENT_FIELD = "opponent_event_mana_payment_version"
OPPONENT_EVENT_MANA_PAYMENT_CAPABILITY = "effect.choice.opponent_event_fixed_mana_payment"
OPPONENT_SOURCE_POWER_MANA_CAPABILITY = "effect.choice.opponent_source_power_mana_payment"
SOURCE_POWER_PRICE = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, "power")


def uses_opponent_event_mana_payment(effect):
    return OpponentEventManaPayment.marks(effect)


def present_automatic_draw_tax_decline(context, decision, principal, stack):
    """Tell the payer which unaffordable cast-draw choices support auto-pass."""
    if (
        decision.kind != "semantic.choice" or context.get("payable") is not False
        or not principal.startswith("pilot:") or principal[6:] not in decision.actors
    ):
        return
    item = next((row for row in stack if row.ref == context.get("stack")), None)
    if not item or item.kind != "triggered_ability" or item.context.get("event") != "spell.cast":
        return
    effect = decision.continuation.get("effect")
    if not uses_opponent_event_mana_payment(effect):
        return
    unpaid = effect.get("declined_effects", ())
    if len(unpaid) != 1:
        return
    result = unpaid[0].get("op")
    source_power_draw = result == "draw" and uses_opponent_source_power_payment(effect)
    cost = effect.get("cost")
    single_mana_draw_offer = (
        result == "offer_draw" and effect.get(OPPONENT_EVENT_MANA_PAYMENT_FIELD) == 1
        and isinstance(cost, Mapping) and cost.get("GENERIC") == 1
    )
    if source_power_draw or single_mana_draw_offer:
        context["allow_automatic_decline"] = True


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


def ignores_draw_ordinals(program) -> bool:
    if program is None or program.event != "card.drawn" or len(program.effects) != 1:
        return False
    effect = program.effects[0]
    if not uses_opponent_event_mana_payment(effect):
        return False
    try:
        return bool(opponent_event_mana_payment_program_dependencies(program, effect))
    except (TypeError, ValueError):
        return False


def resolved_opponent_event_mana_payment(effect, actor, beneficiary, *, continuation=False):
    return OpponentEventManaPayment.resolved(effect, actor, beneficiary, continuation)


def bind_event_player_payment_choice(item, effect, *, resuming_actor=None):
    OpponentEventManaPayment.bind(item, effect, resuming_actor)


def payment_concession_offer(host, continuation, actor):
    effect = continuation.effect
    if (actor not in host.active_seats or effect.get("player") != actor
            or not uses_opponent_event_mana_payment(effect)):
        return None
    from .action_catalog import _concede_offer

    return _concede_offer(host, actor)


def departed_payment_effects(host, effect):
    """Use only after native binding has sealed the actor and unpaid branch."""
    if not uses_opponent_event_mana_payment(effect):
        return None
    payer = effect["player"]
    if type(payer) is not str or payer not in host.state.players:
        raise ValueError("Unrecognized event payer")
    if payer not in host.active_seats:
        unpaid = effect.get("declined_effects")
        if not isinstance(unpaid, (list, tuple)) or not unpaid or any(
            not isinstance(child, Mapping) or not child.get("op") for child in unpaid
        ):
            raise ValueError("Missing unpaid payment branch")
        return tuple(unpaid)
    return None
