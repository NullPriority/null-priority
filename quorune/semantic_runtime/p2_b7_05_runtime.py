"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-305`` (``p2-b7-05``).

Cards covered:
1. Aether Gust (Instant)
   - ``Choose target spell or permanent that's red or green. Its owner puts it
     on their choice of the top or bottom of their library.``

2. Mastermind's Acquisition (Sorcery)
   - ``Choose one —
     • Search your library for a card, put it into your hand, then shuffle.
     • Put a card you own from outside the game into your hand.``
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

AETHER_GUST_NAME = "Aether Gust"
AETHER_GUST_TEMPLATE_ID = "p2-b7-05-aether-gust-v1"
AETHER_GUST_OP = "p2_b7_05_aether_gust"
AETHER_GUST_POSITION_OP = "p2_b7_05_aether_gust_position"
AETHER_GUST_HANDLER_ID = "choice.p2_b7_05.aether_gust.v1"
AETHER_GUST_POSITION_HANDLER_ID = "choice.p2_b7_05.aether_gust_position.v1"
AETHER_GUST_CAPABILITY = "spell.aether_gust.target_red_green_owner_top_or_bottom"
AETHER_GUST_EVENT = "p2.b7_05.aether_gust.resolved"
AETHER_GUST_STATS_KEY = "p2_b7_05_aether_gust_records"
AETHER_GUST_POSITIONS: tuple[str, ...] = ("top", "bottom")
_AETHER_GUST_COLORS: frozenset[str] = frozenset({"R", "G"})

MASTERMINDS_ACQUISITION_NAME = "Mastermind's Acquisition"
MASTERMINDS_ACQUISITION_TEMPLATE_ID = "p2-b7-05-masterminds-acquisition-v1"
MASTERMINDS_ACQUISITION_OP = "p2_b7_05_masterminds_acquisition"
MASTERMINDS_ACQUISITION_SEARCH_OP = "p2_b7_05_masterminds_acquisition_search"
MASTERMINDS_ACQUISITION_WISH_OP = "p2_b7_05_masterminds_acquisition_wish"
MASTERMINDS_ACQUISITION_HANDLER_ID = "choice.p2_b7_05.masterminds_acquisition.v1"
MASTERMINDS_ACQUISITION_SEARCH_HANDLER_ID = (
    "choice.p2_b7_05.masterminds_acquisition_search.v1"
)
MASTERMINDS_ACQUISITION_WISH_HANDLER_ID = (
    "choice.p2_b7_05.masterminds_acquisition_wish.v1"
)
MASTERMINDS_ACQUISITION_CAPABILITY = "spell.masterminds_acquisition.modal_tutor_or_wish"
MASTERMINDS_ACQUISITION_EVENT = "p2.b7_05.masterminds_acquisition.resolved"
MASTERMINDS_ACQUISITION_STATS_KEY = "p2_b7_05_masterminds_acquisition_records"
MASTERMINDS_ACQUISITION_MODES: tuple[str, ...] = (
    "search_library",
    "outside_the_game",
)

