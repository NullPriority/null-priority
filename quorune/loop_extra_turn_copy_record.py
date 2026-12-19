"""Compact a verified run of extra-turn spell copies in the current phase."""

from dataclasses import replace
from typing import Any, Mapping

from .loop_extra_turn_copy import public_extra_turn_copy, verify_extra_turn_copy
from .loop_observed_record import ObservedLoopRecord, apply_observed_priority_projection, commit_observed_projection
from .loop_priority_interval import PriorityInterval
from .loop_rule_closure import fixed_loop_activation
from .loop_shortcut import _CYCLE_JOURNAL_FIELDS, _ExtraTurnCopyCycle
from .mana import ManaPlanError, auto_plan_payment
from .permissions import current_turn_controller
from .rules.evidence import _capability_validation_snapshot
from .shortcut_priority import observed_stack_targets


def _closed_turn_copy_scope(host, seat, outcome) -> bool:
    state = host.state
    if (state.active_player != seat or state.step != "main" or len(state.stack) != 1
            or state.annotations or state.continuous_effects or state.delayed_triggers or state.pending_trigger_batches
            or state.soulbond_pairs or host.semantics.runtime_handler_compatibility_enabled
            or any(current_turn_controller(state, actor) for actor in state.active_seats())
            or state.players[seat].stats.get("reversible_mana_activations")):
        return False
    original, = state.stack
    if original.ref != outcome.original or original.controller != seat or original.kind != "spell":
        return False
    found = set()
    for card in state.cards.values():
        if card.zone in {"library", "outside"}:
            continue
        if (card.face_down or card.phased_out or card.active_face is not None or card.is_token
                or card.attachments or card.attached_to
                or any(
                    key != "last_permanent_activation" or value != [card.logical_object_id, state.turn_sequence]
                    for key, value in card.annotations.items()
                )
                or card.permanent_composition is not None
                or card.shared_type_doors is not None or card.temporary_keywords or card.marked_damage or card.counters
                or card.deathtouch_damage or card.object_kind != "card"):
            return False
        for program in host.semantics.programs_for_oracle(card.oracle_id):
            if program.active_zone not in {card.zone, "all"} or program.event in {"step.begin", "untap.step"}:
                continue
            if not program.effects and not program.handlers and program.event in {"continuous", "intrinsic_ability"}:
                continue
            if not host.semantic_program_is_current_trusted(program) or program.trigger_limit is not None:
                return False
            if (card.object_id == original.card_object_id and program.key == original.semantic_key and program.event == "resolve"
                    and not program.handlers and not program.event_condition
                    and program.effects == [{"op": "extra_turn", "player": "$target.0", "source": "$source"}]
                    and program.target_schema == {"zones": ["player"], "categories": ["player"],
                                                  "player_relation": "any", "count": 1}):
                found.add("turn")
                continue
            if not fixed_loop_activation(program):
                return False
            if (card.ref == outcome.source and card.zone == "battlefield" and card.controller == seat
                    and program.effects == [{"op": "copy_stack_item", "stack": "$target.0"}]
                    and any(row.get("ability", {}).get("ability_id") == outcome.ability for row in program.handlers)):
                found.add("copy")
    return found == {"turn", "copy"}


def _project_turn_copies(session, before, seat, outcome, extra, holds) -> bool:
    engine, state = session.engine, session.state
    interval = PriorityInterval.between(before, state, stack_refs=2, trigger_batches=0, additional_refs={"O": 1, "X": 1})
    if interval is None or extra < 1 or state.timestamp_sequence != before.timestamp_sequence + 2:
        return False
    copy_id, = state.cards.keys() - before.cards.keys()
    copy = state.cards[copy_id]
    queued = state.extra_turns[0]
    ref_number, turn_number = state.ref_counters["O"], state.ref_counters["X"]
    if (copy.ref != f"O{ref_number}" or copy.object_id != engine._stable_runtime_id("copy-object", copy.ref)
            or copy.zone_timestamp != state.timestamp_sequence or copy.zone_change_counter != 1
            or queued.turn_id != f"X{turn_number}" or queued.source != copy.ref
            or queued.created_sequence != state.turn_sequence or not queued.extra or queued.skip_steps):
        return False
    activation = next(event for event in state.events[len(before.events):] if event.code == "stack.activate")
    requirements = activation.details["requirements"]
    payment = dict(outcome.payment)
    pool = dict(state.players[seat].mana_pool)
    for _ in range(extra):
        plan = auto_plan_payment(requirements, (), starting_pool=pool).payment
        if any(amount != payment.get(color, 0) for color, amount in plan.items()):
            return False
        pool = {color: amount - payment.get(color, 0) for color, amount in pool.items()}
    turns = []
    for index in range(1, extra + 1):
        ref = f"O{ref_number + index}"
        oid = engine._stable_runtime_id("copy-object", ref)
        if oid in state.cards:
            return False
        state.cards[oid] = replace(copy, object_id=oid, ref=ref, zone_timestamp=copy.zone_timestamp + 2 * index)
        turns.append(replace(queued, turn_id=f"X{turn_number + index}", source=ref))
    state.extra_turns[:0] = reversed(turns)
    state.players[seat].mana_pool.update(pool)
    state.timestamp_sequence += 2 * extra
    return interval.reopen(
        engine, seat, extra, holds, summary=f"Queued {extra} approved extra turns for {outcome.target}.",
        details={"repeats": extra, "target": outcome.target}, changed_players=[seat, outcome.target],
        summary_code="turn.extra.shortcut",
    )


