from __future__ import annotations

"""Selection, snapshot, and resolution helpers extracted from public_zone_moves."""

from typing import TYPE_CHECKING, Any, Iterable, Mapping, Sequence

from .object_query import ObjectDescription, ObjectDomain, ObjectQueryResult, query_objects
from .rules.committed_quantity_followups import CommittedQuantityFollowup
from .rules.different_name_graveyard_return import chosen_permanents_have_different_names, graveyard_front_faces
from .rules.public_exile_result_model import PublicExileFollowup

if TYPE_CHECKING:
    from .public_zone_moves import (
        FixedMixedZoneExileSpec,
        PublicZoneMoveHost,
        PublicZoneMoveQuery,
        PublicZoneMoveSetSpec,
        PublicZoneMoveSnapshot,
    )


def _relation_seat(
    row: ObjectQueryResult,
    spec: PublicZoneMoveSetSpec,
) -> str:
    from . import public_zone_moves as _pzm

    return (
        row.controller
        if spec.relation_axis is _pzm.PublicZoneRelationAxis.CONTROLLER
        else row.owner
    )


def select_public_zone_move_objects(
    rows: Iterable[ObjectQueryResult],
    spec: PublicZoneMoveSetSpec,
    *,
    actor: str,
    active_seats: Iterable[str],
    apnap_order: Iterable[str],
    source_ref: str | None = None,
) -> tuple[ObjectQueryResult, ...]:
    """Select and APNAP-order one immutable public-origin object set."""
    from . import public_zone_moves as _pzm

    if not isinstance(spec, _pzm.PublicZoneMoveSetSpec):
        raise _pzm.PublicZoneMoveError("Public zone-move selection requires a typed set")
    _pzm._nonempty(actor, field="Public zone-move actor")
    active = tuple(active_seats)
    order = tuple(apnap_order)
    if (
        actor not in active
        or len(active) != len(set(active))
        or len(order) != len(active)
        or set(order) != set(active)
    ):
        raise _pzm.PublicZoneMoveError("Public zone-move selection requires a complete APNAP view")
    if spec.exclude_source:
        _pzm._nonempty(source_ref, field="Public zone-move source")
    order_index = {seat: index for index, seat in enumerate(order)}
    # The closed set already requires query.zones to equal its origin. A
    # graveyard card needs a physical card row, while permanents include tokens.
    predicate = (
        ObjectDescription(spec.query, ObjectDomain.CARD)
        if spec.origin is _pzm.PublicZoneOrigin.GRAVEYARD
        else spec.query
    )
    selected = query_objects(tuple(rows), predicate)
    if spec.seat_relation is _pzm.PublicZoneSeatRelation.ACTOR:
        selected = tuple(row for row in selected if _relation_seat(row, spec) == actor)
    elif spec.seat_relation is _pzm.PublicZoneSeatRelation.OPPONENTS:
        selected = tuple(row for row in selected if _relation_seat(row, spec) != actor)
    elif spec.seat_relation is _pzm.PublicZoneSeatRelation.TARGET_PLAYER:
        if spec.target_seat not in active:
            raise _pzm.PublicZoneMoveError("Public zone-move target player is no longer active")
        selected = tuple(row for row in selected if _relation_seat(row, spec) == spec.target_seat)
    elif spec.seat_relation is _pzm.PublicZoneSeatRelation.TARGET_PLAYERS:
        from .target_cardinality import ordered_selected_players

        try:
            seats = ordered_selected_players(spec.target_seats, order)
        except ValueError as exc:
            raise _pzm.PublicZoneMoveError(str(exc)) from exc
        selected = tuple(row for row in selected if _relation_seat(row, spec) in seats)
    if spec.exclude_source:
        selected = tuple(row for row in selected if row.ref != source_ref)
    if spec.announced_mana_value_max is not None:
        selected = tuple(row for row in selected if row.mana_value <= spec.announced_mana_value_max)
    if spec.schema_version == _pzm.PUBLIC_NEGATIVE_POWER_EXILE_VERSION:
        if any(type(row.effective_power) is not int for row in selected):
            raise _pzm.PublicZoneMoveError("Negative-power exile requires exact current creature power")
        selected = tuple(row for row in selected if row.effective_power < 0)
    if spec.graveyard_power is not None:
        if any(type(row.effective_power) is not int for row in selected):
            raise _pzm.PublicZoneMoveError("Graveyard power return requires exact current creature-card power")
        selected = tuple(
            row
            for row in selected
            if spec.graveyard_power.permits(power=row.effective_power, toughness=row.effective_toughness)
        )
    if any(
        _relation_seat(row, spec) not in order_index
        or not row.object_id
        or not row.logical_object_id
        or not row.ref
        or row.phased_out
        for row in selected
    ):
        raise _pzm.PublicZoneMoveError("Public zone-move query returned an invalid identity")
    by_logical_id: dict[str, ObjectQueryResult] = {}
    for row in selected:
        previous = by_logical_id.get(row.logical_object_id)
        if previous is not None and previous.object_id != row.object_id:
            raise _pzm.PublicZoneMoveError("Public zone-move query repeated one logical object")
        by_logical_id[row.logical_object_id] = row
    return tuple(
        sorted(
            by_logical_id.values(),
            key=lambda row: (
                order_index[_relation_seat(row, spec)],
                row.logical_object_id,
                row.object_id,
                row.ref,
            ),
        )
    )


