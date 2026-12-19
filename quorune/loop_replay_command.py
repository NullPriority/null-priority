from __future__ import annotations

"""Server-minted compact Game Record operation for a consented native loop."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from copy import copy
from typing import Any, TYPE_CHECKING

from .characteristic_read_frames import pinned_engine_program_reads

from .loop_shortcut import (
    LoopShortcut, _MAX_PLAN_REPEATS, _Pattern, _Proposal, _RollbackBoundary, _Segment,
    _activate_iteration, _at_boundary,
)

from .turn_priority_model import PriorityWindowHolds

if TYPE_CHECKING:
    from .damage import DamageProposal
    from .session import CommanderSession
    from .loop_turn_fact_program import LoopTurnFactProgram
    from .model import GameState


LOOP_RECORD_ACTION = "loop_shortcut"
LOOP_RECORD_EXECUTION = "consented_loop"


@dataclass(frozen=True, slots=True)
class RecordedLoopBallot:
    seat: str
    pass_repeats: int
    hold_after: bool


@dataclass(frozen=True, slots=True)
class RecordedLoopSchedule:
    """Bind a bounded ordered plan and every participating opponent's vote."""

    proposal_id: str
    pattern: _Pattern
    segments: tuple[_Segment, ...]
    ballots: tuple[RecordedLoopBallot, ...]

    @property
    def agreed_repeats(self) -> int:
        return min(ballot.pass_repeats for ballot in self.ballots)

    @classmethod
    def capture(cls, session: CommanderSession, proposal: _Proposal) -> RecordedLoopSchedule:
        if (not isinstance(proposal.pattern, _Pattern) or proposal.stage != "executing"
                or set(proposal.responses) != set(proposal.opponents)):
            raise ValueError("A recorded loop requires a completed ballot from every opponent.")
        schedule = cls(
            proposal.id, proposal.pattern, proposal.segments,
            tuple(RecordedLoopBallot(seat, proposal.responses[seat], seat in proposal.wants_hold)
                  for seat in proposal.opponents),
        )
        schedule.proposal_for(session)
        return schedule

    def proposal_for(self, session: CommanderSession) -> _Proposal:
        state = session.state
        if session.record_status not in {"created", "in_progress"} or not _at_boundary(session.card_db, state, self.pattern):
            raise ValueError("Recorded loop does not match the source, priority, and turn boundary.")
        opponents = tuple(seat for seat in state.active_seats() if seat != self.pattern.proposer)
        if not opponents or tuple(ballot.seat for ballot in self.ballots) != opponents:
            raise ValueError("Recorded loop does not contain the exact active ballot roster.")
        choices = LoopShortcut._eligible_targets(session, self.pattern, opponents)
        targets = tuple(part.target for part in self.segments)
        if not targets or len(set(targets)) != len(targets) or not set(targets).issubset(choices):
            raise ValueError("Recorded loop targets are unavailable or out of scope.")
        if any(type(part.repeats) is not int or not 1 <= part.repeats <= state.players[part.target].life
               for part in self.segments):
            raise ValueError("Recorded loop segment exceeds the current target boundary.")
        total = sum(part.repeats for part in self.segments)
        if total > _MAX_PLAN_REPEATS or any(
            type(vote.pass_repeats) is not int or not 0 <= vote.pass_repeats <= total
            or type(vote.hold_after) is not bool or (vote.pass_repeats < total and not vote.hold_after)
            for vote in self.ballots
        ) or self.agreed_repeats < 1:
            raise ValueError("Recorded loop has an invalid bound or ballot.")
        current = state.pending_decision
        return _Proposal(
            self.pattern, state.revision, total,
            (state.event_sequence, current.decision_id if current is not None else None),
            opponents, choices, segments=self.segments, id=self.proposal_id, repeat_count=total,
            responses={vote.seat: vote.pass_repeats for vote in self.ballots},
            wants_hold={vote.seat for vote in self.ballots if vote.hold_after}, stage="executing",
        )

    def to_record(self) -> dict[str, Any]:
        pattern = self.pattern
        return {
            "version": 1, "proposal_id": self.proposal_id,
            "pattern": {
                "turn": pattern.turn, "proposer": pattern.proposer, "target": pattern.target,
                "ballista": pattern.ballista, "feeder": pattern.feeder, "mikaeus": pattern.mikaeus,
                "ping_action": pattern.ping_action, "sacrifice_action": pattern.sacrifice_action,
                "target_group": pattern.target_group,
            },
            "segments": [{"target": part.target, "repeats": part.repeats} for part in self.segments],
            "ballots": [{"seat": vote.seat, "pass_repeats": vote.pass_repeats, "hold_after": vote.hold_after}
                        for vote in self.ballots],
        }

    @classmethod
    def from_record(cls, raw: Any) -> RecordedLoopSchedule:
        if (not isinstance(raw, Mapping) or set(raw) != {"version", "proposal_id", "pattern", "segments", "ballots"}
                or type(raw["version"]) is not int or raw["version"] not in {1, 2, 3, 5, 6, 7}
                or type(raw["proposal_id"]) is not str or not raw["proposal_id"]
                or not isinstance(raw["pattern"], Mapping)
                or not isinstance(raw["segments"], list) or not isinstance(raw["ballots"], list)):
            raise ValueError("Malformed compact loop schedule.")
        names = {"proposer", "target", "ballista", "feeder", "mikaeus", "ping_action", "sacrifice_action", "target_group"}
        values = raw["pattern"]
        if (set(values) != names | {"turn"} or type(values["turn"]) is not int or values["turn"] < 1
                or any(type(values[name]) is not str or not values[name] for name in names)):
            raise ValueError("Malformed compact loop source bindings.")
        if any(not isinstance(part, Mapping) or set(part) != {"target", "repeats"}
               or type(part["target"]) is not str or not part["target"] or type(part["repeats"]) is not int
               for part in raw["segments"]):
            raise ValueError("Malformed compact loop segments.")
        if any(not isinstance(vote, Mapping) or set(vote) != {"seat", "pass_repeats", "hold_after"}
               or type(vote["seat"]) is not str or not vote["seat"] or type(vote["pass_repeats"]) is not int
               or type(vote["hold_after"]) is not bool for vote in raw["ballots"]):
            raise ValueError("Malformed compact loop ballots.")
        return cls(
            raw["proposal_id"], _Pattern(**values),
            tuple(_Segment(**part) for part in raw["segments"]),
            tuple(RecordedLoopBallot(**vote) for vote in raw["ballots"]),
        )


