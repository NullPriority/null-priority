"""Semantic runtime handlers for Bioshift (move any number of +1/+1 counters
from target creature onto another target creature with the same controller)
and Coerced Confession (target player mills four cards; you draw a card for
each creature card put into their graveyard this way).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .zone_move_intent import remove_from_all_player_zones as _remove_from_all_zones
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)
from ..object_query import is_battlefield_creature


def _card_ref(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    counters = {}
    setattr(card, "counters", counters)
    return counters


def _is_targetable_by(host: Any, card: Any, actor: str) -> bool:
    keywords = {str(k).casefold() for k in host._combat_keywords(card)}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and card.controller != actor:
        return False
    return True

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BIOSHIFT_NAME = "Bioshift"
BIOSHIFT_ORACLE_ID = "3da604fc-68e9-4749-98f9-6fbcebcab9b6"
BIOSHIFT_TEMPLATE_ID = "bioshift-plus-counter-transfer-v1"
BIOSHIFT_OP = "bioshift_move_plus_one_counters"
BIOSHIFT_HANDLER_ID = "choice.plus_counter_transfer.bioshift.v1"
BIOSHIFT_CAPABILITY = "spell.move_any_plus_one_counters_same_controller"
BIOSHIFT_EVENT = "plus_counter_transfer.bioshift.resolved"
BIOSHIFT_COUNTER_REMOVED_EVENT = "plus_counter_transfer.counter.removed"
BIOSHIFT_COUNTER_PLACED_EVENT = "plus_counter_transfer.counter.placed"
BIOSHIFT_STATS_KEY = "bioshift_records"
PLUS_ONE_COUNTER_KEY = "+1/+1"

COERCED_CONFESSION_NAME = "Coerced Confession"
COERCED_CONFESSION_ORACLE_ID = "49b84c50-ca0a-4947-8225-ae41aa08e1f1"
COERCED_CONFESSION_TEMPLATE_ID = "coerced-confession-mill-creature-draw-v1"
COERCED_CONFESSION_OP = "coerced_confession_mill_four_draw_creatures"
COERCED_CONFESSION_HANDLER_ID = (
    "choice.mill_creature_draw.coerced_confession.v1"
)
COERCED_CONFESSION_CAPABILITY = "spell.mill_four_draw_per_creature_card"
COERCED_CONFESSION_EVENT = "mill_creature_draw.coerced_confession.resolved"
COERCED_CONFESSION_STATS_KEY = "coerced_confession_records"
COERCED_CONFESSION_MILL_COUNT = 4

PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_OPS: frozenset[str] = frozenset(
    {
        BIOSHIFT_OP,
        COERCED_CONFESSION_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BioshiftIntent:
    """Intent for Bioshift: move any number of +1/+1 counters from one target
    creature onto another target creature with the same controller.
    """

    controller: str
    source_ref: str
    from_ref: str = ""
    to_ref: str = ""
    count: int | None = None


@dataclass(frozen=True)
class CoercedConfessionIntent:
    """Intent for Coerced Confession: target player mills four cards, and
    the spell's controller draws a card for each creature card put into that
    player's graveyard this way.
    """

    controller: str
    source_ref: str
    target_player: str = ""


PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_INTENT_TYPES: tuple[type[Any], ...] = (
    BioshiftIntent,
    CoercedConfessionIntent,
)


# ---------------------------------------------------------------------------
# Shared card-type, zone, and targeting helpers
# ---------------------------------------------------------------------------


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _subtypes, _supertypes = type_parts(tl)
    return frozenset(t.casefold() for t in types)


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    """Return True iff card has the Creature card type."""
    return "creature" in _card_types(host_or_query, card)


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    from collections.abc import Sequence as _Sequence
    state = getattr(host_or_query, "state", host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    if isinstance(cards, _Sequence) and not isinstance(cards, (str, bytes)):
        return list(cards)
    return []


from .semantic_runtime_helpers_01 import shared_player_state as _player_state


def _player_zone_list(player: Any, zone_name: str) -> list[str] | None:
    if player is None:
        return None
    zones = getattr(player, "zones", None)
    if isinstance(zones, Mapping):
        z = zones.get(zone_name)
        if isinstance(z, list):
            return z
    return None


def _is_legal_battlefield_creature(
    host_or_query: Any,
    card: Any | None,
    caster: str,
) -> bool:
    if not is_battlefield_creature(
        host_or_query, card, check_phased_out=True, is_creature_fn=is_creature_card
    ):
        return False
    if hasattr(host_or_query, "_combat_keywords") and not _is_targetable_by(host_or_query, card, caster):
        return False
    return True


def _resolve_card_from_zone_entry(
    host_or_query: Any,
    entry: str,
) -> Any | None:
    state = _resolve_state(host_or_query)
    if state is not None:
        cards = getattr(state, "cards", None)
        if isinstance(cards, Mapping) and entry in cards:
            return cards[entry]
    return _card_by_ref(host_or_query, entry)


def plus_one_counter_count(card: Any) -> int:
    """Return the current number of +1/+1 counters on card (clamped >= 0)."""
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return 0
    return max(0, int(counters.get(PLUS_ONE_COUNTER_KEY, 0) or 0))


def legal_bioshift_target_pairs(
    host_or_query: Any,
    caster: str,
) -> tuple[tuple[str, str], ...]:
    """Return sorted (from_ref, to_ref) pairs of distinct targetable creatures
    on the battlefield sharing the same controller (CR 115.1a).
    """
    by_controller: dict[str, list[str]] = {}
    for card in _iter_state_cards(host_or_query):
        ref = _card_ref(card)
        if not ref:
            continue
        if not _is_legal_battlefield_creature(host_or_query, card, caster):
            continue
        ctrl = _card_controller(card)
        if not ctrl:
            continue
        by_controller.setdefault(ctrl, []).append(ref)

    pairs: list[tuple[str, str]] = []
    for refs in by_controller.values():
        unique = sorted(dict.fromkeys(refs))
        for from_ref in unique:
            for to_ref in unique:
                if from_ref != to_ref:
                    pairs.append((from_ref, to_ref))
    return tuple(sorted(pairs))


def legal_coerced_confession_targets(
    host_or_query: Any,
) -> tuple[str, ...]:
    """Return sorted player seats that are legally targetable by Coerced Confession."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        return ()
    active_seats = getattr(host_or_query, "active_seats", None)
    active_set = set(active_seats) if active_seats is not None else None
    seats: list[str] = []
    for seat in players.keys():
        seat_str = str(seat)
        if not seat_str:
            continue
        if active_set is not None and seat_str not in active_set:
            continue
        pstate = players[seat]
        if getattr(pstate, "eliminated", False) or getattr(pstate, "lost", False):
            continue
        seats.append(seat_str)
    return tuple(sorted(seats))


