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
from .command_sources import may_observe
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
    VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT,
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


def _entry_facts(departure: ZoneDepartureSnapshot, destination: str) -> dict[str, Any]:
    """Use the same CR 400.7d projection at capture and before trigger dispatch."""
    entry = destination == "battlefield"
    resolving = entry and departure.origin == "stack"
    return {
        "cast_option": departure.cast_option if resolving else None,
        "paid_entry_copy": departure.paid_entry_copy if resolving else None,
        "multikicker_paid": departure.multikicker_paid if resolving else None,
        "paired_kicker_paid": departure.paired_kicker_paid if resolving else None,
        "declared_cast_costs": departure.declared_cast_costs if resolving else None,
        "putting_player": departure.putting_player if entry else None,
        "exiling_controller": departure.exiling_controller if destination == "exile" else None,
    }


def _committed_entry_facts(host, card, departure):
    """Bind each entry reader to the same resolution at capture and dispatch."""
    from .rules.entry_cast_information import information_for_committed_entry
    from .rules.paid_alternative_cast_facts import information_for_paid_entry
    from .rules.etb_if_madness_paid_return_gy import information_for_madness_entry
    from .rules.variable_kicker_effects import information_for_variable_kicker_entry
    from .rules.ravenous import ravenous_entry_information

    return {
        **_entry_facts(departure, card.zone),
        "source_entry_cast_information": information_for_committed_entry(host, card, departure),
        "source_entry_x_information": (ravenous_entry_information(host, card, departure)
                                       if getattr(host, "semantics", None) is not None else None),
        "paid_alternative_entry_information": information_for_paid_entry(host, card, departure),
        "madness_entry_information": information_for_madness_entry(host, card, departure),
        "variable_kicker_entry_information": information_for_variable_kicker_entry(host, card, departure),
    }


def _origin_visible_to_all(
    host: ZoneTriggerProcessingHost,
    card: CardInstance,
    departure: ZoneDepartureSnapshot,
    destination: str,
) -> bool | None:
    """Capture CR 603.10a pre-move all-player visibility for hand/library arrivals."""
    if (
        destination not in {"hand", "library"}
        or departure.origin == destination
        or not _has_visible_object_to_hand_or_library_subscriber(host)
    ):
        return None
    if departure.origin not in {"battlefield", "graveyard", _EXILE_ZONE, "stack", "command"}:
        return False
    sources = departure.trigger_sources.sources
    prior = next(
        (
            source for source in sources
            if source.object_id == card.object_id
            and source.logical_object_id == departure.logical_object_id
        ),
        None,
    )
    if prior is None:
        return False
    if getattr(prior, "face_down", False):
        return False
    if departure.origin == "command" and not may_observe(host, prior, departure.origin):
        return False
    return True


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
        **_committed_entry_facts(owner.host, card, departure),
        discard_effect_origin=discard_effect_origin,
        discard_was_revealed=discard_was_revealed,
        origin_visible_to_all=_origin_visible_to_all(
            owner.host, card, departure, destination or card.zone,
        ),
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
_UNPLAYED_LAND_BATCH = ContextVar("unplayed_opponent_land_batch", default=None)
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



def _visible_observers(host, candidates, source_zones, *, include_static, skip_plain_hand=False):
    """Filter before LKI and count each physical observer once per occurrence."""
    from .errors import StateInvariantError
    from .phasing_model import PHASING_TRIGGER_SOURCE_VISIBILITY_VERSION, PREPARED_PHASE_IN_VERSION

    zones = source_zones or {}
    check_phasing = getattr(getattr(host, "state", None), "phasing_lifecycle_version", None) in (
        PHASING_TRIGGER_SOURCE_VISIBILITY_VERSION, PREPARED_PHASE_IN_VERSION,
    )
    unique = {}
    observed = {}
    for source in candidates:
        # Eligibility can differ between stale and current incarnations.
        # Check ambiguity before filtering either out of the prior roster.
        if observed.setdefault(source.object_id, source) is not source:
            raise StateInvariantError("Ambiguous trigger observer")
        if skip_plain_hand and plain_hand_card_has_no_trigger_program(host, source):
            continue
        zone = zones.get(source.object_id, source.zone)
        if check_phasing and zone == "battlefield" and source.phased_out:
            continue
        if not may_observe(host, source, zone, include_static=include_static):
            continue
        unique[source.object_id] = source
    return list(unique.values())


