"""Runtime mechanics for scaled multi-target +1/+1 counters and multi-bounce + draw spells.

Cards covered:
1. **Incremental Growth** ({3}{G}{G}, Sorcery):
   "Put a +1/+1 counter on target creature, two +1/+1 counters on another
   target creature, and three +1/+1 counters on a third target creature."
   - Requires three distinct target creatures (CR 115.3).
   - Counts (1, 2, 3) are assigned to target_refs[0], [1], [2] respectively.
   - On resolution (CR 608.2b), illegal targets are skipped without shifting
     counts; if all three are illegal, the spell fizzles.

2. **Roiling Waters** ({5}{U}{U}, Sorcery):
   "Return up to two target creatures your opponents control to their owners'
   hands. Target player draws two cards."
   - Bounce targets: 0 to 2 distinct creatures controlled by opponents.
   - Draw target: 1 player currently in the game.
   - On resolution (CR 608.2b), illegal targets are skipped; remaining legal
     bounce targets return to their owners' hands (not controllers' hands) and
     a still-legal target player draws two cards. If all chosen targets are
     illegal, the spell fizzles.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
    shared_current_turn_sequence_3606e6e2 as _current_turn_sequence,
)
from .semantic_runtime_helpers_03 import shared_log_event_1bf4bccd as _log_event

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

INCREMENTAL_GROWTH_NAME = "Incremental Growth"
INCREMENTAL_GROWTH_ORACLE_ID = "802ff367-e52e-4f79-aa0f-96c45fe477a0"
INCREMENTAL_GROWTH_TEMPLATE_ID = "scaled-counters-incremental-growth-v1"
INCREMENTAL_GROWTH_OP = "scaled_counters_incremental_growth"
INCREMENTAL_GROWTH_HANDLER_ID = "choice.scaled_counters.incremental_growth.v1"
INCREMENTAL_GROWTH_CAPABILITY = "spell.incremental_growth.three_distinct_creatures_scaled_plus_counters"
INCREMENTAL_GROWTH_EVENT = "scaled_counters.incremental_growth.resolved"
INCREMENTAL_GROWTH_STATS_KEY = "incremental_growth_records"
INCREMENTAL_GROWTH_AMOUNTS: tuple[int, int, int] = (1, 2, 3)

ROILING_WATERS_NAME = "Roiling Waters"
ROILING_WATERS_ORACLE_ID = "77fef82d-e8d0-444b-8d76-68e9b533f38b"
ROILING_WATERS_TEMPLATE_ID = "multi-bounce-draw-roiling-waters-v1"
ROILING_WATERS_OP = "multi_bounce_roiling_waters"
ROILING_WATERS_DRAW_OP = "multi_bounce_roiling_waters_draw_target"
ROILING_WATERS_HANDLER_ID = "choice.multi_bounce.roiling_waters.v1"
ROILING_WATERS_DRAW_HANDLER_ID = "choice.multi_bounce.roiling_waters_draw_target.v1"
ROILING_WATERS_CAPABILITY = "spell.roiling_waters.bounce_up_to_two_opponent_creatures_target_draw_two"
ROILING_WATERS_EVENT = "multi_bounce.roiling_waters.resolved"
ROILING_WATERS_STATS_KEY = "roiling_waters_records"
ROILING_WATERS_MAX_BOUNCE = 2
ROILING_WATERS_DRAW_COUNT = 2

SCALED_COUNTERS_AND_MULTI_BOUNCE_OPS: frozenset[str] = frozenset(
    {
        INCREMENTAL_GROWTH_OP,
        ROILING_WATERS_OP,
        ROILING_WATERS_DRAW_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    for line in str(tl).split("//"):
        left = line.partition("\u2014")[0].partition("--")[0]
        if "creature" in type_parts(left)[0]:
            return True
    return False


def _has_targeting_block(card: Any, controller: str) -> bool:
    """Best-effort check for shroud / hexproof / illegal_target annotation."""
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return False
    if ann.get("shroud") is True or ann.get("illegal_target") is True:
        return True
    if ann.get("hexproof") is True:
        card_ctrl = str(getattr(card, "controller", "") or "")
        if card_ctrl and controller and card_ctrl != controller:
            return True
    return False


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    return []


def is_legal_creature_target(
    host_or_query: Any,
    card: Any,
    *,
    controller: str = "",
    source_ref: str = "",
) -> bool:
    if card is None:
        return False
    ref = str(getattr(card, "ref", "") or "")
    if not ref or (source_ref and ref == source_ref):
        return False
    if str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if not _is_creature_card(host_or_query, card):
        return False
    if _has_targeting_block(card, controller):
        return False
    return True


def is_legal_opponent_creature_target(
    host_or_query: Any,
    card: Any,
    *,
    controller: str,
    source_ref: str = "",
) -> bool:
    if not is_legal_creature_target(
        host_or_query,
        card,
        controller=controller,
        source_ref=source_ref,
    ):
        return False
    card_ctrl = str(getattr(card, "controller", "") or "")
    return bool(card_ctrl) and card_ctrl != controller


def legal_creature_target_refs(
    host_or_query: Any,
    *,
    controller: str = "",
    source_ref: str = "",
) -> tuple[str, ...]:
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if is_legal_creature_target(
            host_or_query,
            card,
            controller=controller,
            source_ref=source_ref,
        ):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_opponent_creature_refs(
    host_or_query: Any,
    controller: str,
    *,
    source_ref: str = "",
) -> tuple[str, ...]:
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if is_legal_opponent_creature_target(
            host_or_query,
            card,
            controller=controller,
            source_ref=source_ref,
        ):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_player_seats(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        return ()
    turn_order = list(getattr(state, "turn_order", None) or players.keys())
    seats: list[str] = []
    seen: set[str] = set()
    for seat in turn_order:
        if seat in seen or seat not in players:
            continue
        pstate = players[seat]
        if getattr(pstate, "in_game", True):
            seats.append(str(seat))
            seen.add(str(seat))
    for seat, pstate in sorted(players.items()):
        if seat not in seen and getattr(pstate, "in_game", True):
            seats.append(str(seat))
            seen.add(str(seat))
    return tuple(seats)


def _add_plus_one_counters(sink: Any, card: Any, amount: int) -> None:
    if amount <= 0:
        return
    adder = getattr(sink, "add_counters", None)
    if callable(adder):
        adder(card, "+1/+1", amount)
        return
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        card.counters = counters
    counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + amount


def _return_card_to_owner_hand(sink: Any, state: Any, card: Any) -> str:
    """Return a battlefield permanent to its owner's hand, resetting battlefield state."""
    owner = str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")
    oid = str(getattr(card, "object_id", "") or "")
    _remove_from_all_zones(state, oid)
    card.zone = "hand"
    card.controller = owner
    if hasattr(card, "tapped"):
        card.tapped = False
    if hasattr(card, "marked_damage"):
        card.marked_damage = 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        counters.clear()
    owner_state = state.players.get(owner)
    if owner_state is not None:
        hand = owner_state.zones.setdefault("hand", [])
        if oid and oid not in hand:
            hand.append(oid)
    return owner


