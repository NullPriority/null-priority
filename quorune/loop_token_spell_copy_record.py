"""Compact a closed run of hasty tokens made by spell copies."""

from dataclasses import replace
from typing import Any, Mapping

from .loop_observed_record import ObservedLoopRecord, apply_observed_projection, commit_observed_projection
from .loop_priority_interval import PriorityInterval
from .loop_shortcut import _CYCLE_JOURNAL_FIELDS, _TokenSpellCopyCycle, _replay_observed_priority_cycle
from .loop_token_projection import rebind_output_identities
from .loop_token_spell_copy import (
    TokenSpellCopy, token_spell_copy_boundary, token_spell_copy_specimen, verify_token_spell_copy,
)
from .loop_token_spell_copy_closure import certify_token_spell_copy
from .rules.evidence import _capability_validation_snapshot
from .shortcut_priority import observed_stack_targets


def _project_token_copies(session, before, seat, outcome, extra, holds) -> bool:
    engine, state = session.engine, session.state
    interval = PriorityInterval.between(
        before, state, stack_refs=2, trigger_batches=1, additional_refs={"O": 1, "T": 1, "DT": 1},
    )
    if interval is None or extra < 1:
        return False
    trigger = state.stack[-1]
    token = state.cards[trigger.source_object_id]
    copy_id, = (state.cards.keys() - before.cards.keys()) - {token.object_id}
    copy = state.cards[copy_id]
    cleanup = state.delayed_triggers[-1]
    counters = state.ref_counters
    if (token.ref != f"T{counters['T']}" or token.object_id != engine._stable_runtime_id("token-object", token.ref)
            or copy.ref != f"O{counters['O']}" or copy.object_id != engine._stable_runtime_id("copy-object", copy.ref)
            or cleanup.ref != f"DT{counters['DT']}" or cleanup.trigger_id != engine._stable_runtime_id("delayed-trigger", cleanup.ref)
            or trigger.ref != f"S{counters['S']}" or trigger.stack_id != engine._stable_runtime_id("stack", trigger.ref)
            or copy.zone_timestamp != state.timestamp_sequence or token.zone_timestamp != state.timestamp_sequence - 1):
        return False
    fact = state.turn_history.events[-1]
    follows_source = outcome.specimen is None
    prior_specimen = before.cards.get(before.stack[-1].source_object_id) if follows_source else None
    previous = token
    created = []
    for index in range(1, extra + 1):
        token_ref = f"T{counters['T'] + index}"
        copy_ref = f"O{counters['O'] + index}"
        cleanup_ref = f"DT{counters['DT'] + index}"
        new_token = replace(token, ref=token_ref, object_id=engine._stable_runtime_id("token-object", token_ref),
                            zone_timestamp=token.zone_timestamp + 3 * index,
                            acquired_control_timestamp=token.acquired_control_timestamp + 3 * index)
        new_copy = replace(copy, ref=copy_ref, object_id=engine._stable_runtime_id("copy-object", copy_ref),
                           zone_timestamp=copy.zone_timestamp + 3 * index)
        if new_token.object_id in state.cards or new_copy.object_id in state.cards:
            return False
        new_source_identity = f"{new_copy.object_id}@0"
        bindings = {
            token.ref: new_token.ref, token.object_id: new_token.object_id,
            token.logical_object_id: new_token.logical_object_id,
            copy.ref: new_copy.ref, copy.object_id: new_copy.object_id,
            f"{copy.object_id}@0": new_source_identity, copy.logical_object_id: new_copy.logical_object_id,
        }
        if prior_specimen is not None:
            new_token = replace(new_token, annotations={**new_token.annotations, "copied_from": previous.object_id})
            bindings.update({prior_specimen.ref: previous.ref, prior_specimen.object_id: previous.object_id,
                             prior_specimen.logical_object_id: previous.logical_object_id})
        previous = new_token
        state.cards[new_token.object_id] = new_token
        state.cards[new_copy.object_id] = new_copy
        state.players[seat].zones["battlefield"].append(new_token.object_id)
        state.turn_history.events.append(replace(fact, object_incarnation=new_token.logical_object_id))
        state.delayed_triggers.append(replace(
            cleanup, ref=cleanup_ref, trigger_id=engine._stable_runtime_id("delayed-trigger", cleanup_ref),
            source_object_id=new_copy.object_id, source_logical_object_id=new_source_identity,
            stack_template=rebind_output_identities(cleanup.stack_template, bindings), referred_object_ids=[new_token.object_id],
        ))
        created.append(new_token)
    stack_ref = f"S{counters['S'] + extra * 2}"
    state.stack[-1] = replace(
        trigger, stack_id=engine._stable_runtime_id("stack", stack_ref), ref=stack_ref,
        source_object_id=new_token.object_id, context=rebind_output_identities(trigger.context, bindings),
    )
    state.timestamp_sequence += 3 * extra
    state.players[seat].stats["tokens_created_by_turn"][str(state.turn_sequence)] += extra
    return interval.reopen(
        engine, seat, extra, holds, target_choice=True, summary_code="token.create",
        summary=f"Created {extra} tokens in the approved spell-copy repeats.",
        details={"repeats": extra, "objects": [card.ref for card in created], "base_quantity": extra, "replacement_count": 0},
        changed_players=[seat], changed_objects=[card.object_id for card in created],
    ) and token_spell_copy_boundary(state, seat)


