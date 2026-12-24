"""Runtime & choice helpers for Invasion of Gobakhan // Lightshield Array (#121).

Handles:
1. Front ETB: private reveal of target opponent's hand, optional nonland card exile
   choice validation, zone move to exile, and attaching ``GobakhanTaxedExilePermission``.
2. Back end-step trigger: putting a +1/+1 counter on each creature currently on the
   battlefield whose incarnation (CR 400.7) attacked this turn.
3. Back activated ability: sacrificing Lightshield Array to grant hexproof and
   indestructible until end of turn to each creature the controller controls.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..rules.invasion_of_gobakhan import (
    GENERIC_TAX,
    grant_gobakhan_exile_play,
)
from ..turn_history import current_turn_history_events


@dataclass(frozen=True, slots=True)
class HandExileChoiceResult:
    """Outcome of resolving Invasion of Gobakhan's ETB hand-exile choice."""

    target_opponent: str
    revealed_refs: tuple[str, ...]
    exiled_ref: str | None
    tax_generic: int


def _is_land(card: Any) -> bool:
    types = getattr(card, "types", None)
    if isinstance(types, (set, frozenset, list, tuple)):
        return "land" in {str(t).casefold() for t in types}
    type_line = getattr(card, "type_line", "")
    return "land" in str(type_line).casefold()


def _is_creature(card: Any) -> bool:
    types = getattr(card, "types", None)
    if isinstance(types, (set, frozenset, list, tuple)):
        return "creature" in {str(t).casefold() for t in types}
    type_line = getattr(card, "type_line", "")
    return "creature" in str(type_line).casefold()


def _is_enchantment(card: Any) -> bool:
    types = getattr(card, "types", None)
    if isinstance(types, (set, frozenset, list, tuple)):
        return "enchantment" in {str(t).casefold() for t in types}
    type_line = getattr(card, "type_line", "")
    return "enchantment" in str(type_line).casefold()


def build_hand_exile_offer(
    *,
    controller: str,
    target_opponent: str,
    hand_cards: Iterable[Any],
) -> dict[str, Any]:
    """Build a private-view offer revealing ``target_opponent``'s hand only to ``controller``."""
    if controller == target_opponent:
        raise GameRuleError("Invasion of Gobakhan must target an opponent")
    cards = tuple(hand_cards)
    revealed = [
        {
            "ref": card.ref,
            "name": getattr(card, "name", card.ref),
            "is_land": _is_land(card),
            "selectable": not _is_land(card),
        }
        for card in cards
    ]
    return {
        "kind": "gobakhan.hand_exile",
        "viewer": controller,
        "private_to": [controller],
        "target_opponent": target_opponent,
        "optional": True,
        "revealed_cards": revealed,
        "eligible_refs": [row["ref"] for row in revealed if row["selectable"]],
        "tax_generic": GENERIC_TAX,
    }


def validate_hand_exile_choice(
    hand_cards: Iterable[Any],
    selected_ref: str | None,
) -> Any | None:
    """Validate optional selection of one nonland card from the target opponent's hand."""
    if selected_ref is None:
        return None
    if type(selected_ref) is not str or not selected_ref:
        raise GameRuleError("Exile selection must be None or a non-empty card ref")
    by_ref = {card.ref: card for card in hand_cards}
    card = by_ref.get(selected_ref)
    if card is None:
        raise GameRuleError(f"Selected card is not in the target opponent's hand: {selected_ref}")
    if _is_land(card):
        raise GameRuleError(f"Invasion of Gobakhan cannot exile a land card: {selected_ref}")
    return card


def apply_gobakhan_hand_exile(
    host: Any,
    *,
    controller: str,
    target_opponent: str,
    selected_ref: str | None,
    reason: str = "invasion_of_gobakhan_etb",
) -> HandExileChoiceResult:
    """Resolve Invasion of Gobakhan's ETB: look at opponent's hand and optionally exile a nonland."""
    state = host.state
    if controller == target_opponent:
        raise GameRuleError("Invasion of Gobakhan must target an opponent")
    opp_player = state.players.get(target_opponent)
    if opp_player is None or not getattr(opp_player, "in_game", False):
        raise GameRuleError(f"Target opponent is not active: {target_opponent}")

    hand_cards = [
        card
        for card in state.cards.values()
        if getattr(card, "zone", None) == "hand" and getattr(card, "owner", None) == target_opponent
    ]
    revealed_refs = tuple(sorted(card.ref for card in hand_cards))
    chosen = validate_hand_exile_choice(hand_cards, selected_ref)

    exiled_ref: str | None = None
    if chosen is not None:
        move_fn = getattr(host, "_move_card", None)
        if callable(move_fn):
            move_fn(chosen, "exile", reason=reason)
        else:
            chosen.zone = "exile"
            chosen.face_down = False
            # New zone incarnation per CR 400.7 if host doesn't handle it
            new_id = f"{chosen.logical_object_id}:exile"
            chosen.logical_object_id = new_id
        if getattr(chosen, "zone", None) == "exile":
            grant_gobakhan_exile_play(chosen, exiled_by=controller)
            exiled_ref = chosen.ref

    log_fn = getattr(host, "_log", None)
    if callable(log_fn):
        # Privacy: never include unchosen hand card refs in public changed_players log.
        log_fn(
            controller,
            "gobakhan.hand_exile",
            (
                f"{controller} looked at {target_opponent}'s hand and exiled {exiled_ref}."
                if exiled_ref
                else f"{controller} looked at {target_opponent}'s hand and exiled nothing."
            ),
            {
                "controller": controller,
                "target_opponent": target_opponent,
                "exiled_ref": exiled_ref,
                "tax_generic": GENERIC_TAX if exiled_ref else 0,
                "reason": reason,
            },
            changed_players=[controller, target_opponent],
        )

    return HandExileChoiceResult(
        target_opponent=target_opponent,
        revealed_refs=revealed_refs,
        exiled_ref=exiled_ref,
        tax_generic=GENERIC_TAX if exiled_ref else 0,
    )