P2_B7_05_OPS: frozenset[str] = frozenset(
    {
        AETHER_GUST_OP,
        AETHER_GUST_POSITION_OP,
        MASTERMINDS_ACQUISITION_OP,
        MASTERMINDS_ACQUISITION_SEARCH_OP,
        MASTERMINDS_ACQUISITION_WISH_OP,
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


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id and hasattr(card_db, "by_oracle_id"):
        try:
            rec = card_db.by_oracle_id(oracle_id)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _normalize_color_set(raw: Any) -> frozenset[str]:
    if isinstance(raw, str):
        raw = [ch for ch in raw.upper() if ch in {"W", "U", "B", "R", "G"}]
    if not isinstance(raw, (list, tuple, set, frozenset)):
        return frozenset()
    out: set[str] = set()
    name_map = {
        "WHITE": "W",
        "BLUE": "U",
        "BLACK": "B",
        "RED": "R",
        "GREEN": "G",
    }
    for entry in raw:
        text = str(entry).strip().upper()
        if text in {"W", "U", "B", "R", "G"}:
            out.add(text)
        elif text in name_map:
            out.add(name_map[text])
    return frozenset(out)


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    if card is None:
        return frozenset()
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and "colors" in ann:
        return _normalize_color_set(ann.get("colors"))
    direct = getattr(card, "colors", None)
    if direct is not None:
        return _normalize_color_set(direct)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_colors = getattr(rec, "colors", None)
        if rec_colors is not None:
            return _normalize_color_set(rec_colors)
    return frozenset()


def _is_dungeon_record(record: Any) -> bool:
    if record is None:
        return False
    if getattr(record, "layout", None) == "dungeon":
        return True
    tl = getattr(record, "type_line", None)
    if isinstance(tl, str) and tl:
        for line in tl.split("//"):
            if "dungeon" in type_parts(line.partition("\u2014")[0])[0]:
                return True
    for face in getattr(record, "faces", None) or ():
        ftl = (face.get("type_line") or "") if isinstance(face, Mapping) else ""
        if ftl and "dungeon" in type_parts(ftl.partition("\u2014")[0])[0]:
            return True
    return False


def _is_legal_aether_gust_card(host_or_query: Any, card: Any, source_ref: str = "") -> bool:
    if card is None:
        return False
    if source_ref and str(getattr(card, "ref", "") or "") == source_ref:
        return False
    zone = str(getattr(card, "zone", "") or "")
    if zone == "battlefield":
        pass
    elif zone == "stack":
        kind = str(getattr(card, "object_kind", "card") or "card")
        if kind not in {"card", "spell_copy"}:
            return False
    else:
        return False
    return bool(_card_colors(host_or_query, card) & _AETHER_GUST_COLORS)


def _is_legal_outside_card(host_or_query: Any, card: Any, owner: str) -> bool:
    if card is None:
        return False
    if str(getattr(card, "zone", "") or "") != "outside":
        return False
    if str(getattr(card, "owner", "") or "") != owner:
        return False
    if getattr(card, "is_token", False):
        return False
    if not getattr(card, "is_card_object", True):
        return False
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        from ..zone_object_state import outside_entry_allowed

        if not outside_entry_allowed(rec) or _is_dungeon_record(rec):
            return False
    return True


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, list):
        entry = []
        stats[key] = entry
    return entry


def _ensure_zone_list(pstate: Any, zone: str) -> list[str]:
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        zones = {}
        setattr(pstate, "zones", zones)
    zlist = zones.get(zone)
    if not isinstance(zlist, list):
        zlist = list(zlist) if isinstance(zlist, (tuple, set)) else []
        zones[zone] = zlist
    return zlist


def _remove_from_stack(state: Any, card: Any) -> None:
    stack = getattr(state, "stack", None)
    if not isinstance(stack, list):
        return
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    stack[:] = [
        item
        for item in stack
        if str(getattr(item, "card_object_id", "") or "") != oid
        and str(getattr(item, "source_object_id", "") or "") != oid
        and str(getattr(item, "ref", "") or "") != ref
    ]


def _increment_zcc(card: Any) -> None:
    zcc = getattr(card, "zone_change_counter", None)
    if isinstance(zcc, int) and not isinstance(zcc, bool):
        card.zone_change_counter = zcc + 1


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
    if not isinstance(events, list):
        return
    from ..model import Event

    next_id = len(events) + 1
    events.append(
        Event(
            event_id=next_id,
            revision=int(getattr(state, "revision", 0) or 0),
            turn_sequence=_current_turn_sequence(state),
            active_player=str(getattr(state, "active_player", actor) or actor),
            phase=str(getattr(state, "phase", "main1") or "main1"),
            step=str(getattr(state, "step", "main1") or "main1"),
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
    )


def _shuffle_library(sink: Any, seat: str) -> bool:
    if hasattr(sink, "shuffle_library") and callable(sink.shuffle_library):
        try:
            sink.shuffle_library(seat)
            return True
        except Exception:
            pass
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    lib = _ensure_zone_list(pstate, "library")
    if len(lib) <= 1:
        return True
    rng = getattr(sink, "rng", None) or getattr(state, "rng", None)
    if isinstance(rng, random.Random):
        rng.shuffle(lib)
    else:
        random.Random(f"p2_b7_05:{seat}:{len(lib)}:{_current_turn_sequence(state)}").shuffle(lib)
    return True


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_aether_gust_targets(
    host_or_query: Any,
    source_ref: str = "",
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_legal_aether_gust_card(host_or_query, card, source_ref=source_ref)
    ]
    return tuple(sorted(set(refs)))


def legal_masterminds_library_cards(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and str(getattr(card, "zone", "") or "") == "library"
        and str(getattr(card, "owner", "") or "") == controller
    ]
    return tuple(sorted(set(refs)))


def legal_masterminds_outside_cards(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_legal_outside_card(host_or_query, card, controller)
    ]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AetherGustIntent:
    controller: str
    owner: str
    source_ref: str
    target_ref: str
    position: str
    capability: str = AETHER_GUST_CAPABILITY


@dataclass(frozen=True)
class MastermindsAcquisitionSearchIntent:
    controller: str
    source_ref: str
    chosen_ref: str | None
    shuffle: bool = True
    capability: str = MASTERMINDS_ACQUISITION_CAPABILITY


@dataclass(frozen=True)
class MastermindsAcquisitionWishIntent:
    controller: str
    source_ref: str
    chosen_ref: str | None
    capability: str = MASTERMINDS_ACQUISITION_CAPABILITY


P2_B7_05_INTENT_TYPES = (
    AetherGustIntent,
    MastermindsAcquisitionSearchIntent,
    MastermindsAcquisitionWishIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_aether_gust(
    sink: Any,
    intent: AetherGustIntent,
) -> tuple[str, dict[str, Any]]:
    if intent.position not in AETHER_GUST_POSITIONS:
        raise SemanticNodeError(
            f"Unsupported library position for {AETHER_GUST_NAME}: {intent.position!r}"
        )
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    card = _card_by_ref(sink, intent.target_ref)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "owner": intent.owner,
        "position": intent.position,
        "from_zone": None,
        "moved": False,
        "ceased_to_exist": False,
        "reason": "",
    }
    if not _is_legal_aether_gust_card(sink, card, source_ref=intent.source_ref):
        details["reason"] = "target_no_longer_legal"
    else:
        from_zone = str(getattr(card, "zone", "") or "")
        owner = str(getattr(card, "owner", "") or intent.owner)
        details["from_zone"] = from_zone
        details["owner"] = owner
        oid = str(getattr(card, "object_id", "") or "")

        if getattr(card, "is_token", False) or not getattr(card, "is_card_object", True):
            if from_zone == "stack":
                _remove_from_stack(state, card)
            owner_pstate = players.get(str(getattr(card, "controller", "") or owner))
            if owner_pstate is not None and from_zone in (getattr(owner_pstate, "zones", None) or {}):
                zlist = _ensure_zone_list(owner_pstate, from_zone)
                if oid in zlist:
                    zlist.remove(oid)
            card.zone = "outside"
            _increment_zcc(card)
            details["ceased_to_exist"] = True
            details["reason"] = "token_or_copy_ceased_to_exist"
        elif callable(getattr(sink, "active_seats", None)):
            from ..zone_transitions import ZoneTransitionOwner

            ZoneTransitionOwner(sink).move_card(
                oid,
                "library",
                controller=owner,
                position=intent.position,
            )
            details["moved"] = True
            details["reason"] = f"moved_to_library_{intent.position}"
        else:
            if from_zone == "stack":
                _remove_from_stack(state, card)
            prev_seat = str(getattr(card, "controller", "") or owner)
            prev_pstate = players.get(prev_seat)
            if prev_pstate is not None:
                src_list = _ensure_zone_list(prev_pstate, from_zone)
                if oid in src_list:
                    src_list.remove(oid)
            owner_pstate = players.get(owner)
            if owner_pstate is not None:
                lib = _ensure_zone_list(owner_pstate, "library")
                if oid in lib:
                    lib.remove(oid)
                if intent.position == "top":
                    lib.append(oid)
                else:
                    lib.insert(0, oid)
            card.zone = "library"
            card.controller = owner
            _increment_zcc(card)
            details["moved"] = True
            details["reason"] = f"moved_to_library_{intent.position}"

    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, AETHER_GUST_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        AETHER_GUST_EVENT,
        f"{AETHER_GUST_NAME}: {details['reason']} ({intent.target_ref})",
        details,
    )
    return intent.controller, details


def _execute_masterminds_search(
    sink: Any,
    intent: MastermindsAcquisitionSearchIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "mode": "search_library",
        "chosen_ref": intent.chosen_ref,
        "moved": False,
        "shuffled": False,
        "reason": "",
    }
    if intent.chosen_ref:
        card = _card_by_ref(sink, intent.chosen_ref)
        if (
            card is not None
            and str(getattr(card, "zone", "") or "") == "library"
            and str(getattr(card, "owner", "") or "") == intent.controller
        ):
            oid = str(getattr(card, "object_id", "") or "")
            if callable(getattr(sink, "active_seats", None)):
                from ..zone_transitions import ZoneTransitionOwner

                ZoneTransitionOwner(sink).move_card(
                    oid,
                    "hand",
                    controller=intent.controller,
                )
            else:
                pstate = players.get(intent.controller)
                if pstate is not None:
                    lib = _ensure_zone_list(pstate, "library")
                    if oid in lib:
                        lib.remove(oid)
                    hand = _ensure_zone_list(pstate, "hand")
                    if oid not in hand:
                        hand.append(oid)
                card.zone = "hand"
                card.controller = intent.controller
                _increment_zcc(card)
            details["moved"] = True
            details["reason"] = "searched_library_to_hand"
        else:
            details["reason"] = "chosen_card_no_longer_in_library"
    else:
        details["reason"] = "failed_to_find"

    if intent.shuffle:
        details["shuffled"] = _shuffle_library(sink, intent.controller)

    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, MASTERMINDS_ACQUISITION_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        MASTERMINDS_ACQUISITION_EVENT,
        f"{MASTERMINDS_ACQUISITION_NAME}: mode=search_library, {details['reason']}",
        details,
    )
    return intent.controller, details