def compact_completed_loop_record(
    session: CommanderSession, start: int, schedule: RecordedLoopSchedule, proposal: _Proposal,
) -> None:
    """Write one ordinary v3 hash boundary for an exactly executed full prefix.

    The server must call this under the game actor after actual accepted native
    commands. Historical readers can still replay the original native rows.
    """
    rows = session.commands[start:]
    count = schedule.agreed_repeats
    live_ballots = tuple(
        RecordedLoopBallot(seat, proposal.responses.get(seat), seat in proposal.wants_hold)
        for seat in proposal.opponents
    )
    if (
        proposal.id != schedule.proposal_id or proposal.pattern != schedule.pattern
        or proposal.segments != schedule.segments or live_ballots != schedule.ballots
        or proposal.stage != "finished" or proposal.reason is not None
        or proposal.completed_repeats != count or len(rows) != 2 * count
        or any(row.get("action") != "activate" or row.get("actor") != schedule.pattern.proposer
               or row.get("shortcut_priority", {}).get("proposer") != schedule.pattern.proposer
               or row["rng"]["consumed"] for row in rows)
        or any(left["after_state_hash"] != right["before_state_hash"] for left, right in zip(rows, rows[1:]))
    ):
        raise ValueError("A partial or divergent native loop cannot emit a compact command.")
    first, last = rows[0], rows[-1]
    target_order = tuple(target.target for target in schedule.segments for _ in range(target.repeats))[:count]
    pattern = schedule.pattern
    ballista = session.state.cards[pattern.ballista].ref
    feeder = session.state.cards[pattern.feeder].ref
    if any(
        ping.get("action_template_id") != pattern.ping_action
        or ping["payload"].get("source") != ballista
        or ping["payload"].get("targets") != {pattern.target_group: [target]}
        or sacrifice.get("action_template_id") != pattern.sacrifice_action
        or sacrifice["payload"].get("source") != feeder
        or sacrifice["payload"].get("cost_cards") != [ballista]
        for target, ping, sacrifice in zip(target_order, rows[::2], rows[1::2], strict=True)
    ):
        raise ValueError("Native loop command order or physical bindings differ from the approved schedule.")
    scopes = [row.get("priority_window_holds", {}) for row in rows]
    if any(value != scopes[0] for value in scopes):
        raise ValueError("The native loop did not retain one priority-hold configuration.")
    _replace_with_compact_row(session, start, rows, schedule, version=1, after_hash=last["after_state_hash"])


