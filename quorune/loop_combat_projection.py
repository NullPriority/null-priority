"""Project the public changes between two native extra-combat witnesses."""

from dataclasses import replace
from typing import TYPE_CHECKING, Mapping

from .continuous_effect_model import ContinuousEffect
from .loop_combat_outcome import CombatCycleOutcome
from .record_checkpoint import authoritative_state_hash

if TYPE_CHECKING:
    from .model import GameState
    from .session import CommanderSession
    from .turn_priority_model import PriorityWindowHolds


def project_closed_combats(
    session: "CommanderSession", before: "GameState", outcome: CombatCycleOutcome,
    extra: int, holds: "Mapping[str, PriorityWindowHolds]",
) -> bool:
    """Advance a closed, nonlethal cycle. The caller owns rollback on failure."""
    if extra <= 0:
        return extra == 0
    engine, state = session.engine, session.state
    seat = state.active_player
    target = outcome.target
    if (seat is None or state.priority_player != seat or state.pending_decision is None
            or state.pending_decision.kind != "priority" or extra > outcome.safe_repeats(state)
            or state.turn_history is None or before.turn_history is None or not state.continuous_effects):
        return False
    counters = state.ref_counters
    deltas = {key: value - before.ref_counters.get(key, 0) for key, value in counters.items()}
    changed = {key for key, delta in deltas.items() if delta}
    event_step = state.event_sequence - before.event_sequence
    priority_step = state.priority_epoch - before.priority_epoch
    revision_step = state.revision - before.revision
    grant = state.continuous_effects[-1]
    if (not before.ref_counters.keys() <= counters.keys() or any(delta < 0 for delta in deltas.values())
            or changed - {"CD", "CE", "S", "TB", "decision", "yield_change:stack", "yield_change:public"}
            or deltas.get("CD") != 1 or deltas.get("CE") != 1 or deltas.get("decision", 0) <= 0
            or min(event_step, priority_step, revision_step) <= 0
            or state.timestamp_sequence != before.timestamp_sequence + 1
            or not isinstance(grant, ContinuousEffect) or grant.effect_id != f"CE{counters['CE']}:1"
            or grant.timestamp != state.timestamp_sequence or state.combat.damage_sequence_id != f"CD{counters['CD']}"):
        return False

    facts = state.turn_history.events[len(before.turn_history.events):]
    if not facts:
        return False
    state.turn_history.events.extend(facts * extra)
    state.continuous_effects.extend(replace(
        grant, effect_id=f"CE{counters['CE'] + index}:1", timestamp=grant.timestamp + index,
    ) for index in range(1, extra + 1))
    state.timestamp_sequence += extra
    state.players[target].life -= outcome.damage * extra
    ledger = state.players[target].commander_damage_received
    for key, amount in outcome.commander_damage:
        ledger[key] = ledger.get(key, 0) + amount * extra
    state.players[seat].life += outcome.gain * extra
    state.ref_counters = {key: value + deltas[key] * extra for key, value in counters.items()}
    state.combat.damage_sequence_id = f"CD{state.ref_counters['CD']}"
    state.ref_counters["decision"] -= 1
    state.priority_epoch += priority_step * extra - 1
    state.revision += revision_step * extra
    state.event_sequence += event_step * extra - 1
    engine.permissions.invalidate_current()
    state.pending_decision = None
    settled = authoritative_state_hash(state)
    if engine._stabilize() or authoritative_state_hash(state) != settled:
        return False
    engine._log(seat, "combat.shortcut", f"Repeated the approved extra combat {extra} more times.",
                {"target": target, "repeats": extra, "damage_per_repeat": outcome.damage,
                 "life_gain_per_repeat": outcome.gain}, changed_players=[seat, target])
    priority = engine.turn_priority
    previous_holds = priority.window_holds
    priority.window_holds = holds
    try:
        priority.grant_stabilized_priority(seat)
        engine.pump()
    finally:
        priority.window_holds = previous_holds
    return state.priority_player == seat and state.pending_decision is not None and state.pending_decision.kind == "priority"
