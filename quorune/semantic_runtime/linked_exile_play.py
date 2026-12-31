"""Read the live controller's normal-cost permission over linked exiled cards."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..activation_condition_model import ActivationConditionKind
from ..rules.activation.turn_event_conditions import activation_turn_event_status
from ..rules.linked_exile_play import (
    LINKED_EXILE_PLAY_EVENT,
    LINKED_EXILE_PLAY_HANDLER,
    PERMISSION_BASE_DEPENDENCIES,
    LinkedExilePlaySpec,
    is_opposing_draw_pair,
)
from .action_permissions import ActionPermissionKind, StaticActionPermission, controller_action_permissions
from .context import SemanticNodeError


@dataclass(frozen=True, slots=True)
class LinkedExilePlayPermissionHandler:
    handler_id: str = LINKED_EXILE_PLAY_HANDLER
    schema_version: int = 1
    family: str = "permission.action.static"
    event: str = LINKED_EXILE_PLAY_EVENT
    rule_references: tuple[str, ...] = ("118.9", "305.2", "601.2", "607.2a")
    capability_dependencies: tuple[str, ...] = PERMISSION_BASE_DEPENDENCIES

    def validate(self, descriptor):
        try:
            return LinkedExilePlaySpec.from_descriptor(descriptor)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(self, descriptor, context):
        spec = self.validate(descriptor)
        from ..rules.share_the_spoils import SHARE_THE_SPOILS_ABILITY_PAIR
        shared = spec.ability_pair == SHARE_THE_SPOILS_ABILITY_PAIR
        per_player = shared or spec.per_player_same_turn or is_opposing_draw_pair(spec.ability_pair)
        players = context.active_seats if per_player else (context.source_controller,)
        return tuple(
            StaticActionPermission(
                kind=ActionPermissionKind.LINKED_EXILE_PLAY,
                player=seat,
                source_ref=context.source_ref,
                source_logical_object_id=context.source_logical_object_id,
                source_semantic_key=context.source_semantic_key,
                linked_exile_ability_pair=spec.ability_pair,
                linked_exile_own_turn_only=spec.own_turn_only,
                linked_exile_require_opponent_lost_life=spec.require_opponent_lost_life,
                linked_exile_per_player_same_turn=spec.per_player_same_turn,
            )
            for seat in players
        )


def controller_linked_exile_play_permissions(host, seat, card):
    if card.zone != "exile":
        return ()
    from ..linked_ability_exile_state import card_has_current_exile_link

    matched = []
    opponent_lost_life_ok: bool | None = None
    for permission in controller_action_permissions(host, seat):
        if permission.kind is not ActionPermissionKind.LINKED_EXILE_PLAY:
            continue
        if is_opposing_draw_pair(permission.linked_exile_ability_pair):
            from ..linked_ability_exile_state import can_play_opposing_draw_card
            from ..zone_object_state import face_down_exile_viewers

            # A prospective face can be a view. Revalidate the physical card
            # before using either its private knowledge or its source link.
            physical = host.state.cards.get(card.object_id)
            if (physical is None or physical.logical_object_id != card.logical_object_id
                    or seat not in face_down_exile_viewers(host.state, physical)):
                continue
            if can_play_opposing_draw_card(
                physical,
                seat=seat,
                source_incarnation=permission.source_logical_object_id,
                ability_pair=permission.linked_exile_ability_pair,
            ):
                matched.append(permission)
            continue
        if card.face_down:
            continue
        if permission.linked_exile_own_turn_only and seat != host.state.active_player:
            continue
        from ..rules.share_the_spoils import SHARE_THE_SPOILS_ABILITY_PAIR, _used
        if (permission.linked_exile_ability_pair == SHARE_THE_SPOILS_ABILITY_PAIR
                and _used(host.state, seat, permission.source_logical_object_id)):
            continue
        if permission.linked_exile_require_opponent_lost_life:
            if opponent_lost_life_ok is None:
                status, _reason = activation_turn_event_status(
                    host, seat, ActivationConditionKind.OPPONENT_LOST_LIFE_THIS_TURN,
                )
                opponent_lost_life_ok = status == "payable"
            if not opponent_lost_life_ok:
                continue
        if permission.linked_exile_per_player_same_turn:
            marker = card.annotations.get("linked_exile_draw_turn")
            if (
                not isinstance(marker, Mapping)
                or marker.get("player") != seat
                or marker.get("turn_sequence") != host.state.turn_sequence
                or marker.get("exiled_logical_object_id") != card.logical_object_id
            ):
                continue
        if card_has_current_exile_link(
            card,
            source_incarnation=permission.source_logical_object_id,
            ability_pair=permission.linked_exile_ability_pair,
        ):
            matched.append(permission)
    return tuple(matched)
