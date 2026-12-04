"""Compact token commands with a native witness and versioned replay."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Mapping

from .characteristic_read_frames import pinned_oracle_program_reads
from .loop_shortcut import (
    _MAX_PLAN_REPEATS, _ObservedStep, _Proposal, _RollbackBoundary, _TokenCycle,
    _replay_observed_priority_cycle,
)
from .loop_token_closure import certify_token_copy_cycle
from .loop_entry_ping import EntryPing, observed_entry_ping
from .loop_observed_record import ObservedLoopRecord, apply_observed_projection, commit_observed_projection
from .loop_token_outcome import TokenCycleOutcome, token_cycle_outcome
from .loop_token_projection import project_token_outputs
from .record_checkpoint import authoritative_state_hash
from .rules.evidence import _capability_validation_snapshot

if TYPE_CHECKING:
    from .engine import ActionResult, CommanderEngine
    from .model import GameState
    from .session import CommanderSession
    from .turn_priority_model import PriorityWindowHolds


@dataclass(frozen=True, slots=True)
class TokenLoopRecord:
    proposal_id: str
    proposer: str
    steps: tuple[_ObservedStep, ...]
    total: int
    ballots: tuple[tuple[str, int], ...]

    @property
    def repeats(self) -> int:
        return min(count for _, count in self.ballots)

    def encode(self) -> dict[str, Any]:
        steps = [
            {"seat": step.seat, "action_id": step.action_id, "offer": deepcopy(step.offer),
             "choices": deepcopy(step.choices), "kind": step.kind}
            for step in self.steps
        ]
        return {
            "version": 4, "proposal_id": self.proposal_id,
            "pattern": {"proposer": self.proposer, "steps": steps},
            "segments": [{"repeats": self.total}],
            "ballots": [{"seat": seat, "pass_repeats": count} for seat, count in self.ballots],
        }

    @classmethod
    def decode(cls, value: Any) -> TokenLoopRecord:
        if (not isinstance(value, dict) or set(value) != {"version", "proposal_id", "pattern", "segments", "ballots"}
                or type(value["version"]) is not int or value["version"] != 4
                or type(value["proposal_id"]) is not str or not value["proposal_id"]):
            raise ValueError("Malformed compact token loop.")
        pattern, segments, ballots = value["pattern"], value["segments"], value["ballots"]
        if (not isinstance(pattern, dict) or set(pattern) != {"proposer", "steps"}
                or type(pattern["proposer"]) is not str or not pattern["proposer"]
                or not isinstance(pattern["steps"], list) or not 1 <= len(pattern["steps"]) <= 40
                or not isinstance(segments, list) or len(segments) != 1 or not isinstance(segments[0], dict)
                or set(segments[0]) != {"repeats"} or type(segments[0]["repeats"]) is not int
                or not 2 <= segments[0]["repeats"] <= _MAX_PLAN_REPEATS
                or not isinstance(ballots, list) or not ballots):
            raise ValueError("Invalid token loop shape.")
        total = segments[0]["repeats"]
        for row in ballots:
            if (not isinstance(row, dict) or set(row) != {"seat", "pass_repeats"}
                    or type(row["seat"]) is not str or not row["seat"]
                    or type(row["pass_repeats"]) is not int or not 2 <= row["pass_repeats"] <= total):
                raise ValueError("Malformed token loop ballot.")
        steps = []
        for row in pattern["steps"]:
            if (not isinstance(row, dict) or set(row) != {"seat", "action_id", "offer", "choices", "kind"}
                    or type(row["seat"]) is not str or not row["seat"]
                    or type(row["action_id"]) is not str or not row["action_id"]
                    or row["kind"] not in ("priority", "semantic.target", "semantic.choice")
                    or not isinstance(row["offer"], dict) or not isinstance(row["choices"], dict)
                    or row["offer"].get("id") != row["action_id"]
                    or row["offer"].get("action") not in ("activate", "pass", "choose")):
                raise ValueError("Malformed token loop step.")
            steps.append(_ObservedStep(**row))
        return cls(value["proposal_id"], pattern["proposer"], tuple(steps), total,
                   tuple((row["seat"], row["pass_repeats"]) for row in ballots))


def _append_projected_tokens(
    session: CommanderSession, before: GameState, after: GameState, record: TokenLoopRecord | ObservedLoopRecord,
    holds: Mapping[str, PriorityWindowHolds], *, ping: EntryPing | None = None,
) -> bool:
    engine = session.engine
    seat = record.proposer
    extra = record.repeats - (2 if ping is not None else 1)
    projection = project_token_outputs(engine, before, seat, additional_repeats=extra, ping=ping)
    refs = {entry.ref for entry in after.cards.values()}
    if any(card.ref in refs or card.object_id in after.cards for card in projection.tokens):
        return False
    assert after.turn_history is not None
    after.cards.update((card.object_id, card) for card in projection.tokens)
    after.players[seat].zones["battlefield"].extend(card.object_id for card in projection.tokens)
    after.delayed_triggers.extend(projection.delayed)
    after.turn_history.events.extend(projection.facts)
    totals = after.players[seat].stats["tokens_created_by_turn"]
    totals[str(after.turn_sequence)] += len(projection.tokens)
    after.timestamp_sequence = projection.timestamp_sequence
    after.ref_counters = projection.ref_counters
    after.revision += (after.revision - before.revision) * extra
    after.priority_epoch += (after.priority_epoch - before.priority_epoch) * extra - 1
    if ping is not None:
        for opponent in ping.opponents:
            after.players[opponent].life -= ping.amount * extra
    engine.permissions.invalidate_current()
    after.pending_decision = None
    # Confirm the final board once with the native SBA owner. Any unexpected
    # mutation or pending choice rejects the compact path transactionally.
    state_hash = authoritative_state_hash(after)
    if engine._stabilize() or authoritative_state_hash(session.state) != state_hash:
        return False
    engine._log(
        seat, "token.create", f"Repeated the approved loop {extra} more times.",
        {"objects": [card.ref for card in projection.tokens], "repeats": extra,
         "base_quantity": len(projection.tokens), "replacement_count": 0,
         "base_name": projection.tokens[0].printed_name},
        changed_objects=[card.object_id for card in projection.tokens], changed_players=[seat],
    )
    if ping is not None:
        engine._log(
            seat, "loop.entry.damage", f"Repeated the approved entry damage {extra} times.",
            {"source": ping.source, "damage_per_repeat": ping.amount,
             "opponents": list(ping.opponents), "repeats": extra}, changed_players=list(ping.opponents),
        )
    priority = engine.turn_priority
    previous_holds = priority.window_holds
    priority.window_holds = holds
    try:
        priority.grant_stabilized_priority(seat)
        engine.pump()
    finally:
        priority.window_holds = previous_holds
    return (session.state.pending_decision is not None and session.state.pending_decision.kind == "priority"
            and session.state.priority_player == seat and not session.state.stack)


@_capability_validation_snapshot()
def _apply_token_record(
    session: CommanderSession, record: TokenLoopRecord, holds: Mapping[str, PriorityWindowHolds],
    *, expected: TokenCycleOutcome | None = None,
) -> bool:
    state = session.state
    seat = record.proposer
    if (seat not in state.active_seats()
            or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in state.active_seats() if actor != seat)
            or state.pending_decision is None or state.pending_decision.kind != "priority" or state.priority_player != seat
            or not certify_token_copy_cycle(session.engine, seat, record.steps)):
        return False
    initial = _RollbackBoundary.capture(session)
    accepted = False

    def verify(before: GameState, after: GameState) -> bool:
        gain = token_cycle_outcome(before, after, seat)
        return gain is not None and (expected is None or gain == expected)

    try:
        with pinned_oracle_program_reads(session.engine.semantics):
            if not _replay_observed_priority_cycle(
                session, record.steps, holds, consented=frozenset(state.active_seats()), verify=verify,
                accelerate_passes=True, allow_candidate_growth=True,
            ):
                return False
            after = session.state
            new_cards = after.cards.keys() - initial.state.cards.keys()
            # Same-name legend and world rules cannot be projected from a
            # nonterminal witness with only one new object.
            for object_id in new_cards:
                data = session.engine._effective_card_data(object_id)
                types, _, supertypes = session.engine._type_parts(str(data.get("type_line", "")))
                if "creature" not in types or supertypes.intersection({"legendary", "world"}):
                    return False
            accepted = _append_projected_tokens(session, initial.state, after, record, holds)
            return accepted
    except ValueError:
        return False
    finally:
        if not accepted:
            initial.restore(session)


@_capability_validation_snapshot()
def _apply_token_ping_record(session, record, holds, *, expected=None) -> bool:
    state = session.state
    seat = record.proposer
    card = state.cards.get(record.object_id)
    if (
        card is None or record.steps[0].offer.get("source") != card.ref
        or record.repeats < 3 or state.priority_player != seat
        or state.pending_decision is None or state.pending_decision.kind != "priority"
        or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in state.active_seats() if actor != seat)
    ):
        return False
    observed = expected
    consented = frozenset(state.active_seats())

    def verify(before, after):
        nonlocal observed
        ping = observed_entry_ping(before, after, seat)
        if ping is None:
            return False
        receipt = token_cycle_outcome(before, after, seat, ping=ping)
        if receipt is None or (observed is not None and observed != receipt):
            return False
        observed = receipt
        return True

    def native_repeat():
        return _replay_observed_priority_cycle(
            session, record.steps, holds, consented=consented, verify=verify,
            accelerate_passes=True, batch_pass_rounds=True, allow_candidate_growth=True,
        )

    def project_middle(before):
        ping = observed.ping if observed is not None else None
        return (
            ping is not None and ping.safe_repeats(before) >= record.repeats
            and certify_token_copy_cycle(session.engine, seat, record.steps, ping=ping)
            and _append_projected_tokens(session, before, session.state, record, holds, ping=ping)
        )

    return apply_observed_projection(session, native_repeat, project_middle, pin_deck_bindings=True)


def execute_with_compact_token_record(
    session: CommanderSession, proposal: _Proposal, holds: Mapping[str, PriorityWindowHolds],
) -> bool:
    from .loop_replay_command import replace_with_compact_row

    pattern = proposal.pattern
    if (not isinstance(pattern, _TokenCycle) or pattern.outcome is None or proposal.repeat_count is None
            or proposal.stage != "executing" or set(proposal.responses) != set(proposal.opponents)):
        return False
    ballots = tuple((seat, proposal.responses[seat]) for seat in proposal.opponents)
    if pattern.ping is not None:
        source = next((card for card in session.state.cards.values()
                       if card.ref == pattern.steps[0].offer.get("source")), None)
        if source is None:
            return False
        observed = ObservedLoopRecord(
            proposal.id, pattern.proposer, source.object_id, pattern.steps, proposal.repeat_count, ballots, 24,
        )
        return commit_observed_projection(
            session, proposal, observed,
            lambda: _apply_token_ping_record(session, observed, holds, expected=pattern.outcome),
        )
    record = TokenLoopRecord(proposal.id, pattern.proposer, pattern.steps, proposal.repeat_count, ballots)
    if not record.ballots or not 2 <= record.repeats <= record.total <= _MAX_PLAN_REPEATS:
        return False
    start = len(session.commands)
    if not _apply_token_record(session, record, holds, expected=pattern.outcome):
        return False
    replace_with_compact_row(session, start, session.commands[start:], payload=record.encode(),
                             targets=[], after_hash=authoritative_state_hash(session.state))
    proposal.completed_repeats = record.repeats
    return True


def submit_recorded_token_loop(
    engine: CommanderEngine, command: Mapping[str, Any], principal: str,
    holds: Mapping[str, PriorityWindowHolds],
) -> ActionResult:
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    payload = command.get("payload")
    ping = isinstance(payload, dict) and payload.get("version") == 24
    record = ObservedLoopRecord.decode(payload) if ping else TokenLoopRecord.decode(payload)
    pending = engine.state.pending_decision
    if (principal != f"pilot:{record.proposer}" or command.get("actor") != record.proposer
            or pending is None or command.get("decision_id") != pending.decision_id):
        raise ValueError("The compact token command does not match its original priority boundary.")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine),
                               record_status="in_progress")
    before = engine.state.event_sequence
    apply = _apply_token_ping_record if ping else _apply_token_record
    if not apply(session, record, holds):
        raise ValueError("The recorded token loop no longer matches its closed rules envelope.")
    return ActionResult(True, "Replayed consented token loop", list(range(before + 1, engine.state.event_sequence + 1)))