def snapshot_public_zone_move_set(
    query: PublicZoneMoveQuery,
    *,
    actor: str,
    spec: PublicZoneMoveSetSpec,
    source_ref: str | None = None,
    object_rows: Sequence[ObjectQueryResult] | None = None,
) -> PublicZoneMoveSnapshot:
    from . import public_zone_moves as _pzm

    rows = query.public_zone_move_object_rows(actor) if object_rows is None else object_rows
    if spec.chosen_cards:
        choices = {card.object_id: card for card in spec.chosen_cards}
        rows = tuple(row for row in rows if row.object_id in choices and choices[row.object_id].matches_row(row))
    selected = select_public_zone_move_objects(
        rows,
        spec,
        actor=actor,
        active_seats=query.public_zone_move_active_seats(),
        apnap_order=query.public_zone_move_apnap_order(),
        source_ref=source_ref,
    )
    if spec.is_different_name_graveyard_return and (
        len(selected) != len(spec.chosen_cards)
        or any(not row.physical_card for row in selected)
        or not chosen_permanents_have_different_names(
            tuple((row.ref, query.public_zone_move_rules_names(row)) for row in selected)
        )
    ):
        raise _pzm.PublicZoneMoveError("The sealed group lost a graveyard incarnation or shares a rules name")
    if spec.same_name_target is not None:
        from .rules.same_name_zone_moves import select_same_name_zone_rows

        selected = select_same_name_zone_rows(query, spec, selected)
    if spec.cast_spell_names is not None:
        names = set(_pzm.checked_spell_names(spec.cast_spell_names))
        selected = tuple(row for row in selected if not names.isdisjoint(query.public_zone_move_rules_names(row)))
    return _pzm.PublicZoneMoveSnapshot(
        spec=spec,
        objects=tuple(_pzm.PublicZoneMoveObject.from_row(row) for row in selected),
    )


def _exile_followup_rows(host, actor, spec, followup):
    from . import public_zone_moves as _pzm
    from .characteristic_query_boundary_model import public_zone_front_faces_enabled

    if not isinstance(followup, PublicExileFollowup):
        raise _pzm.PublicZoneMoveError("Graveyard exile follow-up requires the current public face view")
    followup.validate_move(spec)
    if followup.schema_version in {2, 3, 4}:
        return tuple(row for row in host.public_zone_move_object_rows(actor) if row.zone == "battlefield")
    if not public_zone_front_faces_enabled(getattr(host.state, "characteristic_query_boundary_version", None)):
        raise _pzm.PublicZoneMoveError("Graveyard exile follow-up requires the current public face view")
    return tuple(
        row
        for row in host.public_zone_move_object_rows(actor)
        if row.zone == "graveyard" and getattr(host.state.cards.get(row.object_id), "is_card_object", False)
    )


def _committed_exile_count(snapshot, rows, moved, followup) -> int:
    selected = {value.object_id: value.logical_object_id for value in snapshot.objects}
    counted = {row.object_id for row in query_objects(rows, followup.query)} & selected.keys()
    return len(
        {
            card.object_id
            for card in moved
            if card.object_id in counted
            and card.logical_object_id != selected[card.object_id]
            and (card.zone != "battlefield" if followup.schema_version == 2 else card.zone == "exile")
        }
    )


