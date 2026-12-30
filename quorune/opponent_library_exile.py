from __future__ import annotations

"""Apply actual opponent-library movement and incarnation-scoped play access."""

from collections.abc import Mapping

from .errors import GameRuleError
from .impulse_access import temporary_play_permission_is_current
from .impulse_access_model import ImpulseAccessDuration
from .opponent_library_exile_model import (
    ATTACKING_OPPONENT_TOP_EXILE_VERSION, DAMAGED_PLAYER_PRIVATE_TOP_VERSION, SELF_DAMAGE_PRIVATE_TOP_VERSION,
    FREE_ONE_TURN_PLAY_VERSION, PRIVATE_TOP_EXILE_VERSION,
    TARGET_OPPONENT_PRIVATE_TOP_VERSION,
    validate_each_opponent_top_exile,
    validate_opponent_library_exile_play,
)
from .zone_transitions import ZoneTransitionOwner


PLAY_PERMISSIONS_FIELD = "opponent_library_exile_play_permissions"
INCARNATION_PLAY_FIELD = "opponent_library_exile_incarnation_play"
FREE_ONE_BATCH_FIELD = "opponent_exile_free_one_batch"
LEGACY_FREE_EXILE_CAST_FIELD = "legacy_free_exile_play"


def _instruction(effect):
    return {key: value for key, value in effect.items() if key not in {"reason", "_runtime_source"}}


def apply_each_opponent_top_exile(host, effect, *, actor, operation, reason):
    from .rules.poison_private_exile import VERSION as POISON_PRIVATE_VERSION, apply_poison_private_exile
    from .opponent_library_exile_model import PRIVATE_BOTTOM_VERSION
    if effect.get('schema_version') in (POISON_PRIVATE_VERSION, PRIVATE_BOTTOM_VERSION):
        return apply_poison_private_exile(host, effect, actor=actor, reason=reason)
    del operation
    try:
        grant_play = validate_each_opponent_top_exile(_instruction(effect), actor=actor)
    except (TypeError, ValueError) as error:
        raise GameRuleError(str(error)) from error
    host._require_seat(actor, in_game=True)
    if effect["schema_version"] == TARGET_OPPONENT_PRIVATE_TOP_VERSION:
        from .rules.private_opponent_top_exile import apply_private_target_opponent_top_exile

        return apply_private_target_opponent_top_exile(host, effect, actor, reason)
    if effect["schema_version"] in (DAMAGED_PLAYER_PRIVATE_TOP_VERSION, SELF_DAMAGE_PRIVATE_TOP_VERSION):
        from .rules.private_opponent_top_exile import apply_private_damage_top_exile

        return apply_private_damage_top_exile(host, effect, actor, reason)
    from .rules.private_opponent_top_exile import PrivateTopExileBatch, exile_opponents, library_top_changes

    if effect["schema_version"] == ATTACKING_OPPONENT_TOP_EXILE_VERSION:
        from .rules.attacking_opponent_library_exile import validate_attack_top_exile_source

        attacker = validate_attack_top_exile_source(host, effect, actor)
        opponents = [attacker] if attacker in host.active_seats and attacker in exile_opponents(host, actor) else []
        changes = library_top_changes(host, actor, attacker=attacker) if opponents else []
    else:
        opponents = exile_opponents(host, actor)
        changes = library_top_changes(host, actor)
    private = None
    if effect["schema_version"] == PRIVATE_TOP_EXILE_VERSION:
        from .continuous_effect_state import ResolutionEffectSource

        try:
            private = PrivateTopExileBatch(actor, ResolutionEffectSource.from_effect(effect))
        except (ValueError, TypeError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        changes, reason=reason, **({"private_top_exile":private} if private is not None else {}),
    )
    exiled = tuple(card for card in moved if card.zone == "exile")
    public = tuple(card for card in exiled if not card.face_down)
    if grant_play and effect["schema_version"] == FREE_ONE_TURN_PLAY_VERSION:
        if public:
            batch_id = host._next_ref("EOB")
            members = sorted(card.object_id for card in public)
            for card in public:
                card.annotations[FREE_ONE_BATCH_FIELD] = {
                    "batch_id": batch_id,
                    "actor": actor,
                    "logical_object_id": card.logical_object_id,
                    "expires_turn": host.state.turn_sequence,
                    "members": members,
                    "consumed": False,
                }
        host._log(
            actor, "library.opponents_exile_top",
            f"Opponents exiled {len(exiled)} card(s); {actor} may play one free until end of turn.",
            {"count": len(exiled), "objects": [card.ref for card in public], "reason": reason},
            importance=2, changed_objects=[card.object_id for card in public],
            changed_players=[*opponents, actor] if public else opponents,
        )
        return len(exiled)
    if grant_play:
        for card in public:
            card.annotations[INCARNATION_PLAY_FIELD] = (actor, card.logical_object_id)
    host._log(
        actor, "library.opponents_exile_top", f"Opponents exiled {len(exiled)} card(s) from their libraries.",
        {"count": len(exiled), "objects": [card.ref for card in public], "reason": reason},
        importance=2, changed_objects=[card.object_id for card in public],
        changed_players=[*opponents, actor] if grant_play and public or private is not None and exiled else opponents,
    )
    return len(exiled)