def _replace_with_compact_row(
    session: CommanderSession, start: int, rows: list[dict[str, Any]], schedule: RecordedLoopSchedule,
    *, version: int, after_hash: str,
) -> None:
    replace_with_compact_row(
        session, start, rows, payload={**schedule.to_record(), "version": version},
        targets=[part.target for part in schedule.segments], after_hash=after_hash,
    )


def replace_with_compact_row(
    session: CommanderSession, start: int, rows: list[dict[str, Any]],
    *, payload: dict[str, Any], targets: list[str], after_hash: str,
) -> None:
    first = rows[0]
    semantics = dict(first["semantics"])
    semantics["programs_used"] = [program for row in rows for program in row["semantics"]["programs_used"]]
    semantics["card_programs_used"] = {
        key: value for row in rows for key, value in row["semantics"]["card_programs_used"].items()
    }
    command_id = f"loop-batch-{payload['proposal_id']}"
    if payload.get("prior_repeats"):
        command_id += f"-after-{payload['prior_repeats']}"
    batch = {
        **first, "execution": LOOP_RECORD_EXECUTION, "action": LOOP_RECORD_ACTION,
        "client_command_id": command_id, "action_template_id": None,
        "payload": payload, "normalized_payload": payload,
        "targets": targets, "selected_costs": {},
        "selected_object_refs": list(dict.fromkeys(ref for row in rows for ref in row["selected_object_refs"])),
        "after_state_hash": after_hash, "semantics": semantics,
    }
    batch.pop("shortcut_priority", None)
    session.commands[start:] = [batch]


def _certify_nonlethal_part(session: CommanderSession, pattern: _Pattern, repeats: int) -> None:
    from .loop_observer_closure import certify_loop_observers
    from .loop_resource_plan import prepare_nonlethal_resources
    from .loop_sba_closure import certify_loop_state_based_actions

    count = min(repeats, session.state.players[pattern.target].life - 1)
    if count < 1:
        return
    host = session.engine
    moving = session.state.cards[pattern.ballista]
    feeder = session.state.cards[pattern.feeder]
    resources = prepare_nonlethal_resources(
        host, seat=pattern.proposer, target=pattern.target, ballista_object=moving.object_id,
        feeder_object=feeder.object_id, repetitions=count,
    )
    certify_loop_observers(host, resources, moving, feeder)
    certify_loop_state_based_actions(host, resources, moving, feeder)


def execute_with_compact_loop_record(
    owner: LoopShortcut, session: CommanderSession, proposal: _Proposal, holds: Mapping[str, PriorityWindowHolds],
) -> None:
    """Record a successfully executed native loop prefix as one accepted command."""
    schedule = RecordedLoopSchedule.capture(session, proposal)
    boundary = len(session.commands)
    certified = True

    def certify(current: CommanderSession, pattern: _Pattern, repeats: int) -> None:
        nonlocal certified
        if certified:
            try:
                _certify_nonlethal_part(current, pattern, repeats)
            except ValueError:
                certified = False

    owner.execute(session, proposal, holds, before_segment=certify)
    if certified and proposal.reason is None:
        compact_completed_loop_record(session, boundary, schedule, proposal)


