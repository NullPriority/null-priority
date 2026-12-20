"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-217`` (``p2-b5-37``).

Cards covered:
1. Day's Undoing (``810a6cf5-e9f4-48e1-8e06-3e0af85633ce``)
   - ``Each player shuffles their hand and graveyard into their library, then
     draws seven cards. If it's your turn, end the turn.``

2. Metamorphose (``77d6c141-5670-4120-9346-dc2fdcb66e50``)
   - ``Put target permanent an opponent controls on top of its owner's library.
     That opponent may put an artifact, creature, enchantment, or land card
     from their hand onto the battlefield.``
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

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

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    for attr in ("turn_sequence", "turn_number"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _in_hand(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "hand"


def _resolve_card_db(host_or_query: Any) -> Any | None:
    for attr in ("card_db", "db"):
        db = getattr(host_or_query, attr, None)
        if db is not None:
            return db
    host = getattr(host_or_query, "host", None)
    if host is not None:
        for attr in ("card_db", "db"):
            db = getattr(host, attr, None)
            if db is not None:
                return db
    return None


def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    rec = getattr(card, "card_record", None) or getattr(card, "record", None)
    if rec is not None:
        return rec
    db = _resolve_card_db(host_or_query)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    if oracle_id and hasattr(db, "by_oracle_id"):
        try:
            found = db.by_oracle_id(oracle_id)
            if found is not None:
                return found
        except Exception:
            pass
    name = str(getattr(card, "printed_name", "") or "")
    if name and hasattr(db, "lookup"):
        try:
            found = db.lookup(name)
            if found is not None:
                return found
        except Exception:
            pass
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
        copied = annotations.get("copied_characteristics")
        if isinstance(copied, Mapping):
            ctl = copied.get("type_line")
            if isinstance(ctl, str) and ctl:
                return ctl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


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


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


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
