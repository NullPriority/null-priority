from __future__ import annotations

"""Native Room quote, payment, and event owners through host call signatures."""

from typing import Any, Mapping

from ..native_rules import native
from ..mana_restriction_model import ROOM_UNLOCK_MANA_SPEND_CONTEXT
from ..shared_type_doors import SharedTypeDoors
from .action_proposals import ActionOffer


ROOM_UNLOCK_ACTION = "unlock_room"
_runtime = native.RoomUnlock


def build_room_unlock_offers(host: Any, seat: str, card: Any) -> tuple[ActionOffer, ...]:
    return _runtime.build_room_unlock_offers(host, seat, card)


def commit_room_unlock(host: Any, *, seat: str, response: Mapping[str, Any]) -> None:
    return _runtime.commit_room_unlock(host, seat, response)


def collect_room_unlock_events(
    host: Any, card: Any, before: SharedTypeDoors, after: SharedTypeDoors, *,
    actor: str, trigger_batch: list[Any],
) -> None:
    return _runtime.collect_room_unlock_events(host, card, before, after, actor, trigger_batch)


def _publish_unlock(host, event, context, trigger_batch):
    return _runtime.publish_unlock(host, event, context, trigger_batch)


def room_runtime_dependencies(program: Any) -> tuple[str, ...]:
    return _runtime.room_runtime_dependencies(program)
