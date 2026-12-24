"""Prove and project a witnessed, zero-net-mana graveyard recast."""

from dataclasses import replace

from .loop_observed_record import ObservedLoopRecord, apply_observed_priority_projection, commit_observed_projection
from .loop_priority_interval import PriorityInterval
from .loop_recast_outcome import public_recast_cycle_outcome
from .loop_rule_closure import fixed_loop_activation
from .loop_shortcut import _RecastCycle
from .permissions import current_turn_controller
from .rules.evidence import _capability_validation_snapshot
from .rules.object_continuation import (
    CAST_COST_PROVENANCE_FIELD,
    CastCostProvenance,
    ObjectContinuationError,
    carry_cast_cost_provenance,
)
from .stack_resolution_authority_model import permanent_entry_counter


def _valid_cast_cost_provenance(card, value) -> bool:
    if card.zone != "battlefield":
        return False
    try:
        provenance = CastCostProvenance.from_dict(value)
    except ObjectContinuationError:
        return False
    return provenance.binding.matches_current(
        object_id=card.object_id,
        zone=card.zone,
        logical_object_id=card.logical_object_id,
    )


def _closed_recast(engine, seat, card, source, payment, cast):
    state = engine.state
    if (
        state.active_player != seat or state.step != "main" or state.stack
        or state.continuous_effects or state.delayed_triggers or state.pending_trigger_batches
        or state.annotations or state.soulbond_pairs or engine.semantics.runtime_handler_compatibility_enabled
        or any(current_turn_controller(state, actor) for actor in state.active_seats())
        or state.players[seat].stats.get("reversible_mana_activations")
    ):
        return False
    if source is None or source is card or any(
        permanent.zone != "battlefield" or permanent.owner != seat or permanent.controller != seat
        for permanent in (card, source)
    ):
        return False
    printed = engine.card_record(card)
    if (
        printed is None or printed.faces or card.is_commander or "creature" not in printed.type_line.casefold().split()
        or payment.choices.get("cost_cards") != [card.ref] or set(payment.choices) != {"cost_cards", "mana_output"}
        or cast.offer.get("cost") != printed.mana_cost or cast.choices != {"pay": "auto"}
    ):
        return False
    price = cast.offer.get("cost_options", ())
    if (
        len(price) != 1 or price[0].get("id") != "normal" or price[0].get("kind") != "mana"
        or {color: amount for color, amount in price[0].get("requirements", {}).items() if amount}
        != payment.choices["mana_output"]
    ):
        return False

    found = set()
    for candidate in state.cards.values():
        if candidate.zone == "outside":
            continue
        if candidate.zone == "battlefield" and (
            candidate.face_down or candidate.phased_out or candidate.is_token
            or any(
                not (
                    (key == "last_permanent_activation" and value == [candidate.logical_object_id, state.turn_sequence])
                    or (key == CAST_COST_PROVENANCE_FIELD and _valid_cast_cost_provenance(candidate, value))
                )
                for key, value in candidate.annotations.items()
            )
            or candidate.attachments or candidate.attached_to or candidate.active_face is not None
            or candidate.counters or candidate.temporary_keywords or candidate.marked_damage or candidate.deathtouch_damage
            or candidate.permanent_composition is not None or candidate.shared_type_doors is not None
        ):
            return False
        zones = {candidate.zone, "all"}
        if candidate is card:
            zones.update(("graveyard", "playable", "stack"))
        for program in engine.semantics.programs_for_oracle(candidate.oracle_id):
            if program.active_zone not in zones or program.event in {"step.begin", "combat.declaration"}:
                continue
            if not program.effects and not program.handlers and program.event in {"continuous", "intrinsic_ability"}:
                continue
            if not engine.semantic_program_is_current_trusted(program) or program.trigger_limit is not None:
                return False
            handlers = {entry.get("handler_id") for entry in program.handlers}
            if candidate is card and program.event == "cast.zone.permission":
                if handlers != {"permission.cast.self-zone-controlled-subtype.v1"} or program.effects or program.event_condition:
                    return False
                found.add("cast")
            elif candidate is source and program.ability_id == f"ability:{payment.offer['ability']}":
                if (handlers != {"ability.activated.mana.selected-cost.v3", "activation.catalog.pinned.v1"}
                        or program.effects or program.event_condition or program.target_schema):
                    return False
                found.add("pay")
            elif program.event == "activate" and handlers == {"activation.catalog.pinned.v1"}:
                # These catalog-only abilities can appear in a full legal
                # menu but will execute only if independently selected.
                continue
            elif not fixed_loop_activation(program):
                return False
    return found == {"cast", "pay"} and not engine._static_component_candidate_effects()


