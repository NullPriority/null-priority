"""Compact a closed public damage cycle that leaves a fixed ability on the stack."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, replace
from typing import Mapping

from .abilities import ActivatedAbility, CostChoice
from .card_programs.binding import deck_component_binding_snapshot
from .characteristic_read_frames import characteristic_read_frame, pinned_engine_program_reads
from .damage import damage_proposal, prepare_damage_batch
from .loop_damage_event_closure import require_unmodified_noncombat_player_damage
from .loop_damage_result_closure import certify_unit_life_loss_range, potential_life_result_effects
from .loop_deferred_damage import deferred_damage_outcome
from .loop_grant_closure import certify_loop_undying_grant
from .loop_observed_record import ObservedLoopRecord, apply_observed_priority_projection, commit_observed_projection
from .loop_observer_closure import certify_loop_observers
from .loop_priority_interval import PriorityInterval
from .loop_sba_closure import certify_loop_state_based_actions
from .loop_shortcut import _CYCLE_JOURNAL_FIELDS
from .loop_zone_closure import certify_loop_zone_cycle
from .object_predicate import ObjectQuerySpec
from .replacement.immutable import FrozenMap
from .rules.activation_counter_cost import SourceCounterRemovalCost
from .rules.evidence import _capability_validation_snapshot
from .shortcut_priority import priority_order_from


RESOLVED_VERSION = 27
QUEUED_VERSION = 28
CLOSED_STACK_PREFIX_VERSION = 29
FIXED_QUEUE_VERSION = 30
CLOSED_FIXED_QUEUE_VERSION = 31
_FIXED_VERSIONS = frozenset({FIXED_QUEUE_VERSION, CLOSED_FIXED_QUEUE_VERSION})
_QUEUED_VERSIONS = frozenset({QUEUED_VERSION, CLOSED_STACK_PREFIX_VERSION, *_FIXED_VERSIONS})
_CREATURE_SACRIFICE = CostChoice("sacrifice_one", predicate=FrozenMap(ObjectQuerySpec(
    zones=("battlefield",), controller="$actor", types_any=("creature",), known_to_actor=True,
).to_dict()))


@dataclass(frozen=True, slots=True)
class _DamageScope:
    target: str
    repetitions: int
    nonlethal_repetitions: int
    damage: object | None
    undying: object
    queued_activations: int = 1


def _trusted_activation(engine, card, step, effects, *, fixed_cost=None):
    ability = next((ability for ability in engine._activated_abilities(card)
                    if ability.ability_id == step.offer.get("ability")), None)
    program = engine.semantics.get(ability.builtin_semantic_key) if ability is not None else None
    return (program is not None and program.event == "activate" and program.active_zone == "battlefield"
            and not program.event_condition and not program.trigger_limit and program.effects == effects
            and {row["handler_id"] for row in program.handlers} == {"activation.catalog.pinned.v1"}
            and engine.semantic_program_is_current_trusted(program)
            and (fixed_cost is None or _matches_fixed_price(ability, fixed_cost)))


def _matches_fixed_price(ability, price):
    """Prove that the stock activation has no other costs, conditions or limits."""
    expected = ActivatedAbility(
        ability.ability_id, ability.line_index, ability.oracle_line, ability.cost_text, ability.effect_text,
        ("battlefield",), {}, builtin_semantic_key=ability.builtin_semantic_key, target_schema=ability.target_schema,
        source_counter_removal_cost=price if isinstance(price, SourceCounterRemovalCost) else None,
        choices=(price,) if isinstance(price, CostChoice) else (),
    )
    return expected == ability


def _queue_activations(steps):
    return tuple(step for step in steps if step.offer.get("action") == "activate")


def _queue_width(record):
    if record.version in _FIXED_VERSIONS:
        return len(_queue_activations(record.steps)) - 1
    return int(record.version in _QUEUED_VERSIONS)


def _waiting_effects_stay_outside_repeat(state, moving):
    from .earthbend_model import EARTHBEND_DEPARTURE

    for trigger in state.delayed_triggers:
        if not trigger.active or trigger.event_kind == "step.begin":
            continue
        identity = trigger.condition.get("land_identity")
        if (trigger.event_kind != EARTHBEND_DEPARTURE or set(trigger.condition) != {"land_identity"}
                or type(identity) is not str or "@" not in identity
                or identity.rsplit("@", 1)[0] == moving.object_id):
            return False
    return True


def _closed_announcement_order(state, record, activations):
    """Only the declared payments and one complete pass round may be elided."""
    if record.steps[:len(activations)] != activations:
        return False
    passes = record.steps[len(activations):]
    return (
        all(step.kind == "priority" and step.action_id == "pass" and not step.choices for step in passes)
        and tuple(seat for step in passes for seat in (step.seat, *step.automatic_passes_after))
        == priority_order_from(state, record.proposer)
    )


def _certify_scope(engine, record):
    state = engine.state
    direct = record.version == CLOSED_FIXED_QUEUE_VERSION
    fixed_queue = record.version in _FIXED_VERSIONS
    closed_prefix = fixed_queue or record.version == CLOSED_STACK_PREFIX_VERSION
    kinds = {"activated_ability", "triggered_ability"} if closed_prefix else {"activated_ability"}
    if (any(item.kind not in kinds for item in state.stack)
            or state.annotations or (state.delayed_triggers and not fixed_queue)
            or state.soulbond_pairs or state.priority_passes):
        return None
    steps = _queue_activations(record.steps)
    allowed_widths = range(2, 6) if fixed_queue else (2,)
    if len(steps) not in allowed_widths or any(step.seat != record.proposer for step in steps):
        return None
    if direct and not _closed_announcement_order(state, record, steps):
        return None
    ping, *additional_pings, sacrifice = steps
    if any((step.action_id, step.choices) != (ping.action_id, ping.choices) for step in additional_pings):
        return None
    sources = {card.ref: card for card in state.cards.values() if card.zone == "battlefield"}
    moving = sources.get(ping.offer.get("source"))
    outlet = sources.get(sacrifice.offer.get("source"))
    target = record.object_id
    resolves_damage = record.version == RESOLVED_VERSION
    if (moving is None or outlet is None or moving.object_id == outlet.object_id or outlet.face_down or outlet.phased_out
            or record.proposer != moving.controller or record.proposer != outlet.controller
            or target == record.proposer or target not in state.active_seats()
            or (fixed_queue and not _waiting_effects_stay_outside_repeat(state, moving))
            or (resolves_damage and record.repeats >= state.players[target].life)
            or set(sacrifice.choices) != {"cost_cards"} or sacrifice.choices["cost_cards"] != [moving.ref]
            or set(ping.choices) != {"targets"} or not isinstance(ping.choices["targets"], Mapping)
            or len(ping.choices["targets"]) != 1
            or next(iter(ping.choices["targets"].values())) != [target]):
        return None
    if not _trusted_activation(engine, moving, ping, [
        {"op": "damage", "source": "$source", "target": "$target.0", "amount": 1},
    ], fixed_cost=SourceCounterRemovalCost("+1/+1", 1) if direct else None):
        return None
    outlet_effects = ([{"op": "scry", "player": "$controller", "count": 1}],)
    if closed_prefix:
        outlet_effects += ([{
            "op": "place_counters", "card": "$source.zone_object",
            "counter": "+1/+1", "amount": 1, "source": "$source",
        }],)
    if not any(_trusted_activation(
        engine, outlet, sacrifice, effects, fixed_cost=_CREATURE_SACRIFICE if direct else None,
    ) for effects in outlet_effects):
        return None
    count = _queue_width(record) if fixed_queue else 1
    grant = certify_loop_undying_grant(engine, moving, counters=count, fixed_statistics=fixed_queue)
    certify_loop_zone_cycle(engine, moving, grant, return_counters=count)
    damage = None
    if resolves_damage:
        require_unmodified_noncombat_player_damage(engine, target)
        proposal = damage_proposal(
            engine, proposal_id=f"deferred:{state.revision}:{state.event_sequence}", actor=record.proposer,
            source_ref=moving.ref, target=target, amount=1, combat=False, reason="Approved repeat",
        )
        damage = prepare_damage_batch(engine, (proposal,))
        certify_unit_life_loss_range(damage, target=target, life_before=state.players[target].life,
                                     repetitions=record.repeats, additional_effects=potential_life_result_effects(engine, target))
    scope = _DamageScope(target, record.repeats, record.repeats if resolves_damage else 0, damage, grant, count)
    certify_loop_observers(engine, scope, moving, outlet, resolves_damage=resolves_damage)
    certify_loop_state_based_actions(engine, scope, moving, outlet, grow_feeder=False)
    return moving.object_id, outlet.object_id


def _ping_template(item, before, record, moving_id, stack_ref):
    old = before.cards[moving_id].logical_object_id
    if (item.ref != stack_ref or item.source_object_id != moving_id
            or item.targets != [record.object_id] or item.context.get("source_logical_object_id") != old):
        return None
    context = item.context
    allowed = {"source_logical_object_id", "source_damage_snapshot", "targeting_source_characteristics",
               "target_groups", "target_snapshots", "target_schema_override", "targets_revalidated",
               "targets_chosen_at_creation", "cost_objects", "cost_object_snapshots", "cost_mana_value_plus_one"}
    if set(context) - allowed or context.get("cost_objects") or context.get("cost_object_snapshots"):
        return None
    for field in ("targeting_source_characteristics", "source_damage_snapshot"):
        snapshot = context.get(field)
        if snapshot is not None and (snapshot.get("object_id") != moving_id or snapshot.get("logical_object_id") != old):
            return None
    return item


def _append_queued_ping(engine, item, ref, incarnation):
    context = deepcopy(item.context)
    context["source_logical_object_id"] = incarnation
    for field in ("targeting_source_characteristics", "source_damage_snapshot"):
        if field in context:
            context[field]["logical_object_id"] = incarnation
    engine.state.stack.append(replace(item, ref=ref, stack_id=engine._stable_runtime_id("stack", ref),
                                      context=context))


def _project_middle(session, before, record, moving_id, outlet_id, holds):
    state, engine = session.state, session.engine
    ping_count = _queue_width(record)
    stack_refs = ping_count + 2 if ping_count else 3
    interval = PriorityInterval.between(before, state, stack_refs=stack_refs, trigger_batches=1)
    deferred_count = ping_count + 1
    if (interval is None or len(state.stack) != len(before.stack) + deferred_count
            or before.turn_history is None or state.turn_history is None):
        return False
    pending = state.stack[-1]
    base_stack = before.ref_counters.get("S", 0)
    queued_pings = tuple(
        _ping_template(item, before, record, moving_id, f"S{base_stack + index}")
        for index, item in enumerate(state.stack[len(before.stack):-1], start=1)
    )
    if any(item is None for item in queued_pings):
        return False
    if pending.source_object_id != outlet_id or pending.ref != f"S{base_stack + stack_refs - 1}":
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
    if record.version == CLOSED_FIXED_QUEUE_VERSION and (
        replace(state.turn_history, events=[]) != replace(before.turn_history, events=[])
        or state.turn_history.events[:len(before.turn_history.events)] != before.turn_history.events
    ):
        return False
    ping_ids = {
        engine._stable_runtime_id("stack", f"S{base_stack + index}"): index
        for index in range(1, max(1, ping_count) + 1)
    }
    identities = {f"{moving_id}@{value}": value for value in (departed - 1, departed, departed + 1)}
    if not facts or any(
        fact.target_object_incarnation is not None
        or (fact.object_incarnation is not None and fact.object_incarnation not in identities)
        or (fact.target is not None and fact.target not in {record.object_id, *ping_ids})
        for fact in facts
    ):
        return False

    extra = record.repeats - (1 if record.version == CLOSED_FIXED_QUEUE_VERSION else 2)
    for index in range(1, extra + 1):
        ref_base = base_stack + stack_refs * index
        new_ref = f"S{ref_base + stack_refs - 1}"
        rebased = deepcopy(context)
        rebased["cost_object_snapshots"] = [{**snapshots[0], "zone_change_counter": departed + 2 * index}]
        for offset, item in enumerate(queued_pings, start=1):
            _append_queued_ping(engine, item, f"S{ref_base + offset}", f"{moving_id}@{departed - 1 + 2 * index}")
        state.stack.append(replace(pending, ref=new_ref, stack_id=engine._stable_runtime_id("stack", new_ref),
                                   context=rebased))
        new_targets = {original: engine._stable_runtime_id("stack", f"S{ref_base + offset}")
                       for original, offset in ping_ids.items()}
        for fact in facts:
            origin = fact.object_incarnation
            state.turn_history.events.append(replace(
                fact, object_incarnation=None if origin is None else f"{moving_id}@{identities[origin] + 2 * index}",
                target=new_targets.get(fact.target, fact.target),
            ))
    counter_ts_v2 = getattr(state, "keyword_counter_timestamp_version", None) == 2
    ts_step = 3 if counter_ts_v2 else 2
    moving.zone_change_counter += 2 * extra
    state.timestamp_sequence += ts_step * extra
    moving.zone_timestamp = moving.acquired_control_timestamp = state.timestamp_sequence - int(counter_ts_v2)
    if counter_ts_v2 and moving.keyword_counter_timestamps:
        moving.keyword_counter_timestamps = {
            name: state.timestamp_sequence for name in moving.keyword_counter_timestamps
        }
    if not ping_count:
        state.players[record.object_id].life -= extra
    return interval.reopen(
        engine, record.proposer, extra, holds,
        summary=f"Repeated the approved damage sequence {extra} times, leaving the abilities on the stack.",
        details={"repeats": extra, "damage_per_repeat": int(not ping_count),
                 "deferred_abilities_per_repeat": deferred_count, "target": record.object_id,
                 **({"queued_damage_per_repeat": ping_count} if ping_count else {})},
        changed_players=[record.object_id], changed_objects=[moving_id], summary_code="loop.damage.deferred",
    )


@_capability_validation_snapshot()
def _apply_record(session, record, holds, *, expected=None, prepared_witness=None):
    with pinned_engine_program_reads(session.engine), deck_component_binding_snapshot():
        return _apply_pinned_record(session, record, holds, expected=expected, prepared_witness=prepared_witness)


def _apply_pinned_record(session, record, holds, *, expected, prepared_witness):
    state = session.state
    if (record.repeats < 3 or state.pending_decision is None or state.pending_decision.kind != "priority"
            or state.priority_player != record.proposer
            or tuple(seat for seat, _ in record.ballots) != tuple(seat for seat in state.active_seats() if seat != record.proposer)
            or any(hold.preserve_empty or hold.steps for hold in holds.values())):
        return False
    try:
        with characteristic_read_frame(session.engine):
            scope = _certify_scope(session.engine, record)
    except ValueError:
        return False
    if scope is None:
        return False
    observed = expected

    def verify(before, after):
        nonlocal observed
        queued = record.version in _QUEUED_VERSIONS
        result = deferred_damage_outcome(
            before, after, record.proposer, record.object_id, _CYCLE_JOURNAL_FIELDS,
            engine=session.engine if queued else None,
        )
        width = _queue_width(record)
        if (result is None or result.amount != int(not queued) or result.queued_amount != width
                or len(result.pending) != width + 1 or (observed is not None and observed != result)):
            return False
        observed = result
        return True

    return apply_observed_priority_projection(
        session, record.steps, holds, lambda before: _project_middle(session, before, record, *scope, holds),
        consented=lambda: state.active_seats(), verify=verify, allow_candidate_growth=True,
        batch_pass_rounds=True, batch_announcements=False,
        approved_interval=record.version in _FIXED_VERSIONS,
        prepared_witness=prepared_witness if record.version in _FIXED_VERSIONS else None,
        close_on_projection=record.version == CLOSED_FIXED_QUEUE_VERSION,
    )


def execute_deferred_damage_record(session, proposal, holds):
    pattern = proposal.pattern
    if not proposal.responses or proposal.repeat_count is None or proposal.hold_steps:
        return False
    version = RESOLVED_VERSION
    if pattern.outcome and pattern.outcome.queued_amount:
        version = QUEUED_VERSION
        if proposal.interval_requested and proposal.interval_voters == set(proposal.opponents):
            version = CLOSED_FIXED_QUEUE_VERSION if pattern.outcome.queued_amount > 1 else CLOSED_STACK_PREFIX_VERSION
    record = ObservedLoopRecord(
        proposal.id, pattern.proposer, pattern.target, pattern.steps, proposal.repeat_count,
        tuple((seat, proposal.responses[seat]) for seat in proposal.opponents), version,
    )
    def apply(current):
        return commit_observed_projection(session, proposal, current,
                                          lambda: _apply_record(session, current, holds, expected=pattern.outcome,
                                                                prepared_witness=pattern.prepared_witness))

    return apply(record) or (version == CLOSED_FIXED_QUEUE_VERSION and apply(replace(record, version=FIXED_QUEUE_VERSION)))


def submit_deferred_damage_record(engine, command: Mapping, principal, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = ObservedLoopRecord.decode(command.get("payload"))
    pending = engine.state.pending_decision
    if (record.version not in {RESOLVED_VERSION, *_QUEUED_VERSIONS} or principal != f"pilot:{record.proposer}"
            or command.get("actor") != record.proposer or pending is None or command.get("decision_id") != pending.decision_id):
        raise ValueError("The deferred damage record lost its priority boundary.")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress")
    before = engine.state.event_sequence
    if not _apply_record(session, record, holds):
        raise ValueError("The deferred damage record no longer matches its rules scope.")
    return ActionResult(True, "Replayed consented damage with abilities left on the stack",
                        list(range(before + 1, engine.state.event_sequence + 1)))
