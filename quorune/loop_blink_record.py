"""Compact a closed blink-and-mana cycle between two native witnesses."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any, Mapping

from .loop_blink_closure import certify_blink_mana_cycle
from .loop_blink_outcome import public_blink_cycle_outcome
from .loop_shortcut import (
    _BlinkCycle, _CYCLE_JOURNAL_FIELDS, _MAX_PLAN_REPEATS, _Proposal,
    _cycle_player_mana_gain,
)
from .loop_entry_ping import EntryPing, OpposingEntryGain, observed_entry_ping, observed_opposing_entry_gain
from .loop_observed_record import ObservedLoopRecord, apply_observed_priority_projection, commit_observed_projection
from .loop_priority_interval import PriorityInterval, open_projected_priority, settle_projected_window
from .rules.evidence import _capability_validation_snapshot

if TYPE_CHECKING:
    from .engine import ActionResult, CommanderEngine
    from .model import GameState
    from .session import CommanderSession
    from .turn_priority_model import PriorityWindowHolds


_OPPOSING_GAIN_VERSION = 32


def _project_blinks(
    session: CommanderSession, before: GameState, record: ObservedLoopRecord,
    gain: tuple[tuple[str, int], ...], holds: Mapping[str, PriorityWindowHolds], *, ping: EntryPing | None = None,
    opposing_gain: OpposingEntryGain | None = None,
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
    interval = PriorityInterval.measure(before, state)
    if interval is None:
        return False
    stack_step = interval.refs.get("S", 0)
    if stack_step <= 0 or interval.refs.get("decision", 0) <= 0:
        return False
    assert state.turn_history is not None and before.turn_history is not None
    departed, left, entered, *life_facts = state.turn_history.events[len(before.turn_history.events):]
    incarnation = card.zone_change_counter
    for _ in range(extra):
        state.turn_history.events.extend((
            replace(departed, object_incarnation=f"{object_id}@{incarnation + 1}"),
            replace(left, object_incarnation=f"{object_id}@{incarnation}"),
            replace(entered, object_incarnation=f"{object_id}@{incarnation + 2}"),
            *life_facts,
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
    if opposing_gain is not None:
        state.players[opposing_gain.seat].life += opposing_gain.amount * extra
    # This record writes one event per blink rather than a collapsed event.
    interval.advance(state, extra, event_rows=None)
    if not settle_projected_window(engine):
        return False
    summary = ("Repeated the approved blink, mana, and damage sequence." if ping is not None
               else "Repeated the approved blink and mana sequence.")
    if opposing_gain is not None:
        summary += f" Seat {opposing_gain.seat} gained {opposing_gain.amount} life."
    changed_players = [seat, *(ping.opponents if ping is not None else ())]
    if opposing_gain is not None and opposing_gain.seat not in changed_players:
        changed_players.append(opposing_gain.seat)
    for _ in range(extra):
        details = {"object": card.ref, "mana": dict(gain)}
        if ping is not None:
            details.update(damage=ping.amount, opponents=list(ping.opponents), source=ping.source)
        if opposing_gain is not None:
            details.update(opposing_life_gain={"seat": opposing_gain.seat, "amount": opposing_gain.amount})
        engine._log(seat, "loop.blink.repeat", summary, details,
                    changed_objects=[object_id], changed_players=changed_players)
    open_projected_priority(engine, seat, holds)
    return state.priority_player == seat and state.pending_decision is not None and not state.stack


@_capability_validation_snapshot()
def _apply_blink_record(
    session: CommanderSession, record: ObservedLoopRecord, holds: Mapping[str, PriorityWindowHolds],
    *, expected: _BlinkCycle | None = None,
) -> bool:
    state = session.state
    seat = record.proposer
    composed = record.version == _OPPOSING_GAIN_VERSION
    if (seat not in state.active_seats() or state.priority_player != seat or state.pending_decision is None
            or state.pending_decision.kind != "priority"
            or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in state.active_seats() if actor != seat)
            or (composed and any(hold.preserve_empty or hold.steps for hold in holds.values()))
            or (record.version == 8 and not certify_blink_mana_cycle(session.engine, seat, record.object_id, record.steps))):
        return False
    observed = None
    ping = None
    opposing_gain = None
    mana_gain = ()

    def verify(before: GameState, after: GameState) -> bool:
        nonlocal observed, mana_gain, ping, opposing_gain
        life = observed_opposing_entry_gain(before, after, seat) if composed else None
        if composed and life is None:
            return False
        damage = observed_entry_ping(before, after, seat, life_gain=life) if record.version == 23 or composed else None
        if record.version == 23 and damage is None:
            return False
        outcome = public_blink_cycle_outcome(before, after, seat, record.object_id, _CYCLE_JOURNAL_FIELDS, damage, life)
        gain = _cycle_player_mana_gain(before, after, seat, ping=damage, opposing_gain=life)
        receipt = outcome, gain, damage, life
        if outcome is None or not gain or (expected is not None and
                (expected.outcome, expected.gain, expected.ping, expected.opposing_gain) != receipt):
            return False
        if observed is not None and (observed, mana_gain, ping, opposing_gain) != receipt:
            return False
        observed, mana_gain, ping, opposing_gain = receipt
        return True

    def project_middle(before):
        if ping is not None and ping.safe_repeats(before) < record.repeats:
            return False
        if (ping is not None or composed) and not certify_blink_mana_cycle(
            session.engine, seat, record.object_id, record.steps, ping, opposing_gain,
        ):
            return False
        return _project_blinks(session, before, record, mana_gain, holds, ping=ping, opposing_gain=opposing_gain)

    return apply_observed_priority_projection(
        session, record.steps, holds, project_middle, consented=lambda: state.active_seats(),
        verify=verify, accelerate_passes=not composed, allow_candidate_growth=True, leading_trigger_passes=not composed,
        narrow_mana_followups=not composed,
        batch_announcements=not composed,
        prepared_witness=expected.prepared_witness if composed and expected is not None else None,
    )


def execute_with_compact_blink_record(
    session: CommanderSession, proposal: _Proposal, holds: Mapping[str, PriorityWindowHolds],
) -> bool:
    pattern = proposal.pattern
    if (not isinstance(pattern, _BlinkCycle) or pattern.outcome is None or proposal.repeat_count is None
            or proposal.stage != "executing" or set(proposal.responses) != set(proposal.opponents)):
        return False
    version = 23 if pattern.ping is not None else 8
    if pattern.opposing_gain is not None:
        if not proposal.interval_requested or proposal.interval_voters != set(proposal.opponents):
            return False
        version = _OPPOSING_GAIN_VERSION
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, pattern.object_id, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), version,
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
    if (record.version not in {8, 23, _OPPOSING_GAIN_VERSION} or principal != f"pilot:{record.proposer}" or command.get("actor") != record.proposer
            or pending is None or command.get("decision_id") != pending.decision_id):
        raise ValueError("Compact blink command lost its original priority boundary")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine),
                               record_status="in_progress")
    before = engine.state.event_sequence
    if not _apply_blink_record(session, record, holds):
        raise ValueError("Recorded blink loop no longer matches its closed rules scope")
    return ActionResult(True, "Replayed consented blink loop", list(range(before + 1, engine.state.event_sequence + 1)))