def order_observing_trigger_sources(host, sources, source_zones):
    """Order the represented source snapshots that were present for this occurrence."""
    retained = _ORDERED_DEPARTURE_ROSTER.get()
    if retained is not None:
        owner, roster, ordered = retained
        if host is owner and sources is roster.sources and source_zones == roster.source_zones:
            return ordered
    candidates = sources if sources is not None else host._semantic_event_sources()
    candidates = _visible_observers(host, candidates, source_zones, include_static=False)
    live = _LIVE_EVENT_ROSTER.get()
    if live is None or host is not live[0]:
        return sorted(candidates, key=_observing_source_order)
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

    if not semantic_events or not _needs_departure_observer_facts(host, {origin}):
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
    return capture_zone_trigger_snapshot(
        host, host._semantic_event_sources(zones=source_zones), skip_plain_hand=True,
    )


@characteristic_read_method
def capture_zone_trigger_snapshot(
    host: ZoneTriggerProcessingHost,
    candidates: Iterable[CardInstance],
    *, capture_lki: bool = True, skip_plain_hand: bool = False,
) -> DepartureTriggerSnapshot:
    """Detach the sources with one consistent pre-move characteristic read."""

    # Detached snapshots are keyed by physical object. Multiple roster
    # paths must not multiply an observer or overwrite a different incarnation.
    from .errors import StateInvariantError

    # Only pre-event capture consults live identity. Later discovery must
    # still see a detached observer that has since left or changed control.
    cards = getattr(getattr(host, "state", None), "cards", None)
    if isinstance(cards, Mapping):
        candidates = tuple(candidates)
        for source in candidates:
            current = cards.get(source.object_id)
            if current is source:
                continue
            if (current is None or current.logical_object_id != source.logical_object_id
                    or current.zone != source.zone or current.controller != source.controller
                    or current.phased_out != source.phased_out):
                raise StateInvariantError("Stale prior trigger observer")
    sources = _visible_observers(host, candidates, None, include_static=True, skip_plain_hand=skip_plain_hand)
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


def _has_visible_object_to_hand_or_library_subscriber(host) -> bool:
    semantics = getattr(host, "semantics", None)
    return semantics is not None and bool(
        semantics.programs_for_event(VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT)
        or semantics.programs_for_event(f"{VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT}.self")
    )


def batch_needs_departure_observer_facts(host, changes) -> bool:
    origins = {host.state.cards[object_id].zone for object_id, _ in changes}
    return _needs_departure_observer_facts(host, origins)


def _needs_departure_observer_facts(host, origins: set[str]) -> bool:
    """Use one pre-mutation snapshot policy for single and simultaneous moves."""
    return (
        bool(origins.intersection(("battlefield", "stack")))
        or (
            "graveyard" in origins
            and (_has_graveyard_departure_lookback(host) or _has_owned_zone_exile_subscriber(host)
                 or (getattr(host, "semantics", None) is not None
                     and any(host.semantics.programs_for_event("card.leave_graveyard"))))
        )
        or (
            bool(origins.intersection(("graveyard", _EXILE_ZONE, "command")))
            and _has_visible_object_to_hand_or_library_subscriber(host)
        )
    )


def _dispatch_live_event(host, event, context, pending, *participants, sources=None):
    from .rules.influence import trigger_observers
    from .rules.influence_snapshot import influence_snapshot

    if influence_snapshot(getattr(host, "state", None)) is not None:
        roster = host._semantic_event_sources() if sources is None else sources
        sources = trigger_observers(host, roster, *participants)
        if not sources:
            return
    options = {} if sources is None else {"sources": sources}
    host._dispatch_semantic_event(event, context, trigger_batch=pending, **options)


def _dispatch_after_move(host, event, context, pending, occurrence):
    from .rules.influence_snapshot import influence_snapshot

    # A graveyard departure belongs to the prior controller's scope even
    # when a different player controls the incoming permanent.
    leaving_graveyard = event == "card.leave_graveyard"
    subject = occurrence.previous_controller if leaving_graveyard else occurrence.current_controller
    if not leaving_graveyard and influence_snapshot(getattr(host, "state", None)) is not None and occurrence.destination == "battlefield":
        subject = _battle_subject(host, subject, host.state.cards.get(occurrence.object_id),
                                  occurrence.current_characteristics)
    _dispatch_live_event(host, event, context, pending, subject)