@_capability_validation_snapshot()
def _apply_token_spell_copy_record(session, record, holds, *, expected=None) -> bool:
    state, seat = session.state, record.proposer
    seats = tuple(state.active_seats())
    specimen = state.cards.get(record.object_id)
    if (record.repeats < 3 or seat not in seats or not token_spell_copy_boundary(state, seat)
            or specimen is None or specimen.zone != "battlefield" or specimen.controller != seat or specimen.face_down
            or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in seats if actor != seat)):
        return False
    original, trigger = state.stack
    moves = [(index, step) for index, step in enumerate(record.steps) if step.action_id != "pass"]
    if len(moves) != 2 or not trigger.semantic_key:
        return False
    (start, target), (retarget_at, retarget) = moves
    offset = seats.index(seat)
    order = (*seats[offset:], *seats[:offset])
    if (start != 0 or target.kind != "semantic.target" or retarget.kind != "semantic.choice"
            or any(step.seat != seat or step.action_id != "choose" for step in (target, retarget))
            or observed_stack_targets(target.choices.get("targets")) != (original.ref,)
            or observed_stack_targets(retarget.choices.get("targets")) != (specimen.ref,)
            or any(step.action_id == "pass" and (step.kind != "priority" or step.choices) for step in record.steps)
            or tuple(step.seat for step in record.steps[1:retarget_at]) != order
            or tuple(step.seat for step in record.steps[retarget_at + 1:]) != order):
        return False
    follows_source = record.version == 21
    if follows_source and specimen.object_id != trigger.source_object_id:
        return False
    outcome = TokenSpellCopy(original.ref, None if follows_source else specimen.ref, trigger.semantic_key, specimen.printed_name)
    if expected is not None and outcome != expected:
        return False

    def verify(before, after):
        return verify_token_spell_copy(before, after, seat, outcome, _CYCLE_JOURNAL_FIELDS)

    def native_repeat():
        return _replay_observed_priority_cycle(
            session, record.steps, holds, consented=frozenset(seats), verify=verify,
            allow_candidate_growth=True, token_spell_copy=outcome,
        )

    def project_middle(before):
        return certify_token_spell_copy(session.engine, seat, outcome) and _project_token_copies(
            session, before, seat, outcome, record.repeats - 2, holds,
        )

    return apply_observed_projection(session, native_repeat, project_middle, pin_deck_bindings=True)


def execute_with_compact_token_spell_copy_record(session, proposal, holds) -> bool:
    pattern = proposal.pattern
    if (not isinstance(pattern, _TokenSpellCopyCycle) or proposal.repeat_count is None
            or proposal.stage != "executing" or set(proposal.responses) != set(proposal.opponents)):
        return False
    specimen = token_spell_copy_specimen(session.state, pattern.outcome)
    if specimen is None:
        return False
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, specimen.object_id, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), 21 if pattern.outcome.specimen is None else 20,
    )
    return commit_observed_projection(
        session, proposal, record, lambda: _apply_token_spell_copy_record(session, record, holds, expected=pattern.outcome),
    )


def submit_recorded_token_spell_copy(engine, command: Mapping[str, Any], principal: str, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = ObservedLoopRecord.decode(command.get("payload"))
    pending = engine.state.pending_decision
    if (record.version not in {20, 21} or principal != f"pilot:{record.proposer}" or command.get("actor") != record.proposer
            or pending is None or command.get("decision_id") != pending.decision_id):
        raise ValueError("Compact spell-copy tokens lost their original target boundary")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress")
    offset = len(engine.state.events)
    if not _apply_token_spell_copy_record(session, record, holds):
        raise ValueError("Recorded spell-copy tokens no longer match their closed rules scope")
    return ActionResult(True, "Replayed consented spell-copy tokens",
                        [event.event_id for event in engine.state.events[offset:]])
