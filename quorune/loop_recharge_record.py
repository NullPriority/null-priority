"""Persist a closed, consented damage-and-counter sequence and its native boundaries."""

from dataclasses import replace
from typing import Any, Mapping

from .loop_observed_record import ObservedLoopRecord, apply_observed_priority_projection, commit_observed_projection
from .loop_priority_interval import PriorityInterval
from .loop_recharge_closure import certify_recharge_interval
from .loop_recharge_outcome import public_recharge_receipt, verify_recharge_cycle
from .loop_shortcut import _CYCLE_JOURNAL_FIELDS, _RechargeCycle
from .rules.evidence import _capability_validation_snapshot
from .shortcut_priority import observed_stack_targets


def _project_recharges(session, before, seat, outcome, extra, holds) -> bool:
    engine, state = session.engine, session.state
    if extra == 0:
        return True
    interval = PriorityInterval.between(before, state, stack_refs=2, trigger_batches=1)
    if extra < 0 or interval is None:
        return False

    facts = state.turn_history.events[len(before.turn_history.events):]
    if tuple(fact.kind for fact in facts) != (
        "crime_committed", "player_gained_life", "player_lost_life", "player_damaged", "creature_counters_placed",
        "permanent_plus_one_counters_placed", "controlled_creature_plus_one_counters_placed",
    ):
        return False
    first_stack_ref = state.ref_counters["S"] - 1
    if facts[0].target != engine._stable_runtime_id("stack", f"S{first_stack_ref}"):
        return False
    for index in range(1, extra + 1):
        stack_id = engine._stable_runtime_id("stack", f"S{first_stack_ref + 2 * index}")
        state.turn_history.events.extend((replace(facts[0], target=stack_id), *facts[1:]))

    state.players[seat].life += outcome.gain * extra
    state.players[outcome.target].life -= outcome.damage * extra
    if getattr(state, "keyword_counter_timestamp_version", None) == 2:
        state.timestamp_sequence += extra
        source_card = next(
            (card for card in state.cards.values() if card.ref == outcome.source),
            None,
        )
        if source_card is None:
            return False
        if outcome.counter in source_card.keyword_counter_timestamps:
            source_card.keyword_counter_timestamps[outcome.counter] = state.timestamp_sequence
    return interval.reopen(
        engine, seat, extra, holds, summary=f"Repeated the approved damage and counter recharge {extra} times.",
        details={"target": outcome.target, "repeats": extra, "damage_per_repeat": outcome.damage,
                 "life_gain_per_repeat": outcome.gain, "source": outcome.source, "trigger": outcome.trigger},
        changed_players=[seat, outcome.target],
    )


@_capability_validation_snapshot()
def _apply_recharge_record(session, record, holds, *, expected=None) -> bool:
    state, seat = session.state, record.proposer
    source = state.cards.get(record.object_id)
    consented = frozenset(state.active_seats())
    if (record.repeats < 3 or source is None or seat not in consented or seat != state.priority_player
            or state.stack or state.pending_decision is None or state.pending_decision.kind != "priority"
            or record.steps[0].offer.get("source") != source.ref
            or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in state.active_seats() if actor != seat)):
        return False
    seats = tuple(state.active_seats())
    offset = seats.index(seat)
    order = (*seats[offset:], *seats[:offset])
    size = len(order)
    if (len(record.steps) != 2 * (1 + size)
            or record.steps[0].seat != seat or record.steps[0].offer["action"] != "activate"
            or record.steps[size + 1].seat != seat or record.steps[size + 1].kind != "semantic.target"
            or observed_stack_targets(record.steps[size + 1].choices.get("targets")) != (source.ref,)):
        return False
    for steps in (record.steps[1:size + 1], record.steps[size + 2:]):
        if (tuple(step.seat for step in steps) != order or any(
            step.kind != "priority" or step.action_id != "pass" or step.choices for step in steps
        )):
            return False
    observed = expected

    def verify(before, after):
        nonlocal observed
        outcome = public_recharge_receipt(after.events[len(before.events):], seat)
        if (outcome is None or outcome.source != source.ref or (observed is not None and observed != outcome)
                or not verify_recharge_cycle(before, after, seat, outcome, _CYCLE_JOURNAL_FIELDS)):
            return False
        observed = outcome
        return True

    def project_middle(before):
        return (
            observed is not None and (before.players[observed.target].life - 1) // observed.damage >= record.repeats
            and certify_recharge_interval(session.engine, seat, source, observed)
            and _project_recharges(session, before, seat, observed, record.repeats - 2, holds)
        )

    return apply_observed_priority_projection(
        session, record.steps, holds, project_middle, consented=consented, verify=verify,
        accelerate_passes=True, allow_candidate_growth=True, allow_automatic_passes=True,
        pin_deck_bindings=True,
    )


def execute_with_compact_recharge_record(session, proposal, holds) -> bool:
    pattern = proposal.pattern
    if (not isinstance(pattern, _RechargeCycle) or proposal.repeat_count is None
            or proposal.stage != "executing" or set(proposal.responses) != set(proposal.opponents)):
        return False
    source = next((card for card in session.state.cards.values() if card.ref == pattern.outcome.source), None)
    if source is None:
        return False
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, source.object_id, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), 14,
    )
    return commit_observed_projection(
        session, proposal, record,
        lambda: _apply_recharge_record(session, record, holds, expected=pattern.outcome),
    )


def submit_recorded_recharge_loop(engine, command: Mapping[str, Any], principal: str, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = ObservedLoopRecord.decode(command.get("payload"))
    pending = engine.state.pending_decision
    if (record.version != 14 or principal != f"pilot:{record.proposer}" or command.get("actor") != record.proposer
            or pending is None or command.get("decision_id") != pending.decision_id):
        raise ValueError("Compact counter recharge lost its original priority boundary")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress")
    event_count = len(engine.state.events)
    if not _apply_recharge_record(session, record, holds):
        raise ValueError("Recorded counter recharge no longer matches its closed rules scope")
    return ActionResult(True, "Replayed consented counter recharge",
                        [event.event_id for event in engine.state.events[event_count:]])
