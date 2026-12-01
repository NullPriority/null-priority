"""Compact extra turns that return and draw the same public card."""

from .loop_known_top_turn import KnownTopTurn, verify_known_top_turn
from .loop_observed_record import ObservedLoopRecord, apply_observed_projection, commit_observed_projection
from .loop_shortcut import _CYCLE_JOURNAL_FIELDS, _KnownTopTurnCycle, _replay_observed_priority_cycle
from .loop_turn_projection import certify_closed_extra_turn, observe_extra_turn_stride, project_closed_extra_turns
from .rules.evidence import _capability_validation_snapshot
from .shortcut_priority import observed_stack_targets


def _observed_roles(steps):
    mana = [step for step in steps if step.offer.get("mana_ability")]
    spells = [step for step in steps if step.offer.get("action") == "cast"]
    orders = [step.trigger_order for step in steps if step.kind == "trigger.order"]
    if len(mana) != 1 or len(spells) != 2 or len(orders) != 1 or len(orders[0]) != 2:
        return None
    turn, blink = spells
    targets = observed_stack_targets(blink.choices.get("targets"))
    turn_targets = observed_stack_targets(turn.choices.get("targets"))
    if targets is None or len(targets) != 2 or turn_targets is None:
        return None
    source, ability, turn_spell, return_spell = (
        mana[0].offer.get("source"), mana[0].offer.get("ability"),
        turn.offer.get("card"), blink.offer.get("card"),
    )
    if any(type(ref) is not str or not ref for ref in (source, ability, turn_spell, return_spell)):
        return None
    library, hand = orders[0]
    return KnownTopTurn(source, ability, turn_spell, return_spell, targets, hand[:2], library[:2], turn_targets)


@_capability_validation_snapshot()
def _apply_known_top_turn_record(session, record, holds, *, expected=None):
    state, seat = session.state, record.proposer
    card = state.cards.get(record.object_id)
    roles = _observed_roles(record.steps)
    if (
        card is None or roles is None or card.ref != roles.turn_spell
        or (expected is not None and roles != expected)
        or any(hold.preserve_empty or hold.steps for hold in holds.values())
        or record.repeats < 3 or state.active_player != seat or state.priority_player != seat
        or (state.phase, state.step) != ("precombat_main", "main") or state.priority_passes
        or state.pending_decision is None or state.pending_decision.kind != "priority"
        or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in state.active_seats() if actor != seat)
    ):
        return False
    consented = frozenset(state.active_seats())
    stride = None

    def verify(before, after):
        nonlocal stride
        if not verify_known_top_turn(before, after, seat, roles, _CYCLE_JOURNAL_FIELDS):
            return False
        actual = observe_extra_turn_stride(before, after, seat, roles)
        if actual is None or (stride is not None and actual != stride):
            return False
        stride = actual
        return True

    def native_repeat():
        return _replay_observed_priority_cycle(
            session, record.steps, holds, consented=consented, batch_pass_rounds=True,
            allow_candidate_growth=True, known_top_turn=roles, turn_advance=1,
            verify=verify,
        )

    def project_middle(before):
        return stride is not None and certify_closed_extra_turn(session.engine, seat, roles) and project_closed_extra_turns(
            session, before, seat, roles, stride, record.repeats - 2, holds,
        )

    return apply_observed_projection(session, native_repeat, project_middle, pin_deck_bindings=True)


def execute_with_compact_known_top_turn(session, proposal, holds):
    pattern = proposal.pattern
    if (not isinstance(pattern, _KnownTopTurnCycle) or proposal.stage != "executing"
            or proposal.repeat_count is None or set(proposal.responses) != set(proposal.opponents)):
        return False
    card = next((card for card in session.state.cards.values() if card.ref == pattern.outcome.turn_spell), None)
    if card is None:
        return False
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, card.object_id, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), 22,
        prior_repeats=proposal.completed_repeats,
    )
    return commit_observed_projection(
        session, proposal, record,
        lambda: _apply_known_top_turn_record(session, record, holds, expected=pattern.outcome),
    )


def submit_recorded_known_top_turn(engine, command, principal, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = ObservedLoopRecord.decode(command.get("payload"))
    pending = engine.state.pending_decision
    if (record.version != 22 or principal != f"pilot:{record.proposer}" or command.get("actor") != record.proposer
            or pending is None or command.get("decision_id") != pending.decision_id):
        raise ValueError("Compact extra turns lost their original priority boundary")
    session = CommanderSession(
        engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress",
    )
    offset = len(engine.state.events)
    if not _apply_known_top_turn_record(session, record, holds):
        raise ValueError("Recorded extra turns no longer match their closed rules scope")
    return ActionResult(True, "Replayed consented extra turns", [event.event_id for event in engine.state.events[offset:]])
