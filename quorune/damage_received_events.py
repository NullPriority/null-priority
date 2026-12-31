"""Normalize committed recipient totals without changing dealer packets."""
from .received_damage_model import (
    ReceivedDamageOccurrence, RECEIVED_DAMAGE_EVENT, RECEIVED_COMBAT_DAMAGE_EVENT,
)


def received_damage_occurrences(events, *, event_id: str):
    groups = {}
    for event in events:
        if type(event.dealt_amount) is not int or event.dealt_amount < 0:
            raise ValueError('Only exact committed damage may create receiving occurrences')
        if not event.dealt_amount:
            continue
        if type(event.combat) is not bool:
            raise ValueError('Received combat facts must be boolean')
        key = (event.target_kind, event.target, event.target_object_id, event.target_logical_object_id)
        facts = (event.target_controller, tuple(sorted(set(event.target_types))), tuple(sorted(set(event.target_subtypes))))
        if key not in groups:
            groups[key] = [facts, 0, 0]
        row = groups[key]
        if row[0] != facts:
            raise ValueError('A recipient incarnation has inconsistent simultaneous facts')
        row[1] += event.dealt_amount
        row[2] += event.dealt_amount if event.combat else 0
    return tuple(
        ReceivedDamageOccurrence(
            event_id=event_id, target=key[1], target_kind=key[0],
            target_object_id=key[2], target_logical_object_id=key[3],
            target_controller=groups[key][0][0], target_types=groups[key][0][1],
            target_subtypes=groups[key][0][2], amount=groups[key][1], combat_amount=groups[key][2],
        )
        for key in sorted(groups, key=lambda key: tuple(value or '' for value in key))
    )


def _previously_damaged_permanents(host):
    """Read the journal before CR 120.4b discovery records this simultaneous batch."""
    from .rules.received_damage_events import first_received_damage_condition
    from .replacement.immutable import thaw_value

    lookup = getattr(getattr(host, "semantics", None), "programs_for_event", None)
    if not callable(lookup) or not any(
        thaw_value(program.event_condition) == first_received_damage_condition()
        for program in lookup(RECEIVED_DAMAGE_EVENT)
    ):
        return None
    state = host.state
    history = state.turn_history
    if history is None or history.schema_version != 1 or history.turn_sequence != state.turn_sequence:
        raise ValueError("First damage requires the current turn's committed history")
    return frozenset(
        event.target_object_incarnation for event in history.events
        if event.kind == "permanent_damaged" and event.amount > 0
    )


def dispatch_received_damage_events(host, result, *, sources, source_zones, trigger_batch):
    from .trigger_processing import collect_controlled_combat_token_triggers

    collect_controlled_combat_token_triggers(host, result.events, trigger_batch)
    from .semantic_runtime.combat_triggers_01_runtime import collect_favor_damage_triggers
    collect_favor_damage_triggers(host, result.events, trigger_batch)
    from .trigger_processing import collect_received_damage_watch_items

    # CR 120.10 uses all finalized hits against this incarnation. Neither a
    # combat subset nor a later read of the damaged card has the right facts.
    excess = {(row.object_id, row.logical_object_id): row.amount for row in result.excess}
    from .rules.received_damage_events import FIRST_DAMAGE_FIELD

    previous = _previously_damaged_permanents(host)
    for occurrence in received_damage_occurrences(result.events, event_id=result.event_batch_id):
        context = occurrence.semantic_context()
        if previous is not None and occurrence.target_kind == "permanent":
            context[FIRST_DAMAGE_FIELD] = occurrence.target_logical_object_id not in previous
        amount = excess.get((occurrence.target_object_id, occurrence.target_logical_object_id))
        if amount:
            context["excess_amount"] = amount
        host._dispatch_semantic_event(
            RECEIVED_DAMAGE_EVENT, context, sources=sources,
            source_zones=source_zones, trigger_batch=trigger_batch,
        )
        if host._semantic_pause_annotation() is not None:
            return
        trigger_batch.extend(collect_received_damage_watch_items(host, context))
        if occurrence.combat_amount:
            host._dispatch_semantic_event(
                RECEIVED_COMBAT_DAMAGE_EVENT, occurrence.semantic_context(combat_only=True),
                sources=sources, source_zones=source_zones, trigger_batch=trigger_batch,
            )
            if host._semantic_pause_annotation() is not None:
                return
