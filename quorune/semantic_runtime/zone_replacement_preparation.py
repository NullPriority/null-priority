from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any, Mapping, Sequence

from ..card_program_faces import selected_face_id
from ..discard_effect_origin import DiscardEffectOrigin
from ..entry_counters import EffectEntryCounter
from ..replacement_effects import (
    AffectedObject,
    ReplaceableEvent,
    ReplacementChoiceRequired,
    ReplacementEffect,
    ReplacementEventBatch,
    advance_replacement_batch,
    replacement_choice,
)
from ..zone_trigger_events import ZoneTransitionKind
from .entry_control_opponent import prepare_controlled_entry_batch
from .zone_preparation_results import prepared_from_zone_event as _prepared_from_event
from .zone_replacement_model import (
    PreparedZoneChange,
    ZoneChangeReplacementResolution,
    ZoneChangeReplacementSnapshot,
    ZoneReplacementError,
)

if TYPE_CHECKING:
    from .zone_replacement_registry import ZoneReplacementHost


def prepare_zone_change_replacement(
    host: ZoneReplacementHost,
    card: Any,
    destination: str,
    *,
    sources: Sequence[Any] | None = None,
    source_zones: Mapping[str, str] | None = None,
    destination_controller: str | None = None,
    entry_characteristics: Mapping[str, Any] | None = None,
    effect_entry_counters: Sequence[EffectEntryCounter] = (),
    self_entry_counter_amounts: Mapping[str, int] | None = None,
    mana_colors_spent: Sequence[str] = (),
    requested_tapped: bool = False,
    entry_pay_life: bool = False,
    transition_kind: ZoneTransitionKind = ZoneTransitionKind.ORDINARY,
    selections: Sequence[str | None | Mapping[str, Any]] = (),
    prepared: PreparedZoneChange | None = None,
    error_type: type[Exception] = ZoneReplacementError,
    discard_effect_origin: DiscardEffectOrigin | None = None,
) -> PreparedZoneChange:
    """Resolve ambient destination replacements before a zone mutation."""

    if prepared is not None:
        record = host.card_record(card)
        prospective_name = str(
            (entry_characteristics or {}).get("name") or ""
        )
        entry_face_id = (
            selected_face_id(
                record,
                card,
                prospective_name=prospective_name or None,
            )
            if record is not None
            else "front"
        )
        effective_destination_controller = (
            destination_controller
            if destination_controller is not None
            else card.controller if card.zone == "stack" else card.owner
        )
        if (
            prepared.object_id != card.object_id
            or prepared.logical_object_id != card.logical_object_id
            or prepared.origin != card.zone
            or prepared.requested_destination != destination
            or prepared.destination_controller
            != effective_destination_controller
            or prepared.entry_face_id != entry_face_id
            or prepared.state_revision != host.state.revision
            or prepared.requested_tapped is not requested_tapped
            or prepared.requested_entry_pay_life is not entry_pay_life
            or prepared.transition_kind is not transition_kind
        ):
            raise error_type(
                "Prepared zone replacement does not match the proposed move"
            )
        if selections:
            raise error_type(
                "Replacement selections cannot modify a prepared zone move"
            )
        return prepared
    return prepare_zone_change_replacement_batch(
        host,
        ((card.object_id, destination),),
        destination_controllers=(
            {card.object_id: destination_controller}
            if destination_controller is not None
            else None
        ),
        entry_characteristics=(
            {card.object_id: entry_characteristics}
            if entry_characteristics is not None
            else None
        ),
        effect_entry_counters=(
            {card.object_id: tuple(effect_entry_counters)}
            if effect_entry_counters
            else None
        ),
        self_entry_counter_amounts=(
            {card.object_id: self_entry_counter_amounts}
            if self_entry_counter_amounts is not None
            else None
        ),
        mana_colors_spent=(
            {card.object_id: tuple(mana_colors_spent)}
            if mana_colors_spent
            else None
        ),
        requested_tapped={card.object_id: requested_tapped},
        entry_pay_life={card.object_id: entry_pay_life},
        transition_kinds={card.object_id: transition_kind},
        discard_effect_origin=discard_effect_origin,
        sources=sources,
        source_zones=source_zones,
        selections=selections,
        error_type=error_type,
    )[card.object_id]


