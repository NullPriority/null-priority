"""Consolidated P2 Stage B runtime module: static_control_12_runtime.

Bundles: p2_b5_37_runtime, p2_b5_39_runtime
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_02 import shared_in_hand_1a27f09d as _in_hand
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record
from .semantic_runtime_helpers_03 import shared_card_type_line_53d94f30 as _card_type_line
from .semantic_runtime_helpers_03 import shared_log_event_69e6ee2a as _log_event
from .semantic_runtime_helpers_02 import shared_in_graveyard_4c762151 as _in_graveyard
from .semantic_runtime_helpers_03 import shared_card_has_any_type_3882a08e as _card_has_any_type


# === p2_b5_37_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DAYS_UNDOING_ORACLE_ID = "810a6cf5-e9f4-48e1-8e06-3e0af85633ce"
DAYS_UNDOING_NAME = "Day's Undoing"
DAYS_UNDOING_CAPABILITY = "spell.days_undoing.wheel_seven_end_turn_if_yours"
DAYS_UNDOING_TEMPLATE_ID = "p2-b5-37-days-undoing-v1"
DAYS_UNDOING_OP = "p2_b5_37_days_undoing"
DAYS_UNDOING_HANDLER_ID = "choice.p2_b5_37.days_undoing.v1"
DAYS_UNDOING_EVENT = "p2.b5_37.days_undoing.resolved"
DAYS_UNDOING_DRAW_COUNT = 7
DAYS_UNDOING_DEFAULT_MAX_HAND_SIZE = 7

METAMORPHOSE_ORACLE_ID = "77d6c141-5670-4120-9346-dc2fdcb66e50"
METAMORPHOSE_NAME = "Metamorphose"
METAMORPHOSE_CAPABILITY = "spell.metamorphose.tuck_opponent_permanent_may_put_card"
METAMORPHOSE_TEMPLATE_ID = "p2-b5-37-metamorphose-v1"
METAMORPHOSE_OP = "p2_b5_37_metamorphose"
METAMORPHOSE_HANDLER_ID = "choice.p2_b5_37.metamorphose.v1"
METAMORPHOSE_EVENT = "p2.b5_37.metamorphose.tucked"

METAMORPHOSE_PUT_OP = "p2_b5_37_metamorphose_put"
METAMORPHOSE_PUT_HANDLER_ID = "choice.p2_b5_37.metamorphose_put.v1"
METAMORPHOSE_PUT_EVENT = "p2.b5_37.metamorphose.put_resolved"

METAMORPHOSE_RIDER_KEY = "p2_b5_37_metamorphose_resolved"
METAMORPHOSE_PUT_TYPES: frozenset[str] = frozenset(
    {"artifact", "creature", "enchantment", "land"}
)

P2_B5_37_ORACLE_IDS: dict[str, str] = {
    DAYS_UNDOING_NAME: DAYS_UNDOING_ORACLE_ID,
    METAMORPHOSE_NAME: METAMORPHOSE_ORACLE_ID,
}

P2_B5_37_OPS: frozenset[str] = frozenset(
    {
        DAYS_UNDOING_OP,
        METAMORPHOSE_OP,
        METAMORPHOSE_PUT_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------























def _is_metamorphose_put_eligible(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and (type_parts(tl)[0] & METAMORPHOSE_PUT_TYPES):
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        for card_type in METAMORPHOSE_PUT_TYPES:
            if annotations.get(f"is_{card_type}") is True:
                return True
    return False


def _ordered_seats(state: Any, fallback_actor: str = "") -> tuple[str, ...]:
    turn_order = tuple(str(s) for s in (getattr(state, "turn_order", None) or ()))
    players = getattr(state, "players", None) or {}
    if not turn_order and players:
        turn_order = tuple(str(s) for s in players.keys())
    active_seat = str(getattr(state, "active_player", "") or fallback_actor or "")
    if turn_order and active_seat in turn_order:
        ordered = tuple(apnap_order(turn_order, active_seat))
    else:
        ordered = turn_order
    return tuple(
        seat
        for seat in ordered
        if players.get(seat) is None or getattr(players.get(seat), "in_game", True)
    )


def _opponent_seats_in_order(state: Any, actor: str) -> tuple[str, ...]:
    return tuple(seat for seat in _ordered_seats(state, actor) if seat != actor)




def _move_card_via_owner_or_fallback(
    sink: Any,
    card: Any,
    destination: str,
    *,
    owner_or_controller: str | None = None,
    position: str = "top",
    reason: str = "",
) -> bool:
    """Move ``card`` using ``ZoneTransitionOwner`` when supported, with safe fallback
    for lightweight fake sinks in unit tests."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    dest_seat = owner_or_controller or (
        _card_controller(card) if destination == "battlefield" else _card_owner(card)
    )
    if not dest_seat:
        return False

    try:
        from ..zone_transitions import ZoneTransitionOwner

        if hasattr(sink, "_require_seat"):
            kwargs: dict[str, Any] = {
                "position": position,
                "reason": reason,
            }
            if destination == "battlefield":
                kwargs["controller"] = dest_seat
            ZoneTransitionOwner(sink).move_card(object_id, destination, **kwargs)
            return True
    except Exception:
        pass

    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "")
    old_seat = (
        _card_controller(card) if old_zone == "battlefield" else _card_owner(card)
    )
    old_player = players.get(old_seat)
    if old_player is not None and old_zone in getattr(old_player, "zones", {}):
        old_list = old_player.zones[old_zone]
        if object_id in old_list:
            old_list.remove(object_id)

    dest_player = players.get(dest_seat)
    if dest_player is not None:
        dest_list = dest_player.zones.setdefault(destination, [])
        if object_id in dest_list:
            dest_list.remove(object_id)
        if position == "top":
            dest_list.insert(0, object_id)
        else:
            dest_list.append(object_id)

    card.zone = destination
    if destination == "battlefield":
        card.controller = dest_seat
    else:
        card.controller = _card_owner(card)
    return True