def _publish_compiled_nonlethal_span(
    session: CommanderSession, pattern: _Pattern, repeats: int, witness: LoopTurnFactProgram,
    holds: Mapping[str, PriorityWindowHolds], *, issue_priority: bool = True,
) -> None:
    from .loop_compiled_body import project_compiled_loop_segment
    from .loop_resource_plan import prepare_nonlethal_resources

    engine = session.engine
    resources = prepare_nonlethal_resources(
        engine, seat=pattern.proposer, target=pattern.target,
        ballista_object=pattern.ballista, feeder_object=pattern.feeder, repetitions=repeats,
    )
    state = project_compiled_loop_segment(
        engine, resources, witness, moving_id=pattern.ballista, feeder_id=pattern.feeder,
    )
    _install_compiled_state(session, state, repeats)
    _log_compiled_damage(session, pattern, repeats)
    if issue_priority:
        _issue_loop_priority(session, pattern, holds)
    elif engine._stabilize() or session.state.pending_decision is not None:
        raise ValueError("The projected span requires an ordinary state-based choice.")


def _log_compiled_damage(session: CommanderSession, pattern: _Pattern, repeats: int) -> None:
    state = session.state
    actor = pattern.proposer
    ballista, feeder = state.cards[pattern.ballista], state.cards[pattern.feeder]
    session.engine._log(
        actor, "loop.shortcut",
        f"Repeated the approved loop {repeats} more times. Seat {pattern.target} took {repeats} damage.",
        {"repeats": repeats, "target": pattern.target, "damage": repeats,
         "ballista": ballista.ref, "feeder": feeder.ref, "counter_amount": repeats},
        changed_objects=[ballista.object_id, feeder.object_id], changed_players=[pattern.target],
    )


def _install_compiled_state(session: CommanderSession, state: GameState, repeats: int) -> None:
    from .permissions import CapabilityManager

    session.engine.state = state
    session.engine.permissions = CapabilityManager(state)
    session.projector.state = state
    session.engine.permissions.invalidate_current()
    state.revision += 2 * repeats


def _issue_loop_priority(
    session: CommanderSession, pattern: _Pattern, holds: Mapping[str, PriorityWindowHolds],
    *, already_stabilized: bool = False,
) -> None:
    engine = session.engine
    priority = engine.turn_priority
    previous_holds = priority.window_holds
    priority.window_holds = holds
    try:
        if already_stabilized:
            priority.grant_stabilized_priority(pattern.proposer)
        else:
            engine._grant_priority(pattern.proposer)
        engine.pump()
    finally:
        priority.window_holds = previous_holds
    if not _at_boundary(session.card_db, session.state, pattern):
        raise ValueError("The compiled span changed the ordinary priority boundary.")


def _apply_native_lethal_result(
    session: CommanderSession, pattern: _Pattern, witness: LoopTurnFactProgram,
    holds: Mapping[str, PriorityWindowHolds], *, issue_priority: bool = True,
) -> None:
    from .characteristic_read_frames import CharacteristicReadHost
    from .damage import damage_proposal
    from .loop_compiled_body import project_compiled_loop_segment
    from .loop_resource_plan import prepare_native_lethal_resources

    engine = session.engine
    active_before = set(engine.active_seats)
    moving = session.state.cards[pattern.ballista]
    paid = replace(moving, counters={}, keyword_counter_timestamps={})
    paid_state = copy(session.state)
    paid_state.cards = {**session.state.cards, moving.object_id: paid}
    damage = damage_proposal(
        CharacteristicReadHost(engine, paid_state), proposal_id=f"loop-terminal-ping:{session.state.revision}",
        actor=pattern.proposer, source_ref=moving.ref, target=pattern.target, amount=1,
        combat=False, reason=moving.printed_name,
    )
    resources = prepare_native_lethal_resources(
        engine, seat=pattern.proposer, target=pattern.target,
        ballista_object=pattern.ballista, feeder_object=pattern.feeder,
    )
    state = project_compiled_loop_segment(
        engine, resources, witness, moving_id=pattern.ballista, feeder_id=pattern.feeder,
    )
    _install_compiled_state(session, state, 1)
    _resolve_native_lethal_result(session, pattern, damage, holds, active_before, issue_priority=issue_priority)