def _project_recasts(session, before, seat, object_id, extra, holds):
    state = session.state
    interval = PriorityInterval.between(before, state, stack_refs=1, trigger_batches=0)
    if interval is None or extra < 1:
        return False
    card = state.cards[object_id]
    history = state.turn_history
    ledger = state.spell_resolution_name_ledger
    if history is None or before.turn_history is None or ledger is None or ledger.cast_history is None:
        return False
    facts = history.events[len(before.turn_history.events):]
    if len(facts) != 10:
        return False
    cast_history = ledger.cast_history
    cycle_step = permanent_entry_counter(2, state.permanent_entry_identity_version)
    for index in range(extra):
        counter = card.zone_change_counter + cycle_step * index
        original, graveyard, stack_inc = (f"{object_id}@{counter + offset}" for offset in range(3))
        returned = f"{object_id}@{counter + cycle_step}"
        incarnations = (graveyard, original, original, original, original, original, graveyard, None, stack_inc, returned)
        history.events.extend(replace(fact, object_incarnation=ref) for fact, ref in zip(facts, incarnations, strict=True))
        cast_history = cast_history.note_cast(caster=seat, names=(card.printed_name,))
    state.spell_resolution_name_ledger = replace(ledger, cast_history=cast_history)
    state.timestamp_sequence += 3 * extra
    last_counter = card.zone_change_counter + cycle_step * (extra - 1)
    card.zone_change_counter += cycle_step * extra
    card.zone_timestamp = card.acquired_control_timestamp = state.timestamp_sequence
    if CAST_COST_PROVENANCE_FIELD in card.annotations:
        try:
            existing = CastCostProvenance.from_dict(card.annotations[CAST_COST_PROVENANCE_FIELD])
        except ObjectContinuationError:
            return False
        stack_step = interval.refs.get("S", 0)
        if not existing.stack_ref.startswith("S") or not existing.stack_ref[1:].isdecimal() or stack_step <= 0:
            return False
        new_stack_ref = f"S{int(existing.stack_ref[1:]) + stack_step * extra}"
        try:
            rebound = carry_cast_cost_provenance(
                object_id=object_id,
                origin_zone="stack",
                destination_zone="battlefield",
                origin_logical_id=f"{object_id}@{last_counter + 2}",
                destination_logical_id=card.logical_object_id,
                is_permanent_spell=True,
                caster=existing.caster,
                cast_origin=existing.cast_origin,
                origin_owner=existing.origin_owner,
                stack_ref=new_stack_ref,
                declared_costs=dict(existing.declared_costs),
                mana_spent=dict(existing.mana_spent_by_type),
                treasure_mana_spent=existing.treasure_mana_spent,
                is_spell_copy=existing.is_spell_copy,
                identity_version=state.permanent_entry_identity_version,
            )
        except ObjectContinuationError:
            return False
        if rebound is None:
            return False
        card.annotations[CAST_COST_PROVENANCE_FIELD] = rebound.to_dict()
    return interval.reopen(
        session.engine, seat, extra, holds, summary=f"Repeated the approved sacrifice and recast {extra} times.",
        details={"object": card.ref, "repeats": extra}, changed_players=[seat], changed_objects=[object_id],
        summary_code="loop.recast",
    )


@_capability_validation_snapshot()
def _apply_recast_record(session, record, holds, *, expected=None):
    state, seat = session.state, record.proposer
    seats = tuple(state.active_seats())
    if (
        record.repeats < 3 or seat not in seats or state.priority_player != seat or state.priority_passes
        or state.pending_decision is None or state.pending_decision.kind != "priority"
        or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in seats if actor != seat)
        or len(record.steps) != len(seats) + 2
    ):
        return False
    payment, cast, *passes = record.steps
    card = state.cards.get(record.object_id)
    if (
        card is None or payment.seat != seat or cast.seat != seat or payment.offer.get("action") != "activate"
        or not payment.offer.get("mana_ability") or not isinstance(payment.offer.get("ability"), str)
        or cast.offer.get("action") != "cast" or cast.offer.get("card") != card.ref or cast.offer.get("from") != "graveyard"
        or any(step.kind != "priority" or step.action_id != "pass" or step.choices for step in passes)
    ):
        return False
    source = next((entry for entry in state.cards.values() if entry.ref == payment.offer.get("source")), None)
    observed = expected

    def verify(before, after):
        nonlocal observed
        receipt = public_recast_cycle_outcome(before, after, seat, record.object_id)
        if receipt is None or (observed is not None and observed != receipt):
            return False
        observed = receipt
        return True

    def project_middle(before):
        current = session.state
        return _closed_recast(session.engine, seat, current.cards[record.object_id],
                              current.cards.get(source.object_id) if source else None, payment, cast) and _project_recasts(
            session, before, seat, record.object_id, record.repeats - 2, holds,
        )

    return apply_observed_priority_projection(
        session, record.steps, holds, project_middle, consented=seats, verify=verify,
        accelerate_passes=True, batch_pass_rounds=True, allow_candidate_growth=True,
        pin_deck_bindings=True,
    )


def execute_with_compact_recast_record(session, proposal, holds):
    pattern = proposal.pattern
    if (
        not isinstance(pattern, _RecastCycle) or proposal.repeat_count is None
        or proposal.stage != "executing" or set(proposal.responses) != set(proposal.opponents)
    ):
        return False
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, pattern.object_id, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), 25,
    )
    return commit_observed_projection(
        session, proposal, record, lambda: _apply_recast_record(session, record, holds, expected=pattern.outcome),
    )


def submit_recorded_recast_loop(engine, command, principal, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = ObservedLoopRecord.decode(command.get("payload"))
    pending = engine.state.pending_decision
    if (record.version != 25 or principal != f"pilot:{record.proposer}" or command.get("actor") != record.proposer
            or pending is None or command.get("decision_id") != pending.decision_id):
        raise ValueError("The compact recast command does not match its original priority boundary.")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress")
    before = engine.state.event_sequence
    if not _apply_recast_record(session, record, holds):
        raise ValueError("The recorded recast loop no longer matches its closed rules envelope.")
    return ActionResult(True, "Replayed consented recast loop", list(range(before + 1, engine.state.event_sequence + 1)))