def _shuffle_library_deterministic(
    sink: Any,
    seat: str,
    *,
    reason: str = "shuffle",
) -> None:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return
    try:
        from ..zone_transitions import ZoneTransitionOwner

        if hasattr(sink, "_require_seat"):
            ZoneTransitionOwner(sink).shuffle_library(seat, reason=reason, actor=seat)
            return
    except Exception:
        pass

    library = pstate.zones.setdefault("library", [])
    if len(library) > 1:
        rng = getattr(sink, "rng", None) or getattr(state, "rng", None)
        if rng is not None and hasattr(rng, "shuffle"):
            rng.shuffle(library)
        else:
            config = getattr(state, "config", None)
            seed_val = getattr(config, "seed", 0) or 0
            rev = int(getattr(state, "revision", 0) or 0)
            turn_seq = _current_turn_sequence(state)
            rng_local = random.Random(f"{seed_val}:{rev}:{turn_seq}:{seat}:{reason}")
            rng_local.shuffle(library)
    stats = getattr(pstate, "stats", None)
    if isinstance(stats, dict):
        stats["shuffle_count"] = int(stats.get("shuffle_count", 0) or 0) + 1


def _effective_max_hand_size(sink: Any, seat: str) -> int | None:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return DAYS_UNDOING_DEFAULT_MAX_HAND_SIZE
    stats = getattr(pstate, "stats", None)
    if isinstance(stats, Mapping):
        if stats.get("no_max_hand_size") is True:
            return None
        override = stats.get("max_hand_size")
        if isinstance(override, int) and not isinstance(override, bool):
            return override
    return DAYS_UNDOING_DEFAULT_MAX_HAND_SIZE