def _apply_combined_terminal_span(
    session: CommanderSession, pattern: _Pattern, repeats: int, witness: LoopTurnFactProgram,
    holds: Mapping[str, PriorityWindowHolds], *, issue_priority: bool,
) -> None:
    from .loop_compiled_body import project_terminal_loop_span
    from .loop_resource_plan import prepare_terminal_span_resources

    engine = session.engine
    active_before = set(engine.active_seats)
    resources = prepare_terminal_span_resources(
        engine, seat=pattern.proposer, target=pattern.target, ballista_object=pattern.ballista,
        feeder_object=pattern.feeder, repetitions=repeats,
    )
    state, damage = project_terminal_loop_span(
        engine, resources, witness, moving_id=pattern.ballista, feeder_id=pattern.feeder,
    )
    _install_compiled_state(session, state, repeats)
    _log_compiled_damage(session, pattern, resources.nonlethal_repetitions)
    _resolve_native_lethal_result(session, pattern, damage, holds, active_before, issue_priority=issue_priority)


def _resolve_native_lethal_result(
    session: CommanderSession, pattern: _Pattern, damage: DamageProposal,
    holds: Mapping[str, PriorityWindowHolds], active_before: set[str], *, issue_priority: bool,
) -> None:
    from .damage import resolve_damage_batch

    engine = session.engine
    state = session.state
    result = resolve_damage_batch(engine, (damage,))
    if (len(result.events) != 1 or result.events[0].target != pattern.target
            or result.events[0].dealt_amount != 1 or state.players[pattern.target].life != 0):
        raise ValueError("The native lethal ping changed its result.")
    suspended = engine._stabilize()
    if set(engine.active_seats) != active_before - {pattern.target}:
        raise ValueError("The native lethal ping changed the expected departure.")
    if state.game_over:
        if state.winner != pattern.proposer:
            raise ValueError("The native lethal ping produced a different winner.")
        session.record_status = "complete"
        session.pause_reason = None
    else:
        if suspended:
            raise ValueError("The lethal ping requires an ordinary choice before priority.")
        if issue_priority:
            next_target = next(seat for seat in engine.active_seats if seat != pattern.proposer)
            _issue_loop_priority(session, replace(pattern, target=next_target), holds, already_stabilized=True)


def _apply_compiled_prefix(
    owner: LoopShortcut, session: CommanderSession, proposal: _Proposal,
    holds: Mapping[str, PriorityWindowHolds], *, native_lethal_result: bool = False, defer_internal_priority: bool = False,
    historical_witness: LoopTurnFactProgram | None = None,
    combine_terminal_spans: bool = False,
) -> bool:
    """Compile approved spans and let the native engine own every lethal outcome."""
    from .loop_turn_fact_program import LoopTurnFactProgram

    count = min(proposal.responses.values())
    first = proposal.segments[0]
    if count < 2 or session.state.players[first.target].life <= 1 or session.state.turn_history is None:
        return False
    initial = _RollbackBoundary.capture(session)
    original = proposal.pattern
    accepted = False
    completed = 0
    projected = False
    try:
        proposal.pattern = first_pattern = replace(original, target=first.target)
        witness = historical_witness
        if witness is None:
            offset = len(session.state.turn_history.events)
            if _activate_iteration(session, proposal, 1, holds, continuing=defer_internal_priority) is None:
                return False
            witness = LoopTurnFactProgram.from_native_cycle(tuple(session.state.turn_history.events[offset:]))
            completed = 1
        for index, part in enumerate(proposal.segments):
            if completed == count:
                break
            proposal.pattern = pattern = first_pattern if index == 0 else replace(original, target=part.target)
            if index:
                from .loop_prior_witness import actions_after_departure_match, current_witness_facts_match

                if not actions_after_departure_match(session, pattern):
                    return False
                if historical_witness is not None and not current_witness_facts_match(session, pattern, historical_witness):
                    return False
            amount = min(part.repeats - (index == 0 and historical_witness is None), count - completed)
            life = session.state.players[pattern.target].life
            if not 0 <= amount <= life:
                return False
            nonlethal = min(amount, life - 1)
            if combine_terminal_spans and nonlethal and amount > nonlethal:
                _apply_combined_terminal_span(
                    session, pattern, amount, witness, holds, issue_priority=completed + amount == count,
                )
                completed += amount
                projected = True
                continue
            if nonlethal:
                _publish_compiled_nonlethal_span(
                    session, pattern, nonlethal, witness, holds,
                    issue_priority=not defer_internal_priority or completed + nonlethal == count,
                )
                completed += nonlethal
                projected = True
            if amount > nonlethal:
                if native_lethal_result:
                    _apply_native_lethal_result(
                        session, pattern, witness, holds,
                        issue_priority=not defer_internal_priority or completed + 1 == count,
                    )
                elif _activate_iteration(session, proposal, completed + 1, holds) is None:
                    return False
                completed += 1
        if not projected or completed != count:
            return False
        if historical_witness is not None and any(
            player.stats.get("shuffle_count", 0) != initial.state.players[seat].stats.get("shuffle_count", 0)
            for seat, player in session.state.players.items()
        ):
            return False
        accepted = True
    except ValueError:
        return False
    finally:
        proposal.pattern = original
        if not accepted:
            initial.restore(session)
    proposal.completed_repeats = count
    owner._finish(session, proposal, count)
    return True