def _battle_subject(host, controller, card, characteristics):
    from .rules.influence import TriggerSubject

    protector = getattr(card, "battle_protector", None)
    if protector is not None and card.controller == controller:
        types, _, _ = host._type_parts(str(characteristics.get("type_line") or ""))
        if "battle" in types:
            return TriggerSubject(controller, protector)
    return controller


def _dispatch_before_move(
    host, departure: DepartureTriggerSnapshot, event, context, pending, *,
    occurrence: ZoneChangeOccurrence, characteristics=None,
):
    from .rules.influence import trigger_observers
    from .rules.influence_snapshot import influence_snapshot

    # The owner-only exile notification intentionally omits controller data.
    # Preserve the shared batch roster in unlimited games.
    sources = departure.sources
    if sources and influence_snapshot(getattr(host, "state", None)) is not None:
        subject = occurrence.previous_controller
        if occurrence.origin == "battlefield":
            prior = next((row for row in sources if row.object_id == occurrence.object_id), None)
            subject = _battle_subject(host, subject, prior, occurrence.previous_characteristics)
        sources = trigger_observers(host, sources, subject,
                                    source_zones=departure.source_zones)
    host._dispatch_semantic_event(
        event, context, sources=sources, source_zones=departure.source_zones,
        source_characteristics=departure.source_characteristics if characteristics is None else characteristics,
        trigger_batch=pending,
    )


def _dispatch_graveyard_departure_lookback(host, occurrence, context, departure, pending):
    if occurrence.card_object and not occurrence.token and _has_graveyard_departure_lookback(host):
        _dispatch_before_move(host, departure, GRAVEYARD_DEPARTURE_LOOKBACK_EVENT, context, pending, occurrence=occurrence)


@characteristic_read_method
def _damage_source_characteristics(host, source):
    from .rules.stack_damage_sources import capture_damage_source_characteristics
    from .rules.permanent_event_state import permanent_event_characteristics
    return permanent_event_characteristics(host,source,capture_damage_source_characteristics(host, source))




def dispatch_committed_discard_groups(host, occurrences, *, trigger_batch):
    """Collect one group notification for each player that actually discarded."""
    from .characteristic_evaluation import type_parts
    from .rules.discarded_card_exile import DISCARD_PLAY_CAPABILITY

    discarded = tuple(
        occurrence for occurrence in occurrences
        if occurrence.transition_kind is ZoneTransitionKind.DISCARD
        and occurrence.origin == 'hand' and occurrence.destination != 'hand'
    )
    counts = Counter(occurrence.owner for occurrence in discarded)
    if not counts or not event_has_capability_subscriber(host, DISCARD_BATCH_EVENT, DISCARD_BATCH_CAPABILITY):
        return
    from .zone_transition_model import PUBLIC_ZONES

    track_nonland = event_has_capability_subscriber(host, DISCARD_BATCH_EVENT, DISCARD_PLAY_CAPABILITY)
    track_lands = event_has_capability_subscriber(host, DISCARD_BATCH_EVENT, "life.change.effect")
    land_discarders = set()
    nonland_counts: Counter[str] = Counter()
    public_nonlands: dict[str, list[dict[str, object]]] = {}
    if track_nonland or track_lands:
        for occurrence in discarded:
            types, _, _ = type_parts(str(occurrence.previous_characteristics.get("type_line") or ""))
            if "land" in types:
                if track_lands:
                    arrival = host.state.cards.get(occurrence.object_id)
                    if occurrence.discard_was_revealed or (
                            occurrence.destination in PUBLIC_ZONES and arrival is not None and not arrival.face_down
                            and arrival.logical_object_id == occurrence.current_logical_object_id):
                        land_discarders.add(occurrence.owner)
                continue
            if not track_nonland:
                continue
            nonland_counts[occurrence.owner] += 1
            # Hidden-information safety: expose ONLY public graveyard arrivals,
            # never concealed-zone discards (e.g. Library of Leng to library top).
            if occurrence.destination == "graveyard" and occurrence.card_object:
                public_nonlands.setdefault(occurrence.owner, []).append({
                    "object_id": occurrence.object_id,
                    "ref": occurrence.card_ref,
                    "owner": occurrence.owner,
                    "zone_change_counter": occurrence.zone_change_counter,
                })
    for player, count in counts.items():
        context = {'previous_controller': player, 'discard_count': count}
        if track_lands:
            # Bind only the existence of a qualifying discard, never its concealed identity.
            context["discarded_land"] = player in land_discarders
        if track_nonland:
            context['nonland_discard_count'] = nonland_counts.get(player, 0)
            context['nonland_discard_graveyard_cards'] = list(public_nonlands.get(player, ()))
        _dispatch_live_event(host, DISCARD_BATCH_EVENT, context, trigger_batch, player)


