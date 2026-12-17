from __future__ import annotations
from .death_history_names import occurrence_death_name_fields

import copy
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field
from types import MethodType
from typing import TYPE_CHECKING, Any, Protocol

from .characteristic_read_frames import (
    characteristic_read_frame, characteristic_read_method, invalidate_characteristic_reads,
)
from .model import CardInstance, StackItem
from .discard_effect_origin import DISCARD_BATCH_CAPABILITY, DISCARD_BATCH_EVENT, OPPONENT_SOURCE_DISCARD_EVENT, opponent_discard_origin
from .creature_power_damage_model import OCCURRENCE_POWER_DAMAGE_CONTEXT
from .saga_progression import dispatch_saga_entry_chapters
from .shared_creature_type_model import canonical_creature_types
from .trigger_processing import enqueue_trigger_batch
from .rules.event_subscriptions import (
    GRAVEYARD_DEPARTURE_LOOKBACK_CAPABILITY, GRAVEYARD_DEPARTURE_LOOKBACK_EVENT,
    OWNED_ZONE_EXILE_CAPABILITY, OWNED_ZONE_EXILE_EVENT, event_has_capability_subscriber,
)
from .zone_trigger_events import (
    ZoneChangeOccurrence,
    ZoneTransitionKind,
    normalized_zone_trigger_events,
    sealed_public_characteristic_facts,
)


if TYPE_CHECKING:
    from .zone_transition_model import ZoneDepartureSnapshot


_EXILE_ZONE = "exile"
_DEFAULT_SEMANTIC_SOURCE_ZONES = frozenset(
    {"battlefield", "graveyard", _EXILE_ZONE, "command", "hand"}
)


class ZoneTriggerProcessingHost(Protocol):
    def _semantic_event_sources(
        self, *, zones: set[str] | None = None
    ) -> Sequence[CardInstance]: ...

    def _effective_card_data(
        self, card: CardInstance
    ) -> Mapping[str, Any]: ...

    def _dispatch_semantic_event(
        self,
        event: str,
        context: Mapping[str, Any],
        *,
        sources: Sequence[CardInstance] | None = None,
        source_zones: Mapping[str, str] | None = None,
        source_characteristics: Mapping[
            str, Mapping[str, Any]
        ] | None = None,
        trigger_batch: list[StackItem] | None = None,
    ) -> list[str]: ...

    def _record_turn_history(
        self,
        kind: str,
        *,
        actor: str,
        object_incarnation: str,
        types: set[str],
        target: str | None = None,
        target_kind: str | None = None,
        origin: str | None = None,
        creature_subtypes: tuple[str, ...] | None = None,
        token: bool | None = None,
        rules_names: tuple[str, ...] | None = None,
    ) -> None: ...

@dataclass(frozen=True, slots=True)
class DepartureTriggerSnapshot:
    sources: tuple[CardInstance, ...] = ()
    source_zones: Mapping[str, str] = field(default_factory=dict)
    source_characteristics: Mapping[
        str, Mapping[str, Any]
    ] = field(default_factory=dict)


def build_zone_change_occurrence(
    owner,
    card: CardInstance,
    *,
    departure: ZoneDepartureSnapshot,
    destination: str | None,
    reason: str,
    transition_kind: ZoneTransitionKind,
    read_ahead_chapter: int | None,
    discard_effect_origin: DiscardEffectOrigin | None = None,
    discard_was_revealed: bool = False,
) -> ZoneChangeOccurrence:
    from .rules.permanent_event_state import current_zone_event_characteristics
    from .token_creation import token_copy_snapshot

    from .rules.entry_cast_information import information_for_committed_entry
    from .rules.paid_alternative_cast_facts import information_for_paid_entry
    from .rules.ravenous import ravenous_entry_information

    return ZoneChangeOccurrence(
        object_id=card.object_id,
        card_ref=card.ref,
        owner=card.owner,
        origin=departure.origin,
        destination=destination or card.zone,
        previous_controller=departure.controller,
        current_controller=card.controller,
        previous_logical_object_id=departure.logical_object_id,
        current_logical_object_id=card.logical_object_id,
        zone_change_counter=card.zone_change_counter,
        token=card.is_token,
        card_object=card.is_card_object,
        previous_characteristics=departure.characteristics,
        current_characteristics=current_zone_event_characteristics(owner.host,card),
        previous_counters=departure.counters,
        current_counters=dict(card.counters) if departure.counters is not None else None,
        schema_version=2 if departure.counters is not None else 1,
        previous_copy_snapshot=departure.copy_snapshot,
        current_copy_snapshot=(token_copy_snapshot(owner.host, card)
                               if card.zone == "battlefield" else None),
        previous_attachments=departure.attachments,
        previous_attached_to=departure.attached_to,
        tapped=card.tapped,
        cause=reason,
        transition_kind=transition_kind,
        read_ahead_chapter=read_ahead_chapter,
        cast_option=departure.cast_option if departure.origin == 'stack' and card.zone == 'battlefield' else None,
        paid_entry_copy=departure.paid_entry_copy if departure.origin == 'stack' and card.zone == 'battlefield' else None,
        multikicker_paid=departure.multikicker_paid if departure.origin == 'stack' and card.zone == 'battlefield' else None,
        declared_cast_costs=departure.declared_cast_costs if departure.origin == 'stack' and card.zone == 'battlefield' else None,
        source_entry_cast_information=information_for_committed_entry(owner.host, card, departure),
        source_entry_x_information=ravenous_entry_information(owner.host, card, departure),
        paid_alternative_entry_information=information_for_paid_entry(owner.host, card, departure),
        discard_effect_origin=discard_effect_origin,
        putting_player=departure.putting_player if card.zone == "battlefield" else None,
        discard_was_revealed=discard_was_revealed,
    )


