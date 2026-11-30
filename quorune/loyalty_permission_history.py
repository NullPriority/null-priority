"""Typed turn-scoped loyalty facts for additional activation permissions."""

from .turn_history_model import ADDITIONAL_LOYALTY_GRANTED, PLANESWALKER_LOYALTY_PAID
from .turn_history import current_turn_history_events


def loyalty_permission_history(state):
    history = state.turn_history
    if history is None or history.loyalty_permission_history_version != 1:
        return None
    return history


def planeswalker_loyalty_paid_this_turn(state, actor):
    history = loyalty_permission_history(state)
    if history is None:
        return None
    return any(
        event.actor == actor
        for event in current_turn_history_events(
            history, turn_sequence=state.turn_sequence, kind=PLANESWALKER_LOYALTY_PAID,
        )
    )


def remaining_additional_loyalty_uses(state, actor, incarnation):
    history = loyalty_permission_history(state)
    if history is None:
        return 0
    grants = sum(
        event.actor == actor
        for event in current_turn_history_events(
            history, turn_sequence=state.turn_sequence, kind=ADDITIONAL_LOYALTY_GRANTED,
        )
    )
    spent = sum(
        event.actor == actor and event.object_incarnation == incarnation and event.amount == 1
        for event in current_turn_history_events(
            history, turn_sequence=state.turn_sequence, kind=PLANESWALKER_LOYALTY_PAID,
        )
    )
    return max(0, grants - spent)


def _live_planeswalker(host, player, source):
    return (source.zone == "battlefield" and source.controller == player and not source.phased_out
            and "planeswalker" in host._public_object_query_result(source).types)


def may_use_additional_loyalty(host, player, source):
    return (remaining_additional_loyalty_uses(host.state, player, source.logical_object_id) > 0
            and _live_planeswalker(host, player, source))


def capture_planeswalker_loyalty_payment(host, player, source, ability):
    """Capture the controlled object before payment or a possible departure."""
    if (ability.loyalty_delta is None or loyalty_permission_history(host.state) is None
            or not _live_planeswalker(host, player, source)):
        return None
    from .loyalty_usage import committed_loyalty_uses
    from .semantic_runtime.action_permissions import controlled_planeswalker_loyalty_use_limit

    used = committed_loyalty_uses(
        source.annotations, logical_object_id=source.logical_object_id, turn_sequence=host.state.turn_sequence,
    )
    additional = used >= controlled_planeswalker_loyalty_use_limit(host, player, source)
    if additional and not may_use_additional_loyalty(host, player, source):
        raise ValueError("Loyalty permission changed before payment")
    return source.logical_object_id, int(additional)


def record_planeswalker_loyalty_payment(host, actor, payment):
    if payment is not None:
        incarnation, additional_use = payment
        host._record_turn_history(
            PLANESWALKER_LOYALTY_PAID, actor=actor, object_incarnation=incarnation, amount=additional_use,
        )


def record_additional_loyalty_grant(host, actor, stack_identity):
    history = loyalty_permission_history(host.state)
    if history is None:
        raise ValueError("Additional loyalty permission requires a complete turn history")
    if any(event.target == stack_identity for event in current_turn_history_events(
        history, turn_sequence=host.state.turn_sequence, kind=ADDITIONAL_LOYALTY_GRANTED,
    )):
        raise ValueError("This resolving stack object already granted its additional loyalty use")
    host._record_turn_history(
        ADDITIONAL_LOYALTY_GRANTED, actor=actor, target=stack_identity, target_kind="stack_object",
    )