def prepare_zone_change_replacement_batch(
    host: ZoneReplacementHost,
    changes: Sequence[tuple[str, str]],
    *,
    sources: Sequence[Any] | None = None,
    source_zones: Mapping[str, str] | None = None,
    destination_controllers: Mapping[str, str | None] | None = None,
    entry_characteristics: Mapping[
        str, Mapping[str, Any]
    ] | None = None,
    effect_entry_counters: Mapping[
        str, Sequence[EffectEntryCounter]
    ] | None = None,
    self_entry_counter_amounts: Mapping[
        str, Mapping[str, int]
    ] | None = None,
    mana_colors_spent: Mapping[str, Sequence[str]] | None = None,
    requested_tapped: Mapping[str, bool] | None = None,
    entry_pay_life: Mapping[str, bool | None] | None = None,
    transition_kinds: Mapping[str, ZoneTransitionKind] | None = None,
    selections: Sequence[str | None | Mapping[str, Any]] = (),
    error_type: type[Exception] = ZoneReplacementError,
    discard_effect_origin: DiscardEffectOrigin | None = None,
) -> dict[str, PreparedZoneChange]:
    """Resolve one immutable simultaneous batch before mutating any object."""
    from .zone_replacements import (
        capture_zone_change_replacement_snapshot,
        prepare_zone_change_replacement_snapshot as _prepare_snapshot_entry,
    )

    def capture(controllers):
        return capture_zone_change_replacement_snapshot(
            host, changes, destination_controllers=controllers, entry_characteristics=entry_characteristics,
            effect_entry_counters=effect_entry_counters, self_entry_counter_amounts=self_entry_counter_amounts,
            mana_colors_spent=mana_colors_spent, requested_tapped=requested_tapped,
            entry_pay_life=entry_pay_life, transition_kinds=transition_kinds, sources=sources,
            source_zones=source_zones, error_type=error_type, discard_effect_origin=discard_effect_origin,
        )

    return prepare_controlled_entry_batch(
        host, capture=capture, prepare=_prepare_snapshot_entry,
        destination_controllers=destination_controllers, selections=selections, error_type=error_type,
    )


def prepare_zone_change_replacement_snapshot(
    snapshot: ZoneChangeReplacementSnapshot,
    *,
    selections: Sequence[str | None | Mapping[str, Any]] = (),
    error_type: type[Exception] = ZoneReplacementError,
    event_ids: Mapping[str, str] | None = None,
    host=None,
    prospective_objects=None,
    prepare_entry_discards=True,
) -> dict[str, PreparedZoneChange]:
    """Resolve the captured zone choices and their staged life results."""
    from .zone_life_followup import prepare_zone_life_followups, split_zone_life_selections

    from .graveyard_exile import prepare_direct_token_results, split_direct_token_selections

    remaining, tokens = split_direct_token_selections(selections)
    zone, life = split_zone_life_selections(remaining)
    prepared = _prepare_zone_change_snapshot(
        snapshot, selections=zone, error_type=error_type, event_ids=event_ids, host=host,
        prospective_objects=prospective_objects, prepare_entry_discards=prepare_entry_discards,
    )
    _reserve_prepared_entry_costs(snapshot, prepared, error_type)
    prepared = prepare_zone_life_followups(host, prepared, life, error_type=error_type)
    return prepare_direct_token_results(host, prepared, tokens, error_type=error_type)


def _reserve_prepared_entry_costs(snapshot, prepared, error_type):
    """Check the union of nested payments against the original simultaneous moves."""
    from ..replacement.model import ReplacementEffectError
    from .zone_replacement_inputs import snapshot_entry_scope

    from .zone_life_followup import _all_zone_plans

    # Share the life planner's traversal, omitting only each top-level move.
    payments = tuple(
        child.object_id for root in prepared.values()
        for child in _all_zone_plans((root,)) if child is not root
    )
    if payments:
        try:
            snapshot_entry_scope(snapshot).reserve_zone_changes(payments)
        except ReplacementEffectError as exc:
            # A hidden payment identity must never be included in a choice error.
            raise error_type("Simultaneous entry costs require distinct available objects") from exc