def capture_batch_occurrences(owner, snapshots, prepared, kinds, reason, discard_effect_origin, committed_reveals):
    from .zone_transition_journal import committed_discard_was_revealed

    with characteristic_read_frame(owner.host):
        return tuple(owner._zone_change_occurrence(
            card,
            departure=departure,
            destination=card.zone,
            reason=reason,
            transition_kind=kinds.get(card.object_id, ZoneTransitionKind.ORDINARY),
            read_ahead_chapter=prepared[card.object_id].read_ahead_chapter,
            discard_effect_origin=discard_effect_origin if kinds.get(card.object_id) is ZoneTransitionKind.DISCARD else None,
            discard_was_revealed=committed_discard_was_revealed(
                committed_reveals, object_id=card.object_id, departure=departure, transition_kind=kinds.get(card.object_id),
            ),
        ) for card, departure in snapshots)


def semantic_event_sources(
    cards: Iterable[CardInstance],
    *,
    active_seats: Collection[str],
    zones: set[str] | None = None,
) -> list[CardInstance]:
    """Select zone-visible sources without coupling discovery to the engine."""

    active_zones = zones or _DEFAULT_SEMANTIC_SOURCE_ZONES
    return [
        card
        for card in cards
        if card.zone in active_zones
        and (card.controller in active_seats or card.owner in active_seats)
    ]


_ORDERED_DEPARTURE_ROSTER = ContextVar("ordered_departure_trigger_roster", default=None)
_LIVE_EVENT_ROSTER = ContextVar("live_event_trigger_roster", default=None)


@contextmanager
def ordered_trigger_source_reads(host):
    """Retain ordering only while consecutive occurrences share the same live roster."""
    existing = _LIVE_EVENT_ROSTER.get()
    if existing is not None and existing[0] is host:
        yield
        return
    token = _LIVE_EVENT_ROSTER.set((host, {}))
    try:
        yield
    finally:
        _LIVE_EVENT_ROSTER.reset(token)


@contextmanager
def committed_trigger_source_reads(host):
    """Share live source reads across notifications of an already committed group."""
    from .engine import CommanderEngine, _STOCK_EVENT_DISPATCH

    dispatch = host._dispatch_semantic_event
    stock_dispatch, stock_code = _STOCK_EVENT_DISPATCH
    # Stock dispatch releases characteristic reads around trigger admission.
    reads = characteristic_read_frame(host) if (
        type(host) is CommanderEngine and type(dispatch) is MethodType
        and dispatch.__func__ is stock_dispatch and stock_dispatch.__code__ is stock_code
    ) else nullcontext()
    with ordered_trigger_source_reads(host), reads:
        yield


def ordered_trigger_source_method(owner):
    from functools import wraps

    @wraps(owner)
    def ordered(host, *args, **kwargs):
        with ordered_trigger_source_reads(host):
            return owner(host, *args, **kwargs)
    return ordered