def attacked_incarnations_this_turn(state: Any) -> frozenset[str]:
    """Return the set of ``logical_object_id`` values that attacked this turn (CR 400.7)."""
    history = getattr(state, "turn_history", None)
    turn = getattr(state, "turn_sequence", 0)
    if history is None or getattr(history, "schema_version", None) != 1 or getattr(history, "turn_sequence", None) != turn:
        return frozenset()
    return frozenset(
        event.object_incarnation
        for event in current_turn_history_events(history, turn_sequence=turn, kind="creature_attacked")
        if event.object_incarnation
    )


def apply_lightshield_end_step_counters(
    host: Any,
    *,
    controller: str,
    reason: str = "lightshield_array_end_step",
) -> tuple[str, ...]:
    """Put a +1/+1 counter on each creature on the battlefield that attacked this turn."""
    state = host.state
    attacked = attacked_incarnations_this_turn(state)
    affected: list[str] = []
    if not attacked:
        return ()

    for card in sorted(state.cards.values(), key=lambda c: c.ref):
        if getattr(card, "zone", None) != "battlefield":
            continue
        if not _is_creature(card):
            continue
        if getattr(card, "logical_object_id", None) not in attacked:
            continue
        counters = getattr(card, "counters", None)
        if counters is None:
            card.counters = {"+1/+1": 1}
        else:
            counters["+1/+1"] = int(counters.get("+1/+1", 0)) + 1
        affected.append(card.ref)

    log_fn = getattr(host, "_log", None)
    if callable(log_fn) and affected:
        log_fn(
            controller,
            "lightshield_array.end_step_counters",
            f"Put a +1/+1 counter on {len(affected)} creature(s) that attacked this turn.",
            {"controller": controller, "affected_refs": list(affected), "reason": reason},
            changed_players=list(state.players.keys()),
        )
    return tuple(affected)


def apply_lightshield_sacrifice_protection(
    host: Any,
    *,
    controller: str,
    source_ref: str,
    reason: str = "lightshield_array_sacrifice",
) -> tuple[str, ...]:
    """Sacrifice Lightshield Array to grant controlled creatures hexproof and indestructible EOT."""
    state = host.state
    source = state.cards.get(source_ref)
    if source is None or getattr(source, "zone", None) != "battlefield":
        raise GameRuleError(f"Lightshield Array is not on the battlefield: {source_ref}")
    if getattr(source, "controller", None) != controller:
        raise GameRuleError(f"Seat {controller} does not control {source_ref}")
    if not _is_enchantment(source):
        raise GameRuleError(f"Lightshield Array source must be an enchantment: {source_ref}")

    move_fn = getattr(host, "_move_card", None)
    if callable(move_fn):
        move_fn(source, "graveyard", reason=f"{reason}_cost")
    else:
        source.zone = "graveyard"

    affected: list[str] = []
    for card in sorted(state.cards.values(), key=lambda c: c.ref):
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if not _is_creature(card):
            continue
        temp_kw = getattr(card, "temporary_keywords", None)
        if temp_kw is None:
            card.temporary_keywords = {"hexproof", "indestructible"}
        elif isinstance(temp_kw, set):
            temp_kw.update(("hexproof", "indestructible"))
        elif isinstance(temp_kw, list):
            for kw in ("hexproof", "indestructible"):
                if kw not in temp_kw:
                    temp_kw.append(kw)
        elif isinstance(temp_kw, dict):
            temp_kw["hexproof"] = True
            temp_kw["indestructible"] = True
        affected.append(card.ref)

    log_fn = getattr(host, "_log", None)
    if callable(log_fn):
        log_fn(
            controller,
            "lightshield_array.protection",
            f"{controller}'s creatures gain hexproof and indestructible until end of turn.",
            {
                "controller": controller,
                "sacrificed_ref": source_ref,
                "affected_refs": list(affected),
                "keywords": ["hexproof", "indestructible"],
                "reason": reason,
            },
            changed_players=list(state.players.keys()),
        )
    return tuple(affected)
