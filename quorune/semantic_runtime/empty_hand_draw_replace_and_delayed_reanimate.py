"""Semantic runtime handlers for Blood Scrivener (if you would draw a card
while you have no cards in hand, instead you draw two cards and you lose 1
life) and Rescue from the Underworld (additional cost sacrifice a creature;
choose target creature card in your graveyard; return that card and the
sacrificed card to the battlefield under your control at the beginning of your
next upkeep; exile Rescue from the Underworld).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
    shared_current_turn_sequence_fc903167 as _current_turn_sequence,
    shared_draw_one_card_dcb33937 as _draw_one_card,
    shared_logical_incarnation_613ac2d5 as _logical_incarnation,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BLOOD_SCRIVENER_NAME = "Blood Scrivener"
BLOOD_SCRIVENER_ORACLE_ID = "af66da4b-2f36-4dd2-a5c6-18e6023c5aba"
BLOOD_SCRIVENER_TEMPLATE_ID = "blood-scrivener-empty-hand-draw-replace-v1"
BLOOD_SCRIVENER_OP = "blood_scrivener_empty_hand_draw_replace"
BLOOD_SCRIVENER_HANDLER_ID = "choice.empty_hand_draw_replace.blood_scrivener.v1"
BLOOD_SCRIVENER_CAPABILITY = "replacement.draw.empty_hand_draw_two_lose_one"
BLOOD_SCRIVENER_EVENT = "empty_hand_draw_replace.blood_scrivener.resolved"
BLOOD_SCRIVENER_STATS_KEY = "blood_scrivener_records"

RESCUE_UNDERWORLD_NAME = "Rescue from the Underworld"
RESCUE_UNDERWORLD_ORACLE_ID = "7217ea53-3685-48d6-9df1-58a551f8c979"
RESCUE_UNDERWORLD_TEMPLATE_ID = "rescue-from-the-underworld-delayed-reanimate-v1"
RESCUE_UNDERWORLD_OP = "rescue_from_the_underworld_delayed_reanimate"
RESCUE_UNDERWORLD_UPKEEP_OP = "rescue_from_the_underworld_upkeep_return"
RESCUE_UNDERWORLD_HANDLER_ID = "choice.delayed_reanimate.rescue_from_the_underworld.v1"
RESCUE_UNDERWORLD_CAPABILITY = "spell.sacrifice_cost_delayed_next_upkeep_reanimate_exile_self"
RESCUE_UNDERWORLD_EVENT = "delayed_reanimate.rescue_from_the_underworld.resolved"
RESCUE_UNDERWORLD_UPKEEP_EVENT = "delayed_reanimate.rescue_from_the_underworld.upkeep_resolved"
RESCUE_UNDERWORLD_STATS_KEY = "rescue_from_the_underworld_records"
RESCUE_UNDERWORLD_DELAYED_KEY = "rescue_from_the_underworld_delayed_triggers"

PUBLIC_RETURN_ZONES: frozenset[str] = frozenset({"graveyard", "exile", "command"})

EMPTY_HAND_DRAW_REPLACE_AND_DELAYED_REANIMATE_OPS: frozenset[str] = frozenset(
    {
        BLOOD_SCRIVENER_OP,
        RESCUE_UNDERWORLD_OP,
        RESCUE_UNDERWORLD_UPKEEP_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BloodScrivenerDrawIntent:
    """Intent for Blood Scrivener draw replacement: when drawing cards one at a
    time while having no cards in hand, each unapplied Blood Scrivener on the
    battlefield replaces a draw with drawing two cards and losing 1 life.
    """

    controller: str
    source_ref: str
    draw_count: int = 1
    replacement_order: tuple[str, ...] = ()


@dataclass(frozen=True)
class RescueFromTheUnderworldIntent:
    """Intent for Rescue from the Underworld resolution: schedules a delayed
    triggered ability for the controller's next upkeep to return the targeted
    creature card from the graveyard and the sacrificed non-token creature card
    from its current public zone to the battlefield under the controller's
    control, then exiles Rescue from the Underworld immediately upon resolution.
    """

    controller: str
    source_ref: str
    sacrificed_ref: str = ""
    sacrificed_zone: str = "graveyard"
    sacrificed_is_token: bool = False
    sacrificed_logical_id: str = ""
    target_ref: str = ""
    target_logical_id: str = ""
    had_target: bool = True
    target_illegal: bool = False
    cast_turn_sequence: int | None = None


@dataclass(frozen=True)
class RescueFromTheUnderworldUpkeepIntent:
    """Intent for resolving a pending Rescue from the Underworld delayed upkeep
    trigger."""

    controller: str
    trigger_id: str = ""
    turn_sequence: int | None = None


EMPTY_HAND_DRAW_REPLACE_AND_DELAYED_REANIMATE_INTENT_TYPES: tuple[type[Any], ...] = (
    BloodScrivenerDrawIntent,
    RescueFromTheUnderworldIntent,
    RescueFromTheUnderworldUpkeepIntent,
)


# ---------------------------------------------------------------------------
# Shared state helpers
# ---------------------------------------------------------------------------


def _ensure_annotations_list(state: Any, key: str) -> list[dict[str, Any]]:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, dict):
        annotations = {}
        try:
            setattr(state, "annotations", annotations)
        except Exception:
            pass
    bucket = annotations.get(key)
    if not isinstance(bucket, list):
        bucket = []
        annotations[key] = bucket
    return bucket


def _hand_list(state: Any, controller: str) -> list[str]:
    player = _player_by_seat(state, controller)
    if player is not None:
        zones = getattr(player, "zones", None)
        if isinstance(zones, dict):
            hand = zones.get("hand")
            if isinstance(hand, list):
                return hand
        hand = getattr(player, "hand", None)
        if isinstance(hand, list):
            return hand
    hands = getattr(state, "hands", None)
    if isinstance(hands, dict):
        hand = hands.get(controller)
        if isinstance(hand, list):
            return hand
    return []


def _draw_single_card_ref(state_or_host: Any, state: Any, controller: str) -> str | None:
    """Draw one card for ``controller`` and return its card ref, or ``None`` if
    the library is empty. Supports both real ``GameState`` players (with
    ``.zones``) and dict-based ``libraries``/``hands`` stubs."""
    pstate = _player_by_seat(state, controller)
    if pstate is not None and isinstance(getattr(pstate, "zones", None), dict):
        library = pstate.zones.get("library")
        if not library:
            return None
        top_ref = str(library[-1])
        if _draw_one_card(state_or_host, controller):
            return top_ref
        return None
    libraries = getattr(state, "libraries", None)
    if isinstance(libraries, dict):
        lib = libraries.get(controller)
        if not isinstance(lib, list) or not lib:
            return None
        drawn_ref = str(lib.pop(0))
        hands = getattr(state, "hands", None)
        if not isinstance(hands, dict):
            hands = {}
            try:
                setattr(state, "hands", hands)
            except Exception:
                pass
        hand = hands.setdefault(controller, [])
        hand.append(drawn_ref)
        card = _card_by_ref(state, drawn_ref)
        if card is not None:
            setattr(card, "zone", "hand")
            setattr(card, "controller", controller)
        return drawn_ref
    return None


def _player_by_seat(state: Any, seat: str) -> Any | None:
    players = getattr(state, "players", None)
    if isinstance(players, dict):
        return players.get(seat)
    return None


def _lose_life(state: Any, seat: str, amount: int) -> int:
    if amount <= 0:
        return 0
    player = _player_by_seat(state, seat)
    if player is None:
        return 0
    current = int(getattr(player, "life", 0))
    setattr(player, "life", current - amount)
    return amount


def _card_zone(card: Any) -> str:
    return str(getattr(card, "zone", "") or "").lower()


def _card_name(state: Any, card: Any) -> str:
    if card is None:
        return ""
    eff = getattr(state, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                val = data.get("name")
                if isinstance(val, str) and val.strip():
                    return val.strip()
        except Exception:
            pass
    val = getattr(card, "name", None)
    if isinstance(val, str) and val.strip():
        return val.strip()
    return ""


def _is_creature_card(state: Any, card: Any) -> bool:
    tl = _card_type_line(state, card)
    types_fn = getattr(state, "_type_parts", None)
    if callable(types_fn):
        try:
            types, _subtypes, _supertypes = types_fn(tl)
            return "creature" in types
        except Exception:
            pass
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _is_token_card(card: Any) -> bool:
    return bool(getattr(card, "is_token", False) or getattr(card, "token", False))


def _card_owner(card: Any) -> str:
    owner = str(getattr(card, "owner", "") or "")
    if owner:
        return owner
    return str(getattr(card, "controller", "") or "")


def _iter_cards(state: Any) -> Sequence[tuple[str, Any]]:
    cards = getattr(state, "cards", None)
    if isinstance(cards, dict):
        return tuple(sorted(cards.items(), key=lambda kv: str(kv[0])))
    return ()


def _move_card_between_zone_lists(
    state: Any,
    card_ref: str,
    old_zone: str,
    new_zone: str,
    owner: str,
    controller: str,
) -> None:
    zone_attr_map = {
        "graveyard": ("graveyards", owner),
        "exile": ("exiles", owner),
        "command": ("command_zones", owner),
        "stack": ("stack", None),
        "battlefield": ("battlefield", controller),
        "hand": ("hands", owner),
    }
    if old_zone in zone_attr_map:
        attr_name, seat = zone_attr_map[old_zone]
        container = getattr(state, attr_name, None)
        if seat is None and isinstance(container, list) and card_ref in container:
            container.remove(card_ref)
        elif isinstance(container, dict):
            zlist = container.get(seat)
            if isinstance(zlist, list) and card_ref in zlist:
                zlist.remove(card_ref)
    if new_zone in zone_attr_map:
        attr_name, seat = zone_attr_map[new_zone]
        container = getattr(state, attr_name, None)
        if seat is None and isinstance(container, list) and card_ref not in container:
            container.append(card_ref)
        elif isinstance(container, dict):
            zlist = container.get(seat)
            if isinstance(zlist, list) and card_ref not in zlist:
                zlist.append(card_ref)


# ---------------------------------------------------------------------------
# Blood Scrivener helpers & execution
# ---------------------------------------------------------------------------


def active_blood_scrivener_refs(
    state_or_host: Any,
    controller: str,
    *,
    replacement_order: Sequence[str] = (),
) -> tuple[str, ...]:
    """Return active, non-phased-out Blood Scrivener refs controlled by
    ``controller`` on the battlefield."""
    state = _resolve_state(state_or_host)
    if state is None or not controller:
        return ()
    found: list[str] = []
    for ref, card in _iter_cards(state):
        if _card_zone(card) != "battlefield":
            continue
        if bool(getattr(card, "phased_out", False)):
            continue
        if _card_controller(card) != controller:
            continue
        if _card_name(state, card) != BLOOD_SCRIVENER_NAME:
            continue
        found.append(str(ref))
    if not replacement_order:
        return tuple(found)
    order_index = {str(ref): idx for idx, ref in enumerate(replacement_order)}
    return tuple(sorted(found, key=lambda r: (order_index.get(r, len(order_index)), r)))


def resolve_empty_hand_draw_sequence(
    state_or_host: Any,
    controller: str,
    *,
    draw_count: int = 1,
    replacement_order: Sequence[str] = (),
) -> dict[str, Any]:
    """Resolve ``draw_count`` sequential card draws for ``controller`` with
    Blood Scrivener's replacement effect applied one draw at a time.

    Scryfall rulings implemented faithfully:
    1. Drawing multiple cards happens one at a time. With 1 Blood Scrivener and
       no cards in hand, "draw two cards" replaces the first draw with "draw
       two cards and lose 1 life", then draws the second card normally (3 cards
       drawn, 1 life lost).
    2. Multiple Blood Scriveners each apply at most once per draw event chain.
       With 2 Blood Scriveners and no cards in hand, drawing 1 card becomes:
       draw 2 cards, lose 1 life, draw 1 card, lose 1 life (3 cards drawn, 2
       life lost).
    """
    state = _resolve_state(state_or_host)
    if state is None:
        raise SemanticNodeError("Blood Scrivener requires a game state")
    if not controller:
        raise SemanticNodeError("Blood Scrivener requires a controller seat")
    if draw_count < 0:
        raise SemanticNodeError("Blood Scrivener draw_count must be non-negative")

    active_refs = active_blood_scrivener_refs(
        state,
        controller,
        replacement_order=replacement_order,
    )
    # LIFO stack of operations: ("draw", frozenset_of_applied_scriveners) | ("lose_life", 1)
    work: list[tuple[str, Any]] = [("draw", frozenset()) for _ in range(draw_count)]
    drawn_refs: list[str] = []
    life_lost = 0
    empty_library_attempts = 0
    replacements_applied: list[str] = []
    event_order: list[str] = []

    while work:
        op_kind, payload = work.pop()
        if op_kind == "lose_life":
            lost = _lose_life(state, controller, int(payload))
            life_lost += lost
            event_order.append(f"lose_life:{lost}")
            continue

        applied: frozenset[str] = payload
        hand = _hand_list(state, controller)
        if not hand:
            next_scrivener = next((r for r in active_refs if r not in applied), None)
            if next_scrivener is not None:
                new_applied = applied | {next_scrivener}
                replacements_applied.append(next_scrivener)
                # LIFO push in reverse execution order:
                # execute draw -> draw -> lose 1 life.
                work.append(("lose_life", 1))
                work.append(("draw", new_applied))
                work.append(("draw", new_applied))
                continue

        drawn_ref = _draw_single_card_ref(state_or_host, state, controller)
        if drawn_ref:
            drawn_refs.append(str(drawn_ref))
            event_order.append(f"draw:{drawn_ref}")
        else:
            empty_library_attempts += 1
            event_order.append("draw:empty_library")

    details = {
        "controller": controller,
        "requested_draws": int(draw_count),
        "drawn_refs": list(drawn_refs),
        "cards_drawn": len(drawn_refs),
        "life_lost": life_lost,
        "empty_library_attempts": empty_library_attempts,
        "active_scriveners": list(active_refs),
        "replacements_applied": list(replacements_applied),
        "event_order": list(event_order),
    }
    _ensure_stats_list(state, BLOOD_SCRIVENER_STATS_KEY).append(details)
    _log_event(
        state,
        controller,
        BLOOD_SCRIVENER_EVENT,
        f"Blood Scrivener resolved {len(drawn_refs)} draw(s) and {life_lost} life loss",
        details,
    )
    return details


def execute_blood_scrivener_draw_intent(
    state_or_host: Any,
    intent: BloodScrivenerDrawIntent,
) -> dict[str, Any]:
    return resolve_empty_hand_draw_sequence(
        state_or_host,
        intent.controller,
        draw_count=intent.draw_count,
        replacement_order=intent.replacement_order,
    )


# ---------------------------------------------------------------------------
# Rescue from the Underworld helpers & execution
# ---------------------------------------------------------------------------


def legal_graveyard_creature_targets(
    state_or_host: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of legal creature cards in ``controller``'s graveyard."""
    state = _resolve_state(state_or_host)
    if state is None or not controller:
        return ()
    legal: list[str] = []
    for ref, card in _iter_cards(state):
        if _card_zone(card) != "graveyard":
            continue
        if _card_owner(card) != controller:
            continue
        if _is_token_card(card):
            continue
        if not _is_creature_card(state, card):
            continue
        legal.append(str(ref))
    return tuple(legal)


