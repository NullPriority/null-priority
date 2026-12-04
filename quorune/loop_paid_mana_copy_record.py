"""Persist the closed interval of a consented paid ability-copy loop."""

from typing import Any, Mapping

from .loop_observed_record import ObservedLoopRecord, apply_observed_projection, commit_observed_projection
from .loop_paid_mana_copy import public_paid_mana_copy
from .loop_paid_mana_copy_closure import certify_paid_mana_copy
from .loop_priority_interval import PriorityInterval
from .loop_shortcut import _ManaCycle, _mana_cycle_gain, _replay_observed_priority_cycle
from .rules.evidence import _capability_validation_snapshot


@_capability_validation_snapshot()
def _apply_paid_mana_copy_record(session, record, holds, *, expected=None, expected_gain=None) -> bool:
    engine, state, seat = session.engine, session.state, record.proposer
    seats = tuple(state.active_seats())
    pending = state.pending_decision
    source = state.cards.get(record.object_id)
    if (record.repeats < 3 or seat not in seats or seat != state.priority_player or state.stack or state.priority_passes
            or pending is None or pending.kind != "priority" or source is None or source.zone != "battlefield"
            or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in seats if actor != seat)):
        return False
    moves = tuple((index, step) for index, step in enumerate(record.steps) if step.action_id != "pass")
    if len(moves) != 4:
        return False
    (start, mana), (charge, untap), (payment, choice), (refill, _) = moves
    offset = seats.index(seat)
    order = (*seats[offset:], *seats[:offset])
    if (start != 0 or charge != 1 or record.steps[refill] != mana
            or any(step.action_id == "pass" and (step.kind != "priority" or step.choices) for step in record.steps)
            or any(step.seat != seat for _, step in moves)
            or not mana.offer.get("mana_ability") or untap.offer.get("mana_ability")
            or any(step.kind != "priority" or step.offer["action"] != "activate" or step.offer.get("source") != source.ref
                   for step in (mana, untap))
            or choice.kind != "semantic.choice" or choice.action_id != "choose" or choice.choices != {"pay": True}
            or tuple(tuple(step.seat for step in round_steps) for round_steps in (
                record.steps[charge + 1:payment], record.steps[payment + 1:refill], record.steps[refill + 1:],
            )) != (order, order, order)):
        return False
    observed = expected
    gain = expected_gain

    def verify(before, after):
        nonlocal observed, gain
        receipt = public_paid_mana_copy(after.events[len(before.events):], seat)
        if receipt is None or receipt.source != source.ref or (observed is not None and receipt != observed):
            return False
        result = _mana_cycle_gain(before, after, seat, paid_copy=receipt)
        if not result or (gain is not None and result != gain):
            return False
        observed, gain = receipt, result
        return True

    def native_repeat():
        return _replay_observed_priority_cycle(
            session, record.steps, holds, consented=frozenset(seats), verify=verify, allow_candidate_growth=True,
            allow_automatic_passes=True,
        )

    def project_middle(before):
        if observed is None or gain is None or not certify_paid_mana_copy(engine, seat, observed, gain):
            return False
        interval = PriorityInterval.between(before, state, stack_refs=3, trigger_batches=1)
        if interval is None:
            return False
        extra = record.repeats - 2
        for color, amount in gain:
            state.players[seat].mana_pool[color] += amount * extra
        return interval.reopen(
            engine, seat, extra, holds, summary=f"Repeated the approved mana loop {extra} times.",
            details={"repeats": extra, "gain_per_repeat": dict(gain)}, changed_players=[seat],
            summary_code="mana.shortcut",
        )

    return apply_observed_projection(session, native_repeat, project_middle, pin_deck_bindings=True)


def execute_with_compact_paid_mana_copy_record(session, proposal, holds) -> bool:
    pattern = proposal.pattern
    if (not isinstance(pattern, _ManaCycle) or pattern.paid_copy is None or not pattern.gain
            or proposal.repeat_count is None or proposal.stage != "executing"
            or set(proposal.responses) != set(proposal.opponents)):
        return False
    source = next((card for card in session.state.cards.values() if card.ref == pattern.paid_copy.source), None)
    if source is None:
        return False
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, source.object_id, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), 17,
    )
    return commit_observed_projection(
        session, proposal, record,
        lambda: _apply_paid_mana_copy_record(session, record, holds, expected=pattern.paid_copy, expected_gain=pattern.gain),
    )


def submit_recorded_paid_mana_copy_loop(engine, command: Mapping[str, Any], principal: str, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = ObservedLoopRecord.decode(command.get("payload"))
    pending = engine.state.pending_decision
    if (record.version != 17 or principal != f"pilot:{record.proposer}" or command.get("actor") != record.proposer
            or pending is None or command.get("decision_id") != pending.decision_id):
        raise ValueError("Compact paid ability copy lost its original priority boundary")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress")
    offset = len(engine.state.events)
    if not _apply_paid_mana_copy_record(session, record, holds):
        raise ValueError("Recorded paid ability copy no longer matches its closed rules scope")
    return ActionResult(True, "Replayed consented paid ability copy",
                        [event.event_id for event in engine.state.events[offset:]])
