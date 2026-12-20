"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-285`` (``p2-b6-45``).

Cards covered:
1. Feast on the Fallen (``8ce9afd9-0c96-42a2-a534-d92ae04f0151``)
   - ``At the beginning of each upkeep, if an opponent lost life last turn,
     put a +1/+1 counter on target creature you control.``

2. Rampaging Growth (``acd81d2c-e438-44db-86eb-32fc9cb3fd8f``)
   - ``Search your library for a basic land card, put it onto the battlefield,
     then shuffle. Until end of turn, that land becomes a 4/3 Insect creature
     with reach and haste. It's still a land.``
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FEAST_ON_THE_FALLEN_ORACLE_ID = "8ce9afd9-0c96-42a2-a534-d92ae04f0151"
FEAST_ON_THE_FALLEN_NAME = "Feast on the Fallen"
FEAST_ON_THE_FALLEN_TEMPLATE_ID = "p2-b6-45-feast-on-the-fallen-v1"
FEAST_ON_THE_FALLEN_OP = "p2_b6_45_feast_on_the_fallen"
FEAST_ON_THE_FALLEN_HANDLER_ID = "choice.p2_b6_45.feast_on_the_fallen.v1"
FEAST_ON_THE_FALLEN_CAPABILITY = (
    "trigger.feast_on_the_fallen.upkeep_opponent_lost_life_counter"
)
FEAST_ON_THE_FALLEN_EVENT = "p2.b6_45.feast_on_the_fallen.resolved"
FEAST_LIFE_LOST_STATS_KEY = "p2_b6_45_life_lost_by_turn"

RAMPAGING_GROWTH_ORACLE_ID = "acd81d2c-e438-44db-86eb-32fc9cb3fd8f"
RAMPAGING_GROWTH_NAME = "Rampaging Growth"
RAMPAGING_GROWTH_TEMPLATE_ID = "p2-b6-45-rampaging-growth-v1"
RAMPAGING_GROWTH_OP = "p2_b6_45_rampaging_growth"
RAMPAGING_GROWTH_HANDLER_ID = "choice.p2_b6_45.rampaging_growth.v1"
RAMPAGING_GROWTH_CAPABILITY = (
    "spell.rampaging_growth.search_basic_land_animate_4_3_insect_reach_haste"
)
RAMPAGING_GROWTH_EVENT = "p2.b6_45.rampaging_growth.resolved"
RAMPAGING_GROWTH_STATS_KEY = "p2_b6_45_rampaging_growth_riders"
RAMPAGING_GROWTH_RIDER_KIND = "p2_b6_45_rampaging_growth_animation"
RAMPAGING_OPTION_DECLINE = "decline"

P2_B6_45_ORACLE_IDS: dict[str, str] = {
    FEAST_ON_THE_FALLEN_NAME: FEAST_ON_THE_FALLEN_ORACLE_ID,
    RAMPAGING_GROWTH_NAME: RAMPAGING_GROWTH_ORACLE_ID,
}