def grant_controlled_search_exile_play(card, player):
    if card.zone != "exile" or card.face_down or not card.is_card_object or card.owner == player:
        raise GameRuleError("Search permission requires the found public exile incarnation")
    card.annotations[INCARNATION_PLAY_FIELD] = (player, card.logical_object_id)


def _existing_permissions(card):
    raw = card.annotations.get(PLAY_PERMISSIONS_FIELD)
    return raw if isinstance(raw, Mapping) else {}


def apply_opponent_library_exile_play(host, effect, *, actor, operation, reason):
    del operation
    try:
        occurrence = validate_opponent_library_exile_play(_instruction(effect), actor=actor)
    except (TypeError, ValueError) as error:
        raise GameRuleError(str(error)) from error
    host._require_seat(actor, in_game=True)
    host._require_seat(occurrence.library_owner)
    exiled = []
    for identity in occurrence.objects:
        card = host.state.cards.get(identity.object_id)
        if (card is None or card.logical_object_id != identity.logical_object_id
                or card.zone != "exile" or not card.is_card_object):
            continue
        if card.owner != occurrence.library_owner:
            raise GameRuleError("Opponent-library permission lost its original library owner")
        exiled.append(card)
    for card in exiled:
        grant_bounded_opponent_play(host, card, actor)
    public = tuple(card for card in exiled if not card.face_down)
    if public:
        host._log(
            actor, "permission.opponent_library_exile_play", "The controller may play these exiled cards until the end of their next turn.",
            {"player": actor, "objects": [card.ref for card in public], "reason": reason},
            importance=2, changed_objects=[card.object_id for card in public], changed_players=[actor],
        )
    return len(public)


def grant_bounded_opponent_play(host, card, actor, *, color_only=False):
    card.annotations[PLAY_PERMISSIONS_FIELD] = {
        **_existing_permissions(card),
        actor: {"schema_version": 2 if color_only else 1, "logical_object_id": card.logical_object_id,
                "expires_at_turns_begun": host.state.players[actor].turns_begun + 1},
    }


def grant_chosen_bounded_opponent_play(host, card, actor):
    grant_bounded_opponent_play(host, card, actor, color_only=True)


def _current_bounded_exile_play_permission(state, seat, card):
    """Return the next-turn permission for this original face-up object."""
    if card.zone != "exile" or card.face_down or not card.is_card_object or seat not in state.players:
        return None
    stored = _existing_permissions(card).get(seat)
    if not isinstance(stored, Mapping) or set(stored) != {
        "schema_version", "logical_object_id", "expires_at_turns_begun",
    }:
        return None
    if (type(stored["schema_version"]) is not int or stored["schema_version"] not in {1, 2}
            or stored["logical_object_id"] != card.logical_object_id):
        return None
    permission = {
        "player": seat, "zone": "exile", "without_mana_cost": False,
        "allow_land": True, "allow_spell": True, "duration": ImpulseAccessDuration.END_OF_NEXT_TURN.value,
        "expires_at_turns_begun": stored["expires_at_turns_begun"],
        **({"color_only": True} if stored["schema_version"] == 2 else {}),
    }
    return permission if temporary_play_permission_is_current(state, seat, card, permission) else None


def current_free_one_batch_permission(state, seat, card):
    if card.zone != "exile" or card.face_down or not card.is_card_object or seat not in state.players:
        return None
    entry = card.annotations.get(FREE_ONE_BATCH_FIELD)
    if not isinstance(entry, Mapping):
        return None
    if set(entry) != {"batch_id", "actor", "logical_object_id", "expires_turn", "members", "consumed"}:
        return None
    player = state.players.get(seat)
    if (
        player is None or not player.in_game
        or entry["actor"] != seat
        or entry["logical_object_id"] != card.logical_object_id
        or type(entry["expires_turn"]) is not int
        or entry["expires_turn"] != state.turn_sequence
        or entry["consumed"] is not False
        or not isinstance(entry["batch_id"], str) or not entry["batch_id"]
        or not isinstance(entry["members"], (list, tuple))
    ):
        return None
    for member_id in entry["members"]:
        member = state.cards.get(member_id)
        if member is None:
            continue
        other = member.annotations.get(FREE_ONE_BATCH_FIELD)
        if isinstance(other, Mapping) and other.get("batch_id") == entry["batch_id"] and other.get("consumed"):
            return None
    return {
        "player": seat,
        "zone": "exile",
        "without_mana_cost": True,
        "allow_land": True,
        "allow_spell": True,
        "duration": ImpulseAccessDuration.END_OF_TURN.value,
        "expires_turn": entry["expires_turn"],
        "free_one_batch_id": entry["batch_id"],
    }


