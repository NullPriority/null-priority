from __future__ import annotations

"""Shared read-only legality for ordinary cast and land source zones."""

from typing import Any, Mapping

from ..compiled_cast_lifecycles import compiled_fixed_zone_cast_permission
from ..compiled_cast_lifecycles import compiled_mayhem_permission, compiled_fixed_cast_lifecycle_spec
from ..cast_lifecycles import FixedCastLifecycleKind
from .self_graveyard_discard import compiled_self_graveyard_discard_specs
from ..compiled_flashback import (
    compiled_fixed_mana_flashback_spec, compiled_harmonize_spec,
    compiled_ordinary_zone_cast_permission,
)
from ..semantic_runtime.action_permissions import (
    ActionPermissionKind,
    controller_has_action_permission,
    controller_has_library_top_land_permission,
    controller_has_library_top_spell_permission,
)


def _has_linked_graveyard_exile_permission(host, seat, card):
    from ..semantic_runtime.linked_graveyard_exile_play import controller_linked_graveyard_exile_permissions
    return bool(controller_linked_graveyard_exile_permissions(host, seat, card))


def _has_linked_exile_play_permission(host, seat, card):
    from ..semantic_runtime.linked_exile_play import controller_linked_exile_play_permissions
    return bool(controller_linked_exile_play_permissions(host, seat, card))


def compiled_land_play_permission(
    host: Any, seat: str, card: Any, *, include_source_grants: bool = True,
    land_face: Mapping[str, Any] | None = None,
) -> bool:
    permission = host._temporary_play_permission(seat, card)
    if permission is not None and bool(permission.get("allow_land", True)):
        return True
    if _has_linked_graveyard_exile_permission(host, seat, card):
        return True
    # A private linked land uses the ordinary quota, even when the caller
    # excludes consumable turn grants. The linked reader checks both viewer
    # authority and the current source and exile incarnations.
    if ((include_source_grants or (card.zone == "exile" and card.face_down))
            and _has_linked_exile_play_permission(host, seat, card)):
        return True
    from .invasion_of_gobakhan import gobakhan_exile_play_permission
    from .owner_cast_exile import soul_partition_play_permission
    from .summon_brynhildr import brynhildr_lore_play_permission
    if (
        soul_partition_play_permission(card, seat) is not None
        or brynhildr_lore_play_permission(host, seat, card) is not None
        or gobakhan_exile_play_permission(card, seat) is not None
    ):
        return True
    if card.owner != seat:
        return False
    from .owned_graveyard_turn_play import owned_graveyard_turn_play_permission

    if owned_graveyard_turn_play_permission(host, seat, card, for_land=True):
        return True
    if include_source_grants:
        from .casting.turn_cast_grants import current_turn_cast_grants
        if current_turn_cast_grants(host,seat,card,for_land=True):return True
        if card.zone == "graveyard":
            from ..semantic_runtime.static_control_07_runtime import eighth_doctor_land_play_permission
            if eighth_doctor_land_play_permission(host, seat, card, land_face=land_face):
                return True
    if card.zone == "hand":
        return True
    if card.zone == "library":
        return controller_has_library_top_land_permission(host, seat, card)
    if compiled_mayhem_permission(host, seat, card):
        spec = compiled_fixed_cast_lifecycle_spec(host, card, FixedCastLifecycleKind.MAYHEM)
        if spec is not None and spec.mana_cost is None:
            return True
    if card.zone != "graveyard":
        return False
    if controller_has_action_permission(host, seat, ActionPermissionKind.LAND_PLAY_FROM_OWN_GRAVEYARD):
        return True
    if not (card.is_card_object and controller_has_action_permission(
            host, seat, ActionPermissionKind.FOREST_PLAY_FROM_OWN_GRAVEYARD)):
        return False
    from .land_play_permissions import land_play_face_type_line

    record = host.card_record(card)
    if record is None:
        return False
    faces = (land_face,) if land_face is not None else host._land_play_faces(record)
    for face in faces:
        types, subtypes, _ = host._type_parts(land_play_face_type_line(record, face))
        if "land" in types and "forest" in subtypes:
            return True
    return False


def compiled_zone_cast_permission(host: Any, seat: str, card: Any, *, include_source_grants: bool = True,
    include_qualified_death: bool = True, include_linked_exile: bool = True) -> bool:
    from .airbend import current_airbend_cast_permission
    from .casting.escape_grants import compiled_granted_escape_permission
    from .casting.flashback_grants import granted_flashback_permission
    from .graveyard_cast_costs import compiled_paid_graveyard_specs
    if include_source_grants and include_linked_exile and (
        _has_linked_graveyard_exile_permission(host, seat, card)
        or _has_linked_exile_play_permission(host, seat, card)
    ):
        return True
    from .invasion_of_gobakhan import gobakhan_exile_play_permission
    from .owner_cast_exile import soul_partition_play_permission
    from .summon_brynhildr import brynhildr_lore_play_permission
    if (
        soul_partition_play_permission(card, seat) is not None
        or brynhildr_lore_play_permission(host, seat, card) is not None
        or gobakhan_exile_play_permission(card, seat) is not None
    ):
        return True
    if card.zone == "graveyard" and include_source_grants and granted_flashback_permission(host, seat, card):
        return True
    if card.zone == "graveyard" and include_source_grants and card.owner == seat:
        from ..semantic_runtime.static_control_07_runtime import eighth_doctor_spell_cast_permission
        if eighth_doctor_spell_cast_permission(host, seat, card):
            return True
    if card.zone == "graveyard" and include_source_grants and card.owner != seat:
        from .equipped_combat_damage_effects import damaged_player_graveyard_cast_permission
        if damaged_player_graveyard_cast_permission(host, seat, card) is not None:
            return True
    if compiled_paid_graveyard_specs(host, seat, card):
        return True
    if compiled_self_graveyard_discard_specs(host,seat,card):
        return True
    if compiled_ordinary_zone_cast_permission(host, seat, card, include_source_grants=include_source_grants,
            include_qualified_death=include_qualified_death):
        return True
    if card.zone == "library" and controller_has_library_top_spell_permission(
        host,
        seat,
        card,
    ):
        return True
    return bool(
        (
            card.owner == seat
            and card.zone == "graveyard"
            and (compiled_fixed_mana_flashback_spec(host, card) is not None
                 or compiled_harmonize_spec(host, card) is not None)
        )
        or compiled_fixed_zone_cast_permission(host, seat, card)
        or current_airbend_cast_permission(card, seat) is not None
        or (include_source_grants and compiled_granted_escape_permission(host, seat, card))
    )


__all__ = [
    "compiled_land_play_permission",
    "compiled_zone_cast_permission",
]