def legal_metamorphose_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[Any, ...]:
    """All permanents on the battlefield controlled by an opponent of ``actor``."""
    state = _resolve_state(host_or_query)
    opponents = set(_opponent_seats_in_order(state, actor))
    cards = getattr(state, "cards", None) or {}
    result = [
        card
        for card in cards.values()
        if _on_battlefield(card) and _card_controller(card) in opponents
    ]
    result.sort(key=lambda c: str(getattr(c, "object_id", "") or ""))
    return tuple(result)


def legal_metamorphose_put_cards(
    host_or_query: Any,
    opponent: str,
) -> tuple[Any, ...]:
    """All artifact, creature, enchantment, or land cards in ``opponent``'s hand."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(opponent)
    cards = getattr(state, "cards", None) or {}
    hand_ids = list((getattr(pstate, "zones", None) or {}).get("hand", ()))
    result: list[Any] = []
    seen: set[str] = set()
    for oid in hand_ids:
        card = cards.get(oid)
        if card is None or oid in seen:
            continue
        if _in_hand(card) and _is_metamorphose_put_eligible(host_or_query, card):
            seen.add(oid)
            result.append(card)
    if not result:
        for card in cards.values():
            oid = str(getattr(card, "object_id", "") or "")
            if oid in seen:
                continue
            if (
                _in_hand(card)
                and _card_owner(card) == opponent
                and _is_metamorphose_put_eligible(host_or_query, card)
            ):
                seen.add(oid)
                result.append(card)
    return tuple(result)


def _rider_bucket(state: Any, actor: str) -> dict[str, Any] | None:
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        return None
    bucket = stats.get(METAMORPHOSE_RIDER_KEY)
    if not isinstance(bucket, dict):
        bucket = {}
        stats[METAMORPHOSE_RIDER_KEY] = bucket
    return bucket


def was_metamorphose_target_tucked(
    host_or_query: Any,
    caster: str,
    source_ref: str,
    target_ref: str,
) -> bool | None:
    """Return True/False if a resolution rider was recorded, else None."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(caster)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return None
    bucket = stats.get(METAMORPHOSE_RIDER_KEY)
    if not isinstance(bucket, Mapping):
        return None
    key = f"{source_ref}|{target_ref}"
    if key in bucket:
        return bool(bucket[key])
    return None


# ---------------------------------------------------------------------------
# Intent dataclasses
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DaysUndoingIntent:
    actor: str
    source_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class MetamorphoseIntent:
    actor: str
    source_ref: str
    target_ref: str
    opponent: str
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class MetamorphosePutIntent:
    actor: str
    source_ref: str
    caster: str
    card_ref: str
    turn_sequence: int = 0


