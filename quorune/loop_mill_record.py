"""Commit and replay a consented mill shortcut with native boundary checks."""

from dataclasses import replace
from typing import Any, Mapping

from .card_programs.binding import deck_component_binding_snapshot
from .characteristic_read_frames import pinned_oracle_program_reads
from .loop_mill_closure import closed_mill_prefix
from .loop_mill_outcome import mill_choice_boundary, public_mill_cycle_outcome
from .loop_mill_projection import project_closed_mills
from .loop_observed_record import ObservedLoopRecord
from .loop_shortcut import _CYCLE_JOURNAL_FIELDS, _MillCycle, _RollbackBoundary, _replay_observed_priority_cycle
from .record_checkpoint import authoritative_state_hash
from .rules.evidence import _capability_validation_snapshot


@_capability_validation_snapshot()
def _apply_mill_record(session, record, holds, *, expected=None, allow_shorter=False) -> int:
    state = session.state
    seat = record.proposer
    consented = frozenset(state.active_seats())
    at_choice = record.steps[0].kind == "semantic.choice"
    boundary = (mill_choice_boundary(state, seat) if at_choice else
                seat == state.priority_player and state.pending_decision is not None and state.pending_decision.kind == "priority")
    if (record.repeats < 3 or not boundary or seat not in consented or not state.stack
            or state.stack[-1].source_object_id != record.object_id or state.pending_decision is None
            or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in state.active_seats() if actor != seat)):
        return 0
    initial = _RollbackBoundary.capture(session)
    accepted = False
    observed = expected

    def verify(before, after):
        nonlocal observed
        result = public_mill_cycle_outcome(before, after, seat, _CYCLE_JOURNAL_FIELDS)
        if result is None or (observed is not None and result != observed):
            return False
        observed = result
        return True

    def native_repeat():
        result = _replay_observed_priority_cycle(
            session, record.steps, holds, consented=consented, verify=verify, mill_outcome=observed,
            accelerate_passes=True, leading_trigger_passes=True,
        )
        return result is not None and not result.interrupted

    try:
        with pinned_oracle_program_reads(session.engine.semantics), deck_component_binding_snapshot():
            if not native_repeat() or observed is None:
                return 0
            verified = closed_mill_prefix(session.engine, initial.state, seat, observed, record.repeats)
            if verified < 3 or (verified != record.repeats and not allow_shorter):
                return 0
            if not project_closed_mills(session, initial.state, observed, verified - 2, holds):
                return 0
            accepted = native_repeat()
            return verified if accepted else 0
    except ValueError:
        return 0
    finally:
        if not accepted:
            initial.restore(session)


def execute_with_compact_mill_record(session, proposal, holds) -> bool:
    from .loop_replay_command import replace_with_compact_row

    pattern = proposal.pattern
    if (not isinstance(pattern, _MillCycle) or proposal.repeat_count is None or not session.state.stack
            or proposal.stage != "executing" or set(proposal.responses) != set(proposal.opponents)):
        return False
    source = session.state.stack[-1].source_object_id
    if source is None:
        return False
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, source, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), 11,
        prior_repeats=proposal.completed_repeats,
    )
    start = len(session.commands)
    completed = _apply_mill_record(session, record, holds, expected=pattern.outcome, allow_shorter=True)
    if not completed:
        return False
    if completed < record.repeats:
        record = replace(record, committed_repeats=completed)
    replace_with_compact_row(session, start, session.commands[start:], payload=record.encode(),
                             targets=[], after_hash=authoritative_state_hash(session.state))
    proposal.completed_repeats += completed
    return True


def submit_recorded_mill_loop(engine, command: Mapping[str, Any], principal: str, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = ObservedLoopRecord.decode(command.get("payload"))
    pending = engine.state.pending_decision
    if (record.version != 11 or principal != f"pilot:{record.proposer}" or command.get("actor") != record.proposer
            or pending is None or command.get("decision_id") != pending.decision_id):
        raise ValueError("Compact mill command lost its original priority boundary")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress")
    event_count = len(engine.state.events)
    if not _apply_mill_record(session, record, holds):
        raise ValueError("Recorded mill no longer matches its closed rules scope")
    return ActionResult(True, "Replayed consented mill loop", [event.event_id for event in engine.state.events[event_count:]])