def execute_with_compiled_loop_record(
    owner: LoopShortcut, session: CommanderSession, proposal: _Proposal, holds: Mapping[str, PriorityWindowHolds],
) -> bool:
    """Record one compiled operation when its fully approved shape fits."""
    from .record import authoritative_state_hash
    from .loop_prior_witness import checked_prior_witness

    try:
        schedule = RecordedLoopSchedule.capture(session, proposal)
    except ValueError:
        return False
    start = len(session.commands)
    native_lethal_result = schedule.agreed_repeats >= session.state.players[schedule.segments[0].target].life
    with pinned_engine_program_reads(session.engine):
        if native_lethal_result:
            witness = checked_prior_witness(session, replace(schedule.pattern, target=schedule.segments[0].target))
            template = _historical_command_template(session, schedule.pattern.proposer, holds) if witness else None
            if template is not None:
                for version in (7, 6):
                    if _apply_compiled_prefix(
                        owner, session, proposal, holds, native_lethal_result=True,
                        defer_internal_priority=True, historical_witness=witness, combine_terminal_spans=version == 7,
                    ):
                        _replace_with_compact_row(
                            session, start, [template], schedule, version=version,
                            after_hash=authoritative_state_hash(session.state),
                        )
                        return True
        if not _apply_compiled_prefix(
            owner, session, proposal, holds, native_lethal_result=native_lethal_result,
            defer_internal_priority=native_lethal_result,
        ):
            return False
    _replace_with_compact_row(
        session, start, session.commands[start:], schedule, version=5 if native_lethal_result else 2,
        after_hash=authoritative_state_hash(session.state),
    )
    return True


def _historical_command_template(
    session: CommanderSession, seat: str, holds: Mapping[str, PriorityWindowHolds],
) -> dict[str, Any] | None:
    """Capture the original priority authorization before projecting the span."""
    from .record_checkpoint import authoritative_state_hash, capability_id
    from .record_trust import semantics_fingerprint
    from .turn_priority_model import PRIORITY_WINDOW_HOLDS_FIELD

    principal = f"pilot:{seat}"
    cap = session.engine.permissions.capability_for(principal)
    decision = session.state.pending_decision
    if cap is None or cap.actor != seat or decision is None or decision.kind != "priority":
        return None
    sequence = len(session.commands) + 1
    shuffles = {actor: int(player.stats.get("shuffle_count", 0)) for actor, player in session.state.players.items()}
    fingerprint = semantics_fingerprint(session.engine.semantics)
    return {
        "sequence": sequence, "command_id": f"C{sequence}", "decision_id": decision.decision_id,
        "principal": principal, "actor": seat, "capability_id": capability_id(cap.token),
        **({PRIORITY_WINDOW_HOLDS_FIELD: {actor: hold.to_dict() for actor, hold in holds.items()}} if holds else {}),
        "selected_object_refs": [], "modes": [], "x": None,
        "before_state_hash": authoritative_state_hash(session.state),
        "rng": {"shuffle_counts_before": shuffles, "shuffle_counts_after": dict(shuffles), "consumed": False, "results": {}},
        "semantics_fingerprint": fingerprint,
        "semantics": {"registry_schema_version": 1, "registry_hash": fingerprint, "programs_used": [],
                      "card_program_schema_version": 2, "card_programs_used": {}},
    }