def _same_turn_graveyard_return_rows(host, actor, spec):
    from . import public_zone_moves as _pzm
    from .public_history_query_model import matching_public_history_events

    refs = spec.target_refs
    if spec.schema_version in _pzm.TARGETED_SAME_TURN_GRAVEYARD_RETURN_VERSIONS:
        if not isinstance(refs, tuple):
            raise _pzm.PublicZoneMoveError("Targeted arrival return must use the revalidated target set")
        if not refs:
            return ()
    events = matching_public_history_events(
        host.state, actor, _pzm.same_turn_graveyard_return_history_query(spec.seat_relation)
    )
    if events is None:
        raise _pzm.PublicZoneMoveError("Current battlefield-to-graveyard arrival history is unavailable")
    arrivals = {(event.actor, event.object_incarnation) for event in events}
    return tuple(
        row
        for row in host.public_zone_move_object_rows(actor)
        if row.zone == "graveyard"
        and (row.owner, row.logical_object_id) in arrivals
        and (refs is None or row.ref in refs)
    )


def resolve_fixed_mixed_zone_exile(
    host, *, actor, spec, reason, replacement_selections=(), triggered_movement_cause=None
):
    """Select the entire fixed hidden and public batch inside the authoritative owner."""
    from . import public_zone_moves as _pzm

    if spec.scope is _pzm.MixedZoneExileScope.CONTROLLER_HAND_DRAW_AND_PLAY:
        from .rules.controller_hand_exile import resolve_controller_hand_exile

        return resolve_controller_hand_exile(host, actor, reason, replacement_selections)
    from .zone_transitions import ZoneTransitionOwner

    public_types = frozenset({"artifact", "creature", "land"})
    live = frozenset(host.active_seats)
    affected = set()
    for seat in live:
        for zone in ("hand", "graveyard"):
            affected.update(
                object_id
                for object_id in host.state.players[seat].zones[zone]
                if host.state.cards[object_id].is_card_object
            )
    if spec.scope is _pzm.MixedZoneExileScope.ARTIFACTS_CREATURES_LANDS_HANDS_AND_GRAVEYARDS:
        for card in host.state.cards.values():
            if card.zone != "battlefield" or card.phased_out:
                continue
            types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
            if not public_types.isdisjoint(types):
                affected.add(card.object_id)
    changes = tuple((object_id, "exile") for object_id in sorted(affected))
    owners = tuple(sorted({host.state.cards[object_id].owner for object_id in affected}))
    if changes or replacement_selections:
        ZoneTransitionOwner(host).move_cards_simultaneously(
            changes,
            reason=reason,
            log=False,
            replacement_selections=replacement_selections,
            **({"triggered_movement_cause": triggered_movement_cause} if triggered_movement_cause is not None else {}),
        )
    host._log(
        actor,
        "effect.fixed_mixed_zone_exile",
        "Moved the fixed mixed-zone batch toward exile.",
        {"scope": spec.scope.value, "affected_count": len(changes)},
        importance=2,
        changed_players=owners,
        changed_objects=tuple(
            object_id
            for object_id, _ in changes
            if host.state.cards[object_id].zone == "exile" and not host.state.cards[object_id].face_down
        ),
    )
    return len(changes)