def order_observing_trigger_sources(host, sources, source_zones):
    """Order the represented source snapshots that were present for this occurrence."""
    from .phasing_model import PHASING_TRIGGER_SOURCE_VISIBILITY_VERSION, PREPARED_PHASE_IN_VERSION

    retained = _ORDERED_DEPARTURE_ROSTER.get()
    if retained is not None:
        owner, roster, ordered = retained
        if host is owner and sources is roster.sources and source_zones == roster.source_zones:
            return ordered
    candidates = sources if sources is not None else host._semantic_event_sources()
    zones = source_zones or {}
    if getattr(host.state, "phasing_lifecycle_version", None) in (PHASING_TRIGGER_SOURCE_VISIBILITY_VERSION, PREPARED_PHASE_IN_VERSION):
        candidates = [
            source for source in candidates
            if zones.get(source.object_id, source.zone) != "battlefield" or not source.phased_out
        ]
    live = _LIVE_EVENT_ROSTER.get()
    if live is None or host is not live[0]:
        return sorted(candidates, key=_observing_source_order)
    if not isinstance(candidates, (list, tuple)):
        candidates = tuple(candidates)
    mode = sources is None, source_zones is None
    signature = tuple((id(source), source.zone_timestamp, source.zone_change_counter) for source in candidates)
    stored = live[1].get(mode)
    if stored is None or stored[0] != signature:
        stored = signature, tuple(sorted(candidates, key=_observing_source_order))
        live[1][mode] = stored
    return stored[1]


def _observing_source_order(source):
    return source.zone_timestamp, source.object_id, source.logical_object_id


def plain_hand_card_has_no_trigger_program(host, source) -> bool:
    """An unmodified hand card cannot supply a triggered ability without a program."""
    return (
        source.zone == "hand" and source.object_kind == "card" and not source.face_down
        and not source.annotations and source.active_face is None and source.permanent_composition is None
        and not getattr(host.semantics, "runtime_handler_compatibility_enabled", True)
        and all(
            program.event == "intrinsic_ability" and not program.handlers
            and set(program.event_condition or {}) <= {"card_form_rule"}
            for program in host.semantics.programs_for_oracle(source.oracle_id)
        )
    )


@characteristic_read_method
def capture_departure_trigger_sources(
    host: ZoneTriggerProcessingHost,
    *,
    semantic_events: bool,
    origin: str,
) -> DepartureTriggerSnapshot:
    """Snapshot battlefield trigger sources and LKI before zone mutation."""

    if not semantic_events or (origin not in {"battlefield", "stack"} and not (
        origin == "graveyard" and (_has_graveyard_departure_lookback(host) or _has_owned_zone_exile_subscriber(host))
    )):
        return DepartureTriggerSnapshot((), {}, {})
    source_zones = None
    if origin == "stack":
        source_zones = {
            "battlefield",
            "graveyard",
            _EXILE_ZONE,
            "command",
            "hand",
            "stack",
        }
    sources = (
        source for source in host._semantic_event_sources(zones=source_zones)
        if not plain_hand_card_has_no_trigger_program(host, source)
    )
    return capture_zone_trigger_snapshot(host, sources)


@characteristic_read_method
def capture_zone_trigger_snapshot(
    host: ZoneTriggerProcessingHost,
    candidates: Iterable[CardInstance],
    *, capture_lki: bool = True,
) -> DepartureTriggerSnapshot:
    """Detach the sources with one consistent pre-move characteristic read."""

    sources = tuple(candidates)
    return DepartureTriggerSnapshot(
        sources=tuple(copy.deepcopy(source) for source in sources),
        source_zones={source.object_id: source.zone for source in sources},
        # Use the original incarnations for pre-move reads so the layer solver
        # can share its battlefield order across observers in this frame.
        source_characteristics={
            source.object_id: _damage_source_characteristics(host, source)
            for source in sources
        } if capture_lki else {},
    )


def _has_graveyard_departure_lookback(host):
    return event_has_capability_subscriber(
        host, GRAVEYARD_DEPARTURE_LOOKBACK_EVENT, GRAVEYARD_DEPARTURE_LOOKBACK_CAPABILITY,
    )


def _has_owned_zone_exile_subscriber(host):
    return event_has_capability_subscriber(host, OWNED_ZONE_EXILE_EVENT, OWNED_ZONE_EXILE_CAPABILITY)


def batch_needs_departure_observer_facts(host, changes) -> bool:
    origins = {host.state.cards[object_id].zone for object_id, _ in changes}
    return bool(origins.intersection(("battlefield", "stack"))) or (
        "graveyard" in origins
        and (_has_graveyard_departure_lookback(host) or _has_owned_zone_exile_subscriber(host))
    )


