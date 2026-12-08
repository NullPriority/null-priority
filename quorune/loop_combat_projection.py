"""Project the public changes between two native extra-combat witnesses."""

from dataclasses import replace
from typing import TYPE_CHECKING, Mapping

from .continuous_effect_model import ContinuousEffect
from .loop_combat_outcome import CombatCycleOutcome
from .turn_history import record_begun_combat_phase
from .loop_priority_interval import (
    PriorityInterval, at_projected_priority, open_projected_priority, settle_projected_window,
)

if TYPE_CHECKING:
    from .model import GameState
    from .session import CommanderSession
    from .turn_priority_model import PriorityWindowHolds


def project_closed_combats(
    session: "CommanderSession", before: "GameState", outcome: CombatCycleOutcome,
    remaining: int, holds: "Mapping[str, PriorityWindowHolds]",
) -> bool:
    """Project closed repeats while reserving the last one for native replay."""
    if remaining < 1 or remaining > outcome.safe_repeats(session.state):
        return False
    extra = remaining - 1
    if not extra:
        return True
    engine, state = session.engine, session.state
    seat = state.active_player
    target = outcome.target
    if (seat is None or state.priority_player != seat or state.pending_decision is None
            or state.pending_decision.kind != "priority"
            or state.turn_history is None or before.turn_history is None or not state.continuous_effects):
        return False
    counters = state.ref_counters
    interval = PriorityInterval.measure(before, state)
    grant = state.continuous_effects[-1]
    if (interval is None or not interval.has_reopening_steps() or not interval.changes_only("CD", "CE", "S", "TB")
            or interval.refs.get("CD") != 1 or interval.refs.get("CE") != 1
            or state.timestamp_sequence != before.timestamp_sequence + 1
            or not isinstance(grant, ContinuousEffect) or grant.effect_id != f"CE{counters['CE']}:1"
            or grant.timestamp != state.timestamp_sequence or state.combat.damage_sequence_id != f"CD{counters['CD']}"):
        return False

    facts = state.turn_history.events[len(before.turn_history.events):]
    if not facts:
        return False
    state.turn_history.events.extend(facts * extra)
    for _ in range(extra):
        record_begun_combat_phase(state)
    state.continuous_effects.extend(replace(
        grant, effect_id=f"CE{counters['CE'] + index}:1", timestamp=grant.timestamp + index,
    ) for index in range(1, extra + 1))
    state.timestamp_sequence += extra
    state.players[target].life -= outcome.damage * extra
    ledger = state.players[target].commander_damage_received
    for key, amount in outcome.commander_damage:
        ledger[key] = ledger.get(key, 0) + amount * extra
    state.players[seat].life += outcome.gain * extra
    interval.advance(state, extra)
    state.combat.damage_sequence_id = f"CD{state.ref_counters['CD']}"
    if not settle_projected_window(engine):
        return False
    engine._log(seat, "combat.shortcut", f"Repeated the approved extra combat {extra} more times.",
                {"target": target, "repeats": extra, "damage_per_repeat": outcome.damage,
                 "life_gain_per_repeat": outcome.gain}, changed_players=[seat, target])
    open_projected_priority(engine, seat, holds)
    return at_projected_priority(state, seat)
