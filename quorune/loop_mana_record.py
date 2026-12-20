"""Compact a witnessed fixed tap-mana and self-untap interval."""

from collections.abc import Mapping
from dataclasses import MISSING, fields, replace

from .counter_placement import (
    CounterPlacementError, CounterPlacementRequest,
    plan_prepared_counter_placement_commit, prepare_counter_placements,
)
from .loop_observed_record import ObservedLoopRecord, apply_observed_priority_projection, commit_observed_projection
from .loop_paid_mana_copy_record import execute_with_compact_paid_mana_copy_record, submit_recorded_paid_mana_copy_loop
from .loop_priority_interval import PriorityInterval
from .loop_rule_closure import fixed_loop_activation
from .loop_shortcut import _mana_cycle_gain
from .mana import MANA_COLORS
from .mana_undo import available_mana_undo, mana_undo_stack, store_mana_undo_stack
from .permissions import current_turn_controller
from .replacement_effects import ReplacementChoiceRequired
from .rules.evidence import _capability_validation_snapshot


_RECORD_VERSION = 26
_CATALOG = "activation.catalog.pinned.v1"
_FIXED_MANA = "ability.activated.mana.fixed-output.v1"
_QUANTITY_REPLACEMENTS = {
    "replacement.counter.quantity.v1", "replacement.counter.quantity.v2", "replacement.counter.opponent-halving.v1",
}


def _default_cost_and_conditions(ability, extra):
    named = {
        "ability_id", "line_index", "oracle_line", "cost_text", "effect_text",
        "zones", "mana", "builtin_semantic_key", *extra,
    }
    return (
        ability.zones == ("battlefield",)
        and not any(ability.mana.values())
        and all(
            field.name in named or (field.default is not MISSING and getattr(ability, field.name) == field.default)
            for field in fields(ability)
        )
    )


def _ability_pair(engine, card, untap, tap):
    abilities = {ability.ability_id: ability for ability in engine._activated_abilities(card)}
    renewal = abilities.get(untap.offer.get("ability"))
    production = abilities.get(tap.offer.get("ability"))
    if (
        renewal is None or production is None or not production.mana_ability or not production.tap_source
        or not _default_cost_and_conditions(renewal, {"source_counter_placement_cost"})
        or not _default_cost_and_conditions(production, {"tap_source", "mana_ability", "fixed_mana_outputs"})
        or len(production.fixed_mana_outputs) != 1
    ):
        return None
    renewal_program = engine.semantics.get(renewal.builtin_semantic_key)
    production_program = engine.semantics.get(production.builtin_semantic_key)
    if (
        renewal_program is None or production_program is None
        or {_CATALOG} != {row["handler_id"] for row in renewal_program.handlers}
        or {_CATALOG, _FIXED_MANA} != {row["handler_id"] for row in production_program.handlers}
        or renewal_program.effects != [{"op": "untap", "card": "$source.zone_object"}]
        or production_program.effects
        or any(
            not engine.semantic_program_is_current_trusted(program) or program.event != "activate"
            or program.active_zone != "battlefield" or program.event_condition or program.target_schema
            or program.trigger_limit is not None
            for program in (renewal_program, production_program)
        )
    ):
        return None
    bundle = production.fixed_mana_outputs[0].bundle
    return renewal.source_counter_placement_cost, tuple((color, bundle[color]) for color in MANA_COLORS if bundle.get(color))


def _counter_price_disappears(engine, card, counter_price):
    if counter_price is None:
        return True
    from .rules.activation.counter_costs import source_counter_placement_is_payable

    if not source_counter_placement_is_payable(engine, card.controller, card):
        return False
    request = CounterPlacementRequest(
        "permanent", card.object_id, counter_price.counter_name, 1, card.controller, card.ref,
        effect_generated=False,
    )
    try:
        prepared = prepare_counter_placements(engine, (request,), for_cost=True)
        plan = plan_prepared_counter_placement_commit(engine, prepared)
    except (ReplacementChoiceRequired, CounterPlacementError):
        return False
    return len(plan.rows) == 1 and plan.rows[0].amount == 0


def _closed_board(engine, counters):
    state = engine.state
    if (
        state.step != "main" or state.stack or state.continuous_effects or state.delayed_triggers
        or state.pending_trigger_batches or state.annotations or state.soulbond_pairs
        or engine.semantics.runtime_handler_compatibility_enabled
        or any(current_turn_controller(state, actor) for actor in state.active_seats())
        or engine._static_component_candidate_effects()
    ):
        return False
    for card in state.cards.values():
        if card.zone == "outside":
            continue
        if card.zone == "battlefield" and (
            card.is_token or card.face_down or card.phased_out or card.active_face is not None
            or any(
                key != "last_permanent_activation" or value != [card.logical_object_id, state.turn_sequence]
                for key, value in card.annotations.items()
            )
            or card.attachments or card.attached_to
            or card.permanent_composition is not None or card.shared_type_doors is not None
            or card.temporary_keywords or card.marked_damage or card.deathtouch_damage
        ):
            return False
        for program in engine.semantics.programs_for_oracle(card.oracle_id):
            if program.active_zone not in {card.zone, "all"} or program.event in {
                "resolve", "step.begin", "combat.declaration",
            }:
                continue
            handlers = {row["handler_id"] for row in program.handlers}
            if program.event in {"continuous", "intrinsic_ability"} and not handlers and not program.effects:
                continue
            if not engine.semantic_program_is_current_trusted(program) or program.trigger_limit is not None:
                return False
            if program.event == "activate" and (handlers == {_CATALOG, _FIXED_MANA} or fixed_loop_activation(program)):
                continue
            if (
                counters and program.event == "counter.place" and not program.event_condition and not program.effects
                and not program.target_schema and not program.cost_schema
                and handlers and handlers <= _QUANTITY_REPLACEMENTS
            ):
                continue
            return False
    return True