def _move_plus_one_counters(
    host_or_query: Any,
    caster: str,
    from_card: Any,
    to_card: Any,
    requested_count: int,
) -> int:
    """Move up to requested_count +1/+1 counters from from_card to to_card.

    Per CR 122.5 / Bioshift ruling (2013-01-24), moving a counter removes it
    from the source creature and places it on the destination creature so any
    abilities watching removals or placements observe both events.
    """
    if requested_count <= 0:
        return 0
    from_counters = _ensure_counters_dict(from_card)
    available = max(0, int(from_counters.get(PLUS_ONE_COUNTER_KEY, 0) or 0))
    moved = min(available, requested_count)
    if moved <= 0:
        return 0

    remaining = available - moved
    if remaining > 0:
        from_counters[PLUS_ONE_COUNTER_KEY] = remaining
    else:
        from_counters.pop(PLUS_ONE_COUNTER_KEY, None)

    to_counters = _ensure_counters_dict(to_card)
    to_counters[PLUS_ONE_COUNTER_KEY] = (
        int(to_counters.get(PLUS_ONE_COUNTER_KEY, 0) or 0) + moved
    )

    from_ref = _card_ref(from_card)
    to_ref = _card_ref(to_card)
    _log_event(
        host_or_query,
        caster,
        BIOSHIFT_COUNTER_REMOVED_EVENT,
        f"Removed {moved} {PLUS_ONE_COUNTER_KEY} counter(s) from {from_ref}",
        {
            "card_ref": from_ref,
            "counter_kind": PLUS_ONE_COUNTER_KEY,
            "amount": moved,
            "reason": "move",
        },
    )
    _log_event(
        host_or_query,
        caster,
        BIOSHIFT_COUNTER_PLACED_EVENT,
        f"Placed {moved} {PLUS_ONE_COUNTER_KEY} counter(s) on {to_ref}",
        {
            "card_ref": to_ref,
            "counter_kind": PLUS_ONE_COUNTER_KEY,
            "amount": moved,
            "reason": "move",
        },
    )
    return moved