@_capability_validation_snapshot()
def _apply_extra_turn_copy_record(session, record, holds, *, expected=None) -> bool:
    state, seat = session.state, record.proposer
    seats = tuple(state.active_seats())
    source = state.cards.get(record.object_id)
    pending = state.pending_decision
    if (record.repeats < 3 or seat not in seats or state.priority_player != seat or state.priority_passes
            or pending is None or pending.kind != "priority" or len(state.stack) != 1
            or state.stack[0].kind != "spell" or state.stack[0].controller != seat or source is None
            or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in seats if actor != seat)):
        return False
    moves = [(index, step) for index, step in enumerate(record.steps) if step.action_id != "pass"]
    if len(moves) != 2:
        return False
    (start, activation), (payment, choice) = moves
    offset = seats.index(seat)
    order = (*seats[offset:], *seats[:offset])
    if (start != 0 or activation.kind != "priority" or activation.offer["action"] != "activate"
            or activation.seat != seat or activation.offer.get("source") != source.ref
            or observed_stack_targets(activation.choices.get("targets")) != (state.stack[0].ref,)
            or choice.kind != "semantic.choice" or choice.seat != seat or choice.action_id != "choose" or choice.choices
            or any(step.action_id == "pass" and (step.kind != "priority" or step.choices) for step in record.steps)
            or tuple(step.seat for step in record.steps[1:payment]) != order
            or tuple(step.seat for step in record.steps[payment + 1:]) != order):
        return False
    observed = expected

    def verify(before, after):
        nonlocal observed
        outcome = public_extra_turn_copy(after.events[len(before.events):], seat)
        if (outcome is None or outcome.source != source.ref or outcome.target not in seats
                or before.stack[0].targets != [outcome.target]
                or (observed is not None and outcome != observed)
                or not verify_extra_turn_copy(before, after, seat, outcome, _CYCLE_JOURNAL_FIELDS)):
            return False
        observed = outcome
        return True

    def project_middle(before):
        return (
            observed is not None and observed.safe_repeats(before, seat) >= record.repeats
            and _closed_turn_copy_scope(session.engine, seat, observed)
            and _project_turn_copies(session, before, seat, observed, record.repeats - 2, holds)
        )

    try:
        return apply_observed_priority_projection(
            session, record.steps, holds, project_middle, consented=seats, verify=verify,
            allow_candidate_growth=True, allow_automatic_passes=True, pin_deck_bindings=True,
        )
    except ManaPlanError:
        return False


def execute_with_compact_extra_turn_copy_record(session, proposal, holds) -> bool:
    pattern = proposal.pattern
    if (not isinstance(pattern, _ExtraTurnCopyCycle) or proposal.repeat_count is None
            or proposal.stage != "executing" or set(proposal.responses) != set(proposal.opponents)):
        return False
    source = next((card for card in session.state.cards.values() if card.ref == pattern.outcome.source), None)
    if source is None:
        return False
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, source.object_id, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), 19,
    )
    return commit_observed_projection(
        session, proposal, record, lambda: _apply_extra_turn_copy_record(session, record, holds, expected=pattern.outcome),
    )


def submit_recorded_extra_turn_copy(engine, command: Mapping[str, Any], principal: str, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = ObservedLoopRecord.decode(command.get("payload"))
    pending = engine.state.pending_decision
    if (record.version != 19 or principal != f"pilot:{record.proposer}" or command.get("actor") != record.proposer
            or pending is None or command.get("decision_id") != pending.decision_id):
        raise ValueError("Compact extra-turn copy lost its original priority boundary")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress")
    offset = len(engine.state.events)
    if not _apply_extra_turn_copy_record(session, record, holds):
        raise ValueError("Recorded extra-turn copy no longer matches its closed rules scope")
    return ActionResult(True, "Replayed consented extra-turn copies",
                        [event.event_id for event in engine.state.events[offset:]])