def _dispatch_graveyard_departure_lookback(host, occurrence, context, departure, pending):
    if occurrence.card_object and not occurrence.token and _has_graveyard_departure_lookback(host):
        host._dispatch_semantic_event(
            GRAVEYARD_DEPARTURE_LOOKBACK_EVENT, context,
            sources=departure.sources, source_zones=departure.source_zones,
            source_characteristics=departure.source_characteristics, trigger_batch=pending,
        )


@characteristic_read_method
def _damage_source_characteristics(host, source):
    from .rules.stack_damage_sources import capture_damage_source_characteristics
    from .rules.permanent_event_state import permanent_event_characteristics
    return permanent_event_characteristics(host,source,capture_damage_source_characteristics(host, source))




def dispatch_committed_discard_groups(host, occurrences, *, trigger_batch):
    """Collect one group notification for each player that actually discarded."""
    counts = Counter(occurrence.owner for occurrence in occurrences
        if occurrence.transition_kind is ZoneTransitionKind.DISCARD
        and occurrence.origin == 'hand' and occurrence.destination != 'hand')
    if not counts or not event_has_capability_subscriber(host, DISCARD_BATCH_EVENT, DISCARD_BATCH_CAPABILITY):
        return
    for player, count in counts.items():
        host._dispatch_semantic_event(DISCARD_BATCH_EVENT,
            {'previous_controller': player, 'discard_count': count}, trigger_batch=trigger_batch)


def dispatch_committed_batch_zone_events(host, snapshots, occurrences, *, trigger_batch):
    """Dispatch each committed batch member against its sealed departure inputs."""
    from .rules.unpaid_creature_entry import capture_batch

    retained = None
    if snapshots:
        roster = snapshots[0][1].trigger_sources
        retained = host, roster, order_observing_trigger_sources(host, roster.sources, roster.source_zones)
    token = _ORDERED_DEPARTURE_ROSTER.set(retained)
    try:
        share_post_move_reads = all(
            (occurrence.origin, occurrence.destination) in {("library", "graveyard"), ("graveyard", "exile")}
            and occurrence.transition_kind is ZoneTransitionKind.ORDINARY
            and occurrence.composition is None
            for occurrence in occurrences
        )
        with (
            characteristic_read_frame(host) if share_post_move_reads else nullcontext(),
            ordered_trigger_source_reads(host),
            capture_batch(host, occurrences),
        ):
            _dispatch_batch_zone_members(host, snapshots, occurrences, trigger_batch=trigger_batch)
    finally:
        _ORDERED_DEPARTURE_ROSTER.reset(token)
    dispatch_committed_discard_groups(host, occurrences, trigger_batch=trigger_batch)
    from .rules.library_creature_arrival import dispatch_grouped_library_arrivals, dispatch_grouped_owned_land_arrivals

    dispatch_grouped_library_arrivals(host, occurrences, trigger_batch=trigger_batch)
    dispatch_grouped_owned_land_arrivals(host, occurrences, trigger_batch=trigger_batch)


def _dispatch_batch_zone_members(host, snapshots, occurrences, *, trigger_batch):
    from .rules.linked_death_token_copy import death_copy_dispatch_facts

    for (card, departure), occurrence in zip(snapshots, occurrences, strict=True):
        sources = departure.trigger_sources
        host._dispatch_zone_change_events(
            card,
            origin=departure.origin,
            destination=card.zone,
            origin_controller=departure.controller,
            origin_logical_object_id=departure.logical_object_id,
            origin_data=departure.characteristics,
            origin_counters=departure.counters,
            origin_attachments=departure.attachments,
            origin_attached_to=departure.attached_to,
            cast_option=departure.cast_option,
            paid_entry_copy=departure.paid_entry_copy,
            multikicker_paid=departure.multikicker_paid,
            declared_cast_costs=departure.declared_cast_costs if card.zone == "battlefield" else None,
            departure_sources=sources.sources,
            departure_source_zones=sources.source_zones,
            departure_source_characteristics=sources.source_characteristics,
            reason=occurrence.cause,
            transition_kind=occurrence.transition_kind,
            read_ahead_chapter=occurrence.read_ahead_chapter,
            trigger_batch=trigger_batch,
            history_pre_recorded=True,
            discard_batch_member=True,
            **({"discard_was_revealed": True} if occurrence.discard_was_revealed else {}),
            **death_copy_dispatch_facts(host, departure, card.zone),
            **({"putting_player": occurrence.putting_player} if occurrence.putting_player is not None else {}),
            **({"discard_effect_origin": occurrence.discard_effect_origin} if occurrence.discard_effect_origin is not None else {}),
        )