def _prepare_zone_change_snapshot(
    snapshot: ZoneChangeReplacementSnapshot, *, selections=(), error_type=ZoneReplacementError,
    event_ids=None, host=None, prospective_objects=None, prepare_entry_discards=True,
):
    """Resolve only zone choices, including their nested entry costs."""
    from .zone_replacements import zone_change_snapshot_events

    if not isinstance(snapshot, ZoneChangeReplacementSnapshot):
        raise error_type(
            "Zone replacement preparation requires an immutable snapshot"
        )
    if event_ids is not None:
        refs = {subject.object_ref for subject in snapshot.subjects}
        if (not isinstance(event_ids, Mapping) or set(event_ids) != refs
                or len(refs) != len(snapshot.subjects)
                or any(type(value) is not str or not value for value in event_ids.values())
                or len(set(event_ids.values())) != len(event_ids)):
            raise error_type('Explicit zone event identities must cover each original subject exactly once')
    denied = tuple(subject for subject in snapshot.subjects if subject.entry_admission is not None
                   and subject.entry_admission.prohibited)
    if denied:
        from .zone_replacement_inputs import zone_change_snapshot_event

        prepared = {}
        for subject in denied:
            event = zone_change_snapshot_event(snapshot, subject)
            unchanged = replace(
                event, event_id=event.event_id if event_ids is None else event_ids[subject.object_ref],
                payload={**event.payload, "destination": subject.origin},
            )
            prepared[subject.object_id] = _prepared_from_event(
                subject, unchanged, state_revision=snapshot.revision, event_sequence=snapshot.event_sequence,
                effects=(), journal=(),
            )
        admitted = tuple(subject for subject in snapshot.subjects if subject not in denied)
        if not admitted:
            if selections:
                raise error_type("A prohibited entry has no replacement choice")
            return prepared
        admitted_event_ids = None if event_ids is None else {
            subject.object_ref: event_ids[subject.object_ref]
            for subject in admitted if subject.object_ref in event_ids
        }
        # The caller stages life choices once across the whole prepared batch.
        return {**prepared, **_prepare_zone_change_snapshot(
            replace(snapshot, subjects=admitted), selections=selections, error_type=error_type,
            event_ids=admitted_event_ids, host=host, prospective_objects=prospective_objects,
            prepare_entry_discards=prepare_entry_discards,
        )}
    from .entry_cost_preparation import prepare_special_entry_costs
    costs = prepare_special_entry_costs(snapshot, host=host, selections=selections,
        error_type=error_type, prospective_objects=prospective_objects, event_ids=event_ids,
        prepare_entry_discards=prepare_entry_discards)
    if costs is not None:
        return costs
    events = zone_change_snapshot_events(snapshot)
    if event_ids is not None:
        events = tuple(replace(event, event_id=event_ids[event.payload['object_ref']]) for event in events)
    applicable = tuple(
        (subject, event)
        for subject, event in zip(snapshot.subjects, events, strict=True)
        if replacement_choice(event, snapshot.effects) is not None
    )
    if not applicable:
        if selections:
            raise error_type(
                "Replacement selections were supplied without an applicable "
                "zone-change replacement"
            )
        return {
            subject.object_id: _prepared_from_event(
                subject,
                event,
                state_revision=snapshot.revision,
                event_sequence=snapshot.event_sequence,
                effects=snapshot.effects,
                journal=(),
            )
            for subject, event in zip(snapshot.subjects, events, strict=True)
        }
    applicable_subjects = tuple(subject for subject, _event in applicable)
    applicable_events = tuple(event for _subject, event in applicable)
    progress = advance_replacement_batch(
        ReplacementEventBatch(
            batch_id=(
                f"replacement:zone.batch:{snapshot.revision}:"
                f"{snapshot.event_sequence + 1}"
            ),
            events=applicable_events,
            apnap_order=snapshot.apnap_order,
        ),
        snapshot.effects,
        selections=tuple(selections),
        allow_bound_single_event=event_ids is not None,
    )
    if progress.pending is not None:
        raise ReplacementChoiceRequired(
            batch=progress.batch,
            effects=snapshot.effects,
            pending=progress.pending,
        )
    prepared: dict[str, PreparedZoneChange] = {
        subject.object_id: _prepared_from_event(
            subject,
            event,
            state_revision=snapshot.revision,
            event_sequence=snapshot.event_sequence,
            effects=snapshot.effects,
            journal=(),
        )
        for subject, event in zip(snapshot.subjects, events, strict=True)
    }
    for subject, event in zip(
        applicable_subjects,
        progress.batch.events,
        strict=True,
    ):
        event_journal = tuple(
            selection
            for selection in progress.batch.journal
            if selection.event_id == event.event_id
        )
        prepared[subject.object_id] = _prepared_from_event(
            subject,
            event,
            state_revision=snapshot.revision,
            event_sequence=snapshot.event_sequence,
            effects=snapshot.effects,
            journal=event_journal,
        )
    return prepared


def resolve_zone_change_replacements(
    *,
    event_id: str,
    object_id: str,
    owner: str,
    controller: str | None,
    origin: str,
    destination: str,
    is_card_object: bool,
    effects: Sequence[ReplacementEffect],
    apnap_order: Sequence[str],
    selections: Sequence[str | None | Mapping[str, Any]] = (),
    object_ref: str | None = None,
    logical_object_id: str | None = None,
    object_types: Sequence[str] = (),
    destination_controller: str | None = None,
) -> ZoneChangeReplacementResolution:
    event = ReplaceableEvent(
        event_id=event_id,
        kind="zone.change",
        affected_player=None,
        affected_object=AffectedObject(
            object_id=object_id,
            owner=owner,
            controller=controller,
        ),
        payload={
            "origin": origin,
            "destination": destination,
            "destination_controller": (
                destination_controller
                if destination_controller is not None
                else controller
            ),
            "object_kind": "card" if is_card_object else "noncard",
            "object_ref": object_ref or object_id,
            "object_types": sorted(set(object_types)),
            "logical_object_id": logical_object_id or object_id,
            "owner": owner,
        },
    )
    progress = advance_replacement_batch(
        ReplacementEventBatch(
            batch_id=f"replacement:{event_id}",
            events=(event,),
            apnap_order=tuple(apnap_order),
        ),
        tuple(effects),
        selections=tuple(selections),
    )
    resolved_event = progress.batch.events[0]
    return ZoneChangeReplacementResolution(
        batch=progress.batch,
        event=resolved_event,
        effects=tuple(effects),
        journal=progress.batch.journal,
        pending=progress.pending,
    )