P2_B6_45_OPS: frozenset[str] = frozenset(
    {
        FEAST_ON_THE_FALLEN_OP,
        RAMPAGING_GROWTH_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    val = getattr(state, "turn_sequence", None)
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


def _card_by_object_id_or_ref(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return _card_by_ref(host_or_query, ident)


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oid = getattr(card, "oracle_id", None)
    if oid and callable(getattr(card_db, "by_oracle_id", None)):
        try:
            rec = card_db.by_oracle_id(oid)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if name and callable(getattr(card_db, "lookup", None)):
        try:
            return card_db.lookup(name)
        except Exception:
            pass
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _card_type_parts_lower(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return (frozenset(), frozenset(), frozenset())
    types, subtypes, supertypes = type_parts(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
        frozenset(sp.lower() for sp in supertypes),
    )


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    types, _, _ = _card_type_parts_lower(host_or_query, card)
    return "creature" in types


def _is_basic_land(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    types, _, supertypes = _card_type_parts_lower(host_or_query, card)
    return "land" in types and "basic" in supertypes


def _ensure_stats_dict(player_state: Any, key: str) -> dict[Any, Any]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, dict):
        bucket = {}
        stats[key] = bucket
    return bucket


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if ann is None:
        new_list: list[dict[str, Any]] = []
        setattr(state, "annotations", new_list)
        return new_list
    if isinstance(ann, dict):
        bucket = ann.get(RAMPAGING_GROWTH_STATS_KEY)
        if not isinstance(bucket, list):
            bucket = []
            ann[RAMPAGING_GROWTH_STATS_KEY] = bucket
        return bucket
    return []


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _opponent_seats(state: Any, controller: str) -> tuple[str, ...]:
    players = getattr(state, "players", None) or {}
    return tuple(
        seat
        for seat in players.keys()
        if seat != controller
    )


# ---------------------------------------------------------------------------
# Feast on the Fallen helpers (CR 603.4 intervening-if)
# ---------------------------------------------------------------------------

def record_life_loss(
    host_or_state: Any,
    seat: str,
    amount: int,
    turn_sequence: int | None = None,
) -> None:
    """Record positive life loss for ``seat`` during ``turn_sequence`` on player stats."""
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
        return
    state = _resolve_state(host_or_state)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return
    turn_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    by_turn = _ensure_stats_dict(pstate, FEAST_LIFE_LOST_STATS_KEY)
    key = str(turn_seq)
    by_turn[key] = int(by_turn.get(key, 0) or 0) + amount


def _seat_lost_life_on_turn(state: Any, seat: str, turn_seq: int) -> bool:
    if turn_seq <= 0:
        return False
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, Mapping):
            by_turn = stats.get(FEAST_LIFE_LOST_STATS_KEY)
            if isinstance(by_turn, Mapping):
                val = by_turn.get(str(turn_seq), by_turn.get(turn_seq, 0))
                if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                    return True
            generic_by_turn = stats.get("life_lost_by_turn")
            if isinstance(generic_by_turn, Mapping):
                val = generic_by_turn.get(str(turn_seq), generic_by_turn.get(turn_seq, 0))
                if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                    return True
    # Check turn_history if present
    th = getattr(state, "turn_history", None)
    if th is not None:
        turns = getattr(th, "turns", None)
        if isinstance(turns, (list, tuple)):
            for rec in turns:
                rec_seq = getattr(rec, "turn_sequence", None)
                if rec_seq is None and isinstance(rec, Mapping):
                    rec_seq = rec.get("turn_sequence")
                if rec_seq != turn_seq:
                    continue
                ll = getattr(rec, "life_lost", None)
                if ll is None and isinstance(rec, Mapping):
                    ll = rec.get("life_lost")
                if isinstance(ll, Mapping):
                    val = ll.get(seat, 0)
                    if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                        return True
    # Fallback: scan state.events for life-loss events in `turn_seq`
    events = getattr(state, "events", None) or ()
    for ev in events:
        ev_turn = getattr(ev, "turn_sequence", None)
        if ev_turn != turn_seq:
            continue
        code = str(getattr(ev, "code", "") or "").lower()
        details = getattr(ev, "details", None)
        if not isinstance(details, Mapping):
            continue
        if code in ("life.lost", "player.life_lost", "life_lost"):
            ev_seat = details.get("player") or details.get("seat") or getattr(ev, "actor", None)
            amt = details.get("amount", details.get("loss", 0))
            if ev_seat == seat and isinstance(amt, int) and not isinstance(amt, bool) and amt > 0:
                return True
        elif code in ("life.changed", "life.delta"):
            ev_seat = details.get("player") or details.get("seat") or getattr(ev, "actor", None)
            delta = details.get("delta", 0)
            if ev_seat == seat and isinstance(delta, int) and not isinstance(delta, bool) and delta < 0:
                return True
    return False


def opponent_lost_life_last_turn(
    host_or_query: Any,
    controller: str,
    *,
    last_turn_sequence: int | None = None,
    effect: Mapping[str, Any] | None = None,
) -> bool:
    """Return True if any opponent of ``controller`` lost life during the previous turn."""
    if isinstance(effect, Mapping) and "opponent_lost_life_last_turn" in effect:
        override = effect.get("opponent_lost_life_last_turn")
        if isinstance(override, bool):
            return override
    state = _resolve_state(host_or_query)
    if last_turn_sequence is None:
        last_turn_sequence = _current_turn_sequence(host_or_query) - 1
    if last_turn_sequence <= 0:
        return False
    for seat in _opponent_seats(state, controller):
        if _seat_lost_life_on_turn(state, seat, last_turn_sequence):
            return True
    return False


def legal_own_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Rampaging Growth helpers (basic land search + shuffle + animation rider)
# ---------------------------------------------------------------------------

def legal_basic_lands_in_library(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of basic land cards in ``controller``'s library."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    cards = getattr(state, "cards", None) or {}
    lib_ids = list((getattr(pstate, "zones", None) or {}).get("library", ())) if pstate is not None else []
    refs: list[str] = []
    if lib_ids:
        for oid in lib_ids:
            card = cards.get(oid)
            if card is not None and getattr(card, "ref", None) and _is_basic_land(host_or_query, card):
                refs.append(str(card.ref))
    else:
        for card in cards.values():
            if (
                getattr(card, "zone", None) == "library"
                and getattr(card, "owner", None) == controller
                and getattr(card, "ref", None)
                and _is_basic_land(host_or_query, card)
            ):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def _shuffle_library_deterministic(sink: Any, controller: str) -> bool:
    """Shuffle ``controller``'s library deterministically and return True if shuffled."""
    shuffle_fn = getattr(sink, "shuffle_library", None)
    if callable(shuffle_fn):
        shuffle_fn(controller)
        return True
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return False
    zones = getattr(pstate, "zones", None) or {}
    lib = zones.get("library")
    if not isinstance(lib, list) or len(lib) <= 1:
        return isinstance(lib, list)
    rng = getattr(sink, "rng", None)
    if rng is None or not callable(getattr(rng, "shuffle", None)):
        config = getattr(state, "config", None)
        seed = getattr(config, "seed", 0)
        turn_seq = _current_turn_sequence(state)
        rng = random.Random(f"{seed}:{controller}:{turn_seq}:p2_b6_45_shuffle:{len(lib)}")
    rng.shuffle(lib)
    return True


def _move_land_to_battlefield(sink: Any, card: Any, controller: str) -> None:
    """Put ``card`` onto the battlefield untapped under ``controller``'s control."""
    oid = str(getattr(card, "object_id", ""))
    old_zone = str(getattr(card, "zone", "") or "")
    old_owner = str(getattr(card, "owner", None) or controller)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            oid, "battlefield", controller=controller, tapped=False
        )
        return

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    if old_zone and old_owner in players:
        src_zone = (getattr(players[old_owner], "zones", None) or {}).get(old_zone)
        if isinstance(src_zone, list) and oid in src_zone:
            src_zone.remove(oid)
    dest_player = players.get(controller)
    if dest_player is not None:
        dest_zones = getattr(dest_player, "zones", None)
        if isinstance(dest_zones, dict):
            bf = dest_zones.setdefault("battlefield", [])
            if oid not in bf:
                bf.append(oid)
    card.zone = "battlefield"
    card.controller = controller
    card.tapped = False


def get_rampaging_growth_animation(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> dict[str, Any] | None:
    """Return active Rampaging Growth animation rider for ``card``, or None."""
    if card is None or getattr(card, "zone", None) != "battlefield":
        return None
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    target_oid = str(getattr(card, "object_id", "") or "")
    target_ref = str(getattr(card, "ref", "") or "")
    controller = str(getattr(card, "controller", "") or "")

    players = getattr(state, "players", None) or {}
    search_buckets: list[Any] = []
    if controller in players:
        stats = getattr(players[controller], "stats", None)
        if isinstance(stats, Mapping):
            search_buckets.append(stats.get(RAMPAGING_GROWTH_STATS_KEY))
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        search_buckets.append(ann)
    elif isinstance(ann, Mapping):
        search_buckets.append(ann.get(RAMPAGING_GROWTH_STATS_KEY))

    for bucket in search_buckets:
        if not isinstance(bucket, list):
            continue
        for entry in reversed(bucket):
            if not isinstance(entry, Mapping):
                continue
            if entry.get("kind") != RAMPAGING_GROWTH_RIDER_KIND:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            if entry.get("target_object_id") == target_oid or (
                target_ref and entry.get("target_ref") == target_ref
            ):
                return dict(entry)
    return None


def cleanup_rampaging_growth_riders(state: Any, expired_turn_sequence: int) -> int:
    """Remove end-of-turn Rampaging Growth riders created on ``expired_turn_sequence``."""
    removed = 0
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        bucket = stats.get(RAMPAGING_GROWTH_STATS_KEY)
        if not isinstance(bucket, list):
            continue
        kept = [
            entry
            for entry in bucket
            if not (
                isinstance(entry, Mapping)
                and entry.get("kind") == RAMPAGING_GROWTH_RIDER_KIND
                and entry.get("expires") == "end_of_turn"
                and entry.get("turn_sequence") == expired_turn_sequence
            )
        ]
        removed += len(bucket) - len(kept)
        stats[RAMPAGING_GROWTH_STATS_KEY] = kept

    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        kept = [
            entry
            for entry in ann
            if not (
                isinstance(entry, Mapping)
                and entry.get("kind") == RAMPAGING_GROWTH_RIDER_KIND
                and entry.get("expires") == "end_of_turn"
                and entry.get("turn_sequence") == expired_turn_sequence
            )
        ]
        ann[:] = kept
    elif isinstance(ann, dict) and isinstance(ann.get(RAMPAGING_GROWTH_STATS_KEY), list):
        bucket = ann[RAMPAGING_GROWTH_STATS_KEY]
        ann[RAMPAGING_GROWTH_STATS_KEY] = [
            entry
            for entry in bucket
            if not (
                isinstance(entry, Mapping)
                and entry.get("kind") == RAMPAGING_GROWTH_RIDER_KIND
                and entry.get("expires") == "end_of_turn"
                and entry.get("turn_sequence") == expired_turn_sequence
            )
        ]
    return removed


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FeastOnTheFallenIntent:
    controller: str
    source_ref: str
    target_ref: str
    turn_sequence: int
    last_turn_sequence: int
    capability: str = FEAST_ON_THE_FALLEN_CAPABILITY


@dataclass(frozen=True)
class RampagingGrowthIntent:
    controller: str
    source_ref: str
    land_ref: str
    turn_sequence: int
    capability: str = RAMPAGING_GROWTH_CAPABILITY


P2_B6_45_INTENT_TYPES = (
    FeastOnTheFallenIntent,
    RampagingGrowthIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_feast_on_the_fallen(
    sink: Any,
    intent: FeastOnTheFallenIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    # CR 603.4: re-check intervening-if on resolution
    if not opponent_lost_life_last_turn(
        sink, actor, last_turn_sequence=intent.last_turn_sequence
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "counters_added": 0,
            "fizzled": True,
            "reason": "no_opponent_lost_life_last_turn",
            "last_turn_sequence": intent.last_turn_sequence,
        }
        _log_event(
            sink,
            actor,
            FEAST_ON_THE_FALLEN_EVENT,
            f"{FEAST_ON_THE_FALLEN_NAME}: fizzled (no opponent lost life last turn)",
            details,
        )
        return actor, details

    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    # CR 608.2b: target must still be a creature controlled by `actor` on the battlefield
    if (
        target is None
        or getattr(target, "controller", None) != actor
        or not _is_battlefield_creature(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "counters_added": 0,
            "fizzled": True,
            "reason": "illegal_target",
        }
        _log_event(
            sink,
            actor,
            FEAST_ON_THE_FALLEN_EVENT,
            f"{FEAST_ON_THE_FALLEN_NAME}: fizzled (target {intent.target_ref} illegal)",
            details,
        )
        return actor, details

    counters = getattr(target, "counters", None)
    if counters is None:
        counters = {}
        setattr(target, "counters", counters)
    counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "counters_added": 1,
        "new_plus_counters": counters["+1/+1"],
        "fizzled": False,
        "last_turn_sequence": intent.last_turn_sequence,
    }
    _log_event(
        sink,
        actor,
        FEAST_ON_THE_FALLEN_EVENT,
        f"{FEAST_ON_THE_FALLEN_NAME}: put a +1/+1 counter on {target.ref}",
        details,
    )
    return actor, details


def _execute_rampaging_growth(
    sink: Any,
    intent: RampagingGrowthIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    moved_land_ref = ""
    moved_land_oid = ""
    animated = False

    if intent.land_ref:
        legal_refs = set(legal_basic_lands_in_library(sink, actor))
        if intent.land_ref in legal_refs:
            card = _card_by_object_id_or_ref(sink, intent.land_ref)
            if card is not None and _is_basic_land(sink, card):
                _move_land_to_battlefield(sink, card, actor)
                moved_land_ref = str(getattr(card, "ref", intent.land_ref))
                moved_land_oid = str(getattr(card, "object_id", "") or "")
                rider = {
                    "kind": RAMPAGING_GROWTH_RIDER_KIND,
                    "source_ref": intent.source_ref,
                    "controller": actor,
                    "target_object_id": moved_land_oid,
                    "target_ref": moved_land_ref,
                    "base_power": 4,
                    "base_toughness": 3,
                    "added_types": ["creature"],
                    "added_subtypes": ["insect"],
                    "granted_keywords": ["reach", "haste"],
                    "still_a_land": True,
                    "expires": "end_of_turn",
                    "turn_sequence": intent.turn_sequence,
                }
                pstate = (getattr(state, "players", None) or {}).get(actor)
                if pstate is not None:
                    _ensure_stats_list(pstate, RAMPAGING_GROWTH_STATS_KEY).append(rider)
                _ensure_annotations_list(state).append(dict(rider))
                animated = True

    # CR 701.19 / 701.20: always shuffle library after searching, even on fail-to-find.
    shuffled = _shuffle_library_deterministic(sink, actor)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "land_ref": moved_land_ref,
        "land_object_id": moved_land_oid,
        "declined": not bool(moved_land_ref),
        "shuffled": shuffled,
        "animated": animated,
        "base_power": 4 if animated else None,
        "base_toughness": 3 if animated else None,
        "added_types": ["creature"] if animated else [],
        "added_subtypes": ["insect"] if animated else [],
        "granted_keywords": ["reach", "haste"] if animated else [],
        "still_a_land": animated,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        RAMPAGING_GROWTH_EVENT,
        f"{RAMPAGING_GROWTH_NAME}: moved={moved_land_ref or 'none'}, shuffled={shuffled}, animated={animated}",
        details,
    )
    return actor, details


def execute_p2_b6_45_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, FeastOnTheFallenIntent):
        return _execute_feast_on_the_fallen(sink, intent)
    if isinstance(intent, RampagingGrowthIntent):
        return _execute_rampaging_growth(sink, intent)
    raise SemanticNodeError(f"Unsupported P2 B6-45 intent: {type(intent).__name__}")


def bind_p2_b6_45_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_45_OPS:
        return None
    controller = str(
        raw_effect.get("controller")
        or raw_effect.get("player")
        or getattr(item, "controller", "")
        or ""
    )
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["player"] = controller
    bound["source_ref"] = source_ref
    if op == FEAST_ON_THE_FALLEN_OP and "last_turn_sequence" not in bound:
        bound["last_turn_sequence"] = _current_turn_sequence(host) - 1
    return bound


__all__ = [
    "FEAST_LIFE_LOST_STATS_KEY",
    "FEAST_ON_THE_FALLEN_CAPABILITY",
    "FEAST_ON_THE_FALLEN_EVENT",
    "FEAST_ON_THE_FALLEN_HANDLER_ID",
    "FEAST_ON_THE_FALLEN_NAME",
    "FEAST_ON_THE_FALLEN_OP",
    "FEAST_ON_THE_FALLEN_ORACLE_ID",
    "FEAST_ON_THE_FALLEN_TEMPLATE_ID",
    "FeastOnTheFallenIntent",
    "P2_B6_45_INTENT_TYPES",
    "P2_B6_45_OPS",
    "P2_B6_45_ORACLE_IDS",
    "RAMPAGING_GROWTH_CAPABILITY",
    "RAMPAGING_GROWTH_EVENT",
    "RAMPAGING_GROWTH_HANDLER_ID",
    "RAMPAGING_GROWTH_NAME",
    "RAMPAGING_GROWTH_OP",
    "RAMPAGING_GROWTH_ORACLE_ID",
    "RAMPAGING_GROWTH_RIDER_KIND",
    "RAMPAGING_GROWTH_STATS_KEY",
    "RAMPAGING_GROWTH_TEMPLATE_ID",
    "RAMPAGING_OPTION_DECLINE",
    "RampagingGrowthIntent",
    "bind_p2_b6_45_effect",
    "cleanup_rampaging_growth_riders",
    "execute_p2_b6_45_intent",
    "get_rampaging_growth_animation",
    "legal_basic_lands_in_library",
    "legal_own_creatures",
    "opponent_lost_life_last_turn",
    "record_life_loss",
]
