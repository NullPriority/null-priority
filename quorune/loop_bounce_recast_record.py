"""Persist a verified interval of alternating public hand recasts."""

from dataclasses import replace
from typing import Any, Mapping

from .loop_bounce_recast import public_bounce_recast, recast_historic_stats, verify_bounce_recast
from .loop_bounce_recast_closure import certify_bounce_recast
from .loop_observed_record import ObservedLoopRecord, apply_observed_priority_projection, commit_observed_projection
from .loop_priority_interval import PriorityInterval
from .loop_shortcut import _BounceCycle, _CYCLE_JOURNAL_FIELDS
from .rules.evidence import _capability_validation_snapshot
from .rules.object_continuation import CAST_COST_PROVENANCE_FIELD
from .shortcut_priority import observed_stack_targets
from .stack_resolution_authority_model import permanent_entry_counter


def _project_recasts(session, before, seat, outcome, extra, holds) -> bool:
    engine, state = session.engine, session.state
    interval = PriorityInterval.between(before, state, stack_refs=4, trigger_batches=2)
    if interval is None or extra < 1:
        return False
    cards = {card.ref: card for card in state.cards.values() if card.ref in {outcome.source, outcome.alternate}}
    source, alternate = cards[outcome.source], cards[outcome.alternate]
    source_counter, alternate_counter = source.zone_change_counter, alternate.zone_change_counter
    facts = state.turn_history.events[len(before.turn_history.events):]
    ledger = state.spell_resolution_name_ledger
    cast_history = ledger.cast_history
    entry_step = permanent_entry_counter(1, state.permanent_entry_identity_version)
    cycle_step = permanent_entry_counter(2, state.permanent_entry_identity_version)
    for index in range(extra):
        alt_base = alternate_counter + cycle_step * index
        src_base = source_counter + cycle_step * index
        alt_cast = f"{alternate.object_id}@{alt_base + 1}"
        alt_entered = f"{alternate.object_id}@{alt_base + entry_step}"
        src_start = f"{source.object_id}@{src_base}"
        src_cast = f"{source.object_id}@{src_base + 2}"
        src_next = f"{source.object_id}@{src_base + cycle_step}"
        incarnations = (alt_cast, src_start, src_start, alt_entered, src_cast, alt_entered, alt_entered, src_next)
        state.turn_history.events.extend(
            replace(fact, object_incarnation=ref) for fact, ref in zip(facts, incarnations, strict=True)
        )
        cast_history = cast_history.note_cast(caster=seat, names=(alternate.printed_name,))
        cast_history = cast_history.note_cast(caster=seat, names=(source.printed_name,))
    state.spell_resolution_name_ledger = replace(ledger, cast_history=cast_history)
    state.timestamp_sequence += 6 * extra
    source.zone_change_counter += cycle_step * extra
    alternate.zone_change_counter += cycle_step * extra
    source.zone_timestamp = source.acquired_control_timestamp = state.timestamp_sequence
    alternate.zone_timestamp = state.timestamp_sequence - 1
    alternate.acquired_control_timestamp = state.timestamp_sequence - 3
    if CAST_COST_PROVENANCE_FIELD in source.annotations:
        prov = dict(source.annotations[CAST_COST_PROVENANCE_FIELD])
        binding = dict(prov["binding"])
        last_src_base = source_counter + cycle_step * (extra - 1)
        binding["origin_logical_object_id"] = f"{source.object_id}@{last_src_base + 2}"
        binding["destination_logical_object_id"] = source.logical_object_id
        prov["binding"] = binding
        stack_ref = prov.get("stack_ref")
        if isinstance(stack_ref, str) and stack_ref.startswith("S") and stack_ref[1:].isdigit():
            prov["stack_ref"] = f"S{int(stack_ref[1:]) + 4 * extra}"
        source.annotations = {**source.annotations, CAST_COST_PROVENANCE_FIELD: prov}
    for color, amount in outcome.gain:
        state.players[seat].mana_pool[color] += amount * extra
    player_stats = state.players[seat].stats
    player_stats.update(recast_historic_stats(state, seat, extra))
    if isinstance(player_stats.get("mana_provenance_v1"), list):
        gains = dict(outcome.gain)
        extra_lots = [
            {
                "bundle": dict(gains),
                "snow": False,
                "restriction": None,
                "source_ref": source.ref,
                "producer_identity": [source.object_id, f"{source.object_id}@{source_counter + cycle_step * index}"],
            }
            for index in range(extra)
        ]
        player_stats["mana_provenance_v1"] = [*player_stats["mana_provenance_v1"], *extra_lots]
    return interval.reopen(
        engine, seat, extra, holds, summary=f"Repeated the approved returns and recasts {extra} times.",
        details={"repeats": extra, "gain_per_repeat": dict(outcome.gain), "objects": [source.ref, alternate.ref]},
        changed_players=[seat], changed_objects=[source.object_id, alternate.object_id], summary_code="mana.shortcut",
    )


