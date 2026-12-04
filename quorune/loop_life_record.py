"""Certify and record a closed loop of alternating life-loss and life-gain triggers."""

from dataclasses import replace
from typing import Any, Mapping

from .loop_life_outcome import public_life_cycle_outcome
from .loop_trigger_order import pending_trigger_target_boundary
from .loop_observed_record import ObservedLoopRecord, apply_observed_projection, commit_observed_projection
from .loop_priority_interval import PriorityInterval
from .loop_rule_closure import fixed_loop_activation
from .loop_shortcut import _CYCLE_JOURNAL_FIELDS, _LifeCycle, _replay_observed_priority_cycle
from .permissions import current_turn_controller
from .rules.evidence import _capability_validation_snapshot
from .scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec
from .shortcut_priority import observed_stack_targets


def _closed_life_exchange(host, seat, outcome) -> bool:
    state = host.state
    if (seat != state.active_player or state.pending_trigger_batches or state.delayed_triggers
            or state.continuous_effects or state.annotations or state.soulbond_pairs
            or host.semantics.runtime_handler_compatibility_enabled
            or any(current_turn_controller(state, actor) for actor in state.active_seats())):
        return False
    amount = ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT).to_dict()
    effects = {
        outcome.loss_trigger: ("life.gained", "eq", {"op": "lose_life", "player": "$target.0", "amount": amount},
                               {"zones": ["player"], "categories": ["player"], "player_relation": "opponent", "count": 1}),
        outcome.gain_trigger: ("life.lost", "ne", {"op": "life", "player": "$controller", "delta": amount}, None),
    }
    found = set()
    for card in state.cards.values():
        if card.zone in {"library", "outside"}:
            continue
        if (card.face_down or card.phased_out or card.active_face is not None or card.is_token
                or card.attachments or card.attached_to or card.annotations or card.permanent_composition is not None
                or card.shared_type_doors is not None or card.temporary_keywords or card.counters
                or card.marked_damage or card.deathtouch_damage or card.object_kind != "card"):
            return False
        for program in host.semantics.programs_for_oracle(card.oracle_id):
            if program.active_zone not in {card.zone, "all"} or program.event in {"resolve", "step.begin"}:
                continue
            if not host.semantic_program_is_current_trusted(program) or program.trigger_limit is not None:
                return False
            if not program.effects and not program.handlers and program.event in {"continuous", "intrinsic_ability"}:
                continue
            if fixed_loop_activation(program):
                continue
            identity = (card.ref, program.key)
            if (identity not in effects or card.zone != "battlefield" or card.controller != seat
                    or program.handlers or program.cost_schema):
                return False
            event, comparison, effect, targets = effects[identity]
            if (program.event != event or program.event_condition != {
                "field": "player", "op": comparison, "value": "$source.controller",
            } or program.effects != [effect] or program.target_schema != targets):
                return False
            found.add(identity)
    return found == effects.keys()


def _project_life_exchange(session, before, seat, target, outcome, extra, holds) -> bool:
    engine, state = session.engine, session.state
    interval = PriorityInterval.between(before, state, stack_refs=2, trigger_batches=2)
    if extra < 1 or interval is None:
        return False
    item, = state.stack
    stack_ref = state.ref_counters["S"]
    if item.ref != f"S{stack_ref}" or item.stack_id != engine._stable_runtime_id("stack", item.ref):
        return False
    facts = state.turn_history.events[len(before.turn_history.events):]
    at_choice = pending_trigger_target_boundary(before, seat)
    crime_index = 0 if at_choice else 2
    crime = facts[crime_index] if len(facts) == 3 else None
    if crime is not None and (crime.kind != "crime_committed"
                              or crime.target != (before.stack[0].stack_id if at_choice else item.stack_id)):
        return False
    for index in range(1, extra + 1):
        ref = f"S{stack_ref + 2 * index}"
        stack_id = engine._stable_runtime_id("stack", ref)
        if crime is None:
            state.turn_history.events.extend(facts)
        elif at_choice:
            crime_id = engine._stable_runtime_id("stack", f"S{stack_ref + 2 * (index - 1)}")
            state.turn_history.events.extend((replace(crime, target=crime_id), *facts[1:]))
        else:
            state.turn_history.events.extend((*facts[:2], replace(crime, target=stack_id)))
    state.stack[0] = replace(item, ref=ref, stack_id=stack_id)
    state.players[seat].life += outcome.gain * extra
    state.players[target].life -= outcome.loss * extra
    reopened = interval.reopen(
        engine, seat, extra, holds, summary=f"Repeated the approved life exchange {extra} times.",
        details={"target": target, "repeats": extra, "life_loss": outcome.loss, "life_gain": outcome.gain},
        changed_players=[seat, target], target_choice=at_choice,
    )
    return reopened and (not at_choice or pending_trigger_target_boundary(state, seat))


