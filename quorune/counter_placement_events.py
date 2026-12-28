from __future__ import annotations

"""Sealed gameplay occurrences from committed canonical counter placements."""

from collections import OrderedDict
from .characteristic_read_frames import characteristic_read_method, read_oracle_program_candidates
from .replacement.immutable import FrozenMap,thaw_value
from .zone_trigger_events import sealed_public_characteristic_facts
from .trigger_processing import enqueue_trigger_batch
from .counter_placement_event_model import COUNTER_PLACEMENT_EVENT,SINGLE_COUNTER_EVENT,CounterPlacementOccurrence
from .counter_transition_model import (
    COUNTER_TRANSITION_EVENT, CounterTransitionOccurrence, counter_transitions_enabled, group_counter_transitions,
)
from .recipient_counter_occurrences import (
    RECIPIENT_COUNTER_EVENT, RecipientCounterOccurrence, recipient_counter_occurrences,
)

def capture_counter_placement_occurrences(host,events,*,reason,recipient_totals=False,results=()):
    """Capture after all mutations in the containing instruction are committed."""
    # CR 122.7 uses one interval per incarnation and kind, even across
    # different placing players. Keep the actor-specific put events separate.
    results = tuple(results)
    intervals = {} if (any(row.committed_transition is not None for row in results)
                       or counter_transitions_enabled(host)) else None
    grouped=OrderedDict()
    for event in events:
        amount=event.payload.get('amount')
        if event.kind!='counter.place' or event.children or type(amount) is not int or amount<0:
            raise ValueError('Counter occurrences require resolved canonical placement leaves')
        if not amount or event.affected_object is None:
            continue
        object_id=event.affected_object.object_id
        card=host.state.cards.get(object_id)
        if card is None:
            raise ValueError('Counter placement occurrence subject is unavailable')
        if card.zone!='battlefield':
            continue
        identity=event.payload.get('target_logical_object_id')
        if identity is not None and identity!=card.logical_object_id:
            raise ValueError('Counter placement occurrence incarnation changed')
        counter=event.payload.get('counter_name');actor=event.payload.get('placing_player')
        if type(actor) is not str or actor not in host.active_seats:
            raise ValueError('Counter placement occurrence placing player is unavailable')
        if intervals is not None and event.payload.get("target_zone", "battlefield") == "battlefield":
            subject = (object_id, card.logical_object_id, counter)
            intervals.setdefault(subject, []).append((event.event_id, amount))
        key=(object_id,card.logical_object_id,counter,actor)
        if key not in grouped:
            grouped[key]={'card':card.ref,'card_object_identity':card.logical_object_id,
                'controller':card.controller,'owner':card.owner,'placing_player':actor,'counter':counter,
                'amount':0,'counter_event_ids':[],'reason':reason,
                'token':card.object_kind=='token','card_zone_change_counter':card.zone_change_counter,
                **sealed_public_characteristic_facts(host._effective_card_data(card))}
        grouped[key]['amount']+=amount
        grouped[key]['counter_event_ids'].append(event.event_id)
    occurrences=[];indices={}
    for context in grouped.values():
        key=(context['card_object_identity'],context['placing_player'])
        indices[key]=indices.get(key,0)+1
        context['counter_kind_index']=indices[key]
        context['event_id']='counter.put:'+':'.join(context['counter_event_ids'])
        occurrences.append(CounterPlacementOccurrence(FrozenMap(context)))
    if recipient_totals:
        occurrences.extend(recipient_counter_occurrences(host, events, reason=reason))
    if intervals is not None:
        _validate_transition_leaves(intervals, results)
    return (*occurrences, *group_counter_transitions(results))


