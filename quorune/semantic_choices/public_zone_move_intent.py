"""Commit a choice-owned public zone movement through the existing rules owner."""

from ..errors import GameRuleError
from ..public_zone_moves import PublicZoneMoveError, resolve_public_zone_move_set
from ..replacement.immutable import thaw_value


def commit_public_zone_move_intent(host, intent):
    try:
        return resolve_public_zone_move_set(
            host,
            actor=intent.actor,
            followup=intent.followup,
            spec=intent.spec,
            reason=intent.reason,
            source_ref=intent.source_ref,
            triggered_movement_cause=intent.triggered_movement_cause,
            aura_target_refs=thaw_value(intent.aura_target_refs) if intent.aura_target_refs is not None else None,
            replacement_selections=tuple(
                thaw_value(value)
                for value in intent.replacement_selections
            ),
        )
    except PublicZoneMoveError as exc:
        raise GameRuleError(str(exc)) from exc


def commit_single_zone_move(host, card, intent, *, types, tapped, selections, prepared):
    move = host.move_card
    cause = intent.triggered_movement_cause
    options = {}
    if cause is not None:
        from ..semantic_runtime.triggered_token_movement import denies_triggered_token_move
        from ..zone_transitions import ZoneTransitionOwner

        if denies_triggered_token_move(host, card, intent.destination, intent.transition_kind, cause, types=types):
            return ""
        move = ZoneTransitionOwner(host).move_card
        options["triggered_movement_cause"] = cause
    if intent.destination == "battlefield" and card.zone != "battlefield":
        options["putting_player"] = intent.actor
    move(
        card.object_id,
        intent.destination,
        controller=intent.new_controller,
        tapped=tapped,
        reason=intent.reason,
        semantic_events=intent.semantic_events,
        replacement_selections=selections,
        prepared_replacement=prepared,
        transition_kind=intent.transition_kind,
        **options,
    )
    return card.ref
