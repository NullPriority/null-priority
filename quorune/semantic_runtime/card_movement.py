"""Card zone movement, draw, and stack-counter helpers for semantic_runtime.

Companion to ``zone_move_intent.py`` (one-way import of ``_is_zone_transition_host``).
Lazily imports ``ZoneTransitionOwner`` from ``..zone_transitions`` inside functions.
"""
from __future__ import annotations

from typing import Any

from .card_lookup import card_by_key_or_ref_str, card_by_object_id_or_ref, card_by_oid
from .stack_item_queries import is_spell_stack_item
from .state_access import card_controller, card_owner, resolve_state
from .zone_move_intent import _is_zone_transition_host


def move_card_to_graveyard(sink: Any, card: Any, actor: str) -> None:
    """Move ``card`` to its owner's graveyard using ``ZoneTransitionOwner`` when ``sink.move_card`` is callable."""
    state = resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "graveyard", controller=owner)
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("graveyard", [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = "graveyard"
    card.controller = owner
    card.tapped = False


def draw_one_card_bool(sink: Any, controller: str) -> bool:
    """Draw 1 card for ``controller``, returning True iff a card was drawn."""
    state = resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    library = pstate.zones.get("library")
    if not library:
        return False
    top_oid = library[-1]
    if _is_zone_transition_host(sink):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(top_oid, "hand")
    else:
        library.pop()
        hand = pstate.zones.setdefault("hand", [])
        hand.append(top_oid)
        card = (getattr(state, "cards", None) or {}).get(top_oid)
        if card is not None:
            card.zone = "hand"
            card.controller = controller
    return True


def move_card_with_fallback(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    tapped: bool = False,
) -> bool:
    """Move ``card`` to ``destination`` (trying ``ZoneTransitionOwner`` unconditionally, then direct fallback)."""
    state = resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    dest_controller = controller if controller is not None else card_owner(card)
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, destination, controller=dest_controller, tapped=tapped)
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = card_controller(card)
    owner_seat = card_owner(card)
    players = getattr(state, "players", None) or {}

    for seat in dict.fromkeys((old_ctrl, owner_seat)):
        pstate = players.get(seat)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_list = zones.get(old_zone)
            if isinstance(src_list, list):
                src_list[:] = [
                    x for x in src_list if x != object_id and x != getattr(card, "ref", None)
                ]

    target_seat = dest_controller if destination == "battlefield" else owner_seat
    dst_pstate = players.get(target_seat) or players.get(owner_seat)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.get(destination)
            if isinstance(dst_list, list) and object_id not in dst_list:
                dst_list.append(object_id)

    card.zone = destination
    if destination == "battlefield":
        card.controller = dest_controller
        card.tapped = tapped
    else:
        card.controller = owner_seat
        card.tapped = False
    return True


def move_card_to_zone_with_owner(
    sink: Any,
    card: Any,
    dest_zone: str,
    *,
    owner_seat: str,
) -> None:
    """Move ``card`` to ``dest_zone`` under ``owner_seat``, updating only ``card.zone`` on fallback."""
    oid = str(getattr(card, "object_id", "") or "")
    if _is_zone_transition_host(sink) and callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, dest_zone, controller=owner_seat)
        return
    if callable(getattr(sink, "move_card", None)):
        sink.move_card(oid, dest_zone, controller=owner_seat)
        return
    state = resolve_state(sink)
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "")
    old_owner = str(getattr(card, "owner", "") or owner_seat)
    old_pstate = players.get(old_owner)
    if old_pstate is not None and old_zone:
        old_list = (getattr(old_pstate, "zones", None) or {}).get(old_zone)
        if isinstance(old_list, list) and oid in old_list:
            old_list.remove(oid)
    dest_pstate = players.get(owner_seat)
    if dest_pstate is not None:
        dest_zones = getattr(dest_pstate, "zones", None)
        if isinstance(dest_zones, dict):
            dest_list = dest_zones.setdefault(dest_zone, [])
            if oid not in dest_list:
                dest_list.append(oid)
    card.zone = dest_zone


def counter_stack_entry(sink: Any, item: Any, *, countered_by: str, reason: str) -> bool:
    """Counter ``item`` via ``sink._counter_stack_item`` or direct stack removal + graveyard move."""
    stack_ref = str(getattr(item, "ref", None) or getattr(item, "stack_id", "") or "")
    counter_fn = getattr(sink, "_counter_stack_item", None)
    if callable(counter_fn):
        try:
            counter_fn(stack_ref, reason=reason, countered_by=countered_by)
            return True
        except TypeError:
            pass

    state = resolve_state(sink)
    stack = getattr(state, "stack", None)
    if not isinstance(stack, list):
        return False
    removed_idx: int | None = None
    for idx, entry in enumerate(stack):
        if entry is item or (stack_ref and str(getattr(entry, "ref", "") or "") == stack_ref):
            removed_idx = idx
            break
    if removed_idx is None:
        return False
    removed = stack.pop(removed_idx)

    if not is_spell_stack_item(removed):
        return True

    card_oid = getattr(removed, "card_object_id", None) or getattr(removed, "source_object_id", None)
    card = card_by_oid(sink, str(card_oid)) if card_oid else None
    if card is None and card_oid:
        card = card_by_key_or_ref_str(sink, str(card_oid))
    if card is not None and getattr(card, "zone", None) == "stack":
        owner = str(getattr(card, "owner", None) or getattr(removed, "controller", "") or "")
        move_card_to_zone_with_owner(sink, card, "graveyard", owner_seat=owner)
    return True


def draw_one_card_ref(sink: Any, seat: str) -> str | None:
    """Draw 1 card for ``seat`` using ``card_by_object_id_or_ref(state, ...)`` and return its ref."""
    state = resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None
    lib = zones.get("library")
    if not isinstance(lib, list) or not lib:
        return None
    top_oid = str(lib[-1])
    card = card_by_object_id_or_ref(state, top_oid)
    if card is None:
        lib.pop()
        return None
    move_card_with_fallback(sink, card, "hand", controller=seat, tapped=False)
    return str(getattr(card, "ref", "") or top_oid)


__all__ = [
    "counter_stack_entry",
    "draw_one_card_bool",
    "draw_one_card_ref",
    "move_card_to_graveyard",
    "move_card_to_zone_with_owner",
    "move_card_with_fallback",
]