def _dispatch_opponent_source_discard(host, card, occurrence, context, trigger_batch):
    """Observe the same face-up discarded object in the zone reached by the effect."""
    if occurrence.discard_effect_origin is None:
        return
    from .zone_transition_model import PUBLIC_ZONES

    if (card.zone not in PUBLIC_ZONES or card.face_down or card.zone != occurrence.destination
            or card.logical_object_id != occurrence.current_logical_object_id
            or occurrence.owner not in host.active_seats):
        return
    causer = opponent_discard_origin(
        occurrence.discard_effect_origin.to_dict(), discarding_player=occurrence.owner,
        opponents=host.state.players,
    )
    if causer is None:
        return
    host._dispatch_semantic_event(
        OPPONENT_SOURCE_DISCARD_EVENT,
        {**context, "previous_controller": occurrence.owner, "causing_player": causer.controller,
         "discarded_logical_object_id": occurrence.current_logical_object_id},
        sources=(card,), trigger_batch=trigger_batch,
    )


def _committed_entry_context(host, context, card, occurrence):
    from .rules.attacking_entry_copy import capture_entry_fact
    from .rules.unpaid_creature_entry import capture_group
    from .tribute_entry_results import tribute_entry_context
    from .devour import devour_entry_context
    from .rules.entry_permanent_results import capture_tapped_entry_fact

    context = capture_entry_fact(host, context, card, occurrence)
    context = capture_group(host, context, occurrence)
    context = {**dict(context), **tribute_entry_context(card, occurrence),
               **devour_entry_context(card, occurrence.current_logical_object_id)}
    return capture_tapped_entry_fact(host, context, card, occurrence)


def _prepare_entry_notification(host, context, card, occurrence, pending):
    from .delayed_triggers import collect_same_turn_entry_draws
    from .rules.voyage_exile import collect_voyage_land_entry

    context = _committed_entry_context(host, context, card, occurrence)
    collect_same_turn_entry_draws(host, context, pending)
    collect_voyage_land_entry(host, occurrence, context, pending)
    if getattr(card, "face_down", False):
        from .face_up_effect_model import FACE_DOWN_ENTRY_CAPABILITY, FACE_DOWN_ENTRY_FIELD

        if event_has_capability_subscriber(host, "permanent.enter", FACE_DOWN_ENTRY_CAPABILITY):
            context = {**context, FACE_DOWN_ENTRY_FIELD: True}
    return context


_TYPED_ENTRY_NOTIFICATIONS = frozenset({"artifact.enter", "creature.enter", "land.enter", "enchantment.enter"})


def _dispatch_live_entry_notifications(host, events, card, occurrence, pending):
    """Share reads across the live notifications of one committed entry."""
    first = events[0]
    first_context = _prepare_entry_notification(host, first.context, card, occurrence, pending)
    with committed_trigger_source_reads(host):
        for event in events:
            preceding_count = len(pending)
            context = first_context if event is first else event.context
            host._dispatch_semantic_event(event.kind, context, trigger_batch=pending)
            if len(pending) != preceding_count:
                invalidate_characteristic_reads(host)


def _append_allocated_populate_triggers(host, occurrence, pending):
    from .trigger_processing import TriggerProcessingOwner

    if getattr(host.state, "delayed_triggers", ()):
        owner = TriggerProcessingOwner(host)
        watched = {"damaged_object": occurrence.object_id,
                   "damaged_incarnation": occurrence.previous_logical_object_id}
        for trigger in owner.matching_delayed_triggers("creature.dies.allocated_populate", watched):
            if (trigger.condition != watched or trigger.once is not True
                    or trigger.referred_object_ids != [occurrence.object_id]
                    or trigger.created_turn_sequence != trigger.expires_turn_sequence
                    or trigger.stack_template != {"context": {"dynamic_effects": [{"op": "populate"}]}}):
                raise ValueError("Malformed allocated damage death trigger")
            if trigger.controller in host.active_seats:
                pending.append(owner.materialize_delayed_trigger(trigger))