@_capability_validation_snapshot()
def _apply_life_record(session, record, holds, *, expected=None) -> bool:
    state, seat = session.state, record.proposer
    seats = tuple(state.active_seats())
    at_choice = pending_trigger_target_boundary(state, seat)
    if (record.repeats < 3 or seat not in seats or state.priority_passes
            or (not at_choice and (seat != state.priority_player or state.pending_decision is None
                                   or state.pending_decision.kind != "priority"))
            or len(state.stack) != 1 or state.stack[0].source_object_id != record.object_id
            or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in seats if actor != seat)):
        return False
    choice = record.steps[0] if at_choice else record.steps[-1]
    passes = record.steps[1:] if at_choice else record.steps[:-1]
    target_rows = observed_stack_targets(choice.choices.get("targets")) if at_choice else state.stack[0].targets
    if target_rows is None:
        return False
    if len(target_rows) != 1 or target_rows[0] not in seats or target_rows[0] == seat:
        return False
    target, = target_rows
    offset = seats.index(seat)
    order = (*seats[offset:], *seats[:offset])
    if (tuple(step.seat for step in passes) != order * 2
            or any(step.kind != "priority" or step.action_id != "pass" or step.choices for step in passes)
            or choice.seat != seat or choice.kind != "semantic.target" or choice.action_id != "choose"
            or observed_stack_targets(choice.choices.get("targets")) != (target,)):
        return False
    observed = expected

    def verify(before, after):
        nonlocal observed
        outcome = public_life_cycle_outcome(before, after, seat, target, _CYCLE_JOURNAL_FIELDS)
        if outcome is None or (observed is not None and outcome != observed):
            return False
        observed = outcome
        return True

    def native_repeat():
        return _replay_observed_priority_cycle(
            session, record.steps, holds, consented=frozenset(seats), verify=verify,
            accelerate_passes=True, allow_candidate_growth=True, leading_trigger_passes=True,
        )

    def project_middle(before):
        return (
            observed is not None and (before.players[target].life - 1) // observed.loss >= record.repeats
            and _closed_life_exchange(session.engine, seat, observed)
            and _project_life_exchange(session, before, seat, target, observed, record.repeats - 2, holds)
        )

    return apply_observed_projection(session, native_repeat, project_middle, pin_deck_bindings=True)


def execute_with_compact_life_record(session, proposal, holds) -> bool:
    pattern = proposal.pattern
    if (not isinstance(pattern, _LifeCycle) or pattern.outcome is None or proposal.repeat_count is None
            or proposal.stage != "executing" or set(proposal.responses) != set(proposal.opponents)
            or len(session.state.stack) != 1 or not session.state.stack[0].source_object_id):
        return False
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, session.state.stack[0].source_object_id, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), 15,
    )
    return commit_observed_projection(
        session, proposal, record,
        lambda: _apply_life_record(session, record, holds, expected=pattern.outcome),
    )


def submit_recorded_life_loop(engine, command: Mapping[str, Any], principal: str, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = ObservedLoopRecord.decode(command.get("payload"))
    decision = engine.state.pending_decision
    if (record.version != 15 or principal != f"pilot:{record.proposer}" or command.get("actor") != record.proposer
            or decision is None or command.get("decision_id") != decision.decision_id):
        raise ValueError("Compact life exchange lost its original priority boundary")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress")
    offset = len(engine.state.events)
    if not _apply_life_record(session, record, holds):
        raise ValueError("Recorded life exchange no longer matches its closed rules scope")
    return ActionResult(True, "Replayed consented life exchange", [event.event_id for event in engine.state.events[offset:]])