# ---------------------------------------------------------------------------
# Runtime execution
# ---------------------------------------------------------------------------


def execute_bioshift(
    host_or_query: Any,
    intent: BioshiftIntent,
) -> dict[str, Any]:
    """Execute Bioshift intent (CR 115.1a, 122.1a, 122.5, 122.6, 608.2b, 608.2d)."""
    state = _resolve_state(host_or_query)
    if state is None:
        raise SemanticNodeError(f"{BIOSHIFT_NAME}: missing GameState")

    controller = intent.controller
    source_ref = intent.source_ref
    from_ref = intent.from_ref.strip()
    to_ref = intent.to_ref.strip()

    if intent.count is not None and int(intent.count) < 0:
        raise SemanticNodeError(
            f"{BIOSHIFT_NAME}: counter move count cannot be negative ({intent.count!r})"
        )

    from_card = _card_by_ref(host_or_query, from_ref) if from_ref else None
    to_card = _card_by_ref(host_or_query, to_ref) if to_ref else None

    reason = ""
    if not from_ref or not to_ref or from_ref == to_ref:
        reason = "invalid_target_pair"
    elif not _is_legal_battlefield_creature(host_or_query, from_card, controller):
        reason = "illegal_source_creature"
    elif not _is_legal_battlefield_creature(host_or_query, to_card, controller):
        reason = "illegal_destination_creature"
    elif _card_controller(from_card) != _card_controller(to_card):
        # Ruling (2013-01-24): If controlled by different players on resolution,
        # no counters will move.
        reason = "different_controllers"

    if reason:
        record: dict[str, Any] = {
            "controller": controller,
            "source_ref": source_ref,
            "from_ref": from_ref,
            "to_ref": to_ref,
            "counter_kind": PLUS_ONE_COUNTER_KEY,
            "requested_count": intent.count,
            "moved_count": 0,
            "removed_from": "",
            "placed_on": "",
            "fizzled": True,
            "reason": reason,
        }
        pstate = _player_state(host_or_query, controller)
        if pstate is not None:
            _ensure_stats_list(pstate, BIOSHIFT_STATS_KEY).append(record)
        _log_event(
            host_or_query,
            controller,
            BIOSHIFT_EVENT,
            f"{BIOSHIFT_NAME} moved no counters ({reason})",
            record,
        )
        return record

    available = plus_one_counter_count(from_card)
    requested = available if intent.count is None else int(intent.count)
    moved = _move_plus_one_counters(
        host_or_query, controller, from_card, to_card, requested
    )

    record = {
        "controller": controller,
        "source_ref": source_ref,
        "from_ref": from_ref,
        "to_ref": to_ref,
        "counter_kind": PLUS_ONE_COUNTER_KEY,
        "requested_count": requested,
        "moved_count": moved,
        "removed_from": from_ref if moved > 0 else "",
        "placed_on": to_ref if moved > 0 else "",
        "fizzled": False,
        "reason": "",
    }
    pstate = _player_state(host_or_query, controller)
    if pstate is not None:
        _ensure_stats_list(pstate, BIOSHIFT_STATS_KEY).append(record)
    _log_event(
        host_or_query,
        controller,
        BIOSHIFT_EVENT,
        f"{BIOSHIFT_NAME} moved {moved} {PLUS_ONE_COUNTER_KEY} counter(s) from {from_ref} to {to_ref}",
        record,
    )
    return record