def dispatch_zone_change_occurrence(
    host: ZoneTriggerProcessingHost,
    occurrence: ZoneChangeOccurrence,
    card: CardInstance,
    *,
    departure_sources: Sequence[CardInstance],
    departure_source_zones: Mapping[str, str],
    departure_source_characteristics: Mapping[
        str, Mapping[str, Any]
    ],
    trigger_batch: list[StackItem] | None = None,
    history_pre_recorded: bool = False,
    composition_departures: Sequence[ZoneChangeOccurrence] = (),
) -> None:
    """Detect represented events from immutable facts, then use CR 603.3."""

    owns_trigger_batch = trigger_batch is None
    pending = trigger_batch if trigger_batch is not None else []
    events = normalized_zone_trigger_events(occurrence)
    if not history_pre_recorded:
        record_zone_change_history(host, occurrence, events=events)
        from .rules.library_creature_arrival import dispatch_grouped_library_arrivals, dispatch_grouped_owned_land_arrivals

        dispatch_grouped_library_arrivals(host, (occurrence,), trigger_batch=pending)
        dispatch_grouped_owned_land_arrivals(host, (occurrence,), trigger_batch=pending)
    from .unattachment_triggers import dispatch_departure_unattachments
    departure = DepartureTriggerSnapshot(
        tuple(departure_sources), departure_source_zones, departure_source_characteristics,
    )
    dispatch_departure_unattachments(host, occurrence, departure, trigger_batch=pending)
    remaining_events = events
    if (
        len(events) > 1
        and events[0].kind == "permanent.enter"
        and events[0].source_timing == "after"
        and all(event.source_timing == "after" and event.kind in _TYPED_ENTRY_NOTIFICATIONS for event in events[1:])
    ):
        _dispatch_live_entry_notifications(host, events, card, occurrence, pending)
        remaining_events = ()
    for event in remaining_events:
        if event.kind == OWNED_ZONE_EXILE_EVENT and not _has_owned_zone_exile_subscriber(host):
            continue
        context = event.context
        if event.kind == "card.leave_graveyard":
            _dispatch_graveyard_departure_lookback(host, occurrence, context, departure, pending)
        if event.kind == "card.discarded":
            from .rules.sacrifice_battlefield_return import capture_discard_graveyard_arrival

            context = capture_discard_graveyard_arrival(host, card, context, occurrence)
            _dispatch_opponent_source_discard(host, card, occurrence, context, pending)
        if event.kind == "permanent.enter":
            context = _prepare_entry_notification(host, context, card, occurrence, pending)
        if event.kind == "permanent.sacrificed":
            from .rules.sacrifice_battlefield_return import capture_sacrifice_arrivals

            context = capture_sacrifice_arrivals(host, context, occurrence, composition_departures)
        if event.kind == "creature.dies":
            from .event_card_return import death_source_exile_context, event_library_departure_context
            _append_allocated_populate_triggers(host, occurrence, pending)

            from .rules.death_battlefield_return import death_battlefield_return_context

            context = death_source_exile_context(host, context, occurrence, composition_departures)
            context = death_battlefield_return_context(host, context, occurrence, composition_departures)
            from .rules.entry_death_shrink import collect_entry_death_shrinks

            collect_entry_death_shrinks(host, context, pending)
            if composition_departures:
                context = event_library_departure_context(
                    host, context, occurrence, composition_departures, event=event.kind,
                )
        if event.kind == "artifact.graveyard" and occurrence.composition is not None:
            from .delayed_object_actions import capture_artifact_graveyard_composition

            context = capture_artifact_graveyard_composition(host, context, occurrence, composition_departures)
        if event.kind == "permanent.graveyard":
            from .delayed_object_actions import collect_target_graveyard_triggers
            from .rules.death_battlefield_return import death_battlefield_return_context
            from .rules.source_bound_delayed_return import small_creature_death_context

            context = death_battlefield_return_context(host, context, occurrence, composition_departures,
                                                       permanent_graveyard=True)
            context = small_creature_death_context(host, context, occurrence, composition_departures)
            collect_target_graveyard_triggers(host, occurrence, composition_departures, pending)
        if event.kind == "permanent.leave":
            from .aura.runtime import collect_reanimating_aura_departure
            from .counter_snapshot import permanent_counter_snapshot
            from .rules.departure_counter_copy import departure_counter_copy_context
            from .rules.departure_counter_transfer import (
                DEPARTURE_COUNTER_SNAPSHOT_FIELD, DEPARTURE_COUNTER_TRANSFER_CAPABILITY,
            )

            from .rules.linked_vehicle_token import collect_linked_vehicle_token_leave

            collect_linked_vehicle_token_leave(host, occurrence, pending)
            collect_reanimating_aura_departure(host, occurrence, pending)
            context = departure_counter_copy_context(host, event.kind, context, occurrence)
            if event_has_capability_subscriber(host, event.kind, DEPARTURE_COUNTER_TRANSFER_CAPABILITY):
                context = {**context, DEPARTURE_COUNTER_SNAPSHOT_FIELD: dict(
                    permanent_counter_snapshot(occurrence.previous_counters or {}))}
            from .rules.enchanted_departure_events import enchanted_departure_context

            context = enchanted_departure_context(host, context, occurrence, composition_departures)
            if composition_departures:
                from .event_card_return import event_library_departure_context

                context = event_library_departure_context(host, context, occurrence, composition_departures)
        if event.source_timing == "before":
            characteristics = departure_source_characteristics
            if event.kind == "creature.dies":
                snapshot = occurrence.previous_characteristics.get(OCCURRENCE_POWER_DAMAGE_CONTEXT)
                if snapshot is not None:
                    characteristics = {
                        **characteristics,
                        occurrence.object_id: {
                            **characteristics.get(occurrence.object_id, {}),
                            OCCURRENCE_POWER_DAMAGE_CONTEXT: snapshot,
                        },
                    }
            host._dispatch_semantic_event(
                event.kind,
                context,
                sources=departure_sources,
                source_zones=departure_source_zones,
                source_characteristics=characteristics,
                trigger_batch=pending,
            )
        else:
            host._dispatch_semantic_event(
                event.kind,
                context,
                trigger_batch=pending,
            )
    if occurrence.destination == "graveyard":
        from .event_card_return import dispatch_graveyard_source_arrival

        dispatch_graveyard_source_arrival(host, occurrence, card, trigger_batch=pending)
    if occurrence.origin == "battlefield" and occurrence.destination in {"graveyard", "exile"}:
        from .earthbend import collect_earthbend_departure

        collect_earthbend_departure(host, occurrence, composition_departures, pending)
    if any(
        event.kind == "permanent.enter"
        and "saga" in event.context.get("subtypes", ())
        for event in events
    ):
        dispatch_saga_entry_chapters(
            host,
            card,
            read_ahead_chapter=occurrence.read_ahead_chapter,
            trigger_batch=pending,
        )
    if occurrence.origin == "stack" and occurrence.destination == "battlefield" and card.shared_type_doors is not None:
        from .rules.room_unlock import collect_room_unlock_events
        from .shared_type_doors import SharedTypeDoors

        after = card.shared_type_doors
        collect_room_unlock_events(
            host, card, SharedTypeDoors(after.faces), after, actor=card.controller, trigger_batch=pending,
        )
    if owns_trigger_batch:
        enqueue_trigger_batch(host, pending)