@_capability_validation_snapshot()
def _apply_bounce_recast_record(session, record, holds, *, expected=None) -> bool:
    state, seat = session.state, record.proposer
    seats = tuple(state.active_seats())
    pending = state.pending_decision
    source = state.cards.get(record.object_id)
    if (record.repeats < 3 or seat not in seats or seat != state.priority_player or state.priority_passes or state.stack
            or pending is None or pending.kind != "priority" or source is None or source.zone != "battlefield"
            or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in seats if actor != seat)):
        return False
    moves = tuple((index, step) for index, step in enumerate(record.steps) if step.action_id != "pass")
    if len(moves) != 5:
        return False
    (start, tap), (first, cast_a), (choose_a, bounce_a), (second, cast_b), (choose_b, bounce_b) = moves
    offset = seats.index(seat)
    order = (*seats[offset:], *seats[:offset])
    mode = bounce_a.choices.get("modes")
    if ((start, first, choose_a) != (0, 1, 2) or choose_b != second + 1
            or any(step.action_id == "pass" and (step.kind != "priority" or step.choices) for step in record.steps)
            or any(step.seat != seat for _, step in moves)
            or tap.kind != "priority" or tap.offer["action"] != "activate" or not tap.offer.get("mana_ability")
            or tap.offer.get("source") != source.ref or cast_b.offer.get("card") != source.ref
            or any(step.kind != "priority" or step.offer["action"] != "cast" or step.offer.get("from") != "hand"
                   for step in (cast_a, cast_b))
            or any(step.kind != "semantic.target" or step.action_id != "choose" for step in (bounce_a, bounce_b))
            or not isinstance(mode, (list, tuple)) or len(mode) != 1 or not isinstance(mode[0], str)
            or bounce_b.choices.get("modes") != mode
            or observed_stack_targets(bounce_a.choices.get("targets")) != (source.ref,)
            or observed_stack_targets(bounce_b.choices.get("targets")) != (cast_a.offer.get("card"),)
            or tuple(step.seat for step in record.steps[choose_a + 1:second]) != order * 2
            or tuple(step.seat for step in record.steps[choose_b + 1:]) != order * 2):
        return False

    observed = expected

    def verify(before, after):
        nonlocal observed
        result = public_bounce_recast(after.events[len(before.events):], seat)
        if (result is None or (result.source, result.alternate) != (source.ref, cast_a.offer.get("card"))
                or (observed is not None and observed != result)
                or not verify_bounce_recast(before, after, seat, result, _CYCLE_JOURNAL_FIELDS)):
            return False
        observed = result
        return True

    def project_middle(before):
        return (
            observed is not None and certify_bounce_recast(session.engine, seat, observed, mode[0])
            and _project_recasts(session, before, seat, observed, record.repeats - 2, holds)
        )

    return apply_observed_priority_projection(
        session, record.steps, holds, project_middle, consented=seats, verify=verify,
        allow_candidate_growth=True, allow_automatic_passes=True, pin_deck_bindings=True,
    )


def execute_with_compact_bounce_recast_record(session, proposal, holds) -> bool:
    pattern = proposal.pattern
    if (not isinstance(pattern, _BounceCycle) or proposal.repeat_count is None
            or proposal.stage != "executing" or set(proposal.responses) != set(proposal.opponents)):
        return False
    source = next((card for card in session.state.cards.values() if card.ref == pattern.outcome.source), None)
    if source is None:
        return False
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, source.object_id, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), 18,
    )
    return commit_observed_projection(
        session, proposal, record, lambda: _apply_bounce_recast_record(session, record, holds, expected=pattern.outcome),
    )


def submit_recorded_bounce_recast_loop(engine, command: Mapping[str, Any], principal: str, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = ObservedLoopRecord.decode(command.get("payload"))
    pending = engine.state.pending_decision
    if (record.version != 18 or principal != f"pilot:{record.proposer}" or command.get("actor") != record.proposer
            or pending is None or command.get("decision_id") != pending.decision_id):
        raise ValueError("Compact hand recast lost its original priority boundary")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress")
    offset = len(engine.state.events)
    if not _apply_bounce_recast_record(session, record, holds):
        raise ValueError("Recorded hand recast no longer matches its closed rules scope")
    return ActionResult(True, "Replayed consented hand recasts", [event.event_id for event in engine.state.events[offset:]])
