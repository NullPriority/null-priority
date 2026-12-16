"""Count declared direct recipients, including players who have since left."""

from ..attack_history_quantity import CAPABILITY as CAPABILITY, OpponentsAttacked as OpponentsAttacked


def opponents_attacked(state, controller: str) -> int:
    from ..native_rules import native
    from ..turn_history import current_turn_history_events

    history = state.turn_history
    if history is None or history.schema_version != 1 or history.turn_sequence != state.turn_sequence:
        raise ValueError("Current attack history required")
    events = current_turn_history_events(
        history, turn_sequence=state.turn_sequence, kind="creature_attacked",
    )
    return native.opponents_attacked(
        controller, [(event.actor, event.target_kind, event.target) for event in events],
    )
