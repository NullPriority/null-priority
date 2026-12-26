"""Resolve moves linked to the original object incarnation."""

from __future__ import annotations

from random import Random
from typing import Any, Mapping, Sequence

from ..errors import GameRuleError
from ..event_card_return import (
    EVENT_LIBRARY_MOVE_VERSION,
    apply_death_source_exile, has_death_source_exile,
    available_event_library_components,
    is_event_hand_return, is_event_library_move,
    validate_event_hand_return, validate_event_library_move,
)
from ..impulse_access import grant_temporary_cast_permission
from ..impulse_access_model import TemporaryCastPermissionError, TemporaryCastPermissionGrant
from ..zone_object_cleanup import resolve_zone_object_cleanup_group
from ..zone_trigger_events import ZoneTransitionKind


def commit_resolved_zone_movement(
    host, card, effect, *, destination, reason, transition_kind,
    discard_origin=None, putting_player=None, actor=None,
):
    """Apply a resolved movement through the ordinary zone transition owner."""
    if "hand_entry_query" in effect:
        from ..hand_entry_queries import uses_distinct_land_entry

        if uses_distinct_land_entry(effect["hand_entry_query"]):
            from ..hand_entry_move import distinct_land_hand_entry_intent

            if (actor is None or card.zone != "hand" or destination != "battlefield"
                    or putting_player != actor or transition_kind is not ZoneTransitionKind.ORDINARY):
                raise GameRuleError("Conditional entry counters require the selected hand-to-battlefield move")
            host.move_object_intent(distinct_land_hand_entry_intent(host, card, effect, actor=actor, reason=reason))
            return host.state.cards[card.object_id]
    if transition_kind is ZoneTransitionKind.SACRIFICE:
        from ..sacrifice_prohibition_model import sacrifice_is_prohibited

        if sacrifice_is_prohibited(host.state, card):
            return None
    cause = None
    move = host.move_card
    if actor is not None and card.zone == "battlefield" and (destination == "exile" or transition_kind is ZoneTransitionKind.SACRIFICE):
        from ..semantic_runtime.triggered_token_movement import denies_triggered_token_move, protected_move_cause_from_effect
        from ..zone_transitions import ZoneTransitionOwner

        cause = protected_move_cause_from_effect(host, effect, actor)
        if denies_triggered_token_move(host, card, destination, transition_kind, cause):
            return None
        if cause is not None:
            move = ZoneTransitionOwner(host).move_card
    from ..aura.runtime import effect_aura_target_ref

    return move(
        card.object_id,
        destination,
        **({"triggered_movement_cause": cause} if cause is not None else {}),
        **({"discard_effect_origin": discard_origin} if discard_origin is not None else {}),
        **({"putting_player": putting_player} if putting_player is not None else {}),
        controller=effect.get("controller"),
        tapped=bool(effect["tapped"]) if "tapped" in effect else None,
        position=effect["position"] if effect.get("position") is not None else "top",
        reason=reason,
        semantic_events=True,
        transition_kind=transition_kind,
        replacement_selections=tuple(effect.get("_replacement_selections") or ()),
        aura_target_ref=effect_aura_target_ref(effect),
    )