def _same_counter_facts(sealed, original):
    return sealed == original and (
        original is None or all(type(count) is int for count in original.values())
    )


def _validate_arrival(card, occurrence, *, host=None, committed_reveals=(), superseded_arrival_of=None):
    from .errors import StateInvariantError

    cards = getattr(getattr(host, "state", None), "cards", None)
    if superseded_arrival_of is not None:
        if (isinstance(cards, Mapping) and cards.get(card.object_id) is not superseded_arrival_of) or (
            superseded_arrival_of.zone_change_counter <= card.zone_change_counter
        ):
            raise StateInvariantError("Mismatched committed zone event")
    elif isinstance(cards, Mapping) and cards.get(card.object_id) is not card:
        raise StateInvariantError("Mismatched committed zone event")
    # A valid destination alone cannot establish which incarnation left.
    # Stack-to-battlefield retains its identifier in reset_zone_change, and
    # CR 701.20d revealed self-graveyard shuffles advance once more on reorder.
    step = 2 if (
        occurrence.destination == "library"
        and card.is_card_object
        and (
            occurrence.discard_was_revealed
            or any(row.object_id == card.object_id
                   and row.logical_object_id == occurrence.previous_logical_object_id
                   for row in committed_reveals)
        )
    ) else 1
    if (isinstance(card, CardInstance) and isinstance(occurrence, ZoneChangeOccurrence)
            and occurrence.composition is None and occurrence.origin != occurrence.destination
            and (occurrence.origin, occurrence.destination) != ("stack", "battlefield")
            and (occurrence.zone_change_counter < step or occurrence.previous_logical_object_id
                 != f"{card.object_id}@{occurrence.zone_change_counter - step}")):
        raise StateInvariantError("Mismatched committed zone event")
    if (type(card.zone_change_counter) is not int or type(occurrence.zone_change_counter) is not int
            or occurrence.object_id != card.object_id or occurrence.current_controller != card.controller
            or occurrence.owner != card.owner or occurrence.card_ref != card.ref
            or occurrence.destination != card.zone
            or occurrence.current_logical_object_id != card.logical_object_id
            or occurrence.zone_change_counter != card.zone_change_counter
            or occurrence.token is not card.is_token or occurrence.card_object is not card.is_card_object
            or (occurrence.current_counters is not None
                and not _same_counter_facts(occurrence.current_counters, card.counters))):
        raise StateInvariantError("Mismatched committed zone event")


