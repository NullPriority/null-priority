"""Project the closed growing resources between native token-and-counter witnesses."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from typing import Any, Mapping

from .loop_counter_token_closure import certify_counter_token_cycle
from .loop_counter_token_outcome import public_counter_token_outcome
from .loop_observed_record import ObservedLoopRecord, apply_observed_projection, commit_observed_projection
from .loop_shortcut import (
    _CYCLE_JOURNAL_FIELDS, _MAX_PLAN_REPEATS, _CounterTokenCycle, _replay_observed_priority_cycle,
)
from .record_checkpoint import authoritative_state_hash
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
    counters = dict(state.ref_counters)
    token_counter, stack_counter = counters.get("T", 0), counters.get("S", 0)
    steps = {key: value - before.ref_counters.get(key, 0) for key, value in counters.items()}
    event_step = state.event_sequence - before.event_sequence
    if (not before.ref_counters.keys() <= counters.keys() or any(value < 0 for value in steps.values())
            or steps.get("T") != 1 or steps.get("S") != 2 or steps.get("decision", 0) <= 0 or event_step <= 0
            or template.ref != f"T{token_counter}" or old_stack.ref != f"S{stack_counter}"
            or template.object_id != engine._stable_runtime_id("token-object", template.ref)
            or template.oracle_id != f"custom-token:{engine._stable_runtime_id('token-oracle', template.ref)}"
            or old_stack.stack_id != engine._stable_runtime_id("stack", old_stack.ref)):
        return False

    assert state.turn_history is not None and before.turn_history is not None
    *counter_facts, token_fact = state.turn_history.events[len(before.turn_history.events):]
    created = []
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
        created.append(token)
    target.counters["+1/+1"] += extra
    state.timestamp_sequence += extra
    state.players[seat].stats["tokens_created_by_turn"][str(state.turn_sequence)] += extra

    latest = created[-1]
    context = deepcopy(old_stack.context)
    context["card"] = latest.ref
    context["card_object_identity"] = latest.logical_object_id
    context["copiable_snapshot"]["oracle_id"] = latest.oracle_id
    context["copiable_snapshot"]["annotations"]["copied_from"] = latest.object_id
    ref = f"S{stack_counter + steps['S'] * extra}"
    state.stack[0] = replace(old_stack, ref=ref, stack_id=engine._stable_runtime_id("stack", ref), context=context)
    state.ref_counters = {key: value + steps[key] * extra for key, value in counters.items()}
    state.ref_counters["decision"] -= 1
    state.revision += (state.revision - before.revision) * extra
    state.priority_epoch += (state.priority_epoch - before.priority_epoch) * extra - 1
    # Preserve native occurrence IDs after the projection. The compact trace
    # writes one public event for this interval instead of its internal steps.
    state.event_sequence += event_step * extra - 1
    engine.permissions.invalidate_current()
    state.pending_decision = None
    settled = authoritative_state_hash(state)
    if engine._stabilize() or authoritative_state_hash(state) != settled:
        return False
    engine._log(seat, "token.create", f"Repeated the approved token and counter loop {extra} more times.",
                {"objects": [token.ref for token in created], "repeats": extra, "base_name": template.printed_name,
                 "base_quantity": extra, "replacement_count": 0, "counter_target": target.ref, "counters": extra},
                changed_objects=[target.object_id, *(token.object_id for token in created)], changed_players=[seat])
    priority = engine.turn_priority
    previous_holds = priority.window_holds
    priority.window_holds = holds
    try:
        priority.grant_stabilized_priority(seat)
        engine.pump()
    finally:
        priority.window_holds = previous_holds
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