def _validate_transition_leaves(leaves, results):
    """Prevent a stale or partial result batch from publishing an ordinal crossing."""
    committed = {}
    for result in results:
        row = result.committed_transition
        if row is None:
            continue
        if (result.subject_kind != "permanent"
                or (result.subject_id, result.counter_name, result.before, result.after, result.placed)
                != (row.object_id, row.counter_name, row.before, row.after, row.after - row.before)):
            raise ValueError("Counter transition differs from its committed result")
        subject = (row.object_id, row.incarnation, row.counter_name)
        committed.setdefault(subject, []).append((row.event_id, result.placed))
    if leaves != committed:
        raise ValueError("Counter transition batch differs from its placement leaves")


class _CounterSubscribers(dict):
    needs_placement_vector = False


@characteristic_read_method
def counter_event_subscribers(host):
    """Use the existing printed-and-granted discovery boundary once per batch."""
    sources=host._semantic_event_sources(zones={'battlefield'})
    from .native_observer_interest import counter_observer_registry, quiet_counter_observer_key
    from .trigger_discovery import _event_programs_for_source, _selected_event_subscription, _STANDARD_TRIGGER_SOURCE_READ
    selected = _CounterSubscribers((event, []) for event in (
        COUNTER_PLACEMENT_EVENT, SINGLE_COUNTER_EVENT, RECIPIENT_COUNTER_EVENT,
    ))
    if counter_transitions_enabled(host):
        selected[COUNTER_TRANSITION_EVENT] = []
    characteristics = {}
    registry = (counter_observer_registry(host)
                if _event_programs_for_source is _STANDARD_TRIGGER_SOURCE_READ else None)
    quiet = {}
    first_event = next(iter(selected))
    for event in selected:
        recording = registry is not None and event == first_event
        for source in sources:
            previous = quiet.get(id(source))
            if (previous is not None and host.semantics is registry
                    and quiet_counter_observer_key(registry, source, characteristics.get(source.object_id)) == previous):
                continue
            _zone, data, programs = _event_programs_for_source(
                host, source, event, source_zones=None, source_characteristics=characteristics,
            )
            # This scan finishes before any trigger dispatch or nested placement.
            # Reuse its current snapshot while retaining event-specific program binding.
            characteristics[source.object_id] = data
            if any(_selected_event_subscription(program,event)[0] for program, _ in programs):
                selected[event].append(source)
                if event == COUNTER_PLACEMENT_EVENT:
                    from .counter_placement_event_model import PLACEMENT_COPY_CAPABILITY
                    selected.needs_placement_vector |= any(
                        PLACEMENT_COPY_CAPABILITY in getattr(program, "capability_dependencies", ())
                        for program, _ in programs
                    )
            elif recording and not programs and host.semantics is registry:
                key = quiet_counter_observer_key(registry, source, data)
                if key is not None:
                    # An empty zone-filtered result alone would not exclude
                    # a program that changes its active zone during the scan.
                    candidates = read_oracle_program_candidates(registry, source.oracle_id)
                    if type(candidates) is tuple and not candidates:
                        quiet[id(source)] = key
    return selected


