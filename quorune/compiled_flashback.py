from __future__ import annotations

from typing import Any, Protocol

from .card_program_faces import program_matches_face
from .card_programs.admission import program_has_complete_card_program_admission
from .flashback import (
    FixedManaFlashbackSpec,
    FixedSacrificeFlashbackSpec, SACRIFICE_FLASHBACK_HANDLER_ID,
    FixedTapFlashbackSpec, TAP_FLASHBACK_HANDLER_ID,
    FLASHBACK_HANDLER_ID, FLASHBACK_MECHANIC_ID,
    COMMANDER_FLASHBACK_CAPABILITY_ID, COMMANDER_FLASHBACK_HANDLER_ID, COMMANDER_FLASHBACK_TEMPLATE_ID,
    FLASHBACK_RUNTIME_EVENT,
)
from .harmonize import (
    FIXED_MANA_HANDLER_ID as FIXED_MANA_HARMONIZE_HANDLER_ID,
    HANDLER_ID as HARMONIZE_HANDLER_ID, MECHANIC as HARMONIZE_MECHANIC, HarmonizeSpec,
)
from .semantic_runtime.flashback import default_fixed_mana_flashback_registry
from .semantic_runtime.casting_activation_metadata import (
    compiled_self_zone_cast_permission,
)


class CompiledFlashbackHost(Protocol):
    semantics: Any

    def card_record(self, card: Any) -> Any: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _temporary_play_permission(self, seat: str, card: Any) -> Any: ...


def compiled_ordinary_zone_cast_permission(
    host: CompiledFlashbackHost,
    seat: str,
    card: Any,
    *, include_source_grants: bool = True, include_qualified_death: bool = True,
) -> bool:
    """Return whether current typed authority permits the printed cost."""

    permission = host._temporary_play_permission(seat, card)
    if permission is not None and bool(permission.get("allow_spell", True)):
        return True
    if include_source_grants and card.zone == "exile":
        from .rules.casting.turn_cast_grants import normal_turn_grant_permission
        if normal_turn_grant_permission(host, seat, card):
            return True
    if card.owner != seat:
        return False
    if card.zone == "exile":
        from .rules.owner_cast_exile import owner_permission

        if owner_permission(card, seat):
            return True

    from .rules.owned_graveyard_turn_play import owned_graveyard_turn_play_permission

    if owned_graveyard_turn_play_permission(host, seat, card):
        return True
    from .semantic_runtime.graveyard_adventure import graveyard_adventure_cast_permission

    if card.zone == "graveyard" and graveyard_adventure_cast_permission(host, seat, card, require_face=True):
        return True
    if card.zone in set(card.annotations.get("cast_from") or []):
        return True
    if compiled_self_zone_cast_permission(host, seat, card):
        return True
    from .rules.death_cast_permissions import qualified_death_zone_permission
    if include_qualified_death and qualified_death_zone_permission(host,seat,card):return True
    from .rules.casting.turn_cast_grants import normal_turn_grant_permission
    return include_source_grants and normal_turn_grant_permission(host, seat, card)


def compiled_fixed_mana_flashback_spec(
    host: CompiledFlashbackHost,
    card: Any,
) -> FixedManaFlashbackSpec | FixedSacrificeFlashbackSpec | FixedTapFlashbackSpec | None:
    """Return one current, complete-card-admitted printed Flashback spec."""

    return _compiled_graveyard_alternative(
        host,
        card,
        keyword=FLASHBACK_MECHANIC_ID,
        handler_ids=(FLASHBACK_HANDLER_ID, COMMANDER_FLASHBACK_HANDLER_ID,
                     SACRIFICE_FLASHBACK_HANDLER_ID, TAP_FLASHBACK_HANDLER_ID),
    )


def compiled_harmonize_spec(host: CompiledFlashbackHost, card: Any) -> HarmonizeSpec | None:
    return _compiled_graveyard_alternative(host, card, keyword=HARMONIZE_MECHANIC,
        handler_ids=(HARMONIZE_HANDLER_ID, FIXED_MANA_HARMONIZE_HANDLER_ID))


def _compiled_graveyard_alternative(host, card, *, keyword, handler_ids):
    record = host.card_record(card)
    if (
        record is None
        or keyword not in {str(value).casefold() for value in record.keywords}
        or card.object_kind != "card"
        or card.annotations.get("copy_overrides") is not None
    ):
        return None
    registry = default_fixed_mana_flashback_registry()
    result: list[FixedManaFlashbackSpec | FixedSacrificeFlashbackSpec | HarmonizeSpec] = []
    for program in host.semantics.runtime_handler_programs_for_oracle(
        record.oracle_id,
        active_zone="all",
        event=FLASHBACK_RUNTIME_EVENT,
    ):
        if (
            not host.semantic_program_is_current_trusted(program)
            or not program_has_complete_card_program_admission(program)
            or not program_matches_face(record, program, card)
        ):
            continue
        for descriptor in program.handlers:
            handler_id = descriptor.get("handler_id")
            if handler_id in handler_ids:
                if handler_id == COMMANDER_FLASHBACK_HANDLER_ID:
                    closure = program.capability_closure or {}
                    required = {COMMANDER_FLASHBACK_CAPABILITY_ID, "trigger.event.normalized_zone_change",
                                "zone.change.destination_replacement"}
                    if (COMMANDER_FLASHBACK_CAPABILITY_ID not in program.capability_dependencies
                            or COMMANDER_FLASHBACK_CAPABILITY_ID not in closure.get("requested", ())
                            or not required.issubset(closure.get("reachable", ()))
                            or closure.get("trusted") is not True
                            or closure.get("profile") not in {"commander_review", "commander_duel"}
                            or program.provenance.get("template_id") != COMMANDER_FLASHBACK_TEMPLATE_ID):
                        return None
                result.extend(registry.lower(descriptor, None))
    return result[0] if len(result) == 1 else None


__all__ = [
    "CompiledFlashbackHost",
    "compiled_fixed_mana_flashback_spec",
    "compiled_ordinary_zone_cast_permission",
]