def _execute_masterminds_wish(
    sink: Any,
    intent: MastermindsAcquisitionWishIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "mode": "outside_the_game",
        "chosen_ref": intent.chosen_ref,
        "moved": False,
        "reason": "",
    }
    if not intent.chosen_ref:
        details["reason"] = "no_card_chosen_from_outside_the_game"
    else:
        card = _card_by_ref(sink, intent.chosen_ref)
        if not _is_legal_outside_card(sink, card, intent.controller):
            details["reason"] = "chosen_card_not_legal_outside_the_game"
        else:
            oid = str(getattr(card, "object_id", "") or "")
            pstate = players.get(intent.controller)
            if pstate is not None:
                outside = _ensure_zone_list(pstate, "outside")
                if oid in outside:
                    outside.remove(oid)
                hand = _ensure_zone_list(pstate, "hand")
                if oid not in hand:
                    hand.append(oid)
            card.zone = "hand"
            card.controller = intent.controller
            _increment_zcc(card)
            details["moved"] = True
            details["reason"] = "put_outside_card_into_hand"

    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, MASTERMINDS_ACQUISITION_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        MASTERMINDS_ACQUISITION_EVENT,
        f"{MASTERMINDS_ACQUISITION_NAME}: mode=outside_the_game, {details['reason']}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_05_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, AetherGustIntent):
        return _execute_aether_gust(sink, intent)
    if isinstance(intent, MastermindsAcquisitionSearchIntent):
        return _execute_masterminds_search(sink, intent)
    if isinstance(intent, MastermindsAcquisitionWishIntent):
        return _execute_masterminds_wish(sink, intent)
    raise TypeError(f"Unsupported p2_b7_05 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_05_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_05_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
