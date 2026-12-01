"""Record a consented private draw interval with native boundary checks."""

from dataclasses import replace
from typing import Any, Mapping

from .card_programs.binding import deck_component_binding_snapshot
from .characteristic_read_frames import pinned_oracle_program_reads
from .loop_draw_closure import closed_draw_prefix
from .loop_draw_outcome import DrawCycleOutcome, verify_draw_repeat
from .loop_observed_record import ObservedLoopRecord
from .loop_priority_interval import PriorityInterval
from .loop_shortcut import _CYCLE_JOURNAL_FIELDS, _DrawCycle, _RollbackBoundary, _replay_observed_priority_cycle
from .loop_trigger_order import pending_trigger_target_boundary
from .record_checkpoint import authoritative_state_hash
from .rules.evidence import _capability_validation_snapshot
from .shortcut_priority import observed_stack_targets
from .zone_object_state import reset_card_after_zone_change


def _project_draws(session, before, seat, outcome, extra, holds) -> bool:
    engine, state = session.engine, session.state
    interval = PriorityInterval.between(before, state, stack_refs=2, trigger_batches=2, additional_refs={f"yield_change:draw:{seat}": 1})
    if interval is None or extra < 1:
        return False
    item, = state.stack
    old, = before.stack
    stack_ref = state.ref_counters["S"]
    ordinal = item.context.get("draw_ordinal")
    player = state.players[seat]
    receipt = player.draw_history[-1]
    facts = state.turn_history.events[len(before.turn_history.events):]
    if (item.ref != f"S{stack_ref}" or item.stack_id != engine._stable_runtime_id("stack", item.ref)
            or type(ordinal) is not int or ordinal != old.context.get("draw_ordinal", 0) + 1
            or replace(item, ref=old.ref, stack_id=old.stack_id,
                       context={**item.context, "draw_ordinal": ordinal - 1}) != old
            or tuple(fact.kind for fact in facts) != ("crime_committed", "player_lost_life", "player_damaged", "card_drawn")
            or facts[0].target != old.stack_id
            or facts[-1].object_incarnation != state.cards[player.zones["hand"][-1]].logical_object_id
            or player.stats["cards_drawn_by_turn"][str(state.turn_sequence)] != ordinal):
        return False

    drawn = []
    for index in range(extra):
        object_id = player.zones["library"].pop()
        card = state.cards[object_id]
        state.timestamp_sequence += 1
        card.zone_change_counter += 1
        card.zone_timestamp = state.timestamp_sequence
        reset_card_after_zone_change(card, destination="hand", stack_to_battlefield=False)
        card.zone = "hand"
        card.revealed_to = []
        card.known_to = sorted({*card.known_to, seat})
        player.zones["hand"].append(object_id)
        player.draw_history.append({**receipt, "card": card.printed_name, "object": card.ref})
        commit_ref = f"S{stack_ref + index * 2}"
        crime = replace(facts[0], target=engine._stable_runtime_id("stack", commit_ref))
        state.turn_history.events.extend((crime, *facts[1:3], replace(facts[-1], object_incarnation=card.logical_object_id)))
        drawn.append(object_id)

    state.players[outcome.target].life -= outcome.damage * extra
    player.stats["cards_drawn_by_turn"][str(state.turn_sequence)] += extra
    ref = f"S{stack_ref + 2 * extra}"
    state.stack[0] = replace(item, ref=ref, stack_id=engine._stable_runtime_id("stack", ref),
                             context={**item.context, "draw_ordinal": ordinal + extra})
    return interval.reopen(
        engine, seat, extra, holds, target_choice=True, private_draw=drawn, summary_code="card.draw",
        summary=f"{seat} drew {extra} cards in the approved repeats.",
        details={"count": extra, "target": outcome.target, "damage_per_repeat": outcome.damage},
        changed_players=[seat, outcome.target],
    ) and pending_trigger_target_boundary(state, seat)