def _draw_cards_for_player(sink: Any, state: Any, seat: str, count: int) -> list[str]:
    if count <= 0:
        return []
    drawer = getattr(sink, "draw_cards", None)
    if callable(drawer):
        drawer(seat, count)
        return []
    pstate = state.players.get(seat)
    if pstate is None:
        return []
    library = pstate.zones.setdefault("library", [])
    hand = pstate.zones.setdefault("hand", [])
    drawn: list[str] = []
    for _ in range(count):
        if not library:
            break
        oid = library.pop(0)
        card = state.cards.get(oid)
        if card is not None:
            card.zone = "hand"
            card.controller = seat
        if oid not in hand:
            hand.append(oid)
        drawn.append(str(getattr(card, "ref", oid) if card is not None else oid))
    return drawn


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class IncrementalGrowthIntent:
    """Place 1, 2, and 3 +1/+1 counters on three distinct target creatures."""

    controller: str
    source_ref: str
    target_refs: tuple[str, ...] = ()
    amounts: tuple[int, ...] = INCREMENTAL_GROWTH_AMOUNTS
    capability: str = INCREMENTAL_GROWTH_CAPABILITY

    def __post_init__(self) -> None:
        if len(self.target_refs) not in (0, 3):
            raise SemanticNodeError(
                f"{INCREMENTAL_GROWTH_NAME} requires 3 distinct target creatures, got {len(self.target_refs)}"
            )
        if len(set(self.target_refs)) != len(self.target_refs):
            raise SemanticNodeError(
                f"{INCREMENTAL_GROWTH_NAME} targets must be distinct: {self.target_refs!r}"
            )
        if self.target_refs and len(self.amounts) != len(self.target_refs):
            raise SemanticNodeError(
                f"{INCREMENTAL_GROWTH_NAME} amounts must match target count"
            )