def legal_sacrifice_creature_refs(
    state_or_host: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of non-phased-out creatures on the battlefield controlled by
    ``controller`` that can be sacrificed as Rescue from the Underworld's
    additional cost."""
    state = _resolve_state(state_or_host)
    if state is None or not controller:
        return ()
    legal: list[str] = []
    for ref, card in _iter_cards(state):
        if _card_zone(card) != "battlefield":
            continue
        if bool(getattr(card, "phased_out", False)):
            continue
        if _card_controller(card) != controller:
            continue
        if not _is_creature_card(state, card):
            continue
        legal.append(str(ref))
    return tuple(legal)


def _exile_spell_on_resolution(state: Any, source_ref: str, controller: str) -> bool:
    if not source_ref:
        return False
    card = _card_by_ref(state, source_ref)
    if card is None:
        return False
    old_zone = _card_zone(card)
    if old_zone == "exile":
        return True
    owner = _card_owner(card) or controller
    setattr(card, "zone", "exile")
    _move_card_between_zone_lists(state, source_ref, old_zone, "exile", owner, controller)
    return True


def execute_rescue_from_the_underworld_intent(
    state_or_host: Any,
    intent: RescueFromTheUnderworldIntent,
) -> dict[str, Any]:
    """Resolve Rescue from the Underworld:
    - If target is illegal or absent, fail closed (no delayed trigger created).
    - Otherwise schedule a delayed upkeep trigger tracking the target creature
      card in the graveyard and (if not a token and in a public zone) the
      sacrificed creature card in the public zone it entered.
    - Exile Rescue from the Underworld immediately as part of resolution.
    """
    state = _resolve_state(state_or_host)
    if state is None:
        raise SemanticNodeError("Rescue from the Underworld requires a game state")
    if not intent.controller:
        raise SemanticNodeError("Rescue from the Underworld requires a controller seat")

    turn_seq = (
        intent.cast_turn_sequence
        if intent.cast_turn_sequence is not None
        else _current_turn_sequence(state)
    )

    if not intent.had_target or intent.target_illegal or not intent.target_ref:
        details = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "resolved": False,
            "reason": "no_legal_target",
            "delayed_trigger_created": False,
            "exiled_self": False,
        }
        _ensure_stats_list(state, RESCUE_UNDERWORLD_STATS_KEY).append(details)
        _log_event(
            state,
            intent.controller,
            RESCUE_UNDERWORLD_EVENT,
            "Rescue from the Underworld failed to resolve (no legal target)",
            details,
        )
        return details

    target_card = _card_by_ref(state, intent.target_ref)
    if (
        target_card is None
        or _card_zone(target_card) != "graveyard"
        or _card_owner(target_card) != intent.controller
        or _is_token_card(target_card)
        or not _is_creature_card(state, target_card)
    ):
        details = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "resolved": False,
            "reason": "target_illegal",
            "delayed_trigger_created": False,
            "exiled_self": False,
        }
        _ensure_stats_list(state, RESCUE_UNDERWORLD_STATS_KEY).append(details)
        _log_event(
            state,
            intent.controller,
            RESCUE_UNDERWORLD_EVENT,
            "Rescue from the Underworld target is illegal on resolution",
            details,
        )
        return details

    target_lid = intent.target_logical_id or _logical_incarnation(target_card)
    tracked_entries: list[dict[str, Any]] = [
        {
            "role": "target",
            "ref": intent.target_ref,
            "expected_zone": "graveyard",
            "logical_id": target_lid,
        }
    ]

    sacrificed_zone = str(intent.sacrificed_zone or "graveyard").lower()
    if (
        intent.sacrificed_ref
        and intent.sacrificed_ref != intent.target_ref
        and not intent.sacrificed_is_token
        and sacrificed_zone in PUBLIC_RETURN_ZONES
    ):
        sac_card = _card_by_ref(state, intent.sacrificed_ref)
        sac_lid = intent.sacrificed_logical_id or (
            _logical_incarnation(sac_card) if sac_card is not None else ""
        )
        if sac_card is not None and not _is_token_card(sac_card):
            tracked_entries.append(
                {
                    "role": "sacrificed",
                    "ref": intent.sacrificed_ref,
                    "expected_zone": sacrificed_zone,
                    "logical_id": sac_lid,
                }
            )

    delayed_list = _ensure_annotations_list(state, RESCUE_UNDERWORLD_DELAYED_KEY)
    trigger_id = f"rescue-underworld:{intent.source_ref}:{turn_seq}:{len(delayed_list)}"
    trigger_record: dict[str, Any] = {
        "trigger_id": trigger_id,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "cast_turn_sequence": turn_seq,
        "entries": tracked_entries,
        "sacrificed_ref": intent.sacrificed_ref,
        "sacrificed_is_token": bool(intent.sacrificed_is_token),
        "sacrificed_zone": sacrificed_zone,
        "resolved": False,
    }
    delayed_list.append(trigger_record)

    exiled_self = _exile_spell_on_resolution(state, intent.source_ref, intent.controller)

    details = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "trigger_id": trigger_id,
        "target_ref": intent.target_ref,
        "sacrificed_ref": intent.sacrificed_ref,
        "sacrificed_is_token": bool(intent.sacrificed_is_token),
        "sacrificed_zone": sacrificed_zone,
        "tracked_count": len(tracked_entries),
        "resolved": True,
        "delayed_trigger_created": True,
        "exiled_self": exiled_self,
    }
    _ensure_stats_list(state, RESCUE_UNDERWORLD_STATS_KEY).append(details)
    _log_event(
        state,
        intent.controller,
        RESCUE_UNDERWORLD_EVENT,
        "Rescue from the Underworld exiled itself and scheduled upkeep return",
        details,
    )
    return details


def resolve_rescue_upkeep_trigger(
    state_or_host: Any,
    controller: str,
    *,
    trigger_id: str = "",
    turn_sequence: int | None = None,
) -> dict[str, Any]:
    """Resolve pending Rescue from the Underworld delayed upkeep trigger(s)
    for ``controller``."""
    state = _resolve_state(state_or_host)
    if state is None:
        raise SemanticNodeError("Rescue from the Underworld upkeep trigger requires a game state")
    if not controller:
        raise SemanticNodeError("Rescue from the Underworld upkeep trigger requires a controller")

    current_turn = turn_sequence if turn_sequence is not None else _current_turn_sequence(state)
    delayed_list = _ensure_annotations_list(state, RESCUE_UNDERWORLD_DELAYED_KEY)

    returned_refs: list[str] = []
    skipped: list[dict[str, str]] = []
    triggers_resolved: list[str] = []

    for record in delayed_list:
        if record.get("resolved"):
            continue
        if record.get("controller") != controller:
            continue
        if trigger_id and record.get("trigger_id") != trigger_id:
            continue
        cast_turn = record.get("cast_turn_sequence")
        if (
            not trigger_id
            and isinstance(cast_turn, int)
            and isinstance(current_turn, int)
            and current_turn <= cast_turn
        ):
            continue

        record["resolved"] = True
        triggers_resolved.append(str(record.get("trigger_id", "")))
        seen_refs: set[str] = set()

        for entry in record.get("entries", ()):
            ref = str(entry.get("ref") or "")
            if not ref or ref in seen_refs:
                continue
            seen_refs.add(ref)
            expected_zone = str(entry.get("expected_zone") or "graveyard").lower()
            expected_lid = str(entry.get("logical_id") or "")
            card = _card_by_ref(state, ref)
            if card is None:
                skipped.append({"ref": ref, "reason": "missing"})
                continue
            if _is_token_card(card):
                skipped.append({"ref": ref, "reason": "token"})
                continue
            actual_zone = _card_zone(card)
            if actual_zone != expected_zone:
                skipped.append({"ref": ref, "reason": f"left_{expected_zone}"})
                continue
            actual_lid = _logical_incarnation(card)
            if expected_lid and actual_lid and actual_lid != expected_lid:
                skipped.append({"ref": ref, "reason": "incarnation_changed"})
                continue

            owner = _card_owner(card) or controller
            setattr(card, "zone", "battlefield")
            setattr(card, "controller", controller)
            _move_card_between_zone_lists(
                state,
                ref,
                actual_zone,
                "battlefield",
                owner,
                controller,
            )
            returned_refs.append(ref)

    details = {
        "controller": controller,
        "turn_sequence": current_turn,
        "triggers_resolved": triggers_resolved,
        "returned_refs": returned_refs,
        "skipped": skipped,
    }
    _ensure_stats_list(state, RESCUE_UNDERWORLD_STATS_KEY).append(details)
    _log_event(
        state,
        controller,
        RESCUE_UNDERWORLD_UPKEEP_EVENT,
        f"Rescue from the Underworld upkeep returned {len(returned_refs)} card(s)",
        details,
    )
    return details


def execute_rescue_upkeep_intent(
    state_or_host: Any,
    intent: RescueFromTheUnderworldUpkeepIntent,
) -> dict[str, Any]:
    return resolve_rescue_upkeep_trigger(
        state_or_host,
        intent.controller,
        trigger_id=intent.trigger_id,
        turn_sequence=intent.turn_sequence,
    )


# ---------------------------------------------------------------------------
# Dispatcher & binding helpers
# ---------------------------------------------------------------------------


def execute_empty_hand_draw_replace_and_delayed_reanimate_intent(
    state_or_host: Any,
    intent: Any,
) -> dict[str, Any]:
    if isinstance(intent, BloodScrivenerDrawIntent):
        return execute_blood_scrivener_draw_intent(state_or_host, intent)
    if isinstance(intent, RescueFromTheUnderworldIntent):
        return execute_rescue_from_the_underworld_intent(state_or_host, intent)
    if isinstance(intent, RescueFromTheUnderworldUpkeepIntent):
        return execute_rescue_upkeep_intent(state_or_host, intent)
    raise SemanticNodeError(f"Unsupported intent type: {type(intent).__name__}")


def bind_empty_hand_draw_replace_and_delayed_reanimate_effect(
    effect: Mapping[str, Any],
    *,
    controller: str,
    source_ref: str,
) -> dict[str, Any]:
    op = str(effect.get("op") or "")
    if op == BLOOD_SCRIVENER_OP:
        return {
            "op": BLOOD_SCRIVENER_OP,
            "controller": controller,
            "source_ref": source_ref,
            "draw_count": int(effect.get("draw_count", 1) or 1),
            "replacement_order": tuple(effect.get("replacement_order") or ()),
        }
    if op == RESCUE_UNDERWORLD_OP:
        return {
            "op": RESCUE_UNDERWORLD_OP,
            "controller": controller,
            "source_ref": source_ref,
            "sacrificed_ref": str(effect.get("sacrificed_ref") or ""),
            "sacrificed_zone": str(effect.get("sacrificed_zone") or "graveyard"),
            "sacrificed_is_token": bool(effect.get("sacrificed_is_token", False)),
            "sacrificed_logical_id": str(effect.get("sacrificed_logical_id") or ""),
            "target_ref": str(effect.get("target_ref") or ""),
            "target_logical_id": str(effect.get("target_logical_id") or ""),
            "had_target": bool(effect.get("had_target", True)),
            "target_illegal": bool(effect.get("target_illegal", False)),
        }
    if op == RESCUE_UNDERWORLD_UPKEEP_OP:
        return {
            "op": RESCUE_UNDERWORLD_UPKEEP_OP,
            "controller": controller,
            "source_ref": source_ref,
            "trigger_id": str(effect.get("trigger_id") or ""),
        }
    raise SemanticNodeError(f"Unsupported operation for binding: {op!r}")