@_capability_validation_snapshot()
def _apply_draw_record(session, record, holds, *, expected=None, allow_shorter=False) -> int:
    state, seat = session.state, record.proposer
    seats = tuple(state.active_seats())
    if (seat not in seats or not pending_trigger_target_boundary(state, seat)
            or state.stack[0].source_object_id != record.object_id or record.repeats < 3
            or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in seats if actor != seat)
            or len(record.steps) != 2 + 2 * len(seats)):
        return 0
    target_step, *passes, draw_step = record.steps
    targets = observed_stack_targets(target_step.choices.get("targets"))
    offset = seats.index(seat)
    order = (*seats[offset:], *seats[:offset])
    if (not targets or len(targets) != 1 or targets[0] not in seats or targets[0] == seat
            or (target_step.kind, target_step.seat) != ("semantic.target", seat)
            or (draw_step.kind, draw_step.seat, draw_step.choices) != ("semantic.choice", seat, {"choice": "apply"})
            or tuple(step.seat for step in passes) != order * 2
            or any(step.kind != "priority" or step.action_id != "pass" or step.choices for step in passes)):
        return 0
    source, draw = record.trigger_witness
    if source != (state.cards[record.object_id].ref, state.stack[0].semantic_key):
        return 0
    program = session.engine.semantics.get(source[1])
    if program is None or len(program.effects) != 1:
        return 0
    damage = program.effects[0].get("amount")
    if type(damage) is not int or damage < 1:
        return 0
    outcome = DrawCycleOutcome(targets[0], damage, source, draw)
    if expected is not None and outcome != expected:
        return 0

    def verify(before, after):
        return verify_draw_repeat(before, after, seat, outcome, _CYCLE_JOURNAL_FIELDS)

    def native_repeat():
        result = _replay_observed_priority_cycle(
            session, record.steps, holds, consented=frozenset(seats), verify=verify,
            accelerate_passes=True, allow_candidate_growth=True, leading_trigger_passes=True, draw_outcome=outcome,
        )
        return result is not None and not result.interrupted

    initial = _RollbackBoundary.capture(session)
    accepted = False
    try:
        with pinned_oracle_program_reads(session.engine.semantics), deck_component_binding_snapshot():
            verified = closed_draw_prefix(session.engine, seat, outcome, record.repeats)
            if verified < 3 or (verified != record.repeats and not allow_shorter):
                return 0
            if not native_repeat() or not _project_draws(session, initial.state, seat, outcome, verified - 2, holds):
                return 0
            accepted = native_repeat()
            return verified if accepted else 0
    except ValueError:
        return 0
    finally:
        if not accepted:
            initial.restore(session)


def execute_with_compact_draw_record(session, proposal, holds) -> bool:
    from .loop_replay_command import replace_with_compact_row

    pattern = proposal.pattern
    state = session.state
    if (not isinstance(pattern, _DrawCycle) or proposal.repeat_count is None
            or proposal.stage != "executing" or set(proposal.responses) != set(proposal.opponents)
            or len(state.stack) != 1 or not state.stack[0].source_object_id):
        return False
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, state.stack[0].source_object_id, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), 16,
        trigger_witness=(pattern.outcome.source, pattern.outcome.draw), prior_repeats=proposal.completed_repeats,
    )
    start = len(session.commands)
    completed = _apply_draw_record(session, record, holds, expected=pattern.outcome, allow_shorter=True)
    if not completed:
        return False
    if completed < record.repeats:
        record = replace(record, committed_repeats=completed)
    replace_with_compact_row(session, start, session.commands[start:], payload=record.encode(), targets=[],
                             after_hash=authoritative_state_hash(session.state))
    proposal.completed_repeats += completed
    return True


def submit_recorded_draw_loop(engine, command: Mapping[str, Any], principal: str, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = ObservedLoopRecord.decode(command.get("payload"))
    decision = engine.state.pending_decision
    if (record.version != 16 or principal != f"pilot:{record.proposer}" or command.get("actor") != record.proposer
            or decision is None or command.get("decision_id") != decision.decision_id):
        raise ValueError("Compact draw loop lost its original priority boundary")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress")
    offset = len(engine.state.events)
    if _apply_draw_record(session, record, holds) != record.repeats:
        raise ValueError("Recorded draw loop no longer matches its closed rules scope")
    return ActionResult(True, "Replayed consented draw and damage", [event.event_id for event in engine.state.events[offset:]])
