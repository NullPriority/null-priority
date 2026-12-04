"""Project identity and stack growth between native sacrifice-token repeats."""

from dataclasses import replace

from .loop_sacrifice_tokens import SacrificeTokenReceipt
from .record_checkpoint import authoritative_state_hash


_FACT_KINDS = {
    "permanent_died", "creature_died", "permanent_arrived_graveyard", "permanent_left", "permanent_sacrificed",
    "crime_committed", "permanent_entered", "artifact_subtype_sacrificed",
}
_STACK_CONTEXT_KEYS = {
    "cost_mana_value_plus_one", "cost_object_snapshots", "cost_objects", "source_logical_object_id",
    "target_groups", "target_schema_override", "target_snapshots", "targeting_source_characteristics",
    "targets_chosen_at_creation", "targets_revalidated",
}


def project_sacrifice_token_repeats(session, before, witness: SacrificeTokenReceipt, extra: int, holds):
    host, state = session.engine, session.state
    seat = witness.plan.seat
    if extra < 1 or before.turn_history is None or state.turn_history is None:
        return None
    by_ref = {card.ref: card for card in state.cards.values()}
    retired, treasure, creature = (by_ref.get(ref) for ref in (witness.spent, witness.treasure, witness.replacement))
    if any(card is None for card in (retired, treasure, creature)):
        return None
    original = before.cards.get(retired.object_id)
    if original is None or original.zone_change_counter != 0 or creature.zone_change_counter != 0:
        return None
    retired_mana = by_ref.get(witness.spent_treasure)
    original_mana = before.cards.get(retired_mana.object_id) if retired_mana is not None else None
    if witness.plan.auto_mana and (original_mana is None or original_mana.zone_change_counter != 0):
        return None
    counters = state.ref_counters
    deltas = {key: value - before.ref_counters.get(key, 0) for key, value in counters.items()}
    changed = {key for key, delta in deltas.items() if delta}
    event_step = state.event_sequence - before.event_sequence
    epoch_step = state.priority_epoch - before.priority_epoch
    revision_step = state.revision - before.revision
    timestamp_step = state.timestamp_sequence - before.timestamp_sequence
    if (not before.ref_counters.keys() <= counters.keys() or any(value < 0 for value in deltas.values())
            or changed - {"S", "T", "TB", "decision", "yield_change:stack", "yield_change:public"}
            or (deltas.get("S"), deltas.get("T"), deltas.get("TB"), timestamp_step) != (2, 2, 1, 3)
            or min(event_step, epoch_step, revision_step, deltas.get("decision", 0)) < 1):
        return None
    queued = state.stack[-1]
    for card, ref in ((treasure, f"T{counters['T'] - 1}"), (creature, f"T{counters['T']}")):
        if (card.ref != ref or card.object_id != host._stable_runtime_id("token-object", ref)
                or card.oracle_id != f"custom-token:{host._stable_runtime_id('token-oracle', ref)}"):
            return None
    if (queued.ref != f"S{counters['S'] - 1}" or queued.stack_id != host._stable_runtime_id("stack", queued.ref)
            or queued.ref != witness.added_stack or set(queued.context) != _STACK_CONTEXT_KEYS
            or queued.context["cost_objects"] != [original.ref]):
        return None
    snapshots = queued.context["cost_object_snapshots"]
    if (len(snapshots) != 1 or snapshots[0].get("ref") != original.ref
            or snapshots[0].get("object_id") != original.object_id or snapshots[0].get("zone_change_counter") != 1):
        return None
    facts = state.turn_history.events[len(before.turn_history.events):]
    treasure_incarnation = f"{treasure.object_id}@0"
    origins = {original.logical_object_id, treasure_incarnation, creature.logical_object_id}
    if original_mana is not None:
        origins.add(original_mana.logical_object_id)
    if not facts or any(
        fact.kind not in _FACT_KINDS or fact.actor != seat or fact.target_object_incarnation is not None
        or (fact.kind == "crime_committed" and fact.target != queued.stack_id)
        or (fact.kind != "crime_committed" and fact.object_incarnation not in origins)
        for fact in facts
    ):
        return None

    def clone_token(example, ref, offset):
        return replace(example, ref=ref, object_id=host._stable_runtime_id("token-object", ref),
                       oracle_id=f"custom-token:{host._stable_runtime_id('token-oracle', ref)}",
                       acquired_control_timestamp=example.acquired_control_timestamp + offset,
                       zone_timestamp=example.zone_timestamp + offset)

    player = state.players[seat]
    squirrel = creature
    live_treasure = treasure if original_mana is not None else None
    created_refs = []
    current = witness

    def retire_token(card, timestamp):
        state.cards[card.object_id] = replace(
            card, zone="outside", zone_change_counter=1, has_left_battlefield=True, zone_timestamp=timestamp,
            annotations={key: value for key, value in card.annotations.items() if key != "token_copy_value_version"},
        )
        player.zones["battlefield"].remove(card.object_id)

    for index in range(1, extra + 1):
        offset = index * timestamp_step
        if live_treasure is not None:
            retire_token(live_treasure, retired_mana.zone_timestamp + offset)
        retire_token(squirrel, retired.zone_timestamp + offset)
        ref = f"S{counters['S'] + index * 2 - 1}"
        stack_id = host._stable_runtime_id("stack", ref)
        context = {**queued.context, "cost_objects": [squirrel.ref],
                   "cost_object_snapshots": [{**snapshots[0], "ref": squirrel.ref, "object_id": squirrel.object_id}]}
        state.stack.append(replace(queued, ref=ref, stack_id=stack_id, context=context))
        renewed_mana = clone_token(treasure, f"T{counters['T'] + index * 2 - 1}", offset)
        new_squirrel = clone_token(creature, f"T{counters['T'] + index * 2}", offset)
        state.cards[renewed_mana.object_id] = renewed_mana
        state.cards[new_squirrel.object_id] = new_squirrel
        if live_treasure is not None:
            player.zones["battlefield"].append(renewed_mana.object_id)
        player.zones["battlefield"].append(new_squirrel.object_id)
        incarnation_map = {original.logical_object_id: squirrel.logical_object_id,
                           treasure_incarnation: f"{renewed_mana.object_id}@0",
                           creature.logical_object_id: new_squirrel.logical_object_id}
        if live_treasure is not None:
            incarnation_map[original_mana.logical_object_id] = live_treasure.logical_object_id
        for fact in facts:
            if fact.kind == "crime_committed":
                state.turn_history.events.append(replace(fact, target=stack_id))
            else:
                state.turn_history.events.append(replace(fact, object_incarnation=incarnation_map[fact.object_incarnation]))
        created_refs.extend((renewed_mana.ref, new_squirrel.ref))
        current = SacrificeTokenReceipt(witness.plan, squirrel.ref, new_squirrel.ref, renewed_mana.ref, ref,
                                         live_treasure.ref if live_treasure is not None else None)
        if live_treasure is not None:
            live_treasure = renewed_mana
        squirrel = new_squirrel

    player.stats["tokens_created_by_turn"][str(state.turn_sequence)] += 2 * extra
    state.timestamp_sequence += timestamp_step * extra
    state.ref_counters = {key: value + deltas[key] * extra for key, value in counters.items()}
    state.ref_counters["decision"] -= 1
    state.priority_epoch += epoch_step * extra - 1
    state.revision += revision_step * extra
    state.event_sequence += event_step * extra - 1
    host.permissions.invalidate_current()
    state.pending_decision = None
    settled = authoritative_state_hash(state)
    if host._stabilize() or authoritative_state_hash(state) != settled:
        return None
    host._log(seat, "loop.sacrifice_tokens", f"Queued {extra} approved sacrifice abilities.",
              {"repeats": extra, "target": witness.plan.target, "created_tokens": created_refs},
              changed_players=[seat])
    priority = host.turn_priority
    previous_holds = priority.window_holds
    priority.window_holds = holds
    try:
        priority.grant_stabilized_priority(seat)
        host.pump()
    finally:
        priority.window_holds = previous_holds
    return current if state.priority_player == seat and state.pending_decision is not None else None