def _resolving_spell_source(host, actor, *, assimilation=None, source_ref=None):
    from . import public_zone_moves as _pzm
    from .continuous_effect_state import ResolutionEffectSource
    from .rules.public_zone_move_capability_shapes import (
        artifact_haste_return_program_dependencies, targeted_same_turn_graveyard_return_runtime_dependencies,
    )

    item = host.state.stack[-1] if host.state.stack else None
    if (
        item is None
        or item.kind not in {"spell", "spell_copy"}
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise _pzm.PublicZoneMoveError("The graveyard return requires its original resolving spell")
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise _pzm.PublicZoneMoveError("The graveyard return lost its original trusted spell program")
    if assimilation is not None:
        from .rules.opponent_graveyard_trigger_return import ARRIVAL_CAPABILITY, validate_opponent_arrival_stack_schema
        from .selection.target_query import target_identity_matches_snapshot

        try:
            required = targeted_same_turn_graveyard_return_runtime_dependencies(program)
            validate_opponent_arrival_stack_schema(program, item, item.context.get("target_schema_override"), host.seats)
        except (ValueError, TypeError, KeyError) as exc:
            raise _pzm.PublicZoneMoveError("The original graveyard assimilation is malformed") from exc
        if (ARRIVAL_CAPABILITY not in required or not set(required).issubset(program.capability_dependencies)
                or item.context.get("targets_revalidated") is not True or source_ref != host._stack_source_ref(item)
                or assimilation.target_refs != tuple(ref for ref in item.targets if ref is not None)
                or item.targets and not assimilation.target_refs
                or any(not target_identity_matches_snapshot(host, ref, item.context["target_snapshots"][ref])
                       for ref in assimilation.target_refs)):
            raise _pzm.PublicZoneMoveError("Assimilation lost its original source or revalidated targets")
    elif not artifact_haste_return_program_dependencies(program):
        raise _pzm.PublicZoneMoveError("Artifact haste return lost its original trusted spell program")
    card = host.state.cards.get(item.card_object_id) if item.kind == "spell" else None
    if card is None:
        return ResolutionEffectSource(item.ref)
    return ResolutionEffectSource(item.ref, card.object_id, card.logical_object_id, card.ref)


def _grant_artifact_arrival_haste(host, source, snapshot, moved):
    from .continuous_effect_state import (
        ContinuousOperation,
        Layer,
        create_resolution_continuous_effect,
    )

    originals = {value.object_id: value.logical_object_id for value in snapshot.objects}
    arrivals = tuple(
        card
        for card in moved
        if card.zone == "battlefield"
        and card.object_id in originals
        and originals[card.object_id] != card.logical_object_id
    )
    if arrivals:
        create_resolution_continuous_effect(
            host,
            source=source,
            targets=arrivals,
            layer=Layer.ABILITY,
            sublayer="6",
            operations=(ContinuousOperation("add_ability", "Haste"),),
        )


def _require_current_move_snapshot(
    host: PublicZoneMoveHost, spec: PublicZoneMoveSetSpec, snapshot: PublicZoneMoveSnapshot,
) -> None:
    from . import public_zone_moves as _pzm
    from .object_query import requested_controller

    for value in snapshot.objects:
        card = host.state.cards.get(value.object_id)
        if (
            card is None
            or card.logical_object_id != value.logical_object_id
            or card.ref != value.ref
            or card.owner != value.owner
            or requested_controller(card) != value.controller
            or (spec.destination is _pzm.PublicZoneDestination.COMMAND and not card.is_commander)
            or card.zone != spec.origin.value
            or card.phased_out
            or (
                spec.origin is _pzm.PublicZoneOrigin.GRAVEYARD
                and not bool(getattr(card, "is_card_object", True))
            )
        ):
            raise _pzm.PublicZoneMoveError("Public zone-move snapshot became stale before commit")


def resolve_public_zone_move_set(
    host: PublicZoneMoveHost,
    *,
    actor: str,
    spec: PublicZoneMoveSetSpec | FixedMixedZoneExileSpec,
    reason: str,
    source_ref: str | None = None,
    replacement_selections: Sequence[str | Mapping[str, Any]] = (),
    followup: PublicExileFollowup | None = None,
    aura_target_refs: Mapping[str, str] | None = None,
    triggered_movement_cause=None,
) -> PublicZoneMoveSnapshot | CommittedQuantityFollowup | int:
    """Resolve a fixed public set through the canonical simultaneous owner."""
    from . import public_zone_moves as _pzm

    _pzm._nonempty(actor, field="Public zone-move actor")
    _pzm._nonempty(reason, field="Public zone-move reason")
    if isinstance(spec, _pzm.FixedMixedZoneExileSpec):
        if followup is not None or aura_target_refs is not None:
            raise _pzm.PublicZoneMoveError("Mixed-zone exile permits one move without a follow-up or Aura choices")
        return resolve_fixed_mixed_zone_exile(
            host,
            actor=actor,
            spec=spec,
            reason=reason,
            replacement_selections=replacement_selections,
            triggered_movement_cause=triggered_movement_cause,
        )
    if aura_target_refs is not None and (
        spec.schema_version not in _pzm.PUBLIC_AURA_ENTRY_VERSIONS
        or spec.destination is not _pzm.PublicZoneDestination.BATTLEFIELD
    ):
        raise _pzm.PublicZoneMoveError("Aura entry selections require version-three battlefield entry")
    assimilation_source = None
    if spec.schema_version == _pzm.TARGET_PLAYER_COMMANDER_RETURN_VERSION and (
        actor != spec.target_seat or not source_ref or replacement_selections or followup is not None
    ):
        raise _pzm.PublicZoneMoveError("Only the target player returns the entire controlled commander set")
    if spec.schema_version == _pzm.OPPONENT_GRAVEYARD_ASSIMILATION_VERSION:
        if followup is not None or triggered_movement_cause is not None:
            raise _pzm.PublicZoneMoveError("Assimilation requires one direct resolving spell instruction")
        assimilation_source = _resolving_spell_source(host, actor, assimilation=spec, source_ref=source_ref)
    haste_source = None
    if spec.schema_version == _pzm.PUBLIC_ARTIFACT_HASTE_RETURN_VERSION:
        if followup is not None:
            raise _pzm.PublicZoneMoveError("Artifact haste return has one fixed battlefield result")
        haste_source = _resolving_spell_source(host, actor)
    rows = _exile_followup_rows(host, actor, spec, followup) if followup is not None else None
    if spec.schema_version in _pzm.SAME_TURN_GRAVEYARD_RETURN_VERSIONS:
        rows = _same_turn_graveyard_return_rows(host, actor, spec)
    snapshot = snapshot_public_zone_move_set(
        host, actor=actor, spec=spec, source_ref=source_ref, object_rows=rows
    )
    _require_current_move_snapshot(host, spec, snapshot)
    entry_inputs = {}
    if assimilation_source is not None:
        from .rules.borg_entry_setting import graveyard_entry_inputs
        from .team import TeamLedger

        teams = TeamLedger.read(host.state)
        owners = {value.owner for value in snapshot.objects}
        if (len(owners) != len(snapshot.objects) or any(not teams.are_opponents(actor, owner) for owner in owners)
                or {value.ref for value in snapshot.objects} != set(spec.target_refs)):
            raise _pzm.PublicZoneMoveError("Assimilation requires exactly the revalidated opposing graveyard cards")
        if snapshot.objects:
            entry_inputs = graveyard_entry_inputs(assimilation_source, actor, snapshot.objects)
    moved = ()
    if snapshot.objects:
        from .zone_transitions import ZoneTransitionOwner

        controllers = (
            {
                value.object_id: (
                    actor
                    if spec.battlefield_controller is _pzm.PublicBattlefieldController.ACTOR
                    else value.owner
                )
                for value in snapshot.objects
            }
            if spec.destination is _pzm.PublicZoneDestination.BATTLEFIELD
            else None
        )
        front_faces = graveyard_front_faces(host, snapshot.objects) if spec.is_different_name_graveyard_return else {}
        putters = None if controllers is None else (
            controllers if spec.cast_spell_names is not None else dict.fromkeys(controllers, actor)
        )
        exiling = (
            {value.object_id: actor for value in snapshot.objects}
            if spec.destination is _pzm.PublicZoneDestination.EXILE
            else None
        )
        moved = ZoneTransitionOwner(host).move_cards_simultaneously(
            tuple((value.object_id, spec.destination.value) for value in snapshot.objects),
            reason=reason,
            log=False,
            tapped=(
                spec.battlefield_tapped
                if spec.destination is _pzm.PublicZoneDestination.BATTLEFIELD
                else None
            ),
            destination_controllers=controllers,
            putting_players=putters,
            exiling_controllers=exiling,
            **({"triggered_movement_cause": triggered_movement_cause} if triggered_movement_cause is not None else {}),
            **({"aura_target_refs": aura_target_refs} if aura_target_refs is not None else {}),
            **({"entry_faces": front_faces} if front_faces else {}),
            **({"command_return": snapshot}
               if spec.schema_version == _pzm.TARGET_PLAYER_COMMANDER_RETURN_VERSION else {}),
            **entry_inputs,
            replacement_selections=replacement_selections,
        )
    host._log(
        actor,
        "effect.public_zone_move_set",
        f"Moved {len(snapshot.objects)} public object(s) toward {spec.destination.value}.",
        {
            "snapshot_fingerprint": snapshot.fingerprint,
            "affected_count": len(snapshot.objects),
            "origin": spec.origin.value,
            "requested_destination": spec.destination.value,
            "reason": reason,
        },
        importance=2,
        changed_objects=tuple(value.object_id for value in snapshot.objects),
        changed_players=tuple(sorted({value.owner for value in snapshot.objects})),
    )
    if haste_source is not None:
        _grant_artifact_arrival_haste(host, haste_source, snapshot, moved)
    if followup is not None:
        if followup.schema_version == 3:
            from .rules.affected_library_search_batch import committed_exile_land_search

            original = {obj.object_id: obj for obj in snapshot.objects}
            committed = tuple(
                card.object_id
                for card in moved
                if card.zone == "exile"
                and card.object_id in original
                and card.logical_object_id != original[card.object_id].logical_object_id
            )
            return committed_exile_land_search(host, actor, (original[oid].controller for oid in committed))
        return followup.from_committed_count(
            _committed_exile_count(snapshot, rows, moved, followup), target_player=spec.target_seat
        )
    return snapshot