@dataclass(frozen=True)
class RoilingWatersIntent:
    """Return up to two target opponent creatures to owners' hands; target player draws two."""

    controller: str
    source_ref: str
    bounce_target_refs: tuple[str, ...] = ()
    draw_target_player: str = ""
    draw_count: int = ROILING_WATERS_DRAW_COUNT
    capability: str = ROILING_WATERS_CAPABILITY

    def __post_init__(self) -> None:
        if len(self.bounce_target_refs) > ROILING_WATERS_MAX_BOUNCE:
            raise SemanticNodeError(
                f"{ROILING_WATERS_NAME} allows at most {ROILING_WATERS_MAX_BOUNCE} bounce targets, "
                f"got {len(self.bounce_target_refs)}"
            )
        if len(set(self.bounce_target_refs)) != len(self.bounce_target_refs):
            raise SemanticNodeError(
                f"{ROILING_WATERS_NAME} bounce targets must be distinct: {self.bounce_target_refs!r}"
            )
        if self.draw_count < 0:
            raise SemanticNodeError(f"{ROILING_WATERS_NAME} draw_count cannot be negative")


SCALED_COUNTERS_AND_MULTI_BOUNCE_INTENT_TYPES = (
    IncrementalGrowthIntent,
    RoilingWatersIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_incremental_growth(sink: Any, intent: IncrementalGrowthIntent) -> None:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    assignments: list[dict[str, Any]] = []
    skipped: list[str] = []

    if not intent.target_refs:
        record = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "turn": turn_seq,
            "assignments": [],
            "skipped_refs": [],
            "fizzled": True,
            "reason": "no_targets",
        }
        pstate = state.players.get(intent.controller)
        if pstate is not None:
            _ensure_stats_list(pstate, INCREMENTAL_GROWTH_STATS_KEY).append(record)
        _log_event(
            sink,
            intent.controller,
            INCREMENTAL_GROWTH_EVENT,
            f"{INCREMENTAL_GROWTH_NAME} did not resolve (no legal targets).",
            record,
        )
        return

    for ref, amount in zip(intent.target_refs, intent.amounts):
        card = _card_by_ref(sink, ref)
        if not is_legal_creature_target(
            sink,
            card,
            controller=intent.controller,
            source_ref=intent.source_ref,
        ):
            skipped.append(ref)
            continue
        _add_plus_one_counters(sink, card, int(amount))
        assignments.append({"ref": ref, "amount": int(amount)})

    fizzled = len(assignments) == 0
    record = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "turn": turn_seq,
        "assignments": assignments,
        "skipped_refs": skipped,
        "fizzled": fizzled,
    }
    pstate = state.players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, INCREMENTAL_GROWTH_STATS_KEY).append(record)
    summary = (
        f"{INCREMENTAL_GROWTH_NAME} fizzled (all targets became illegal)."
        if fizzled
        else f"{INCREMENTAL_GROWTH_NAME} placed +1/+1 counters on {len(assignments)} creature(s)."
    )
    _log_event(sink, intent.controller, INCREMENTAL_GROWTH_EVENT, summary, record)


