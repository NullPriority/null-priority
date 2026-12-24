from __future__ import annotations

"""Native Room quote, payment, and event owners through host call signatures."""

from typing import Any, Mapping

from ..native_rules import native
from ..mana_restriction_model import ROOM_UNLOCK_MANA_SPEND_CONTEXT
from ..shared_type_doors import DoorChange, DoorInstruction, RoomEffect, SharedTypeDoors, shared_type_doors_enabled
from .action_proposals import ActionOffer


ROOM_UNLOCK_ACTION = "unlock_room"
_runtime = native.RoomUnlock


def build_room_unlock_offers(host: Any, seat: str, card: Any) -> tuple[ActionOffer, ...]:
    return _runtime.build_room_unlock_offers(host, seat, card)


def commit_room_unlock(host: Any, *, seat: str, response: Mapping[str, Any]) -> None:
    return _runtime.commit_room_unlock(host, seat, response)


def room_effect_choices(
    host: Any, card: Any, *, item: Any, clause: str,
) -> tuple[DoorChange, ...]:
    """Return server-side options in face order, or one atomic all-doors change."""
    from ..compiler.room_bindings import bind_room_effect
    from ..selection.target_query import TargetSlotQuery

    from ..errors import GameRuleError

    try:
        slots = TargetSlotQuery.for_item(item)
    except GameRuleError as exc:
        raise ValueError("Invalid Room target slots") from exc
    if slots.refs != (card.ref,) or next(slots.current(host), None) is not card:
        raise ValueError("Missing or stale Room target snapshot")
    source = bind_room_effect(clause, item=item, target=card)
    return _room_changes(host, card, source.instruction, source.actor, source)


def _room_changes(
    host: Any, card: Any, instruction: DoorInstruction, actor: str, source: RoomEffect | None,
) -> tuple[DoorChange, ...]:
    from ..card_program_faces import current_shared_type_doors

    state = host.state
    if (not shared_type_doors_enabled(state) or actor not in state.players
            or state.cards.get(card.object_id) is not card or card.zone != "battlefield"
            or card.face_down or card.phased_out or not state.players[actor].in_game):
        raise ValueError("Room choice is no longer available")
    before = current_shared_type_doors(card)
    if before is None:
        raise ValueError("The target has no current shared type line")
    visible = host._public_object_query_result(card)
    if visible is None or "room" not in visible.subtypes or "enchantment" not in visible.types:
        raise ValueError("The target is no longer a Room")
    eligible = before.eligible(instruction)
    if not eligible:
        return ()
    faces = (None,) if instruction is DoorInstruction.UNLOCK_ALL else eligible
    return tuple(DoorChange(card.object_id, card.logical_object_id, state.revision,
                            actor, instruction, face, before, card.controller, source)
                 for face in faces)


def prepare_room_change(
    host: Any, card: Any, instruction: DoorInstruction, *, actor: str, face: str | None = None,
) -> DoorChange | None:
    choices = _room_changes(host, card, instruction, actor, None)
    if not choices and face is None:
        return None
    for choice in choices:
        if type(face) is type(choice.face) and face == choice.face:
            return choice
    raise ValueError("Unavailable Room door")


def commit_room_change(host: Any, change: DoorChange, *, trigger_batch: list[Any],
                       item: Any = None, clause: str | None = None) -> None:
    """Commit within the caller's resolution transaction and shared trigger batch."""
    if type(change) is not DoorChange:
        raise ValueError("Expected a typed Room designation choice")
    card = host.state.cards.get(change.object_id)
    if card is None or type(trigger_batch) is not list:
        raise ValueError("Missing Room or resolution trigger batch")
    if change.source is None and item is None and clause is None:
        choices = _room_changes(host, card, change.instruction, change.actor, None)
    elif change.source is not None and item is not None and clause is not None:
        choices = room_effect_choices(host, card, item=item, clause=clause)
    else:
        raise ValueError("Missing or unexpected resolving Room source")
    # Never commit a caller-provided mask. Use only the live rebound choice.
    change = next((candidate for candidate in choices if candidate == change), None)
    if change is None:
        raise ValueError("Stale Room designation choice")
    after = change.after
    card.shared_type_doors = after
    if change.instruction is DoorInstruction.LOCK:
        host._log(change.actor, "room.door_locked", f"{change.actor} locked {change.face}.",
                  {"card": card.ref, "door": change.face}, changed_objects=[card.object_id])
    collect_room_unlock_events(host, card, change.before, after,
                               actor=change.actor, trigger_batch=trigger_batch)


def collect_room_unlock_events(
    host: Any, card: Any, before: SharedTypeDoors, after: SharedTypeDoors, *,
    actor: str, trigger_batch: list[Any],
) -> None:
    return _runtime.collect_room_unlock_events(host, card, before, after, actor, trigger_batch)


def _publish_unlock(host, event, context, trigger_batch):
    return _runtime.publish_unlock(host, event, context, trigger_batch)


def room_runtime_dependencies(program: Any) -> tuple[str, ...]:
    return _runtime.room_runtime_dependencies(program)
