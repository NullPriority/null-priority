"""Resolve scoped exchanges through the canonical zone-movement owners."""

from __future__ import annotations

from typing import Any, Mapping

from ..composition_ordering import resolve_ordered_sacrifice_batch
from ..continuous_effect_state import matching_battlefield_objects
from ..errors import GameRuleError
from ..rules.graveyard_exchange_model import (
    GRAVEYARD_EXCHANGE_FIELD,
    graveyard_exchange_exiled_objects,
    graveyard_exchange_program_dependencies,
    validate_graveyard_exchange_phase,
)
from ..linked_exile_return_model import ExiledObjectIdentity
from ..object_predicate import ObjectQuerySpec
from ..public_zone_moves import (
    PublicZoneDestination, PublicZoneMoveSetSpec, PublicZoneOrigin, PublicZoneRelationAxis,
    snapshot_public_zone_move_set,
)
from ..zone_transitions import ZoneTransitionOwner
from ..zone_trigger_events import ZoneTransitionKind

_EXILE_GRAVEYARD_CREATURES = PublicZoneMoveSetSpec(
    query=ObjectQuerySpec(zones=("graveyard",), types_all=("creature",), token=False),
    origin=PublicZoneOrigin.GRAVEYARD,
    destination=PublicZoneDestination.EXILE,
    relation_axis=PublicZoneRelationAxis.OWNER,
)


def _require_trusted_exchange(host, item, actor):
    program = host.semantics.get(item.semantic_key)
    if (
        item.kind not in {"spell", "spell_copy"} or item.controller != actor
        or actor not in host.active_seats or item.context.get("currently_resolving") is not True
        or program is None or not host.semantic_program_is_current_trusted(program)
    ):
        raise GameRuleError("A graveyard exchange requires its current trusted resolving spell")
    dependencies = graveyard_exchange_program_dependencies(program)
    if not dependencies or not set(dependencies) <= set(program.capability_dependencies):
        raise GameRuleError("A graveyard exchange requires its complete trusted program")


def resolve_graveyard_exchange_phase(host, item, effect, *, actor, reason):
    instruction = {key: value for key, value in effect.items() if key != "_runtime_source"}
    try:
        validate_graveyard_exchange_phase(instruction)
        _require_trusted_exchange(host, item, actor)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc

    phase = instruction["phase"]
    selections = tuple(instruction.get("_replacement_selections", ()))
    zone_owner = ZoneTransitionOwner(host)
    if phase == "exile":
        return _exile_graveyard_creatures(host, item, zone_owner, selections, actor, reason)

    journal = item.context.get(GRAVEYARD_EXCHANGE_FIELD)
    try:
        exiled = graveyard_exchange_exiled_objects(journal, phase=phase)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc

    if phase == "sacrifice":
        return _sacrifice_creatures(host, zone_owner, journal, selections, actor, reason)

    cards = []
    for identity in exiled:
        card = host.state.cards.get(identity.object_id)
        if identity.matches_exiled_card(card) and card.owner in host.active_seats:
            cards.append(card)
    players = {card.object_id: card.owner for card in cards}
    moved = zone_owner.move_cards_simultaneously(
        tuple((card.object_id, "battlefield") for card in cards), reason=reason,
        destination_controllers=players, putting_players=players,
        replacement_selections=selections, aura_target_refs=instruction.get("_aura_target_refs"),
    )
    journal["next_phase"] = "complete"
    return [card.ref for card in moved if card.zone == "battlefield"]


def _exile_graveyard_creatures(host, item, zone_owner, selections, actor, reason):
    if GRAVEYARD_EXCHANGE_FIELD in item.context:
        raise GameRuleError("The graveyard exchange exile batch already committed")
    snapshot = snapshot_public_zone_move_set(host, actor=actor, spec=_EXILE_GRAVEYARD_CREATURES)
    original = {
        row.object_id: row.logical_object_id
        for row in snapshot.objects
        if host.state.cards[row.object_id].is_card_object
    }
    changes = tuple((object_id, "exile") for object_id in original)
    moved = zone_owner.move_cards_simultaneously(changes, reason=reason, replacement_selections=selections)
    item.context[GRAVEYARD_EXCHANGE_FIELD] = {
        "next_phase": "sacrifice",
        "objects": [
            ExiledObjectIdentity(object_id=card.object_id, logical_object_id=card.logical_object_id, ref=card.ref).to_dict()
            for card in moved
            if card.zone == "exile" and card.logical_object_id != original[card.object_id]
        ],
    }
    return [card.ref for card in moved]


def _sacrifice_creatures(host, zone_owner, journal, selections, actor, reason):
    candidates = matching_battlefield_objects(
        host, ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
    )
    creatures = tuple(card for card in candidates if card.controller in host.active_seats and not card.phased_out)
    moved = resolve_ordered_sacrifice_batch(
        zone_owner, tuple(card.object_id for card in creatures), actor=actor, reason=reason,
        replacement_selections=selections,
    )
    journal["next_phase"] = "return"
    return [card.ref for card in moved]


def apply_artifact_zone_exchange(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    del operation
    typed = "schema_version" in effect
    if typed and (
        type(effect["schema_version"]) is not int or effect["schema_version"] != 1
        or set(effect) - {"op", "schema_version", "battlefield_card", "graveyard_card",
                          "_replacement_selections", "reason", "_runtime_source"}
        or not {"battlefield_card", "graveyard_card"} <= set(effect)
        or any(effect[key] is not None and (type(effect[key]) is not str or not effect[key])
               for key in ("battlefield_card", "graveyard_card"))
    ):
        raise GameRuleError("Artifact sacrifice and return requires both authorized target slots")
    battlefield_ref = effect.get("battlefield_card")
    graveyard_ref = effect.get("graveyard_card")
    if not battlefield_ref or not graveyard_ref:
        return None
    try:
        battlefield_card = host._resolve_object(
            actor,
            str(battlefield_ref),
            zones={"battlefield"},
        )
        graveyard_card = host._resolve_object(
            actor,
            str(graveyard_ref),
            zones={"graveyard"},
        )
    except GameRuleError:
        return None
    battlefield_types, _, _ = host._type_parts(
        str(
            host._effective_card_data(battlefield_card).get(
                "type_line"
            )
            or ""
        )
    )
    graveyard_types, _, _ = host._type_parts(
        str(
            host._effective_card_data(graveyard_card).get(
                "type_line"
            )
            or ""
        )
    )
    if (
        "artifact" not in battlefield_types
        or "artifact" not in graveyard_types
        or battlefield_card.controller != graveyard_card.owner
        or typed and (battlefield_card.phased_out or not graveyard_card.is_card_object
                      or battlefield_card.controller not in host.active_seats)
    ):
        return None
    movement = {}
    if typed:
        controller = battlefield_card.controller
        selections = effect.get("_replacement_selections", ())
        if not isinstance(selections, (list, tuple)):
            raise GameRuleError("Artifact sacrifice and return replacement choices are malformed")
        movement = {
            "transition_kinds": {battlefield_card.object_id: ZoneTransitionKind.SACRIFICE},
            "destination_controllers": {graveyard_card.object_id: controller},
            "putting_players": {graveyard_card.object_id: controller},
            "replacement_selections": tuple(selections),
        }
    host._move_cards_simultaneously(
        [
            (battlefield_card.object_id, "graveyard"),
            (graveyard_card.object_id, "battlefield"),
        ],
        reason=reason,
        log=True,
        **movement,
    )
    return [battlefield_card.ref, graveyard_card.ref]