def record_zone_change_history(
    host: ZoneTriggerProcessingHost,
    occurrence: ZoneChangeOccurrence,
    *,
    events: Sequence[Any] | None = None,
) -> None:
    """Record one committed occurrence without discovering its triggers."""

    history=getattr(host.state,'turn_history',None)
    permanent=occurrence.composition is None or occurrence.composition.permanent_departure
    physical=occurrence.composition is None or occurrence.composition.physical_arrival
    if physical and occurrence.destination=='graveyard' and occurrence.origin!='graveyard' and occurrence.card_object and getattr(history,'arrival_history_version',None)==1:
        types=set(sealed_public_characteristic_facts(occurrence.current_characteristics)['types']) if history.graveyard_type_history_version==1 else set()
        host._record_turn_history('card_arrived_graveyard',actor=occurrence.owner,
            object_incarnation=occurrence.current_logical_object_id,types=types,origin=occurrence.origin)
    if occurrence.origin == "battlefield" or occurrence.destination == "battlefield":
        normalized = normalized_zone_trigger_events(occurrence) if events is None else events
    else:
        # Graveyard entry, exile arrival, and discard history use the sealed
        # movement directly. Only battlefield history consumes trigger facts.
        normalized = ()
    if getattr(history, "permanent_death_history_version", None) == 1:
        for event in normalized:
            if event.kind == "permanent.graveyard":
                host._record_turn_history(
                    "permanent_died",
                    actor=occurrence.previous_controller,
                    object_incarnation=occurrence.previous_logical_object_id,
                    types=set(event.context["types"]),
                    creature_subtypes=canonical_creature_types(event.context["subtypes"]),
                    token=occurrence.token,
                    **occurrence_death_name_fields(history, occurrence.previous_characteristics),
                )
    previous_types = set(
        str(value)
        for event in normalized
        if event.kind == "permanent.leave"
        for value in event.context.get("types", ())
    )
    current_types = set(
        str(value)
        for event in normalized
        if event.kind == "permanent.enter"
        for value in event.context.get("types", ())
    )
    if any(event.kind == "permanent.enter" for event in normalized):
        entry_subtypes = None
        if getattr(history, "entry_creature_subtype_history_version", None) == 1:
            entry_subtypes = canonical_creature_types({
                subtype for event in normalized if event.kind == "permanent.enter"
                for subtype in event.context.get("subtypes", ())
            })
        host._record_turn_history(
            "permanent_entered",
            actor=occurrence.current_controller,
            object_incarnation=(
                f"{occurrence.object_id}@{occurrence.zone_change_counter}"
            ),
            types=current_types,
            token=occurrence.token if getattr(history, "permanent_entry_token_history_version", None) == 1 else None,
            creature_subtypes=entry_subtypes,
        )
        from .turn_history import record_food_entry_history

        for event in normalized:
            if event.kind == "permanent.enter":
                record_food_entry_history(
                    host, controller=occurrence.current_controller,
                    incarnation=occurrence.current_logical_object_id,
                    types=event.context.get("types", ()), subtypes=event.context.get("subtypes", ()),
                )
    if (
        occurrence.origin == "battlefield"
        and occurrence.destination == "graveyard"
        and "creature" in previous_types
    ):
        host._record_turn_history(
            "creature_died",
            actor=occurrence.previous_controller,
            object_incarnation=occurrence.previous_logical_object_id,
            types=previous_types,
        )
    moved = occurrence.origin != occurrence.destination
    history = getattr(getattr(host, "state", None), "turn_history", None)
    movement_history = getattr(history, "public_movement_history_version", None) == 1
    if movement_history and moved:
        if physical and occurrence.destination == "exile" and occurrence.card_object:
            host._record_turn_history(
                "card_arrived_exile", actor=occurrence.owner,
                object_incarnation=occurrence.current_logical_object_id, types=set(),
            )
        if (permanent and previous_types and occurrence.origin == "battlefield"
                and occurrence.destination in {"hand", "graveyard"}):
            kind = "permanent_arrived_hand" if occurrence.destination == "hand" else "permanent_arrived_graveyard"
            host._record_turn_history(
                kind, actor=occurrence.owner, object_incarnation=occurrence.previous_logical_object_id,
                types=previous_types,
            )
    if (
        permanent and moved and occurrence.origin == "battlefield"
        and getattr(history, "departure_history_version", None) == 1
    ):
        host._record_turn_history(
            "permanent_left", actor=occurrence.previous_controller,
            object_incarnation=occurrence.previous_logical_object_id,
            types=previous_types,
        )
    if (
        moved
        and occurrence.origin == "hand"
        and occurrence.transition_kind is ZoneTransitionKind.DISCARD
    ):
        host._record_turn_history(
            "card_discarded",
            actor=occurrence.previous_controller,
            object_incarnation=occurrence.previous_logical_object_id,
        )
    if (
        moved
        and occurrence.origin == "battlefield"
        and occurrence.transition_kind is ZoneTransitionKind.SACRIFICE
        and permanent
    ):
        host._record_turn_history(
            "permanent_sacrificed",
            actor=occurrence.previous_controller,
            object_incarnation=occurrence.previous_logical_object_id,
            types=previous_types,
        )
        if movement_history and "artifact" in previous_types:
            from .type_subtype_vocabulary import ARTIFACT_SUBTYPES

            subtypes = {value for event in normalized if event.kind == "permanent.leave"
                        for value in event.context.get("subtypes", ())}
            for subtype in sorted(subtypes & ARTIFACT_SUBTYPES):
                host._record_turn_history(
                    "artifact_subtype_sacrificed", actor=occurrence.previous_controller,
                    object_incarnation=occurrence.previous_logical_object_id, types=set(),
                    target=subtype, target_kind="artifact_subtype",
                )


__all__ = [
    "ZoneTriggerProcessingHost",
    "DepartureTriggerSnapshot",
    "capture_departure_trigger_sources",
    "dispatch_zone_change_occurrence",
    "record_zone_change_history",
    "build_zone_change_occurrence",
    "semantic_event_sources",
]
