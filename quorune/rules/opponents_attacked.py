"""Count declared direct recipients, including players who have since left."""

from ..attack_history_quantity import (
    BEING_ATTACKED_CAPABILITY as BEING_ATTACKED_CAPABILITY,
    CAPABILITY as CAPABILITY,
    OpponentsAttacked as OpponentsAttacked,
    OpponentsBeingAttacked as OpponentsBeingAttacked,
)


def opponents_being_attacked(host, controller: str) -> int:
    """Count distinct in-game opponents currently being attacked in this combat."""
    combat = getattr(host.state, "combat", None)
    if combat is None or not combat.attackers:
        return 0
    attacked: set[str] = set()
    for attacker_id, target in combat.attackers.items():
        defender = host._defending_player_for_attacker(attacker_id, target)
        if defender is None or defender == controller:
            continue
        player = host.state.players.get(defender)
        if player is not None and player.in_game:
            attacked.add(defender)
    return len(attacked)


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
