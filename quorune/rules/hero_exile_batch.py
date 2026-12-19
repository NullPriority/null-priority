"""Closed batch trigger owner for cards exiled from hand or permanents exiled from the battlefield."""

from collections import Counter
from collections.abc import Mapping

from ..replacement.immutable import FrozenMap


EVENT = "card.exiled_hand_or_controlled_battlefield_batch.v1"
CAPABILITY = "trigger.event.hand_or_controlled_battlefield_exile_batch"
MECHANIC = "hero-hand-or-controlled-battlefield-exile-counters"
TEMPLATE = "hero-hand-or-controlled-battlefield-exile-counters-v1"
DEPENDENCIES = (
    CAPABILITY,
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "counter.producer.fixed_effect",
)


def event_condition() -> dict:
    return {"field": "controller", "op": "eq", "value": "$source.controller"}


def effect() -> dict:
    return {
        "op": "place_counters",
        "card": "$source.zone_object",
        "counter": "+1/+1",
        "amount": "$context.count",
        "source": "$source",
    }


def hero_exile_batch_program_dependencies(program) -> tuple[str, ...]:
    if program.event != EVENT and CAPABILITY not in program.capability_dependencies:
        return ()
    if (program.event != EVENT
            or program.active_zone != "battlefield"
            or program.target_schema is not None
            or program.cost_schema is not None
            or program.handlers
            or FrozenMap(program.event_condition or {}) != FrozenMap(event_condition())
            or len(program.effects) != 1
            or FrozenMap(program.effects[0]) != FrozenMap(effect())):
        raise ValueError(
            "Hero exile-batch trigger requires its exact controller condition and source +1/+1 counter result"
        )
    return DEPENDENCIES


def dispatch_hero_exile_batches(host, occurrences, *, trigger_batch) -> None:
    """Dispatch separate hand-exile (owner) and battlefield-exile (exiling_controller) batches.

    Per Kaldheim ruling (2021-02-05), if a single spell or ability you control
    simultaneously exiles cards from your hand and permanents from the
    battlefield, the ability triggers twice — once per event. Hand-exile events
    never expose card identities or refs.
    """
    from .event_subscriptions import event_has_capability_subscriber

    if not event_has_capability_subscriber(host, EVENT, CAPABILITY):
        return
    hand_counts: Counter[str] = Counter()
    battlefield_counts: Counter[str] = Counter()
    for occurrence in occurrences:
        if occurrence.destination != "exile":
            continue
        if occurrence.origin == "hand":
            hand_counts[occurrence.owner] += 1
        elif occurrence.origin == "battlefield" and occurrence.exiling_controller is not None:
            battlefield_counts[occurrence.exiling_controller] += 1
    if not hand_counts and not battlefield_counts:
        return
    for seat in host.apnap_order():
        if count := hand_counts.get(seat):
            host._dispatch_semantic_event(
                EVENT,
                {"controller": seat, "origin": "hand", "count": int(count)},
                trigger_batch=trigger_batch,
            )
        if count := battlefield_counts.get(seat):
            host._dispatch_semantic_event(
                EVENT,
                {"controller": seat, "origin": "battlefield", "count": int(count)},
                trigger_batch=trigger_batch,
            )