def dispatch_committed_batch_zone_events(
    host, snapshots, occurrences, *, trigger_batch, committed_reveals=(),
):
    """Dispatch each committed batch member against its sealed departure inputs."""
    from .rules.unpaid_creature_entry import capture_batch

    from .errors import StateInvariantError

    from .replacement.immutable import immutable_fingerprint

    # Reject a stale or reordered group before exposing even its first event.
    if len(snapshots) != len(occurrences):
        raise StateInvariantError("Incomplete zone event group")
    seen = set()
    for (card, departure), occurrence in zip(snapshots, occurrences, strict=True):
        _validate_arrival(card, occurrence, host=host, committed_reveals=committed_reveals)
        if (card.object_id in seen or occurrence.previous_controller != departure.controller
                or occurrence.previous_logical_object_id != departure.logical_object_id
                or occurrence.origin != departure.origin
                or occurrence.previous_attachments != departure.attachments
                or occurrence.previous_attached_to != departure.attached_to
                or any(immutable_fingerprint(getattr(occurrence, key)) != immutable_fingerprint(value)
                       for key, value in _committed_entry_facts(host, card, departure).items()
                       if value is not None or getattr(occurrence, key) is not None)
                or not _same_counter_facts(occurrence.previous_counters, departure.counters)
                or immutable_fingerprint(occurrence.previous_characteristics)
                != immutable_fingerprint(departure.characteristics)
                or immutable_fingerprint(occurrence.previous_copy_snapshot)
                != immutable_fingerprint(departure.copy_snapshot)):
            raise StateInvariantError("Mismatched committed zone event")
        seen.add(card.object_id)

    retained = None
    if snapshots:
        roster = snapshots[0][1].trigger_sources
        retained = host, roster, order_observing_trigger_sources(host, roster.sources, roster.source_zones)
    from .rules.unplayed_opponent_land_entry import (
        CAPABILITY as UNPLAYED_OPPONENT_LAND_CAPABILITY,
        qualifying_unplayed_opponent_land_batches,
    )

    unplayed_land_token = None
    if event_has_capability_subscriber(host, "permanent.enter", UNPLAYED_OPPONENT_LAND_CAPABILITY):
        entry_contexts = tuple(
            event.context
            for occurrence in occurrences
            for event in normalized_zone_trigger_events(occurrence)
            if event.kind == "permanent.enter"
        )
        if entry_contexts:
            import hashlib
            from .util import stable_json

            batch_key = hashlib.sha256(
                stable_json(
                    [
                        (o.object_id, o.zone_change_counter, o.current_controller)
                        for o in occurrences
                    ]
                ).encode("utf-8")
            ).hexdigest()
            batch_reps = {}
            for src in (roster.sources if snapshots else ()):
                ctrl = getattr(src, "controller", None)
                if type(ctrl) is str and ctrl and ctrl not in batch_reps:
                    batches = qualifying_unplayed_opponent_land_batches(
                        host, source_controller=ctrl, entries=entry_contexts,
                    )
                    if batches:
                        batch_reps[ctrl] = batches
            if batch_reps:
                unplayed_land_token = _UNPLAYED_LAND_BATCH.set((batch_key, batch_reps))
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
        if unplayed_land_token is not None:
            _UNPLAYED_LAND_BATCH.reset(unplayed_land_token)
    dispatch_committed_discard_groups(host, occurrences, trigger_batch=trigger_batch)
    from .rules.library_creature_arrival import dispatch_grouped_library_arrivals, dispatch_grouped_owned_land_arrivals

    dispatch_grouped_library_arrivals(host, occurrences, trigger_batch=trigger_batch)
    dispatch_grouped_owned_land_arrivals(host, occurrences, trigger_batch=trigger_batch)
    from .rules.hero_exile_batch import dispatch_hero_exile_batches

    dispatch_hero_exile_batches(host, occurrences, trigger_batch=trigger_batch)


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
            cast_option=occurrence.cast_option,
            paid_entry_copy=occurrence.paid_entry_copy,
            multikicker_paid=occurrence.multikicker_paid,
            paired_kicker_paid=occurrence.paired_kicker_paid,
            declared_cast_costs=occurrence.declared_cast_costs,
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
            **death_copy_dispatch_facts(host, departure, card.zone, transition_kind=occurrence.transition_kind),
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
    _dispatch_live_event(host, OPPONENT_SOURCE_DISCARD_EVENT,
        {**context, "previous_controller": occurrence.owner, "causing_player": causer.controller,
         "discarded_logical_object_id": occurrence.current_logical_object_id},
        trigger_batch, occurrence.owner, causer.controller, sources=(card,),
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
    from .gift_card_model import GIFT_CARD_PROMISE_FIELD, GiftCardPromise

    if raw_gift := card.annotations.get(GIFT_CARD_PROMISE_FIELD):
        gift = GiftCardPromise.from_dict(raw_gift)
        if gift.recipient is not None:
            context = {**context, "gift_cost_paid": True, "gift_recipient": gift.recipient}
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
    from .rules.unplayed_opponent_land_entry import (
        CAPABILITY as UNPLAYED_OPPONENT_LAND_CAPABILITY,
        is_played_land_entry_context,
    )

    if event_has_capability_subscriber(host, "permanent.enter", UNPLAYED_OPPONENT_LAND_CAPABILITY):
        updates = {"played_land": is_played_land_entry_context(context)}
        batch_state = _UNPLAYED_LAND_BATCH.get()
        if batch_state is not None and "event_id" not in context:
            updates["event_id"] = batch_state[0]
        context = {**context, **updates}
    return context


def _dispatch_live_entry_notifications(host, events, card, occurrence, pending):
    """Share reads across the live notifications of one committed entry."""
    first = events[0]
    first_context = _prepare_entry_notification(host, first.context, card, occurrence, pending)
    with committed_trigger_source_reads(host):
        for event in events:
            preceding_count = len(pending)
            context = first_context if event is first else event.context
            _dispatch_after_move(host, event.kind, context, pending, occurrence)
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
    committed_reveals: Sequence[Any] = (),
    superseded_arrival_of: CardInstance | None = None,
) -> None:
    """Detect represented events from immutable facts, then use CR 603.3."""

    # Batch dispatch already validated every arrival against its committed reveals.
    if occurrence.composition is None and not history_pre_recorded:
        _validate_arrival(
            card, occurrence, host=host,
            committed_reveals=committed_reveals,
            superseded_arrival_of=superseded_arrival_of,
        )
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
    # The normalizer emits entry notifications together at the end, including
    # for a move out of a graveyard. Dispatch prior events in their own frame.
    for index, event in enumerate(events):
        if event.kind == "permanent.enter":
            _dispatch_live_entry_notifications(host, events[index:], card, occurrence, pending)
            break
        if event.kind == OWNED_ZONE_EXILE_EVENT and not _has_owned_zone_exile_subscriber(host):
            continue
        if (
            event.kind == VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT
            and not _has_visible_object_to_hand_or_library_subscriber(host)
        ):
            continue
        context = event.context
        if event.kind == "card.leave_graveyard":
            _dispatch_graveyard_departure_lookback(host, occurrence, context, departure, pending)
        if event.kind == "card.enter_graveyard":
            from .semantic_runtime.turn_graveyard_loss import collect_turn_opponent_graveyard_losses

            collect_turn_opponent_graveyard_losses(host, context, pending)
        if event.kind == "card.discarded":
            from .rules.sacrifice_battlefield_return import capture_discard_graveyard_arrival

            context = capture_discard_graveyard_arrival(host, card, context, occurrence)
            _dispatch_opponent_source_discard(host, card, occurrence, context, pending)
        if event.kind == "permanent.sacrificed":
            from .rules.sacrifice_battlefield_return import capture_sacrifice_arrivals

            context = capture_sacrifice_arrivals(host, context, occurrence, composition_departures)
        if event.kind == "creature.dies":
            context = _capture_creature_death_context(host, occurrence, context, composition_departures, pending, event)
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
        if event.kind == "creature.dies":
            from .rules.bounty_counter_death_reward import collect_granted_death_rewards
            from .rules.departure_counter_copy import departure_counter_copy_context

            collect_granted_death_rewards(host, occurrence, context, pending)
            context = departure_counter_copy_context(host, event.kind, context, occurrence)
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
            _dispatch_before_move(host, departure, event.kind, context, pending, occurrence=occurrence, characteristics=characteristics)
        else:
            _dispatch_after_move(host, event.kind, context, pending, occurrence)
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
        from .turn_history import record_food_entry_history, stack_departure_treasure_mana_spent

        entry_treasure_spent = stack_departure_treasure_mana_spent(
            history,
            occurrence.origin,
            occurrence.previous_logical_object_id,
            token=bool(occurrence.token),
        )
        host._record_turn_history(
            "permanent_entered",
            actor=occurrence.current_controller,
            object_incarnation=(
                f"{occurrence.object_id}@{occurrence.zone_change_counter}"
            ),
            types=current_types,
            token=occurrence.token if getattr(history, "permanent_entry_token_history_version", None) == 1 else None,
            creature_subtypes=entry_subtypes,
            treasure_mana_spent=entry_treasure_spent,
        )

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


def _capture_creature_death_context(host, occurrence, context, composition_departures, pending, event):
    from .event_card_return import death_source_exile_context, event_library_departure_context
    _append_allocated_populate_triggers(host, occurrence, pending)

    from .rules.death_battlefield_return import death_battlefield_return_context
    from .rules.alone_combat_death_exile import (
        SNAPSHOT_FIELD as _ALONE_COMBAT_DEATH_SNAPSHOT,
    )

    context = death_source_exile_context(host, context, occurrence, composition_departures)
    context = death_battlefield_return_context(host, context, occurrence, composition_departures)
    if _ALONE_COMBAT_DEATH_SNAPSHOT in occurrence.previous_characteristics:
        context = {
            **context,
            "object_id": occurrence.object_id,
            _ALONE_COMBAT_DEATH_SNAPSHOT: dict(
                occurrence.previous_characteristics[_ALONE_COMBAT_DEATH_SNAPSHOT]
            ),
        }
    from .rules.entry_death_shrink import collect_entry_death_shrinks

    collect_entry_death_shrinks(host, context, pending)
    if composition_departures:
        context = event_library_departure_context(
            host, context, occurrence, composition_departures, event=event.kind,
        )
    return context