def submit_recorded_loop(engine: Any, command: Mapping[str, Any], principal: str, holds: Mapping[str, PriorityWindowHolds]):
    """Replay the compact command through the ordinary private native owner."""
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    if command.get("execution") != LOOP_RECORD_EXECUTION or command.get("payload") != command.get("normalized_payload"):
        raise ValueError("Recorded loop execution or normalized payload changed.")
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") in {4, 24}:
        from .loop_token_record import submit_recorded_token_loop

        return submit_recorded_token_loop(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") in {8, 23, 32}:
        from .loop_blink_record import submit_recorded_blink_loop

        return submit_recorded_blink_loop(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") == 9:
        from .loop_counter_token_record import submit_recorded_counter_token_loop

        return submit_recorded_counter_token_loop(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") == 10:
        from .loop_combat_record import submit_recorded_combat_loop

        return submit_recorded_combat_loop(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") == 11:
        from .loop_mill_record import submit_recorded_mill_loop

        return submit_recorded_mill_loop(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") == 12:
        from .loop_sacrifice_token_record import submit_recorded_sacrifice_token_loop

        return submit_recorded_sacrifice_token_loop(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") == 13:
        from .loop_linked_spell_record import submit_recorded_linked_spell_loop

        return submit_recorded_linked_spell_loop(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") == 14:
        from .loop_recharge_record import submit_recorded_recharge_loop

        return submit_recorded_recharge_loop(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") == 15:
        from .loop_life_record import submit_recorded_life_loop

        return submit_recorded_life_loop(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") == 16:
        from .loop_draw_record import submit_recorded_draw_loop

        return submit_recorded_draw_loop(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") in {17, 26}:
        from .loop_mana_record import submit_recorded_mana_loop

        return submit_recorded_mana_loop(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") == 18:
        from .loop_bounce_recast_record import submit_recorded_bounce_recast_loop

        return submit_recorded_bounce_recast_loop(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") == 25:
        from .loop_recast_record import submit_recorded_recast_loop

        return submit_recorded_recast_loop(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") == 19:
        from .loop_extra_turn_copy_record import submit_recorded_extra_turn_copy

        return submit_recorded_extra_turn_copy(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") in {20, 21}:
        from .loop_token_spell_copy_record import submit_recorded_token_spell_copy

        return submit_recorded_token_spell_copy(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") == 22:
        from .loop_known_top_turn_record import submit_recorded_known_top_turn

        return submit_recorded_known_top_turn(engine, command, principal, holds)
    if isinstance(command.get("payload"), Mapping) and command["payload"].get("version") in {27, 28, 29, 30, 31}:
        from .loop_deferred_damage_record import submit_deferred_damage_record

        return submit_deferred_damage_record(engine, command, principal, holds)
    schedule = RecordedLoopSchedule.from_record(command.get("payload"))
    if principal != f"pilot:{schedule.pattern.proposer}" or command.get("actor") != schedule.pattern.proposer:
        raise ValueError("Recorded loop does not belong to the proposer.")
    decision = engine.state.pending_decision
    if decision is None or command.get("decision_id") != decision.decision_id:
        raise ValueError("Recorded loop does not begin at its original priority decision.")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress")
    proposal = schedule.proposal_for(session)
    before = engine.state.event_sequence
    owner = LoopShortcut()
    version = command["payload"]["version"]
    if version in {2, 3, 5, 6, 7}:
        with pinned_engine_program_reads(engine):
            witness = None
            if version in {6, 7}:
                from .loop_prior_witness import checked_prior_witness

                witness = checked_prior_witness(session, replace(schedule.pattern, target=schedule.segments[0].target))
                if witness is None:
                    raise ValueError("Recorded historical loop witness no longer matches its current rules.")
            if not _apply_compiled_prefix(
                owner, session, proposal, holds, native_lethal_result=version in {3, 5, 6, 7},
                defer_internal_priority=version in {5, 6, 7}, historical_witness=witness,
                combine_terminal_spans=version == 7,
            ):
                raise ValueError("Recorded compiled loop no longer matches its native scope.")
    else:
        owner.execute(session, proposal, holds, before_segment=_certify_nonlethal_part)
    if proposal.reason is not None or proposal.completed_repeats != schedule.agreed_repeats:
        raise ValueError("Recorded loop diverged within its unanimously approved prefix.")
    return ActionResult(True, "Replayed consented loop", list(range(before+1, engine.state.event_sequence+1)))