def _witness_actions(state, seat, source, steps):
    if len(steps) != len(state.active_seats()) + 2:
        return None
    untap, *passes, tap = steps
    if (
        any(step.kind != "priority" for step in steps)
        or any(step.seat != seat or step.offer.get("action") != "activate" or step.offer.get("source") != source.ref
               or step.choices not in ({}, {"pay": "auto"}) for step in (untap, tap))
        or untap.offer.get("mana_ability") or not tap.offer.get("mana_ability")
        or any(step.action_id != "pass" or step.choices for step in passes)
    ):
        return None
    from .shortcut_priority import priority_order_from

    return (untap, tap) if tuple(step.seat for step in passes) == priority_order_from(state, seat) else None


def _apply_mana_record(session, record, holds, *, expected=None):
    state, engine, seat = session.state, session.engine, record.proposer
    source = state.cards.get(record.object_id)
    seats = state.active_seats()
    if (
        record.repeats < 3 or seat not in seats or seat != state.active_player or seat != state.priority_player
        or state.priority_passes or state.pending_decision is None or state.pending_decision.kind != "priority"
        or source is None or source.zone != "battlefield" or not source.tapped or source.controller != seat
        or tuple(actor for actor, _ in record.ballots) != tuple(actor for actor in seats if actor != seat)
    ):
        return False
    actions = _witness_actions(state, seat, source, record.steps)
    if actions is None:
        return False
    untap, tap = actions
    pair = _ability_pair(engine, source, untap, tap)
    if pair is None:
        return False
    price, gain = pair
    if not gain or expected is not None and gain != expected or not _closed_board(engine, price is not None):
        return False
    if not _counter_price_disappears(engine, source, price):
        return False

    def verify(before, after):
        undo = available_mana_undo(after, seat)
        return (
            _mana_cycle_gain(before, after, seat) == gain and undo is not None
            and mana_undo_stack(after.players[seat].stats) == (undo,)
            and undo.source_object_id == source.object_id and undo.ability_id == tap.offer["ability"] and undo.bundle == gain
        )

    def project_middle(before):
        interval = PriorityInterval.between(before, state, stack_refs=1, trigger_batches=0)
        undo = available_mana_undo(state, seat)
        if interval is None or undo is None:
            return False
        extra = record.repeats - 2
        player = state.players[seat]
        for color, amount in gain:
            player.mana_pool[color] += amount * extra
        store_mana_undo_stack(player.stats, (replace(undo, priority_epoch=state.priority_epoch + interval.epochs * extra),))
        return interval.reopen(
            engine, seat, extra, holds, summary=f"Repeated the approved mana loop {extra} times.",
            details={"repeats": extra, "gain_per_repeat": dict(gain)}, changed_players=[seat],
            summary_code="mana.shortcut",
        )

    return apply_observed_priority_projection(
        session, record.steps, holds, project_middle, consented=seats, verify=verify,
        accelerate_passes=True, batch_pass_rounds=True, allow_candidate_growth=True,
        pin_deck_bindings=True,
    )


@_capability_validation_snapshot()
def execute_with_compact_mana_record(session, proposal, holds):
    pattern = proposal.pattern
    if pattern.paid_copy is not None:
        return execute_with_compact_paid_mana_copy_record(session, proposal, holds)
    if not pattern.gain or proposal.repeat_count is None or set(proposal.responses) != set(proposal.opponents):
        return False
    source = next((card for card in session.state.cards.values()
                   if card.ref == pattern.steps[0].offer.get("source")), None)
    if source is None:
        return False
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, source.object_id, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), _RECORD_VERSION,
    )
    return commit_observed_projection(
        session, proposal, record, lambda: _apply_mana_record(session, record, holds, expected=pattern.gain),
    )


@_capability_validation_snapshot()
def submit_recorded_mana_loop(engine, command, principal, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    payload = command.get("payload")
    if isinstance(payload, Mapping) and payload.get("version") == 17:
        return submit_recorded_paid_mana_copy_loop(engine, command, principal, holds)
    record = ObservedLoopRecord.decode(payload)
    pending = engine.state.pending_decision
    if (
        record.version != _RECORD_VERSION or principal != f"pilot:{record.proposer}"
        or command.get("actor") != record.proposer or pending is None or command.get("decision_id") != pending.decision_id
    ):
        raise ValueError("The compact mana command lost its original priority boundary.")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress")
    offset = len(engine.state.events)
    if not _apply_mana_record(session, record, holds):
        raise ValueError("The recorded mana loop no longer matches its closed rules scope.")
    return ActionResult(True, "Replayed consented mana loop", [event.event_id for event in engine.state.events[offset:]])