P2_B5_37_INTENT_TYPES: tuple[type, ...] = (
    DaysUndoingIntent,
    MetamorphoseIntent,
    MetamorphosePutIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_37_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_37_OPS:
        return None
    controller = str(getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"{op} requires a stack item controller")
    source_ref = str(
        raw_effect.get("_source_ref")
        or getattr(item, "source_object_id", "")
        or getattr(item, "card_object_id", "")
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound.setdefault("_actor", controller)
    if source_ref:
        bound.setdefault("_source_ref", source_ref)

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == METAMORPHOSE_OP and "target_ref" not in bound:
            tgt = item_ctx.get("target_ref")
            if tgt:
                bound["target_ref"] = str(tgt)
        if op == METAMORPHOSE_PUT_OP:
            if "caster" not in bound and item_ctx.get("caster"):
                bound["caster"] = str(item_ctx["caster"])
            if "opponent" not in bound and item_ctx.get("opponent"):
                bound["opponent"] = str(item_ctx["opponent"])
            if "card_ref" not in bound and item_ctx.get("card_ref") is not None:
                bound["card_ref"] = str(item_ctx["card_ref"])
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_days_undoing(
    sink: Any,
    intent: DaysUndoingIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    players = getattr(state, "players", None) or {}
    seats = _ordered_seats(state, actor)

    shuffled_counts: dict[str, int] = {}
    drawn_counts: dict[str, int] = {}
    empty_draw_seats: list[str] = []

    # 1. Each player shuffles their hand and graveyard into their library.
    for seat in seats:
        pstate = players.get(seat)
        if pstate is None:
            continue
        zones = pstate.zones
        to_shuffle: list[str] = list(zones.get("hand", ())) + list(
            zones.get("graveyard", ())
        )
        moved = 0
        cards = getattr(state, "cards", None) or {}
        for oid in to_shuffle:
            card = cards.get(oid)
            if card is None:
                continue
            if _move_card_via_owner_or_fallback(
                sink,
                card,
                "library",
                owner_or_controller=seat,
                position="bottom",
                reason="day's undoing shuffle into library",
            ):
                moved += 1
        _shuffle_library_deterministic(sink, seat, reason="day's undoing")
        shuffled_counts[seat] = moved

    # 2. Each player draws seven cards (in APNAP order).
    for seat in seats:
        pstate = players.get(seat)
        if pstate is None:
            continue
        drawn = 0
        cards = getattr(state, "cards", None) or {}
        for _ in range(DAYS_UNDOING_DRAW_COUNT):
            library = pstate.zones.get("library", [])
            if not library:
                empty_draw_seats.append(seat)
                break
            top_oid = library[0]
            card = cards.get(top_oid)
            if card is None:
                library.pop(0)
                continue
            if _move_card_via_owner_or_fallback(
                sink,
                card,
                "hand",
                owner_or_controller=seat,
                position="bottom",
                reason="day's undoing draw",
            ):
                drawn += 1
        drawn_counts[seat] = drawn

    # 3. If it's your turn, end the turn (CR 721.1).
    active_seat = str(getattr(state, "active_player", "") or "")
    is_your_turn = bool(active_seat) and active_seat == actor
    exiled_stack_items = 0
    cleared_damage_count = 0
    excess_hand_cards = 0

    if is_your_turn:
        stack = getattr(state, "stack", None)
        if isinstance(stack, list):
            cards = getattr(state, "cards", None) or {}
            while stack:
                item = stack.pop()
                exiled_stack_items += 1
                item_card_oid = getattr(item, "card_object_id", None)
                if item_card_oid:
                    card = cards.get(item_card_oid)
                    if card is not None and str(getattr(card, "zone", "")).lower() == "stack":
                        _move_card_via_owner_or_fallback(
                            sink,
                            card,
                            "exile",
                            owner_or_controller=_card_owner(card),
                            position="bottom",
                            reason="end the turn (exile stack)",
                        )

        # Clear marked damage on all battlefield permanents.
        cards = getattr(state, "cards", None) or {}
        for card in cards.values():
            if _on_battlefield(card) and int(getattr(card, "marked_damage", 0) or 0) > 0:
                card.marked_damage = 0
                cleared_damage_count += 1

        # End "this turn" and "until end of turn" effects when present on stats/host.
        if hasattr(sink, "_end_turn_effects"):
            try:
                sink._end_turn_effects()
            except Exception:
                pass
        for pstate in players.values():
            stats = getattr(pstate, "stats", None)
            if isinstance(stats, dict):
                for key in ("until_end_of_turn", "this_turn_effects", "end_of_turn_effects"):
                    if key in stats:
                        stats[key] = [] if isinstance(stats[key], list) else {}

        # Transition to cleanup step so discard down to max hand size applies.
        state.phase = "ending"
        state.step = "cleanup"
        active_pstate = players.get(actor)
        if active_pstate is not None:
            hand_len = len(active_pstate.zones.get("hand", ()))
            max_hand = _effective_max_hand_size(sink, actor)
            if max_hand is not None and hand_len > max_hand:
                excess_hand_cards = hand_len - max_hand

    details = {
        "source_ref": intent.source_ref,
        "shuffled_counts": shuffled_counts,
        "drawn_counts": drawn_counts,
        "empty_draw_seats": empty_draw_seats,
        "is_your_turn": is_your_turn,
        "ended_turn": is_your_turn,
        "exiled_stack_items": exiled_stack_items,
        "cleared_damage_count": cleared_damage_count,
        "excess_hand_cards": excess_hand_cards,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{DAYS_UNDOING_NAME}: each player shuffled hand & graveyard into library and drew 7"
        + ("; ended the turn" if is_your_turn else "")
    )
    _log_event(sink, actor, DAYS_UNDOING_EVENT, summary, details)
    return actor, details


def _execute_metamorphose_tuck(
    sink: Any,
    intent: MetamorphoseIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    card = _card_by_object_id_or_ref(state, intent.target_ref) if intent.target_ref else None
    tucked = False
    owner = ""
    opponent = intent.opponent

    if card is not None and _on_battlefield(card):
        ctrl = _card_controller(card)
        if ctrl and ctrl != actor:
            opponent = ctrl
            owner = _card_owner(card)
            tucked = _move_card_via_owner_or_fallback(
                sink,
                card,
                "library",
                owner_or_controller=owner,
                position="top",
                reason="metamorphose put on top of owner's library",
            )

    bucket = _rider_bucket(state, actor)
    if bucket is not None:
        bucket[f"{intent.source_ref}|{intent.target_ref}"] = tucked

    details = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "opponent": opponent,
        "owner": owner,
        "tucked": tucked,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{METAMORPHOSE_NAME}: put {getattr(card, 'printed_name', intent.target_ref)} "
        f"on top of {owner}'s library"
        if tucked
        else f"{METAMORPHOSE_NAME}: target no longer legal on resolution"
    )
    _log_event(sink, actor, METAMORPHOSE_EVENT, summary, details)
    return actor, details


def _execute_metamorphose_put(
    sink: Any,
    intent: MetamorphosePutIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    put_card_ref = ""
    declined = not bool(intent.card_ref)

    if intent.card_ref:
        card = _card_by_object_id_or_ref(state, intent.card_ref)
        if (
            card is not None
            and _in_hand(card)
            and _card_owner(card) == actor
            and _is_metamorphose_put_eligible(sink, card)
        ):
            if _move_card_via_owner_or_fallback(
                sink,
                card,
                "battlefield",
                owner_or_controller=actor,
                position="bottom",
                reason="metamorphose put from hand onto battlefield",
            ):
                put_card_ref = str(getattr(card, "ref", intent.card_ref))

    details = {
        "source_ref": intent.source_ref,
        "caster": intent.caster,
        "opponent": actor,
        "card_ref": intent.card_ref,
        "put_card_ref": put_card_ref,
        "declined": declined,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{METAMORPHOSE_NAME}: {actor} put {put_card_ref} from hand onto the battlefield"
        if put_card_ref
        else f"{METAMORPHOSE_NAME}: {actor} declined to put a card onto the battlefield"
    )
    _log_event(sink, actor, METAMORPHOSE_PUT_EVENT, summary, details)
    return actor, details


def execute_p2_b5_37_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DaysUndoingIntent):
        return _execute_days_undoing(sink, intent)
    if isinstance(intent, MetamorphoseIntent):
        return _execute_metamorphose_tuck(sink, intent)
    if isinstance(intent, MetamorphosePutIntent):
        return _execute_metamorphose_put(sink, intent)
    raise TypeError(f"Unsupported p2_b5_37 intent type: {type(intent).__name__}")


# === p2_b5_39_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DONNIE_APRIL_ORACLE_ID = "7b33368f-0668-4233-8bbf-725c66c771cb"
DONNIE_APRIL_NAME = "Donnie & April, Adorkable Duo"
DONNIE_APRIL_CAPABILITY = "trigger.etb.donnie_april_modal_different_players"
DONNIE_APRIL_TEMPLATE_ID = "p2-b5-39-donnie-april-adorkable-duo-v1"
DONNIE_APRIL_OP = "p2_b5_39_donnie_april"
DONNIE_APRIL_HANDLER_ID = "choice.p2_b5_39.donnie_april.v1"
DONNIE_APRIL_DRAW_EVENT = "p2.b5_39.donnie_april.draw_resolved"
DONNIE_APRIL_RETURN_OP = "p2_b5_39_donnie_april_return"
DONNIE_APRIL_RETURN_HANDLER_ID = "choice.p2_b5_39.donnie_april_return.v1"
DONNIE_APRIL_RETURN_EVENT = "p2.b5_39.donnie_april.return_resolved"
DONNIE_APRIL_MODE_DRAW = "draw_two"
DONNIE_APRIL_MODE_RETURN = "return_card"
DONNIE_APRIL_MODES: tuple[str, ...] = (
    DONNIE_APRIL_MODE_DRAW,
    DONNIE_APRIL_MODE_RETURN,
)
DONNIE_APRIL_RETURN_TYPES: frozenset[str] = frozenset({"artifact", "instant", "sorcery"})
DONNIE_APRIL_DRAW_COUNT = 2

LEOS_GUIDANCE_ORACLE_ID = "f386bca6-a08e-462b-b1d9-c3b03929c68d"
LEOS_GUIDANCE_NAME = "Leo's Guidance"
LEOS_GUIDANCE_CAPABILITY = "spell.leos_guidance.counters_and_untap_up_to_three"
LEOS_GUIDANCE_TEMPLATE_ID = "p2-b5-39-leos-guidance-v1"
LEOS_GUIDANCE_OP = "p2_b5_39_leos_guidance"
LEOS_GUIDANCE_HANDLER_ID = "choice.p2_b5_39.leos_guidance.v1"
LEOS_GUIDANCE_EVENT = "p2.b5_39.leos_guidance.resolved"
LEOS_GUIDANCE_MAX_TARGETS = 3
LEOS_GUIDANCE_COUNTER_NAME = "+1/+1"

P2_B5_39_ORACLE_IDS: dict[str, str] = {
    DONNIE_APRIL_NAME: DONNIE_APRIL_ORACLE_ID,
    LEOS_GUIDANCE_NAME: LEOS_GUIDANCE_ORACLE_ID,
}

P2_B5_39_OPS: frozenset[str] = frozenset(
    {
        DONNIE_APRIL_OP,
        DONNIE_APRIL_RETURN_OP,
        LEOS_GUIDANCE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

























def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    return _card_has_any_type(host_or_query, card, frozenset({"creature"}))




def _move_card_to_owner_hand(sink: Any, card: Any) -> bool:
    """Move ``card`` to its owner's hand (lazily using ``ZoneTransitionOwner``)."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    card_owner = _card_owner(card)
    if not card_owner:
        return False

    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "hand", controller=card_owner)
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = _card_controller(card)
    players = getattr(state, "players", None) or {}
    for seat in dict.fromkeys((old_ctrl, card_owner)):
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

    dst_pstate = players.get(card_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            hand_list = zones.setdefault("hand", [])
            if isinstance(hand_list, list) and object_id not in hand_list:
                hand_list.append(object_id)

    card.zone = "hand"
    card.controller = card_owner
    card.tapped = False
    return True


def _draw_cards(sink: Any, player_seat: str, count: int) -> list[str]:
    """Draw up to ``count`` cards for ``player_seat`` and return drawn refs."""
    if count <= 0:
        return []
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(player_seat)
    if pstate is None:
        return []
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return []
    library = zones.get("library")
    if not isinstance(library, list):
        return []
    drawn_refs: list[str] = []
    cards = getattr(state, "cards", None) or {}
    for _ in range(count):
        if not library:
            break
        oid = library[-1]
        card = cards.get(oid) or _card_by_object_id_or_ref(state, str(oid))
        if card is None:
            library.pop()
            continue
        if _move_card_to_owner_hand(sink, card):
            drawn_refs.append(str(getattr(card, "ref", oid)))
        else:
            break
    return drawn_refs


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_player_seats(host_or_query: Any) -> tuple[str, ...]:
    """Return in-game player seats in APNAP order."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or ())
    active = str(getattr(state, "active_player", "") or "")
    if turn_order and active in turn_order:
        ordered = apnap_order(turn_order, active)
    else:
        ordered = tuple(str(s) for s in players.keys())
    result: list[str] = []
    for seat in ordered:
        s = str(seat)
        pstate = players.get(s)
        if pstate is not None and getattr(pstate, "in_game", True) and s not in result:
            result.append(s)
    return tuple(result)


def legal_returnable_graveyard_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of artifact, instant, or sorcery cards in ``seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_graveyard(card):
            continue
        if _card_owner(card) != seat:
            continue
        if _card_has_any_type(host_or_query, card, DONNIE_APRIL_RETURN_TYPES):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def validate_donnie_april_modes(
    host_or_query: Any,
    modes: tuple[str, ...],
    draw_target: str | None,
    return_target: str | None,
) -> tuple[bool, str]:
    """Validate mode selection and player targeting for Donnie & April."""
    if not modes:
        return False, f"Must choose one or both modes for {DONNIE_APRIL_NAME}"
    if len(set(modes)) != len(modes):
        return False, f"Modes must be distinct for {DONNIE_APRIL_NAME}"
    for m in modes:
        if m not in DONNIE_APRIL_MODES:
            return False, f"Illegal mode for {DONNIE_APRIL_NAME}: {m}"

    seats = set(legal_player_seats(host_or_query))
    has_draw = DONNIE_APRIL_MODE_DRAW in modes
    has_return = DONNIE_APRIL_MODE_RETURN in modes

    if has_draw:
        if not draw_target or draw_target not in seats:
            return False, f"Illegal draw target player for {DONNIE_APRIL_NAME}: {draw_target!r}"
    if has_return:
        if not return_target or return_target not in seats:
            return False, f"Illegal return target player for {DONNIE_APRIL_NAME}: {return_target!r}"
    if has_draw and has_return and draw_target == return_target:
        return False, f"Each mode of {DONNIE_APRIL_NAME} must target a different player"
    return True, ""


def validate_leos_guidance_targets(
    host_or_query: Any,
    target_refs: tuple[str, ...],
) -> tuple[bool, str]:
    """Validate up to three distinct creature targets for Leo's Guidance."""
    if len(target_refs) > LEOS_GUIDANCE_MAX_TARGETS:
        return False, f"Choose at most {LEOS_GUIDANCE_MAX_TARGETS} targets for {LEOS_GUIDANCE_NAME}"
    if len(set(target_refs)) != len(target_refs):
        return False, f"Targets must be distinct for {LEOS_GUIDANCE_NAME}"
    legal = set(legal_creature_refs(host_or_query))
    for ref in target_refs:
        if ref not in legal:
            return False, f"Illegal creature target for {LEOS_GUIDANCE_NAME}: {ref}"
    return True, ""


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DonnieAprilDrawIntent:
    actor: str
    source_ref: str
    target_player: str
    modes: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class DonnieAprilReturnIntent:
    actor: str
    source_ref: str
    target_player: str
    card_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class LeosGuidanceIntent:
    actor: str
    source_ref: str
    target_refs: tuple[str, ...]
    turn_sequence: int


P2_B5_39_INTENT_TYPES = (
    DonnieAprilDrawIntent,
    DonnieAprilReturnIntent,
    LeosGuidanceIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_39_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_39_OPS:
        return None
    if raw_effect.get("p2_b5_39_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_39_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == DONNIE_APRIL_OP:
            for key in ("modes", "draw_target", "return_target", "return_card_ref"):
                if key not in bound and key in item_ctx:
                    val = item_ctx.get(key)
                    bound[key] = list(val) if isinstance(val, (list, tuple)) else val
        elif op == DONNIE_APRIL_RETURN_OP:
            for key in ("target_player", "return_card_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx.get(key)
        elif op == LEOS_GUIDANCE_OP:
            if "target_refs" not in bound and "target_refs" in item_ctx:
                bound["target_refs"] = list(item_ctx.get("target_refs") or ())

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_donnie_april_draw(
    sink: Any,
    intent: DonnieAprilDrawIntent,
) -> tuple[str, dict[str, Any]]:
    drawn_refs: list[str] = []
    if DONNIE_APRIL_MODE_DRAW in intent.modes and intent.target_player:
        drawn_refs = _draw_cards(sink, intent.target_player, DONNIE_APRIL_DRAW_COUNT)

    details = {
        "source_ref": intent.source_ref,
        "modes": list(intent.modes),
        "target_player": intent.target_player,
        "drawn_refs": drawn_refs,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        DONNIE_APRIL_DRAW_EVENT,
        f"{DONNIE_APRIL_NAME}: {intent.target_player} drew {len(drawn_refs)} card(s)",
        details,
    )
    return intent.actor, details


def _execute_donnie_april_return(
    sink: Any,
    intent: DonnieAprilReturnIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    returned_ref: str | None = None
    if intent.card_ref and intent.target_player:
        card = _card_by_object_id_or_ref(state, intent.card_ref)
        if (
            card is not None
            and _in_graveyard(card)
            and _card_owner(card) == intent.target_player
            and _card_has_any_type(sink, card, DONNIE_APRIL_RETURN_TYPES)
            and _move_card_to_owner_hand(sink, card)
        ):
            returned_ref = str(getattr(card, "ref", intent.card_ref))

    details = {
        "source_ref": intent.source_ref,
        "target_player": intent.target_player,
        "returned_ref": returned_ref,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.target_player or intent.actor,
        DONNIE_APRIL_RETURN_EVENT,
        (
            f"{DONNIE_APRIL_NAME}: {intent.target_player} returned {returned_ref} to hand"
            if returned_ref
            else f"{DONNIE_APRIL_NAME}: no card returned from {intent.target_player}'s graveyard"
        ),
        details,
    )
    return intent.target_player or intent.actor, details


def _execute_leos_guidance(
    sink: Any,
    intent: LeosGuidanceIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    affected_refs: list[str] = []
    skipped_refs: list[str] = []

    for ref in intent.target_refs:
        card = _card_by_object_id_or_ref(state, ref)
        if card is None or not _on_battlefield(card) or not _card_is_creature(sink, card):
            skipped_refs.append(ref)
            continue
        counters = getattr(card, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            card.counters = counters
        counters[LEOS_GUIDANCE_COUNTER_NAME] = int(counters.get(LEOS_GUIDANCE_COUNTER_NAME, 0)) + 1
        card.tapped = False
        affected_refs.append(str(getattr(card, "ref", ref)))

    details = {
        "source_ref": intent.source_ref,
        "affected_refs": affected_refs,
        "skipped_refs": skipped_refs,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        LEOS_GUIDANCE_EVENT,
        f"{LEOS_GUIDANCE_NAME}: put a +1/+1 counter on and untapped {len(affected_refs)} creature(s)",
        details,
    )
    return intent.actor, details


def execute_p2_b5_39_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DonnieAprilDrawIntent):
        return _execute_donnie_april_draw(sink, intent)
    if isinstance(intent, DonnieAprilReturnIntent):
        return _execute_donnie_april_return(sink, intent)
    if isinstance(intent, LeosGuidanceIntent):
        return _execute_leos_guidance(sink, intent)
    raise TypeError(f"Unsupported p2_b5_39 intent type: {type(intent).__name__}")
