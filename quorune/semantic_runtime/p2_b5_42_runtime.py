"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-222`` (``p2-b5-42``).

Cards covered:
1. Turtle Tracks (``4921dac2-4adf-4ac4-b1f4-d53385afd802``)
   - ``Any number of target players may each search their library for a basic
     land card, put it onto the battlefield under their control, then shuffle.``

2. Heartless Act (``3641d572-8335-4804-88ad-edf4dc67a8e4``)
   - ``Choose one —``
     - ``Destroy target creature with no counters on it.``
     - ``Remove up to three counters from target creature.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TURTLE_TRACKS_ORACLE_ID = "4921dac2-4adf-4ac4-b1f4-d53385afd802"
TURTLE_TRACKS_NAME = "Turtle Tracks"
TURTLE_TRACKS_CAPABILITY = "spell.turtle_tracks.any_number_players_search_basic_land"
TURTLE_TRACKS_TEMPLATE_ID = "p2-b5-42-turtle-tracks-v1"
TURTLE_TRACKS_OP = "p2_b5_42_turtle_tracks"
TURTLE_TRACKS_HANDLER_ID = "choice.p2_b5_42.turtle_tracks.v1"
TURTLE_TRACKS_TARGETS_EVENT = "p2.b5_42.turtle_tracks.targets_chosen"

TURTLE_TRACKS_SEARCH_OP = "p2_b5_42_turtle_tracks_search"
TURTLE_TRACKS_SEARCH_HANDLER_ID = "choice.p2_b5_42.turtle_tracks_search.v1"
TURTLE_TRACKS_SEARCH_EVENT = "p2.b5_42.turtle_tracks.search_resolved"

HEARTLESS_ACT_ORACLE_ID = "3641d572-8335-4804-88ad-edf4dc67a8e4"
HEARTLESS_ACT_NAME = "Heartless Act"
HEARTLESS_ACT_CAPABILITY = "spell.heartless_act.modal_destroy_or_remove_counters"
HEARTLESS_ACT_TEMPLATE_ID = "p2-b5-42-heartless-act-v1"
HEARTLESS_ACT_OP = "p2_b5_42_heartless_act"
HEARTLESS_ACT_HANDLER_ID = "choice.p2_b5_42.heartless_act.v1"
HEARTLESS_ACT_MODE_EVENT = "p2.b5_42.heartless_act.mode_chosen"

HEARTLESS_ACT_DESTROY_TEMPLATE_ID = "p2-b5-42-heartless-act-destroy-v1"
HEARTLESS_ACT_DESTROY_OP = "p2_b5_42_heartless_act_destroy"
HEARTLESS_ACT_DESTROY_HANDLER_ID = "choice.p2_b5_42.heartless_act_destroy.v1"
HEARTLESS_ACT_DESTROY_EVENT = "p2.b5_42.heartless_act.destroyed"

HEARTLESS_ACT_REMOVE_TEMPLATE_ID = "p2-b5-42-heartless-act-remove-v1"
HEARTLESS_ACT_REMOVE_OP = "p2_b5_42_heartless_act_remove"
HEARTLESS_ACT_REMOVE_HANDLER_ID = "choice.p2_b5_42.heartless_act_remove.v1"
HEARTLESS_ACT_REMOVE_EVENT = "p2.b5_42.heartless_act.counters_removed"

HEARTLESS_ACT_MODE_DESTROY = "destroy_no_counters"
HEARTLESS_ACT_MODE_REMOVE = "remove_counters"
HEARTLESS_ACT_MODES: tuple[str, ...] = (
    HEARTLESS_ACT_MODE_DESTROY,
    HEARTLESS_ACT_MODE_REMOVE,
)
HEARTLESS_ACT_MAX_REMOVE_COUNTERS = 3

P2_B5_42_ORACLE_IDS: dict[str, str] = {
    TURTLE_TRACKS_NAME: TURTLE_TRACKS_ORACLE_ID,
    HEARTLESS_ACT_NAME: HEARTLESS_ACT_ORACLE_ID,
}

