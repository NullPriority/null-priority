"""Run and reconstruct a compact, consented extra-combat record."""

from __future__ import annotations

from typing import Any, Mapping

from .loop_combat_closure import certify_combat_cycle
from .loop_combat_outcome import public_combat_cycle_outcome
from .loop_combat_projection import project_closed_combats
from .loop_observed_record import ObservedLoopRecord, apply_observed_projection, commit_observed_projection
from .loop_shortcut import _CYCLE_JOURNAL_FIELDS, _CombatCycle, _replay_observed_priority_cycle
from .rules.evidence import _capability_validation_snapshot


@_capability_validation_snapshot()
def _apply_combat_record(session, record, holds, *, expected=None) -> bool:
    state = session.state
    seat = record.proposer
    active_seats = state.active_seats()
    consented = frozenset(active_seats)
    if (seat != state.active_player or seat != state.priority_player or seat not in consented
            or (state.phase, state.step) != ("combat", "combat_damage")
            or state.pending_decision is None or state.pending_decision.kind != "priority"
            or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in active_seats if actor != seat)
            or not all(step.combat_step is not None for step in record.steps)):
        return False
    attacker = state.cards.get(record.object_id)
    if attacker is None or attacker.object_id not in state.combat.attackers:
        return False
    observed = expected

    def verify(before, after):
        nonlocal observed
        outcome = public_combat_cycle_outcome(before, after, seat, _CYCLE_JOURNAL_FIELDS)
        if outcome is None or (observed is not None and outcome != observed):
            return False
        observed = outcome
        return True

    def native_repeat(boundary=None):
        return _replay_observed_priority_cycle(
            session, record.steps, holds, consented=consented, verify=verify, _outer_boundary=boundary,
        )

    def project_middle(before):
        if not certify_combat_cycle(session.engine, before, record.steps):
            return False
        assert observed is not None
        return project_closed_combats(session, before, observed, record.repeats - 1, holds)

    return apply_observed_projection(
        session, native_repeat, project_middle, pin_deck_bindings=True, first_repeat=native_repeat,
    )


def execute_with_compact_combat_record(session, proposal, holds) -> bool:
    pattern = proposal.pattern
    if (not isinstance(pattern, _CombatCycle) or pattern.outcome is None or proposal.repeat_count is None
            or proposal.stage != "executing" or set(proposal.responses) != set(proposal.opponents)
            or len(session.state.combat.attackers) != 1):
        return False
    attacker_id, = session.state.combat.attackers
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, attacker_id, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), 10,
    )
    return commit_observed_projection(
        session, proposal, record, lambda: _apply_combat_record(session, record, holds, expected=pattern.outcome),
    )


def submit_recorded_combat_loop(engine, command: Mapping[str, Any], principal: str, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = ObservedLoopRecord.decode(command.get("payload"))
    pending = engine.state.pending_decision
    if (record.version != 10 or principal != f"pilot:{record.proposer}" or command.get("actor") != record.proposer
            or pending is None or command.get("decision_id") != pending.decision_id):
        raise ValueError("Compact combat command lost its original priority boundary")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine),
                               record_status="in_progress")
    event_count = len(engine.state.events)
    if not _apply_combat_record(session, record, holds):
        raise ValueError("Recorded extra combat no longer matches its closed rules scope")
    return ActionResult(True, "Replayed consented extra combat loop",
                        [event.event_id for event in engine.state.events[event_count:]])
