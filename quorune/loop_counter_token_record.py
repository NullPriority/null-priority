"""Project the closed growing resources between native token-and-counter witnesses."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from typing import Any, Mapping

from .loop_counter_token_closure import certify_counter_token_cycle
from .loop_counter_token_outcome import public_counter_token_outcome
from .loop_observed_record import ObservedLoopRecord, apply_observed_projection, commit_observed_projection
from .loop_priority_interval import PriorityInterval, open_projected_priority, settle_projected_window
from .loop_shortcut import (
    _CYCLE_JOURNAL_FIELDS, _MAX_PLAN_REPEATS, _CounterTokenCycle, _replay_observed_priority_cycle,
)
from .rules.evidence import _capability_validation_snapshot


def _project_repeats(session, before, record, holds) -> bool:
    extra = record.repeats - 2
    if extra <= 0:
        return True
    engine, state = session.engine, session.state
    seat = record.proposer
    target = state.cards[record.object_id]
    new_id, = state.cards.keys() - before.cards.keys()
    template = state.cards[new_id]
    old_stack, = state.stack
    counters = state.ref_counters
    token_counter, stack_counter = counters.get("T", 0), counters.get("S", 0)
    interval = PriorityInterval.measure(before, state)
    if (interval is None or interval.refs.get("T") != 1 or interval.refs.get("S") != 2
            or interval.refs.get("decision", 0) <= 0 or interval.events <= 0
            or template.ref != f"T{token_counter}" or old_stack.ref != f"S{stack_counter}"
            or template.object_id != engine._stable_runtime_id("token-object", template.ref)
            or template.oracle_id != f"custom-token:{engine._stable_runtime_id('token-oracle', template.ref)}"
            or old_stack.stack_id != engine._stable_runtime_id("stack", old_stack.ref)):
        return False

    assert state.turn_history is not None and before.turn_history is not None
    *counter_facts, token_fact = state.turn_history.events[len(before.turn_history.events):]
    created_refs = []
    changed_objects = [target.object_id]
    for index in range(1, extra + 1):
        ref = f"T{token_counter + index}"
        timestamp = state.timestamp_sequence + index
        token = replace(
            deepcopy(template), ref=ref, object_id=engine._stable_runtime_id("token-object", ref),
            oracle_id=f"custom-token:{engine._stable_runtime_id('token-oracle', ref)}",
            zone_timestamp=timestamp, acquired_control_timestamp=timestamp,
        )
        if token.object_id in state.cards:
            return False
        state.cards[token.object_id] = token
        state.players[seat].zones["battlefield"].append(token.object_id)
        state.turn_history.events.extend((*counter_facts, replace(token_fact, object_incarnation=token.logical_object_id)))
        created_refs.append(token.ref)
        changed_objects.append(token.object_id)
    target.counters["+1/+1"] += extra
    state.timestamp_sequence += extra
    state.players[seat].stats["tokens_created_by_turn"][str(state.turn_sequence)] += extra

    context = deepcopy(old_stack.context)
    context["card"] = token.ref
    context["card_object_identity"] = token.logical_object_id
    context["copiable_snapshot"]["oracle_id"] = token.oracle_id
    context["copiable_snapshot"]["annotations"]["copied_from"] = token.object_id
    ref = f"S{stack_counter + interval.refs['S'] * extra}"
    state.stack[0] = replace(old_stack, ref=ref, stack_id=engine._stable_runtime_id("stack", ref), context=context)
    # Preserve native occurrence IDs after the projection. The compact trace
    # writes one public event for this interval instead of its internal steps.
    interval.advance(state, extra)
    if not settle_projected_window(engine):
        return False
    engine._log(seat, "token.create", f"Repeated the approved token and counter loop {extra} more times.",
                {"objects": created_refs, "repeats": extra, "base_name": template.printed_name,
                 "base_quantity": extra, "replacement_count": 0, "counter_target": target.ref, "counters": extra},
                changed_objects=changed_objects, changed_players=[seat])
    open_projected_priority(engine, seat, holds)
    return state.priority_player == seat and state.pending_decision is not None


@_capability_validation_snapshot()
def _apply_counter_token_record(session, record, holds, *, expected=None) -> bool:
    state = session.state
    seat = record.proposer
    if (seat not in state.active_seats() or state.priority_player != seat or state.pending_decision is None
            or state.pending_decision.kind != "priority"
            or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in state.active_seats() if actor != seat)
            or not certify_counter_token_cycle(session.engine, seat, record.object_id, record.trigger_witness)):
        return False
    observed = expected

    def verify(before, after):
        nonlocal observed
        outcome = public_counter_token_outcome(
            before, after, seat, record.object_id, _CYCLE_JOURNAL_FIELDS, record.trigger_witness,
        )
        if outcome is None or (observed is not None and outcome != observed):
            return False
        observed = outcome
        return True

    def native_repeat():
        return _replay_observed_priority_cycle(
            session, record.steps, holds, consented=frozenset(state.active_seats()), verify=verify,
            accelerate_passes=True, allow_candidate_growth=True, leading_trigger_passes=True,
        )

    return apply_observed_projection(
        session, native_repeat, lambda before: _project_repeats(session, before, record, holds),
    )


def execute_with_compact_counter_token_record(session, proposal, holds) -> bool:
    pattern = proposal.pattern
    if (not isinstance(pattern, _CounterTokenCycle) or pattern.outcome is None or proposal.repeat_count is None
            or proposal.stage != "executing" or set(proposal.responses) != set(proposal.opponents)):
        return False
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, pattern.object_id, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), 9, pattern.trigger_witness,
    )
    if not record.ballots or not 2 <= record.repeats <= record.total <= _MAX_PLAN_REPEATS:
        return False
    return commit_observed_projection(
        session, proposal, record, lambda: _apply_counter_token_record(session, record, holds, expected=pattern.outcome),
    )


def submit_recorded_counter_token_loop(engine, command: Mapping[str, Any], principal: str, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = ObservedLoopRecord.decode(command.get("payload"))
    pending = engine.state.pending_decision
    if (record.version != 9 or principal != f"pilot:{record.proposer}" or command.get("actor") != record.proposer
            or pending is None or command.get("decision_id") != pending.decision_id):
        raise ValueError("Compact counter token command lost its original priority boundary")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine),
                               record_status="in_progress")
    event_count = len(engine.state.events)
    if not _apply_counter_token_record(session, record, holds):
        raise ValueError("Recorded counter token loop no longer matches its closed rules scope")
    return ActionResult(True, "Replayed consented token and counter loop",
                        [event.event_id for event in engine.state.events[event_count:]])