def execute_coerced_confession(
    host_or_query: Any,
    intent: CoercedConfessionIntent,
) -> dict[str, Any]:
    """Execute Coerced Confession intent (CR 115.1a, 121.1, 401.1, 404.1, 608.2b, 701.17a)."""
    state = _resolve_state(host_or_query)
    if state is None:
        raise SemanticNodeError(f"{COERCED_CONFESSION_NAME}: missing GameState")

    controller = intent.controller
    source_ref = intent.source_ref
    target_player = intent.target_player.strip()

    target_state = _player_state(host_or_query, target_player)
    legal_seats = set(legal_coerced_confession_targets(host_or_query))
    if target_state is None or target_player not in legal_seats:
        record: dict[str, Any] = {
            "controller": controller,
            "source_ref": source_ref,
            "target_player": target_player,
            "milled_refs": (),
            "creature_refs_milled": (),
            "creature_cards_milled": 0,
            "drawn_refs": (),
            "cards_drawn": 0,
            "fizzled": True,
        }
        pstate = _player_state(host_or_query, controller)
        if pstate is not None:
            _ensure_stats_list(pstate, COERCED_CONFESSION_STATS_KEY).append(record)
        _log_event(
            host_or_query,
            controller,
            COERCED_CONFESSION_EVENT,
            f"{COERCED_CONFESSION_NAME} fizzled (illegal or missing target player {target_player!r})",
            record,
        )
        return record

    target_library = _player_zone_list(target_state, "library")
    target_graveyard = _player_zone_list(target_state, "graveyard")

    milled_refs: list[str] = []
    creature_refs_milled: list[str] = []

    if target_library is not None:
        for _ in range(COERCED_CONFESSION_MILL_COUNT):
            if not target_library:
                break
            # Null Priority canonical library top is the end of zones["library"]
            # (matching quorune.milling._mandatory_top / CR 401.1).
            entry = str(target_library.pop())
            card = _resolve_card_from_zone_entry(host_or_query, entry)
            if card is None:
                continue
            ref = _card_ref(card)
            owner = _card_owner(card) or target_player
            _remove_from_all_zones(state, ref)
            owner_state = _player_state(host_or_query, owner) or target_state
            owner_gy = _player_zone_list(owner_state, "graveyard")
            if owner_gy is None:
                owner_gy = target_graveyard
            if owner_gy is not None and ref not in owner_gy:
                owner_gy.append(ref)
            if hasattr(card, "zone"):
                card.zone = "graveyard"
            if hasattr(card, "controller"):
                card.controller = owner
            milled_refs.append(ref)
            if owner == target_player and is_creature_card(host_or_query, card):
                creature_refs_milled.append(ref)

    draw_count = len(creature_refs_milled)
    drawn_refs: list[str] = []
    controller_state = _player_state(host_or_query, controller)
    if draw_count > 0 and controller_state is not None:
        controller_library = _player_zone_list(controller_state, "library")
        controller_hand = _player_zone_list(controller_state, "hand")
        if controller_library is not None and controller_hand is not None:
            for _ in range(draw_count):
                if not controller_library:
                    break
                entry = str(controller_library.pop())
                card = _resolve_card_from_zone_entry(host_or_query, entry)
                if card is None:
                    continue
                ref = _card_ref(card)
                _remove_from_all_zones(state, ref)
                if ref not in controller_hand:
                    controller_hand.append(ref)
                if hasattr(card, "zone"):
                    card.zone = "hand"
                if hasattr(card, "controller"):
                    card.controller = controller
                drawn_refs.append(ref)

    record = {
        "controller": controller,
        "source_ref": source_ref,
        "target_player": target_player,
        "milled_refs": tuple(milled_refs),
        "creature_refs_milled": tuple(creature_refs_milled),
        "creature_cards_milled": len(creature_refs_milled),
        "drawn_refs": tuple(drawn_refs),
        "cards_drawn": len(drawn_refs),
        "fizzled": False,
    }
    if controller_state is not None:
        _ensure_stats_list(controller_state, COERCED_CONFESSION_STATS_KEY).append(
            record
        )
    _log_event(
        host_or_query,
        controller,
        COERCED_CONFESSION_EVENT,
        (
            f"{COERCED_CONFESSION_NAME}: {target_player} milled {len(milled_refs)} card(s) "
            f"({len(creature_refs_milled)} creature(s)); {controller} drew {len(drawn_refs)} card(s)"
        ),
        record,
    )
    return record