def _execute_roiling_waters(sink: Any, intent: RoilingWatersIntent) -> None:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)

    legal_bounce_cards: list[tuple[str, Any]] = []
    skipped_bounce_refs: list[str] = []
    for ref in intent.bounce_target_refs:
        card = _card_by_ref(sink, ref)
        if is_legal_opponent_creature_target(
            sink,
            card,
            controller=intent.controller,
            source_ref=intent.source_ref,
        ):
            legal_bounce_cards.append((ref, card))
        else:
            skipped_bounce_refs.append(ref)

    players = getattr(state, "players", None) or {}
    draw_target = intent.draw_target_player
    draw_target_legal = (
        bool(draw_target)
        and draw_target in players
        and getattr(players[draw_target], "in_game", True)
    )

    fizzled = (not legal_bounce_cards) and (not draw_target_legal)
    bounced: list[dict[str, str]] = []
    drawn_refs: list[str] = []

    if not fizzled:
        for ref, card in legal_bounce_cards:
            owner = _return_card_to_owner_hand(sink, state, card)
            bounced.append({"ref": ref, "owner": owner})
        if draw_target_legal:
            drawn_refs = _draw_cards_for_player(sink, state, draw_target, int(intent.draw_count))

    record = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "turn": turn_seq,
        "bounced": bounced,
        "skipped_bounce_refs": skipped_bounce_refs,
        "draw_target_player": draw_target,
        "draw_target_legal": draw_target_legal,
        "drawn_count": int(intent.draw_count) if (not fizzled and draw_target_legal) else 0,
        "drawn_refs": drawn_refs,
        "fizzled": fizzled,
    }
    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, ROILING_WATERS_STATS_KEY).append(record)
    summary = (
        f"{ROILING_WATERS_NAME} fizzled (all targets became illegal)."
        if fizzled
        else f"{ROILING_WATERS_NAME} bounced {len(bounced)} creature(s) and "
        + (f"{draw_target} drew {intent.draw_count} card(s)." if draw_target_legal else "skipped illegal draw target.")
    )
    _log_event(sink, intent.controller, ROILING_WATERS_EVENT, summary, record)


def execute_scaled_counters_and_multi_bounce_intent(sink: Any, intent: Any) -> bool:
    if isinstance(intent, IncrementalGrowthIntent):
        _execute_incremental_growth(sink, intent)
        return True
    if isinstance(intent, RoilingWatersIntent):
        _execute_roiling_waters(sink, intent)
        return True
    return False


__all__ = [
    "INCREMENTAL_GROWTH_AMOUNTS",
    "INCREMENTAL_GROWTH_CAPABILITY",
    "INCREMENTAL_GROWTH_EVENT",
    "INCREMENTAL_GROWTH_HANDLER_ID",
    "INCREMENTAL_GROWTH_NAME",
    "INCREMENTAL_GROWTH_OP",
    "INCREMENTAL_GROWTH_ORACLE_ID",
    "INCREMENTAL_GROWTH_STATS_KEY",
    "INCREMENTAL_GROWTH_TEMPLATE_ID",
    "ROILING_WATERS_CAPABILITY",
    "ROILING_WATERS_DRAW_COUNT",
    "ROILING_WATERS_DRAW_HANDLER_ID",
    "ROILING_WATERS_DRAW_OP",
    "ROILING_WATERS_EVENT",
    "ROILING_WATERS_HANDLER_ID",
    "ROILING_WATERS_MAX_BOUNCE",
    "ROILING_WATERS_NAME",
    "ROILING_WATERS_OP",
    "ROILING_WATERS_ORACLE_ID",
    "ROILING_WATERS_STATS_KEY",
    "ROILING_WATERS_TEMPLATE_ID",
    "SCALED_COUNTERS_AND_MULTI_BOUNCE_INTENT_TYPES",
    "SCALED_COUNTERS_AND_MULTI_BOUNCE_OPS",
    "IncrementalGrowthIntent",
    "RoilingWatersIntent",
    "execute_scaled_counters_and_multi_bounce_intent",
    "is_legal_creature_target",
    "is_legal_opponent_creature_target",
    "legal_creature_target_refs",
    "legal_opponent_creature_refs",
    "legal_player_seats",
]
