"""Compact a closed blink-and-mana cycle between two native witnesses."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any, Mapping

from .loop_blink_closure import certify_blink_mana_cycle
from .loop_blink_outcome import public_blink_cycle_outcome
from .loop_shortcut import (
    _BlinkCycle, _CYCLE_JOURNAL_FIELDS, _MAX_PLAN_REPEATS, _Proposal,
    _cycle_player_mana_gain, _replay_observed_priority_cycle,
)
from .loop_entry_ping import EntryPing, observed_entry_ping
from .loop_observed_record import ObservedLoopRecord, apply_observed_projection, commit_observed_projection
from .record_checkpoint import authoritative_state_hash
from .rules.evidence import _capability_validation_snapshot

if TYPE_CHECKING:
    from .engine import ActionResult, CommanderEngine
    from .model import GameState
    from .session import CommanderSession
    from .turn_priority_model import PriorityWindowHolds



def _project_blinks(
    session: CommanderSession, before: GameState, record: ObservedLoopRecord,
    gain: tuple[tuple[str, int], ...], holds: Mapping[str, PriorityWindowHolds], *, ping: EntryPing | None = None,
) -> bool:
    extra = record.repeats - 2
    if extra <= 0:
        return True
    engine = session.engine
    state = session.state
    seat, object_id = record.proposer, record.object_id
    card = state.cards[object_id]
    pair, = state.soulbond_pairs
    prefix, code, identities = pair.pair_id.split(":", 2)
    if (prefix != "soulbond" or not code.startswith("S") or not code[1:].isdecimal()
            or identities != f"{pair.first.identity.logical_object_id}:{pair.second.identity.logical_object_id}"):
        return False
    counters = dict(state.ref_counters)
    if not before.ref_counters.keys() <= counters.keys():
        return False
    counter_step = {key: value - before.ref_counters.get(key, 0) for key, value in counters.items()}
    stack_step = counter_step.get("S", 0)
    if stack_step <= 0 or counter_step.get("decision", 0) <= 0 or any(value < 0 for value in counter_step.values()):
        return False
    assert state.turn_history is not None and before.turn_history is not None
    departed, left, entered, *damage_facts = state.turn_history.events[len(before.turn_history.events):]
    incarnation = card.zone_change_counter
    for _ in range(extra):
        state.turn_history.events.extend((
            replace(departed, object_incarnation=f"{object_id}@{incarnation + 1}"),
            replace(left, object_incarnation=f"{object_id}@{incarnation}"),
            replace(entered, object_incarnation=f"{object_id}@{incarnation + 2}"),
            *damage_facts,
        ))
        incarnation += 2
    card.zone_change_counter = incarnation
    state.timestamp_sequence += 2 * extra
    card.zone_timestamp = card.acquired_control_timestamp = state.timestamp_sequence

    def rebase(member):
        if member.identity.object_id != object_id:
            return member
        return replace(member, identity=replace(member.identity, logical_object_id=card.logical_object_id))

    first, second = rebase(pair.first), rebase(pair.second)
    pair_id = f"soulbond:S{int(code[1:]) + stack_step * extra}:{first.identity.logical_object_id}:{second.identity.logical_object_id}"
    state.soulbond_pairs = (replace(pair, pair_id=pair_id, first=first, second=second),)
    engine._add_mana_to_pool(seat, {color: amount * extra for color, amount in gain})
    if ping is not None:
        for opponent in ping.opponents:
            state.players[opponent].life -= ping.amount * extra
    state.ref_counters = {key: value + counter_step[key] * extra for key, value in counters.items()}
    # The projection reissues the final priority decision using its native id.
    state.ref_counters["decision"] -= 1
    state.revision += (state.revision - before.revision) * extra
    state.priority_epoch += (state.priority_epoch - before.priority_epoch) * extra - 1
    engine.permissions.invalidate_current()
    state.pending_decision = None
    settled = authoritative_state_hash(state)
    if engine._stabilize() or authoritative_state_hash(state) != settled:
        return False
    for _ in range(extra):
        details = {"object": card.ref, "mana": dict(gain)}
        if ping is not None:
            details.update(damage=ping.amount, opponents=list(ping.opponents), source=ping.source)
        summary = ("Repeated the approved blink, mana, and damage sequence." if ping is not None
                   else "Repeated the approved blink and mana sequence.")
        engine._log(seat, "loop.blink.repeat", summary, details,
                    changed_objects=[object_id], changed_players=[seat, *(ping.opponents if ping is not None else ())])
    priority = engine.turn_priority
    previous_holds = priority.window_holds
    priority.window_holds = holds
    try:
        priority.grant_stabilized_priority(seat)
        engine.pump()
    finally:
        priority.window_holds = previous_holds
    return state.priority_player == seat and state.pending_decision is not None and not state.stack


@_capability_validation_snapshot()
def _apply_blink_record(
    session: CommanderSession, record: ObservedLoopRecord, holds: Mapping[str, PriorityWindowHolds],
    *, expected: _BlinkCycle | None = None,
) -> bool:
    state = session.state
    seat = record.proposer
    if (seat not in state.active_seats() or state.priority_player != seat or state.pending_decision is None
            or state.pending_decision.kind != "priority"
            or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in state.active_seats() if actor != seat)
            or (record.version == 8 and not certify_blink_mana_cycle(session.engine, seat, record.object_id, record.steps))):
        return False
    observed = None
    ping = None
    mana_gain = ()

    def verify(before: GameState, after: GameState) -> bool:
        nonlocal observed, mana_gain, ping
        damage = observed_entry_ping(before, after, seat) if record.version == 23 else None
        if record.version == 23 and damage is None:
            return False
        outcome = public_blink_cycle_outcome(before, after, seat, record.object_id, _CYCLE_JOURNAL_FIELDS, damage)
        gain = _cycle_player_mana_gain(before, after, seat, ping=damage)
        if outcome is None or not gain or (expected is not None and (expected.outcome, expected.gain, expected.ping)
                                           != (outcome, gain, damage)):
            return False
        if observed is not None and (observed, mana_gain, ping) != (outcome, gain, damage):
            return False
        observed, mana_gain, ping = outcome, gain, damage
        return True

    def native_repeat():
        return _replay_observed_priority_cycle(
            session, record.steps, holds, consented=frozenset(state.active_seats()), verify=verify,
            accelerate_passes=True, allow_candidate_growth=True, leading_trigger_passes=True,
            narrow_mana_followups=True,
        )

    def project_middle(before):
        if ping is not None and (ping.safe_repeats(before) < record.repeats
                                 or not certify_blink_mana_cycle(session.engine, seat, record.object_id, record.steps, ping)):
            return False
        return _project_blinks(session, before, record, mana_gain, holds, ping=ping)

    return apply_observed_projection(session, native_repeat, project_middle)


def execute_with_compact_blink_record(
    session: CommanderSession, proposal: _Proposal, holds: Mapping[str, PriorityWindowHolds],
) -> bool:
    pattern = proposal.pattern
    if (not isinstance(pattern, _BlinkCycle) or pattern.outcome is None or proposal.repeat_count is None
            or proposal.stage != "executing" or set(proposal.responses) != set(proposal.opponents)):
        return False
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, pattern.object_id, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), 23 if pattern.ping is not None else 8,
    )
    if not record.ballots or not 2 <= record.repeats <= record.total <= _MAX_PLAN_REPEATS:
        return False
    return commit_observed_projection(
        session, proposal, record, lambda: _apply_blink_record(session, record, holds, expected=pattern),
    )


def submit_recorded_blink_loop(
    engine: CommanderEngine, command: Mapping[str, Any], principal: str, holds: Mapping[str, PriorityWindowHolds],
) -> ActionResult:
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = ObservedLoopRecord.decode(command.get("payload"))
    pending = engine.state.pending_decision
    if (record.version not in {8, 23} or principal != f"pilot:{record.proposer}" or command.get("actor") != record.proposer
            or pending is None or command.get("decision_id") != pending.decision_id):
        raise ValueError("Compact blink command lost its original priority boundary")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine),
                               record_status="in_progress")
    before = engine.state.event_sequence
    if not _apply_blink_record(session, record, holds):
        raise ValueError("Recorded blink loop no longer matches its closed rules scope")
    return ActionResult(True, "Replayed consented blink loop", list(range(before + 1, engine.state.event_sequence + 1)))