def execute_plus_counter_transfer_and_mill_creature_draw_intent(
    host_or_query: Any,
    intent: Any,
) -> dict[str, Any]:
    """Dispatch execution for Bioshift or Coerced Confession intents."""
    if isinstance(intent, BioshiftIntent):
        return execute_bioshift(host_or_query, intent)
    if isinstance(intent, CoercedConfessionIntent):
        return execute_coerced_confession(host_or_query, intent)
    raise SemanticNodeError(
        "Unsupported plus_counter_transfer_and_mill_creature_draw intent: "
        f"{type(intent).__name__}"
    )


def bind_plus_counter_transfer_and_mill_creature_draw_effect(
    host_or_query: Any,
    item: Any,
    effect: Mapping[str, Any],
) -> Any:
    """Bind a wire-spec effect mapping into a Bioshift or Coerced Confession intent."""
    op = str(effect.get("op") or "").strip()
    controller = str(
        effect.get("controller") or getattr(item, "controller", "") or ""
    )
    source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
    if op == BIOSHIFT_OP:
        raw_count = effect.get("count")
        count = None if raw_count is None else int(raw_count)
        return BioshiftIntent(
            controller=controller,
            source_ref=source_ref,
            from_ref=str(effect.get("from_ref") or "").strip(),
            to_ref=str(effect.get("to_ref") or "").strip(),
            count=count,
        )
    if op == COERCED_CONFESSION_OP:
        return CoercedConfessionIntent(
            controller=controller,
            source_ref=source_ref,
            target_player=str(effect.get("target_player") or "").strip(),
        )
    raise SemanticNodeError(
        f"Unsupported plus_counter_transfer_and_mill_creature_draw op: {op!r}"
    )


__all__ = (
    "BIOSHIFT_CAPABILITY",
    "BIOSHIFT_COUNTER_PLACED_EVENT",
    "BIOSHIFT_COUNTER_REMOVED_EVENT",
    "BIOSHIFT_EVENT",
    "BIOSHIFT_HANDLER_ID",
    "BIOSHIFT_NAME",
    "BIOSHIFT_OP",
    "BIOSHIFT_ORACLE_ID",
    "BIOSHIFT_STATS_KEY",
    "BIOSHIFT_TEMPLATE_ID",
    "COERCED_CONFESSION_CAPABILITY",
    "COERCED_CONFESSION_EVENT",
    "COERCED_CONFESSION_HANDLER_ID",
    "COERCED_CONFESSION_MILL_COUNT",
    "COERCED_CONFESSION_NAME",
    "COERCED_CONFESSION_OP",
    "COERCED_CONFESSION_ORACLE_ID",
    "COERCED_CONFESSION_STATS_KEY",
    "COERCED_CONFESSION_TEMPLATE_ID",
    "PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_INTENT_TYPES",
    "PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_OPS",
    "PLUS_ONE_COUNTER_KEY",
    "BioshiftIntent",
    "CoercedConfessionIntent",
    "bind_plus_counter_transfer_and_mill_creature_draw_effect",
    "execute_bioshift",
    "execute_coerced_confession",
    "execute_plus_counter_transfer_and_mill_creature_draw_intent",
    "is_creature_card",
    "legal_bioshift_target_pairs",
    "legal_coerced_confession_targets",
    "plus_one_counter_count",
)
