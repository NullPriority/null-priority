"""Apply the ordered riders using only damage committed by the allocated spell."""

from ..announced_damage import ALLOCATED_DAMAGE_RIDERS_CAPABILITY, ALLOCATED_DAMAGE_RIDERS_FIELD
from ..errors import GameRuleError
from ..public_tap_state_sets import PublicTapStatePermanent, commit_public_tap_state_snapshot
from ..temporary_cast_rule_model import TemporaryCastRestrictionSpec
from .temporary_cast_restrictions import apply_temporary_cast_restriction


def allocated_damage_rider_dependencies(effect, *, group=None, max_targets=None):
    if ALLOCATED_DAMAGE_RIDERS_FIELD not in effect:
        return ()
    if group is not None:
        from .damage_capability_shapes import _FIXED_DAMAGE_TARGET_SCHEMAS

        if max_targets != 0 or group != _FIXED_DAMAGE_TARGET_SCHEMAS["any_target"]:
            raise ValueError("Committed damage riders require one unrestricted paid-X target group")
    return (ALLOCATED_DAMAGE_RIDERS_CAPABILITY, "permanent.tap_state.fixed_set",
            "casting.prohibition.resolution_until_end_of_turn")


def apply_allocated_damage_riders(host, intent, events):
    from _quorune_rules_native import committed_allocated_damage_recipients

    dealt = tuple(event for event in events if event.source == intent.source_ref and event.dealt_amount > 0)
    if not dealt:
        return
    recipients = committed_allocated_damage_recipients([
        (event.target_kind, event.target_object_id or event.target, event.target_logical_object_id)
        for event in dealt
    ])
    if recipients is None:
        raise GameRuleError("Committed allocated damage carried invalid recipient identities.")
    permanents, players = recipients
    snapshot = []
    for object_id, logical_id in permanents:
        card = host.state.cards.get(object_id)
        if card is None or card.zone != "battlefield" or card.phased_out or card.logical_object_id != logical_id:
            continue
        types, *_ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
        if "creature" in types:
            snapshot.append(PublicTapStatePermanent(object_id, logical_id, card.ref, card.controller))
    if snapshot:
        commit_public_tap_state_snapshot(host, tuple(snapshot), actor=intent.actor,
                                        tapped=True, reason="allocated spell damage")
    restriction = TemporaryCastRestrictionSpec("target", "noncreature")
    for player in players:
        if player in host.active_seats:
            apply_temporary_cast_restriction(
                host, actor=intent.actor, restriction=restriction,
                target_player=player, source_id=dealt[0].source_object_id,
            )