def dispatch_counter_placement_occurrences(host,occurrences,*,trigger_batch=None,subscribers=None):
    if not occurrences:
        return
    owned=trigger_batch is None;batch=[] if owned else trigger_batch
    selected=counter_event_subscribers(host) if subscribers is None else subscribers
    if not any(selected.values()):
        return
    vectors = {}
    if getattr(selected, "needs_placement_vector", False):
        # Each occurrence already groups one actual kind per recipient and placer.
        # Keep older stack contexts unchanged in games without a copy observer.
        for row in occurrences:
            if isinstance(row, (CounterTransitionOccurrence, RecipientCounterOccurrence)):
                continue
            facts = row.context
            key = facts["card_object_identity"], facts["placing_player"]
            vectors.setdefault(key, {})[facts["counter"]] = facts["amount"]
    for occurrence in occurrences:
        context=thaw_value(occurrence.context)
        if isinstance(occurrence, CounterTransitionOccurrence):
            if selected.get(COUNTER_TRANSITION_EVENT):
                host._dispatch_semantic_event(COUNTER_TRANSITION_EVENT, context,
                    sources=selected[COUNTER_TRANSITION_EVENT], trigger_batch=batch)
            continue
        if isinstance(occurrence, RecipientCounterOccurrence):
            if selected.get(RECIPIENT_COUNTER_EVENT):
                host._dispatch_semantic_event(RECIPIENT_COUNTER_EVENT, context,
                    sources=selected[RECIPIENT_COUNTER_EVENT], trigger_batch=batch)
            continue
        if selected[COUNTER_PLACEMENT_EVENT]:
            grouped = context
            if vectors and context["counter_kind_index"] == 1:
                key = context["card_object_identity"], context["placing_player"]
                grouped = {**context, "placed_counter_kinds": vectors[key], "recipient_departure_subtypes": None}
            host._dispatch_semantic_event(COUNTER_PLACEMENT_EVENT, grouped,
                                          sources=selected[COUNTER_PLACEMENT_EVENT], trigger_batch=batch)
        # The singular event identity is private rules vocabulary, independent
        # from the once-per-object subscription; no result is multiplied later.
        for index in range(context['amount'] if selected[SINGLE_COUNTER_EVENT] else 0):
            host._dispatch_semantic_event(SINGLE_COUNTER_EVENT,{**context,'counter_index':index+1},
                sources=selected[SINGLE_COUNTER_EVENT],trigger_batch=batch)
    if owned:
        enqueue_trigger_batch(host,batch)


def capture_counter_damage_occurrences(host, events, *, reason, results=()):
    may_have_counters = any(event.payload.get("amount") for event in events)
    recipient_totals = may_have_counters and bool(counter_event_subscribers(host)[RECIPIENT_COUNTER_EVENT])
    return capture_counter_placement_occurrences(host, events, reason=reason, recipient_totals=recipient_totals, results=results)


def _dispatch_counter_leaves(host, events, *, reason, trigger_batch, results=()):
    if not any(type(event.payload.get("amount")) is int and event.payload["amount"] > 0 for event in events):
        if any(result.committed_transition is not None for result in results):
            raise ValueError("Counter transition batch contains no positive placement leaves")
        return
    subscribers = counter_event_subscribers(host)
    if not any(subscribers.values()):
        return
    occurrences = capture_counter_placement_occurrences(
        host, events, reason=reason, recipient_totals=bool(subscribers[RECIPIENT_COUNTER_EVENT]), results=results,
    )
    dispatch_counter_placement_occurrences(host, occurrences, trigger_batch=trigger_batch, subscribers=subscribers)


def dispatch_prepared_counter_events(host,prepared,*,reason,trigger_batch=None,results=()):
    _dispatch_counter_leaves(host, prepared.events, reason=reason, trigger_batch=trigger_batch, results=results)


def dispatch_committed_counter_events(host, prepared, results, *, reason, dispatch_sagas=True):
    """Publish ordinary put-counter and crossed-chapter occurrences together."""
    from .attack_counter_triggers import record_training_placed_counters
    record_training_placed_counters(host, results)
    batch = []
    dispatch_prepared_counter_events(host, prepared, reason=reason, trigger_batch=batch, results=results)
    if dispatch_sagas:
        from .saga_progression import dispatch_saga_chapters
        before_by_object = {}
        for result in results:
            if result.subject_kind == 'permanent' and result.counter_name == 'lore' and result.after > result.before:
                before_by_object[result.subject_id] = min(before_by_object.get(result.subject_id, result.before), result.before)
        for object_id, previous in before_by_object.items():
            card = host.state.cards.get(object_id)
            if card is not None and card.zone == 'battlefield':
                dispatch_saga_chapters(host, card, previous_lore=previous, trigger_batch=batch)
    enqueue_trigger_batch(host, batch)