def consume_free_one_batch(state, seat, card) -> bool:
    entry = card.annotations.get(FREE_ONE_BATCH_FIELD)
    if not isinstance(entry, Mapping):
        return False
    if (
        entry.get("actor") != seat
        or entry.get("logical_object_id") != card.logical_object_id
        or entry.get("expires_turn") != state.turn_sequence
        or entry.get("consumed") is not False
    ):
        return False
    batch_id = entry["batch_id"]
    members = list(entry["members"])
    for member_id in members:
        member = state.cards.get(member_id)
        if member is None:
            continue
        other = member.annotations.get(FREE_ONE_BATCH_FIELD)
        if isinstance(other, Mapping) and other.get("batch_id") == batch_id:
            member.annotations[FREE_ONE_BATCH_FIELD] = {**other, "consumed": True}
    return True


def current_opponent_library_exile_play_permission(state, seat, card):
    """Return an ordinary-play grant limited to the original public exile object."""
    free_one = current_free_one_batch_permission(state, seat, card)
    if free_one is not None:
        return free_one
    bounded = _current_bounded_exile_play_permission(state, seat, card)
    if bounded is not None:
        return bounded
    from .rules.conditional_exile_cast import current_conditional_exile_cast
    from .rules.private_opponent_top_exile import current_private_top_exile_permission

    conditional = current_conditional_exile_cast(state, seat, card)
    if conditional is not None:
        return conditional

    private = current_private_top_exile_permission(state, seat, card)
    if private is not None:
        return private
    from .rules.opponents_graveyards_exile_cast import current_graveyard_exile_cast_permission

    from .rules.vehicle_damage_land_play import current_vehicle_damage_land_permission

    land_only = current_vehicle_damage_land_permission(state, seat, card)
    identity = card.annotations.get(INCARNATION_PLAY_FIELD)
    player = state.players.get(seat)
    if (
        card.zone != "exile"
        or card.face_down or not card.is_card_object
        or not isinstance(identity, (tuple, list))
        or tuple(identity) != (seat, card.logical_object_id)
        or player is None or not player.in_game
    ):
        return current_graveyard_exile_cast_permission(state, seat, card) or land_only
    return {
        "player": seat, "zone": "exile", "without_mana_cost": False,
        "allow_land": True, "allow_spell": True, "duration": "while_exiled",
    }


def opponent_library_exile_spend_context(state, seat, card, spend_context, *, selected_type_line=None):
    from .rules.opponents_graveyards_exile_cast import current_graveyard_exile_cast_permission
    from .combat_damage_library_exile import COMBAT_DAMAGE_COLOR_CAST_INCARNATION_FIELD
    from .impulse_access import current_temporary_play_permission, linked_emblem_play_source_for_view
    from .mana_restrictions import exiled_spell_any_type_payer, exile_play_mana_spend_context
    from .rules.private_opponent_top_exile import DURATION

    permission = (current_graveyard_exile_cast_permission(state, seat, card)
                  or current_opponent_library_exile_play_permission(state, seat, card))

    if permission is None and card.zone == "exile":
        from .rules.p2_b1_w02 import BREECHES_EXILE_PLAY_INCARNATION_FIELD

        temporary = current_temporary_play_permission(state, seat, card)
        if temporary is not None and (
            COMBAT_DAMAGE_COLOR_CAST_INCARNATION_FIELD in temporary
            or BREECHES_EXILE_PLAY_INCARNATION_FIELD in temporary
        ):
            return exile_play_mana_spend_context(spend_context, seat, color_only=True)

    if permission and permission.get("permanent_only"):
        from .native_rules import native
        native_private_permanent_face = native.native_private_permanent_face
        if not native_private_permanent_face(selected_type_line or ""):
            return spend_context
    if exiled_spell_any_type_payer(spend_context) == seat:
        return spend_context
    if permission is None or (permission["duration"] == DURATION and not permission.get("allow_any_mana_type")
                              and not permission.get("color_only")):
        if linked_emblem_play_source_for_view(state, seat, card) is not None:
            return exile_play_mana_spend_context(spend_context, seat, color_only=True)
        from .rules.equipped_combat_damage_effects import damaged_player_gy_cast_allows_spend
        if damaged_player_gy_cast_allows_spend(state, seat, card, selected_type_line=selected_type_line):
            return exile_play_mana_spend_context(spend_context, seat, color_only=True)
        return spend_context
    return exile_play_mana_spend_context(
        spend_context, seat, color_only=permission["duration"] == "while_exiled" or permission.get("color_only") is True,
    )