def apply_shuffle_into_library(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.death_counter_shuffle import DEATH_COUNTER_SHUFFLE_FIELD, resolve_departure_shuffle
    from ..rules.owner_library_position_shapes import END_STEP_SOURCE_OWNER_SHUFFLE_FIELD, resolve_end_step_source_owner_shuffle

    if END_STEP_SOURCE_OWNER_SHUFFLE_FIELD in effect:
        try:
            resolved = resolve_end_step_source_owner_shuffle(host, effect, actor=actor)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        if resolved is None:
            return None
        owner, card = resolved
    elif DEATH_COUNTER_SHUFFLE_FIELD in effect:
        departure = resolve_departure_shuffle(host.state, host.active_seats, effect)
        if departure is None:
            return None
        owner, card = departure
    else:
        card = host._resolve_object(actor, str(effect["card"]), zones={"battlefield", "graveyard", "exile", "stack"})
        owner = card.owner

    moved = None
    if card is not None:
        moved = host.move_card(
            card.object_id,
            "library",
            reason=reason,
            semantic_events=True,
            replacement_selections=tuple(effect.get("_replacement_selections") or ()),
        )
    host.shuffle_library(owner, reason=reason)
    return moved.ref if moved is not None else None


def graveyard_bottom_orders(host, raw_players):
    """Yield each historical bottom order against the current per-seat state."""
    if isinstance(raw_players, Sequence) and not isinstance(raw_players, (str, bytes)):
        players = [str(value) for value in raw_players]
    else:
        players = [str(raw_players)] if raw_players else []
    for seat in players:
        if seat not in host.active_seats:
            continue
        graveyard_ids = list(host.state.players[seat].zones["graveyard"])
        if graveyard_ids:
            randomizer = Random(
                f"{host.state.config.seed}|{host.state.turn_sequence}|"
                f"{seat}|graveyard-bottom|{host.state.event_sequence}"
            )
            randomizer.shuffle(graveyard_ids)
        yield seat, graveyard_ids


def _moved_to_exile_as_expected(moved: Any, movement: Mapping[str, Any]) -> bool:
    return (
        moved is not None
        and moved.zone == "exile"
        and not moved.face_down
        and moved.is_card_object
        and moved.zone_change_counter == movement["expected_zone_change_counter"] + 1
    )


def _apply_discarded_card_play(host, effect, *, actor, operation, reason):
    from ..fixed_top_exile import CHOSEN_IMPULSE_GRANT_FIELD
    from ..impulse_access import apply_chosen_impulse_access
    from ..rules.discarded_card_exile import (
        DISCARD_PLAY_VERSION, discarded_card_play_duration, discarded_card_play_movement,
    )
    from ..rules.library_selection import LibrarySelectionObjectIdentity

    try:
        duration = discarded_card_play_duration(effect.get(DISCARD_PLAY_VERSION))
        movement = discarded_card_play_movement(effect, actor=actor)
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    if movement is None:
        return None
    moved = _apply_move_if_in_zone(
        host, movement, actor=actor, operation=operation, reason=reason, required_owner=actor,
    )
    if _moved_to_exile_as_expected(moved, movement):
        identity = LibrarySelectionObjectIdentity(
            object_id=moved.object_id, ref=moved.ref, logical_object_id=moved.logical_object_id,
        )
        apply_chosen_impulse_access(host, {
            "op": "grant_cast_permission", "schema_version": 1, "player": actor,
            CHOSEN_IMPULSE_GRANT_FIELD: {
                "identity": identity.to_dict(), "duration": duration.value,
            },
        }, actor=actor, reason=reason)
    return moved


def _apply_town_mill_hand_move(host, effect, *, actor, operation, reason):
    from ..rules.committed_mill_cards import committed_town_mill_hand_life, prepare_town_mill_hand_move

    prepare_town_mill_hand_move(host, effect, actor=actor)
    moved = _apply_move_if_in_zone(host, effect, actor=actor, operation=operation, reason=reason, required_owner=actor)
    return committed_town_mill_hand_life(host, effect, moved, actor=actor)


def _apply_linked_discard_exile(host, effect, *, actor, operation, reason):
    from ..linked_ability_exile_state import record_linked_ability_exile
    from ..linked_exile_return_model import ExiledObjectIdentity
    from ..rules.currency_converter_linked import linked_discard_exile_movement

    try:
        resolved = linked_discard_exile_movement(effect, actor=actor)
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    if resolved is None:
        return None
    movement, source, binding = resolved
    moved = _apply_move_if_in_zone(
        host, movement, actor=actor, operation=operation, reason=reason, required_owner=actor,
    )
    if _moved_to_exile_as_expected(moved, movement):
        record_linked_ability_exile(
            host, source=source, ability_pair=binding,
            objects=(ExiledObjectIdentity(
                object_id=moved.object_id, ref=moved.ref, logical_object_id=moved.logical_object_id,
            ),),
        )
    return moved


def _apply_graveyard_arrival_exile(host, effect, *, actor, operation, reason):
    arrival_id = effect.get("arrival_identity")
    card_ref = effect.get("card")
    if (effect.get("graveyard_arrival_exile_v1") != 1
            or effect.get("from") != "graveyard"
            or effect.get("destination") != "exile"
            or type(arrival_id) is not str or not arrival_id
            or type(card_ref) is not str or not card_ref):
        raise GameRuleError("Graveyard-arrival exile requires its sealed arrival identity")
    target_card = next((row for row in host.state.cards.values() if row.ref == card_ref), None)
    if target_card is None or target_card.zone != "graveyard" or target_card.logical_object_id != arrival_id:
        return None
    return _apply_move_if_in_zone(
        host,
        {"op": "move_if_in_zone", "card": card_ref, "from": "graveyard", "destination": "exile"},
        actor=actor, operation=operation, reason=reason,
    )


def _apply_discarded_card_exile(host, effect, *, actor, operation, reason):
    from ..rules.discarded_card_exile import discarded_card_exile_movement

    try:
        movement = discarded_card_exile_movement(effect, actor=actor)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    if movement is None:
        return None
    return _apply_move_if_in_zone(
        host, movement, actor=actor, operation=operation, reason=reason, required_owner=actor,
    )


def _apply_event_library_move(host, effect, *, actor, operation, reason):
    try:
        validate_event_library_move(effect, resolved=True)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    owner = effect["owner"]
    if owner not in host.active_seats:
        return None
    components = available_event_library_components(host, effect)
    if components is not None:
        return _apply_library_component_move(host, effect, components, actor=actor, operation=operation, reason=reason)
    card = next((card for card in host.state.cards.values() if card.ref == effect["card"]), None)
    if card is not None and card.owner != owner:
        raise GameRuleError("The event library owner differs from the departed card owner")
    movement = {key: value for key, value in effect.items()
                if key not in {EVENT_LIBRARY_MOVE_VERSION, "owner", "shuffle", "composition", "components"}}
    moved = _apply_move_if_in_zone(host, movement, actor=actor, operation=operation, reason=reason)
    if effect["shuffle"]:
        host.shuffle_library(owner, reason=reason)
    return moved


def _move_dispatch_table() -> tuple[tuple[Any, Any, bool], ...]:
    from ..rules.committed_mill_cards import MILL_MOVE_FIELD, move_committed_mill_cards_to_hand, uses_town_mill_hand_move
    from ..rules.currency_converter_linked import EXILE_FIELD as LINKED_DISCARD_EXILE_FIELD
    from ..rules.discarded_card_exile import DISCARD_PLAY_VERSION, uses_discarded_card_exile
    from ..rules.laezels_acrobatics import RETURN_FIELD as ACROBATICS_RETURN, apply_laezels_acrobatics_return
    from ..rules.milled_creature_land_to_hand import MILL_HAND_MOVE, move_committed_mill_subset_to_hand
    from ..rules.nonland_discard_cast import NONLAND_DISCARD_MOVE_FIELD, apply_nonland_discard_exile_cast
    from ..rules.optional_death_exile_return import FIELD as OPTIONAL_DEATH_EXILE_FIELD, apply as apply_death_exile_return
    from ..rules.haunt import HAUNT_MOVE, apply_haunt_move
    from ..rules.linked_graveyard_combat import FIELD as STATION_GRAVEYARD, apply_linked_graveyard_combat
    from ..rules.turn_controlled_graveyard_exile_return import COSMIC_INTERVENTION_RETURN_FIELD, apply_cosmic_intervention_return
    from .replacement_shields import REPLACEMENT_SHIELD_OP_FIELD, apply_replacement_shield_effect

    return (
        (MILL_MOVE_FIELD, move_committed_mill_cards_to_hand, False),
        (ACROBATICS_RETURN, apply_laezels_acrobatics_return, False),
        (uses_town_mill_hand_move, _apply_town_mill_hand_move, True),
        (MILL_HAND_MOVE, move_committed_mill_subset_to_hand, False),
        (DISCARD_PLAY_VERSION, _apply_discarded_card_play, True),
        (LINKED_DISCARD_EXILE_FIELD, _apply_linked_discard_exile, True),
        (NONLAND_DISCARD_MOVE_FIELD, apply_nonland_discard_exile_cast, False),
        ("graveyard_arrival_exile_v1", _apply_graveyard_arrival_exile, True),
        (uses_discarded_card_exile, _apply_discarded_card_exile, True),
        (REPLACEMENT_SHIELD_OP_FIELD, apply_replacement_shield_effect, True),
        (COSMIC_INTERVENTION_RETURN_FIELD, apply_cosmic_intervention_return, False),
        (OPTIONAL_DEATH_EXILE_FIELD, apply_death_exile_return, False),
        (HAUNT_MOVE, apply_haunt_move, False),
        (STATION_GRAVEYARD, apply_linked_graveyard_combat, False),
        (has_death_source_exile, apply_death_source_exile, False),
        (is_event_hand_return, _apply_event_hand_return, False),
        (is_event_library_move, _apply_event_library_move, True),
    )


def apply_move_if_in_zone(
    host: Any, effect: Mapping[str, Any], *, actor: str, operation: str, reason: str,
) -> Any:
    for matcher, handler, with_op in _move_dispatch_table():
        if matcher in effect if isinstance(matcher, str) else matcher(effect):
            if with_op:
                return handler(host, effect, actor=actor, operation=operation, reason=reason)
            return handler(host, effect, actor=actor, reason=reason)
    return _apply_move_if_in_zone(host, effect, actor=actor, operation=operation, reason=reason)


def _apply_event_hand_return(host, effect, *, actor, reason):
    from ..semantic_runtime.intents import MoveObjectsSimultaneouslyIntent, ZoneMoveIntent

    try:
        validate_event_hand_return(effect, resolved=True)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    owner = effect["owner"]
    if owner not in host.active_seats:
        return None
    selections = tuple(effect.get("_replacement_selections", ()))
    components = available_event_library_components(host, effect)
    if components is not None:
        if not components:
            return None
        return host.move_objects_simultaneously_intent(MoveObjectsSimultaneouslyIntent(
            actor=actor, object_refs=tuple(card.ref for card in components),
            expected_zones=("graveyard", "exile"), destination="hand", reason=reason,
            replacement_selections=selections,
        ))
    card = next((card for card in host.state.cards.values() if card.ref == effect["card"]), None)
    if card is None or not card.is_card_object or card.is_token:
        return None
    if card.owner != owner:
        raise GameRuleError("The departure hand return owner differs from the departed card owner")
    return host.move_object_intent(ZoneMoveIntent(
        actor=actor, object_ref=effect["card"], expected_zones=(effect["from"],),
        destination="hand", reason=reason, optional_if_missing=True,
        expected_zone_change_counter=effect["expected_zone_change_counter"], replacement_selections=selections,
    ))


def _apply_library_component_move(host, effect, components, *, actor, operation, reason):
    from ..semantic_runtime.intents import MoveObjectsSimultaneouslyIntent

    if effect["shuffle"]:
        moved = None
        if components:
            moved = host.move_objects_simultaneously_intent(MoveObjectsSimultaneouslyIntent(
                actor=actor, object_refs=tuple(card.ref for card in components),
                expected_zones=("graveyard", "exile"), destination="library", reason=reason,
                replacement_selections=tuple(effect.get("_replacement_selections") or ()),
            ))
        host.shuffle_library(effect["owner"], reason=reason)
        return moved
    if not components:
        return None
    if len(components) != 1:
        raise GameRuleError("Multiple departed cards require their owner's private library order")
    card, = components
    return _apply_move_if_in_zone(host, {
        "card": card.ref, "from": card.zone, "expected_zone_change_counter": card.zone_change_counter,
        "destination": "library", "position": effect["position"],
        "_replacement_selections": effect.get("_replacement_selections", ()),
    }, actor=actor, operation=operation, reason=reason)


def _apply_move_if_in_zone(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
    required_owner: str | None = None,
) -> Any:
    if "cards" in effect:
        return resolve_zone_object_cleanup_group(
            host,
            effect,
            actor=actor,
            operation=operation,
            reason=reason,
        )
    op = operation
    expected_zone = str(effect.get("from") or "")
    raw_grant = effect.get("then_cast_permission")
    try:
        grant = (
            TemporaryCastPermissionGrant.from_dict(raw_grant)
            if isinstance(raw_grant, Mapping)
            else None
        )
    except TemporaryCastPermissionError as exc:
        raise GameRuleError(str(exc)) from exc
    if raw_grant is not None and grant is None:
        raise GameRuleError("Linked cast permission must be a typed object")
    warp = grant is not None and grant.source.startswith("warp:")
    if grant is not None and not warp and grant.player != actor:
        raise GameRuleError("Linked cast-permission player changed")
    try:
        card = host._resolve_object(
            actor,
            str(effect["card"]),
        )
    except GameRuleError:
        host._log(
            actor,
            "effect.linked_object_missing",
            "A linked object no longer exists in the game.",
            {
                "object": str(effect["card"]),
                "expected_zone": expected_zone,
                "reason": "object_absent",
            },
            importance=2,
        )
        return None
    if (not expected_zone or card.zone != expected_zone or card.phased_out
            or required_owner is not None and card.owner != required_owner):
        return None
    expected_counter = effect.get(
        "expected_zone_change_counter"
    )
    expected_identity = effect.get(
        "expected_object_identity"
    )
    identity_mismatch = (
        expected_counter is not None
        and (
            type(expected_counter) is not int
            or card.zone_change_counter != expected_counter
        )
    ) or (
        expected_identity is not None
        and (
            type(expected_identity) is not str
            or card.logical_object_id != expected_identity
        )
    )
    if identity_mismatch:
        host._log(
            actor,
            "effect.linked_object_missing",
            (
                f"{card.ref} is no longer the object linked by "
                "the effect."
            ),
            {
                "object": card.ref,
                "expected_zone": expected_zone,
                "reason": "object_identity_changed",
            },
            importance=2,
            changed_objects=[card.object_id],
        )
        return None
    if expected_zone == "graveyard" and effect.get("destination") == "battlefield" and host.state.stack:
        from ..rules.committed_zombie import is_sweep, return_card
        if is_sweep(host, host.state.stack[-1]):
            return return_card(host, card, effect, actor, reason)
    required_controller = effect.get("required_controller")
    if (
        required_controller is not None
        and card.controller != str(required_controller)
    ):
        return None
    destination = str(effect.get("destination") or "graveyard")
    if warp:
        from ..cast_lifecycles import warp_exile_grant

        boundary = grant.not_before_turn_sequence
        if (operation != "move_if_in_zone" or expected_zone != "battlefield"
                or destination != "exile" or card.object_kind != "card"
                or expected_identity != card.logical_object_id
                or type(expected_counter) is not int or expected_counter != card.zone_change_counter
                or card.annotations.get("pending_warp_identity") != expected_identity
                or type(boundary) is not int or not 1 <= boundary <= host.state.turn_sequence + 1
                or grant != warp_exile_grant(card, boundary - 1)):
            raise GameRuleError("Warp requires the paid permanent and its owner's delayed grant")
        grant = warp_exile_grant(card, host.state.turn_sequence)
    moved = commit_resolved_zone_movement(
        host, card, effect, destination=destination, reason=reason, actor=actor,
        transition_kind=(ZoneTransitionKind.SACRIFICE if effect.get("transition_kind") == "sacrifice"
                         else ZoneTransitionKind.ORDINARY),
    )
    if grant is not None and moved is not None and card.zone == destination:
        if warp:
            if card.zone_change_counter != expected_counter + 1:
                return moved
            card.annotations["warped_exile_identity"] = card.logical_object_id
        grant_temporary_cast_permission(
            host,
            card=card,
            grant=grant,
            reason=reason,
        )
    return moved