P2_B5_42_OPS: frozenset[str] = frozenset(
    {
        TURTLE_TRACKS_OP,
        TURTLE_TRACKS_SEARCH_OP,
        HEARTLESS_ACT_OP,
        HEARTLESS_ACT_DESTROY_OP,
        HEARTLESS_ACT_REMOVE_OP,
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


def _in_library(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "library"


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


def _card_is_basic_land(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, supertypes = type_parts(tl)
        if "basic" in supertypes and "land" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_basic_land") is True:
            return True
        if annotations.get("is_basic") is True and annotations.get("is_land") is True:
            return True
    return False


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_creature") is True:
            return True
    return False


def _card_is_indestructible(host_or_query: Any, card: Any) -> bool:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("indestructible") is True:
            return True
        kws = annotations.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "indestructible" for k in kws):
                return True
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        kws = getattr(rec, "keywords", None)
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "indestructible" for k in kws):
                return True
    return False


def _card_counters_dict(card: Any) -> dict[str, int]:
    raw = getattr(card, "counters", None)
    if not isinstance(raw, Mapping):
        return {}
    result: dict[str, int] = {}
    for k, v in raw.items():
        if isinstance(v, int) and not isinstance(v, bool) and v > 0:
            result[str(k)] = v
    return result


def _total_counters(card: Any) -> int:
    return sum(_card_counters_dict(card).values())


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


def _move_card_to_zone(
    sink: Any,
    card: Any,
    dest_zone: str,
    *,
    controller: str,
    tapped: bool = False,
) -> bool:
    """Move ``card`` to ``dest_zone`` (lazily using ``ZoneTransitionOwner``)."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(
            object_id,
            dest_zone,
            controller=controller,
            tapped=tapped,
        )
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = _card_controller(card)
    card_owner = _card_owner(card)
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

    dst_seat = card_owner if dest_zone in ("graveyard", "hand", "library") else controller
    dst_pstate = players.get(dst_seat)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.setdefault(dest_zone, [])
            if isinstance(dst_list, list) and object_id not in dst_list:
                dst_list.append(object_id)

    card.zone = dest_zone
    card.controller = controller
    card.tapped = tapped
    return True


def _shuffle_player_library(sink: Any, seat: str) -> None:
    if hasattr(sink, "shuffle_library"):
        try:
            sink.shuffle_library(seat)
            return
        except Exception:
            pass
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return
    lib = zones.get("library")
    if not isinstance(lib, list) or len(lib) <= 1:
        return
    rng = getattr(sink, "rng", None) or getattr(state, "rng", None)
    if rng is not None and hasattr(rng, "shuffle"):
        rng.shuffle(lib)
    else:
        import random

        seed = getattr(state, "seed", None)
        if seed is None:
            seed = _current_turn_sequence(state)
        random.Random(seed).shuffle(lib)


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_players_in_apnap_order(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or ())
    active = str(getattr(state, "active_player", "") or "")
    if turn_order and active in turn_order:
        ordered = apnap_order(turn_order, active)
    else:
        ordered = tuple(str(seat) for seat in players.keys())
    result: list[str] = []
    for seat in ordered:
        seat_str = str(seat)
        pstate = players.get(seat_str)
        if pstate is not None and getattr(pstate, "in_game", True) and seat_str not in result:
            result.append(seat_str)
    return tuple(result)


def order_players_apnap(host_or_query: Any, seats: tuple[str, ...]) -> tuple[str, ...]:
    ordered = legal_players_in_apnap_order(host_or_query)
    want = set(seats)
    result = [seat for seat in ordered if seat in want]
    for seat in seats:
        if seat not in result:
            result.append(seat)
    return tuple(result)


def legal_basic_lands_in_library(
    host_or_query: Any,
    seat: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_library(card):
            continue
        if _card_owner(card) != seat:
            continue
        if _card_is_basic_land(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_creatures_no_counters(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _card_is_creature(host_or_query, card):
            continue
        if _total_counters(card) == 0:
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_creatures_any(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _card_is_creature(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in refs:
            refs.append(ref)
    return tuple(sorted(refs))


def validate_counter_removals(
    card: Any,
    requested: Mapping[str, int] | None,
) -> tuple[bool, str, dict[str, int]]:
    if requested is None:
        return True, "", {}
    available = _card_counters_dict(card)
    total = 0
    cleaned: dict[str, int] = {}
    for ctype, amount in requested.items():
        if not isinstance(amount, int) or isinstance(amount, bool) or amount < 0:
            return False, f"Invalid counter removal amount for {ctype}: {amount}", {}
        if amount == 0:
            continue
        have = available.get(str(ctype), 0)
        if amount > have:
            return False, f"Cannot remove {amount} {ctype} counter(s); only {have} present", {}
        cleaned[str(ctype)] = amount
        total += amount
    if total > HEARTLESS_ACT_MAX_REMOVE_COUNTERS:
        return (
            False,
            f"Cannot remove more than {HEARTLESS_ACT_MAX_REMOVE_COUNTERS} counters with {HEARTLESS_ACT_NAME}",
            {},
        )
    return True, "", cleaned


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TurtleTracksTargetsIntent:
    actor: str
    source_ref: str
    target_players: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TurtleTracksSearchIntent:
    actor: str
    controller: str
    source_ref: str
    card_ref: str | None
    decline: bool
    shuffle: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class HeartlessActModeIntent:
    actor: str
    source_ref: str
    mode: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class HeartlessActDestroyIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class HeartlessActRemoveCountersIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    counters: tuple[tuple[str, int], ...] | None
    turn_sequence: int


P2_B5_42_INTENT_TYPES = (
    TurtleTracksTargetsIntent,
    TurtleTracksSearchIntent,
    HeartlessActModeIntent,
    HeartlessActDestroyIntent,
    HeartlessActRemoveCountersIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_42_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_42_OPS:
        return None
    if raw_effect.get("p2_b5_42_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_42_version for {op}")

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
        if op == TURTLE_TRACKS_OP:
            if "target_players" not in bound and "target_players" in item_ctx:
                bound["target_players"] = list(item_ctx.get("target_players") or ())
        elif op == TURTLE_TRACKS_SEARCH_OP:
            for key in ("card_ref", "decline"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx.get(key)
        elif op == HEARTLESS_ACT_OP:
            for key in ("mode", "target_ref", "counters"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx.get(key)
        elif op == HEARTLESS_ACT_DESTROY_OP:
            if "target_ref" not in bound and "target_ref" in item_ctx:
                bound["target_ref"] = item_ctx.get("target_ref")
        elif op == HEARTLESS_ACT_REMOVE_OP:
            for key in ("target_ref", "counters"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx.get(key)

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_turtle_tracks_targets(
    sink: Any,
    intent: TurtleTracksTargetsIntent,
) -> tuple[str, dict[str, Any]]:
    details = {
        "source_ref": intent.source_ref,
        "target_players": list(intent.target_players),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        TURTLE_TRACKS_TARGETS_EVENT,
        f"{TURTLE_TRACKS_NAME}: targeted players {list(intent.target_players)}",
        details,
    )
    return intent.actor, details


def _execute_turtle_tracks_search(
    sink: Any,
    intent: TurtleTracksSearchIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    found_ref: str | None = None
    shuffled = False

    if not intent.decline:
        if intent.card_ref:
            card = _card_by_object_id_or_ref(state, intent.card_ref)
            if (
                card is not None
                and _in_library(card)
                and _card_owner(card) == actor
                and _card_is_basic_land(sink, card)
            ):
                if _move_card_to_zone(
                    sink,
                    card,
                    "battlefield",
                    controller=actor,
                    tapped=False,
                ):
                    found_ref = str(getattr(card, "ref", intent.card_ref))
        if intent.shuffle:
            _shuffle_player_library(sink, actor)
            shuffled = True

    details = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "player": actor,
        "found_ref": found_ref,
        "decline": intent.decline,
        "shuffled": shuffled,
        "turn_sequence": intent.turn_sequence,
    }
    if intent.decline:
        summary = f"{TURTLE_TRACKS_NAME}: {actor} declined to search library"
    elif found_ref:
        summary = f"{TURTLE_TRACKS_NAME}: {actor} put basic land {found_ref} onto the battlefield and shuffled"
    else:
        summary = f"{TURTLE_TRACKS_NAME}: {actor} searched library (no basic land put onto battlefield) and shuffled"
    _log_event(sink, actor, TURTLE_TRACKS_SEARCH_EVENT, summary, details)
    return actor, details


def _execute_heartless_act_mode(
    sink: Any,
    intent: HeartlessActModeIntent,
) -> tuple[str, dict[str, Any]]:
    details = {
        "source_ref": intent.source_ref,
        "mode": intent.mode,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        HEARTLESS_ACT_MODE_EVENT,
        f"{HEARTLESS_ACT_NAME}: chose mode {intent.mode}",
        details,
    )
    return intent.actor, details


def _execute_heartless_act_destroy(
    sink: Any,
    intent: HeartlessActDestroyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    destroyed = False
    reason = ""

    if not intent.target_ref:
        reason = "no_target"
    else:
        card = _card_by_object_id_or_ref(state, intent.target_ref)
        if card is None or not _on_battlefield(card) or not _card_is_creature(sink, card):
            reason = "illegal_target_on_resolution"
        elif _total_counters(card) > 0:
            reason = "target_has_counters"
        elif _card_is_indestructible(sink, card):
            reason = "indestructible"
        else:
            card_owner = _card_owner(card)
            destroyed = _move_card_to_zone(
                sink,
                card,
                "graveyard",
                controller=card_owner,
                tapped=False,
            )
            reason = "destroyed" if destroyed else "move_failed"

    details = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "destroyed": destroyed,
        "reason": reason,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{HEARTLESS_ACT_NAME}: destroyed creature {intent.target_ref}"
        if destroyed
        else f"{HEARTLESS_ACT_NAME}: did not destroy {intent.target_ref} ({reason})"
    )
    _log_event(sink, actor, HEARTLESS_ACT_DESTROY_EVENT, summary, details)
    return actor, details


def _execute_heartless_act_remove(
    sink: Any,
    intent: HeartlessActRemoveCountersIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    removed: dict[str, int] = {}
    remaining: dict[str, int] = {}
    reason = ""

    if not intent.target_ref:
        reason = "no_target"
    else:
        card = _card_by_object_id_or_ref(state, intent.target_ref)
        if card is None or not _on_battlefield(card) or not _card_is_creature(sink, card):
            reason = "illegal_target_on_resolution"
        else:
            counters = getattr(card, "counters", None)
            if not isinstance(counters, dict):
                counters = {}
            available = _card_counters_dict(card)
            if intent.counters is not None:
                budget = HEARTLESS_ACT_MAX_REMOVE_COUNTERS
                for ctype, amount in intent.counters:
                    if budget <= 0:
                        break
                    have = available.get(ctype, 0)
                    take = min(int(amount), have, budget)
                    if take > 0:
                        new_val = have - take
                        if new_val > 0:
                            counters[ctype] = new_val
                        else:
                            counters.pop(ctype, None)
                        removed[ctype] = removed.get(ctype, 0) + take
                        budget -= take
            else:
                budget = HEARTLESS_ACT_MAX_REMOVE_COUNTERS
                for ctype in sorted(available.keys()):
                    if budget <= 0:
                        break
                    have = available[ctype]
                    take = min(have, budget)
                    if take > 0:
                        new_val = have - take
                        if new_val > 0:
                            counters[ctype] = new_val
                        else:
                            counters.pop(ctype, None)
                        removed[ctype] = take
                        budget -= take
            if hasattr(card, "counters"):
                card.counters = counters
            remaining = _card_counters_dict(card)
            reason = "removed" if removed else "no_counters_removed"

    details = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "removed": removed,
        "total_removed": sum(removed.values()),
        "remaining": remaining,
        "reason": reason,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        HEARTLESS_ACT_REMOVE_EVENT,
        f"{HEARTLESS_ACT_NAME}: removed {sum(removed.values())} counter(s) from {intent.target_ref}",
        details,
    )
    return actor, details


def execute_p2_b5_42_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TurtleTracksTargetsIntent):
        return _execute_turtle_tracks_targets(sink, intent)
    if isinstance(intent, TurtleTracksSearchIntent):
        return _execute_turtle_tracks_search(sink, intent)
    if isinstance(intent, HeartlessActModeIntent):
        return _execute_heartless_act_mode(sink, intent)
    if isinstance(intent, HeartlessActDestroyIntent):
        return _execute_heartless_act_destroy(sink, intent)
    if isinstance(intent, HeartlessActRemoveCountersIntent):
        return _execute_heartless_act_remove(sink, intent)
    raise TypeError(f"Unsupported p2_b5_42 intent type: {type(intent).__name__}")