def opponent_library_exile_cast_mode(
    state, seat, card, permission, *, force_without_mana_cost, alternative_base,
    intrinsic_disturb, resolving_exile_authority, library_life_base, ordinary_private_authority=False,
):
    """Resolve this bounded permission's free versus separately-payable cast mode."""

    legacy_free = bool(
        permission and permission.get("without_mana_cost") and not intrinsic_disturb
        and not resolving_exile_authority and not library_life_base
    )
    competing_permission = current_opponent_library_exile_play_permission(state, seat, card) if legacy_free else None
    independently_payable = competing_permission is not None
    if legacy_free and competing_permission and competing_permission.get("allows_other_spell_costs") is False:
        # Do not count a private free grant as its own printed-price alternative.
        from .rules.private_opponent_top_exile import DURATION

        if competing_permission.get("duration") == DURATION:
            independently_payable = False
    if legacy_free and "random_hand_exile_identity" in permission:
        from .rules.random_hand_exile_cast import current_permission as current_hand_exile
        if (permission["random_hand_exile_identity"] != card.logical_object_id
                or current_hand_exile(state, seat, card) is None):
            raise ValueError("Missing the original public hand exile permission")
        independently_payable = bool(
            competing_permission and competing_permission.get("allow_spell", True)
            and not competing_permission.get("without_mana_cost")
        )
    separately_payable = (
        legacy_free and not force_without_mana_cost and alternative_base is None
        and not permission.get("free_one_batch_id")
        and (ordinary_private_authority or independently_payable)
    )
    return force_without_mana_cost or (legacy_free and not separately_payable), separately_payable


def commit_opponent_library_exile_spend_context(host, proposal, card, selected_option, details, type_line_field):
    from .rules.casting.spell_mana_payments import cast_mana_spend_context

    spend_context = cast_mana_spend_context(host, proposal.seat, card, details.get(type_line_field, proposal.type_line))
    if not (details.get("during_resolution") or selected_option.get(LEGACY_FREE_EXILE_CAST_FIELD)):
        spend_context = opponent_library_exile_spend_context(
            host.state, proposal.seat, card, spend_context,
            selected_type_line=details.get(type_line_field, proposal.type_line),
        )
    return spend_context


def separately_payable_exile_cast_base_options(
    host, seat, card, program, *, x_value, hint, has_x, suppress_source_costs,
    printed_base_options, zone_base_options,
):
    """Build the optional ordinary-cost branch beside a free exile-play mode."""
    free = printed_base_options(
        host, seat, card, program, x_value=x_value, hint=hint, cast_without_mana=True,
        alternative_base=None, suppress_source_costs=suppress_source_costs,
        resolving_paid_zone=None,
    )
    if free is None:
        return ()
    for option in free[0]:
        option[LEGACY_FREE_EXILE_CAST_FIELD] = 1
        if has_x:
            option["x_value_policy"] = "zero"
    return zone_base_options(
        host, seat, card, free[0], cast_without_mana=True, force_without_mana_cost=False,
        alternative_base=None, suppress_source_costs=suppress_source_costs,
        resolving_paid_zone=None,
    )


def expire_opponent_library_exile_play_permissions(state, *, active_player):
    """Release this player's bounded access at the owning cleanup boundary."""
    player = state.players.get(active_player)
    if player is None:
        return ()
    changed = []
    exile = (object_id for owner in state.players.values() for object_id in owner.zones["exile"])
    for object_id in exile:
        card = state.cards[object_id]
        batch = card.annotations.get(FREE_ONE_BATCH_FIELD)
        if isinstance(batch, Mapping) and (
            type(batch.get("expires_turn")) is not int
            or batch["expires_turn"] <= state.turn_sequence
            or batch.get("consumed") is True
        ):
            card.annotations.pop(FREE_ONE_BATCH_FIELD, None)
            if card.zone == "exile" and not card.face_down:
                changed.append(card.object_id)
        permissions = _existing_permissions(card)
        grant = permissions.get(active_player)
        if not isinstance(grant, Mapping):
            continue
        expires = grant.get("expires_at_turns_begun")
        if type(expires) is not int or player.turns_begun < expires:
            continue
        retained = {seat: value for seat, value in permissions.items() if seat != active_player}
        if retained:
            card.annotations[PLAY_PERMISSIONS_FIELD] = retained
        else:
            card.annotations.pop(PLAY_PERMISSIONS_FIELD)
        if card.zone == "exile" and not card.face_down:
            changed.append(card.object_id)
    return tuple(changed)
