"""Compact a closed public damage cycle that leaves a fixed ability on the stack."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, replace
from typing import Mapping

from .damage import damage_proposal, prepare_damage_batch
from .loop_damage_event_closure import require_unmodified_noncombat_player_damage
from .loop_damage_result_closure import certify_unit_life_loss_range, potential_life_result_effects
from .loop_deferred_damage import deferred_damage_outcome
from .loop_grant_closure import certify_loop_undying_grant
from .loop_observed_record import ObservedLoopRecord, apply_observed_projection, commit_observed_projection
from .loop_observer_closure import certify_loop_observers
from .loop_priority_interval import PriorityInterval
from .loop_sba_closure import certify_loop_state_based_actions
from .loop_shortcut import _CYCLE_JOURNAL_FIELDS, _replay_observed_priority_cycle
from .loop_zone_closure import certify_loop_zone_cycle
from .rules.evidence import _capability_validation_snapshot


VERSION = 27


@dataclass(frozen=True, slots=True)
class _DamageScope:
    target: str
    repetitions: int
    nonlethal_repetitions: int
    damage: object
    undying: object


def _trusted_activation(engine, card, step, effects):
    ability = next((ability for ability in engine._activated_abilities(card)
                    if ability.ability_id == step.offer.get("ability")), None)
    program = engine.semantics.get(ability.builtin_semantic_key) if ability is not None else None
    return (program is not None and program.event == "activate" and program.active_zone == "battlefield"
            and not program.event_condition and not program.trigger_limit and program.effects == effects
            and {row["handler_id"] for row in program.handlers} == {"activation.catalog.pinned.v1"}
            and engine.semantic_program_is_current_trusted(program))


def _certify_scope(engine, record):
    state = engine.state
    if (state.stack and not all(item.kind == "activated_ability" for item in state.stack)
            or state.annotations or state.delayed_triggers or state.soulbond_pairs or state.priority_passes):
        return None
    steps = [step for step in record.steps if step.offer.get("action") == "activate"]
    if len(steps) != 2 or any(step.seat != record.proposer for step in steps):
        return None
    ping, sacrifice = steps
    sources = {card.ref: card for card in state.cards.values() if card.zone == "battlefield"}
    moving = sources.get(ping.offer.get("source"))
    outlet = sources.get(sacrifice.offer.get("source"))
    target = record.object_id
    if (moving is None or outlet is None or moving.object_id == outlet.object_id or outlet.face_down or outlet.phased_out
            or record.proposer != moving.controller or record.proposer != outlet.controller
            or target == record.proposer or target not in state.active_seats()
            or record.repeats >= state.players[target].life
            or set(sacrifice.choices) != {"cost_cards"} or sacrifice.choices["cost_cards"] != [moving.ref]
            or set(ping.choices) != {"targets"} or not isinstance(ping.choices["targets"], Mapping)
            or len(ping.choices["targets"]) != 1
            or next(iter(ping.choices["targets"].values())) != [target]):
        return None
    if not _trusted_activation(engine, moving, ping, [
        {"op": "damage", "source": "$source", "target": "$target.0", "amount": 1},
    ]) or not _trusted_activation(engine, outlet, sacrifice, [
        {"op": "scry", "player": "$controller", "count": 1},
    ]):
        return None
    grant = certify_loop_undying_grant(engine, moving)
    certify_loop_zone_cycle(engine, moving, grant)
    require_unmodified_noncombat_player_damage(engine, target)
    proposal = damage_proposal(
        engine, proposal_id=f"deferred:{state.revision}:{state.event_sequence}", actor=record.proposer,
        source_ref=moving.ref, target=target, amount=1, combat=False, reason="Approved repeat",
    )
    damage = prepare_damage_batch(engine, (proposal,))
    certify_unit_life_loss_range(damage, target=target, life_before=state.players[target].life,
                                 repetitions=record.repeats, additional_effects=potential_life_result_effects(engine, target))
    scope = _DamageScope(target, record.repeats, record.repeats, damage, grant)
    certify_loop_observers(engine, scope, moving, outlet)
    certify_loop_state_based_actions(engine, scope, moving, outlet, grow_feeder=False)
    return moving.object_id, outlet.object_id


def _project_middle(session, before, record, moving_id, outlet_id, holds):
    state, engine = session.state, session.engine
    interval = PriorityInterval.between(before, state, stack_refs=3, trigger_batches=1)
    if interval is None or len(state.stack) != len(before.stack) + 1 or before.turn_history is None or state.turn_history is None:
        return False
    pending = state.stack[-1]
    base_stack = before.ref_counters.get("S", 0)
    if pending.source_object_id != outlet_id or pending.ref != f"S{base_stack + 2}":
        return False
    context = pending.context
    snapshots = context.get("cost_object_snapshots")
    moving = state.cards[moving_id]
    departed = moving.zone_change_counter - 1
    if (not isinstance(snapshots, (list, tuple)) or len(snapshots) != 1
            or snapshots[0].get("object_id") != moving_id or snapshots[0].get("zone_change_counter") != departed
            or set(context) - {"source_logical_object_id", "targeting_source_characteristics", "target_groups",
                "target_snapshots", "targets_revalidated", "targets_chosen_at_creation", "cost_objects",
                "cost_object_snapshots", "cost_mana_value_plus_one"}):
        return False

    facts = state.turn_history.events[len(before.turn_history.events):]
    original_ping_id = engine._stable_runtime_id("stack", f"S{base_stack + 1}")
    identities = {f"{moving_id}@{value}": value for value in (departed - 1, departed, departed + 1)}
    if not facts or any(
        fact.target_object_incarnation is not None
        or (fact.object_incarnation is not None and fact.object_incarnation not in identities)
        or (fact.target is not None and fact.target not in {record.object_id, original_ping_id})
        for fact in facts
    ):
        return False

    extra = record.repeats - 2
    for index in range(1, extra + 1):
        new_ref = f"S{base_stack + 2 + 3 * index}"
        rebased = deepcopy(context)
        rebased["cost_object_snapshots"] = [{**snapshots[0], "zone_change_counter": departed + 2 * index}]
        state.stack.append(replace(pending, ref=new_ref, stack_id=engine._stable_runtime_id("stack", new_ref),
                                   context=rebased))
        new_ping = engine._stable_runtime_id("stack", f"S{base_stack + 1 + 3 * index}")
        for fact in facts:
            origin = fact.object_incarnation
            state.turn_history.events.append(replace(
                fact, object_incarnation=None if origin is None else f"{moving_id}@{identities[origin] + 2 * index}",
                target=new_ping if fact.target == original_ping_id else fact.target,
            ))
    moving.zone_change_counter += 2 * extra
    state.timestamp_sequence += 2 * extra
    moving.zone_timestamp = moving.acquired_control_timestamp = state.timestamp_sequence
    state.players[record.object_id].life -= extra
    return interval.reopen(
        engine, record.proposer, extra, holds,
        summary=f"Repeated the approved damage sequence {extra} times, leaving the abilities on the stack.",
        details={"repeats": extra, "damage_per_repeat": 1, "deferred_abilities_per_repeat": 1, "target": record.object_id},
        changed_players=[record.object_id], changed_objects=[moving_id], summary_code="loop.damage.deferred",
    )


@_capability_validation_snapshot()
def _apply_record(session, record, holds, *, expected=None):
    state = session.state
    if (record.repeats < 3 or state.pending_decision is None or state.pending_decision.kind != "priority"
            or state.priority_player != record.proposer
            or tuple(seat for seat, _ in record.ballots) != tuple(seat for seat in state.active_seats() if seat != record.proposer)
            or any(hold.preserve_empty or hold.steps for hold in holds.values())):
        return False
    try:
        scope = _certify_scope(session.engine, record)
    except ValueError:
        return False
    if scope is None:
        return False
    observed = expected

    def verify(before, after):
        nonlocal observed
        result = deferred_damage_outcome(before, after, record.proposer, record.object_id, _CYCLE_JOURNAL_FIELDS)
        if result is None or result.amount != 1 or len(result.pending) != 1 or (observed is not None and observed != result):
            return False
        observed = result
        return True

    def native():
        return _replay_observed_priority_cycle(
            session, record.steps, holds, consented=frozenset(state.active_seats()), verify=verify,
            allow_candidate_growth=True, batch_pass_rounds=True, batch_announcements=False,
        )

    return apply_observed_projection(
        session, native, lambda before: _project_middle(session, before, record, *scope, holds),
        pin_deck_bindings=True,
    )


def execute_deferred_damage_record(session, proposal, holds):
    pattern = proposal.pattern
    if not proposal.responses or proposal.repeat_count is None or proposal.hold_steps:
        return False
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, pattern.target, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), VERSION,
    )
    return commit_observed_projection(session, proposal, record,
                                      lambda: _apply_record(session, record, holds, expected=pattern.outcome))


def submit_deferred_damage_record(engine, command: Mapping, principal, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = ObservedLoopRecord.decode(command.get("payload"))
    pending = engine.state.pending_decision
    if (record.version != VERSION or principal != f"pilot:{record.proposer}"
            or command.get("actor") != record.proposer or pending is None or command.get("decision_id") != pending.decision_id):
        raise ValueError("The deferred damage record lost its priority boundary.")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress")
    before = engine.state.event_sequence
    if not _apply_record(session, record, holds):
        raise ValueError("The deferred damage record no longer matches its rules scope.")
    return ActionResult(True, "Replayed consented damage with abilities left on the stack",
                        list(range(before + 1, engine.state.event_sequence + 1)))