def dispatch_counter_event_trees(host,resolutions,*,reason,trigger_batch=None,results=()):
    from .counter_placement import prepared_counter_events_from_tree
    events=[]
    for resolution in resolutions:
        if resolution.event is not None:
            events.extend(prepared_counter_events_from_tree(resolution.event,effects=resolution.effects,journal=resolution.journal).events)
    _dispatch_counter_leaves(host, events, reason=reason, trigger_batch=trigger_batch, results=results)


def _recipient_subtypes(host, card):
    from .characteristic_evaluation import type_parts

    return sorted(type_parts(host._effective_card_data(card)["type_line"])[1])


def pin_placement_recipient_departures(host, cards, *, error_type):
    from .trigger_processing import pin_trigger_context_entry

    field = "recipient_departure_subtypes"
    departing = {card.logical_object_id: card for card in cards if card.zone == "battlefield"}

    def capture(context):
        recipient = departing.get(context["card_object_identity"])
        if recipient is not None and context[field] is None:
            if recipient.ref != context["card"]:
                raise error_type("Counter-placement recipient changed its reference")
            return _recipient_subtypes(host, recipient)
        return None

    if departing:
        pin_trigger_context_entry(host, field, capture)


def bind_placement_copy(host, item, effect):
    """Check the intervening subtype again, without recounting the recipient's counters."""
    from .counter_placement_event_model import placement_copy_dependencies, placement_copy_subtype
    from .counter_snapshot import permanent_counter_snapshot

    context = item.context
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    subtype = placement_copy_subtype(effect)
    copied_from = context.get("copied_from_stack")
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not set(placement_copy_dependencies(program)) <= set(program.capability_dependencies)
            or subtype is None or FrozenMap(effect) != FrozenMap(program.effects[0])
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
            or context.get("currently_resolving") is not True
            or item.kind == "triggered_ability_copy" and (
                type(copied_from) is not str or not copied_from or copied_from == item.ref)
            or type(context.get("counter_kind_index")) is not int
            or item.kind == "triggered_ability" and context.get("placing_player") != item.controller
            or context.get("event") != COUNTER_PLACEMENT_EVENT or context.get("counter_kind_index") != 1
            or "creature" not in context.get("types", ()) or subtype in context.get("subtypes", ())):
        raise ValueError("Placement copy lost its original counter event")
    counts = permanent_counter_snapshot(context.get("placed_counter_kinds"))
    if (not counts or counts != FrozenMap(context["placed_counter_kinds"])
            or type(context.get("amount")) is not int
            or counts.get(context.get("counter")) != context.get("amount")):
        raise ValueError("Placement copy lost its committed quantities")
    identity = context.get("source_logical_object_id")
    if type(identity) is not str or identity.rpartition("@")[0] != item.source_object_id:
        raise ValueError("Placement copy is not bound to the original trigger source")
    source = host.state.cards.get(item.source_object_id)
    if (source is None or source.zone != "battlefield" or source.phased_out
            or source.logical_object_id != context.get("source_logical_object_id")):
        return None
    logical = context.get("card_object_identity")
    if (type(logical) is not str or logical == source.logical_object_id
            or context.get("card") == source.ref):
        raise ValueError("A placement copy must observe another creature")
    recipient = host.state.cards.get(logical.rpartition("@")[0])
    subtypes = context.get("recipient_departure_subtypes")
    if recipient is not None and recipient.logical_object_id == logical and recipient.zone == "battlefield":
        if recipient.ref != context.get("card") or subtypes is not None:
            raise ValueError("Counter-placement recipient identity changed")
        subtypes = _recipient_subtypes(host, recipient)
    if not isinstance(subtypes, (tuple, list)):
        raise ValueError("Missing counter recipient's last known subtypes")
    if subtype in subtypes:
        return None
    batch = {"op": "place_counter_batch", "source": source.ref, "card": source.ref,
             "placement_source_identity": source.logical_object_id,
             "placements": [{"counter": name, "amount": amount} for name, amount in counts.items()]}
    return {"op": "offer_optional_counter_placement", "player": item.controller, "effect": batch}
