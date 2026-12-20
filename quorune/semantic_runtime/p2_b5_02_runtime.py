"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-182`` (``p2-b5-02``).

Cards covered:
1. Whirlpool Whelm (``7f527852-bf7d-43a3-be0b-784c73ed88aa``)
   - ``Clash with an opponent, then return target creature to its owner's
     hand. If you win, you may put that creature on top of its owner's
     library instead.``

2. All Hallow's Eve (``ebed900f-6de3-4ae7-9795-fae34882298d``)
   - ``Exile All Hallow's Eve with two scream counters on it.``
   - ``At the beginning of your upkeep, if this card is exiled with a scream
     counter on it, remove a scream counter from it. If there are no more
     scream counters on it, put it into your graveyard and each player returns
     all creature cards from their graveyard to the battlefield.``
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

WHIRLPOOL_WHELM_ORACLE_ID = "7f527852-bf7d-43a3-be0b-784c73ed88aa"
WHIRLPOOL_WHELM_NAME = "Whirlpool Whelm"
WHIRLPOOL_WHELM_CAPABILITY = "spell.whirlpool_whelm.clash_bounce_or_top"
WHIRLPOOL_WHELM_TEMPLATE_ID = "p2-b5-02-whirlpool-whelm-v1"
WHIRLPOOL_WHELM_OP = "p2_b5_02_whirlpool_whelm"
WHIRLPOOL_WHELM_HANDLER_ID = "choice.p2_b5_02.whirlpool_whelm.v1"
WHIRLPOOL_WHELM_EVENT = "p2.b5_02.whirlpool_whelm.clashed"

WHIRLPOOL_WHELM_DEST_OP = "p2_b5_02_whirlpool_whelm_destination"
WHIRLPOOL_WHELM_DEST_HANDLER_ID = "choice.p2_b5_02.whirlpool_whelm_destination.v1"
WHIRLPOOL_WHELM_DEST_EVENT = "p2.b5_02.whirlpool_whelm.returned"

ALL_HALLOWS_EVE_ORACLE_ID = "ebed900f-6de3-4ae7-9795-fae34882298d"
ALL_HALLOWS_EVE_NAME = "All Hallow's Eve"
ALL_HALLOWS_EVE_EXILE_CAPABILITY = "spell.all_hallows_eve.exile_with_scream_counters"
ALL_HALLOWS_EVE_UPKEEP_CAPABILITY = "trigger.upkeep.all_hallows_eve_scream_mass_reanimate"
ALL_HALLOWS_EVE_EXILE_TEMPLATE_ID = "p2-b5-02-all-hallows-eve-exile-v1"
ALL_HALLOWS_EVE_UPKEEP_TEMPLATE_ID = "p2-b5-02-all-hallows-eve-upkeep-v1"
ALL_HALLOWS_EVE_EXILE_OP = "p2_b5_02_all_hallows_eve_exile"
ALL_HALLOWS_EVE_UPKEEP_OP = "p2_b5_02_all_hallows_eve_upkeep"
ALL_HALLOWS_EVE_EXILE_HANDLER_ID = "choice.p2_b5_02.all_hallows_eve_exile.v1"
ALL_HALLOWS_EVE_UPKEEP_HANDLER_ID = "choice.p2_b5_02.all_hallows_eve_upkeep.v1"
ALL_HALLOWS_EVE_EXILED_EVENT = "p2.b5_02.all_hallows_eve.exiled"
ALL_HALLOWS_EVE_COUNTER_EVENT = "p2.b5_02.all_hallows_eve.counter_removed"
ALL_HALLOWS_EVE_REANIMATE_EVENT = "p2.b5_02.all_hallows_eve.mass_reanimate"
ALL_HALLOWS_EVE_ANNOTATION = "p2_b5_02_all_hallows_eve_rider"
ALL_HALLOWS_EVE_STATS_KEY = "p2_b5_02_all_hallows_eve_riders"
SCREAM_COUNTER_KEY = "scream"
INITIAL_SCREAM_COUNTERS = 2

P2_B5_02_ORACLE_IDS: dict[str, str] = {
    WHIRLPOOL_WHELM_NAME: WHIRLPOOL_WHELM_ORACLE_ID,
    ALL_HALLOWS_EVE_NAME: ALL_HALLOWS_EVE_ORACLE_ID,
}

P2_B5_02_OPS: frozenset[str] = frozenset(
    {
        WHIRLPOOL_WHELM_OP,
        WHIRLPOOL_WHELM_DEST_OP,
        ALL_HALLOWS_EVE_EXILE_OP,
        ALL_HALLOWS_EVE_UPKEEP_OP,
    }
)

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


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


def _in_graveyard(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "graveyard"


def _in_exile(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "exile"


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


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _mana_value_from_cost(mana_cost: str) -> int:
    total = 0
    for sym in _MANA_SYMBOL_RE.findall(mana_cost or ""):
        token = sym.strip().upper()
        if not token or token in ("X", "Y", "Z"):
            continue
        if token.isdigit():
            total += int(token)
        elif "/" in token:
            parts = token.split("/")
            nums = [int(p) for p in parts if p.isdigit()]
            total += max(nums) if nums else 1
        else:
            total += 1
    return total


def _card_mana_value(host_or_query: Any, card: Any) -> int:
    for attr in ("mana_value", "cmc"):
        raw = getattr(card, attr, None)
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            return int(raw)
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        for key in ("mana_value", "cmc"):
            raw = annotations.get(key)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                return int(raw)
        cost = annotations.get("mana_cost")
        if isinstance(cost, str) and cost:
            return _mana_value_from_cost(cost)
    cost = getattr(card, "mana_cost", None)
    if isinstance(cost, str) and cost:
        return _mana_value_from_cost(cost)
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            raw = getattr(rec, attr, None)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                return int(raw)
        rec_cost = getattr(rec, "mana_cost", None)
        if isinstance(rec_cost, str) and rec_cost:
            return _mana_value_from_cost(rec_cost)
    return 0


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        return anns
    anns = []
    setattr(state, "annotations", anns)
    return anns


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    existing = stats.get(key)
    if isinstance(existing, list):
        return existing
    created: list[dict[str, Any]] = []
    stats[key] = created
    return created


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    new_counters: dict[str, int] = {}
    if isinstance(counters, Mapping):
        for k, v in counters.items():
            new_counters[str(k)] = int(v)
    setattr(card, "counters", new_counters)
    return new_counters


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
                phase=str(getattr(state, "phase", "") or "main"),
                step=str(getattr(state, "step", "") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _remove_from_zone_list(zone_list: list[Any], card: Any) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    zone_list[:] = [x for x in zone_list if x != oid and x != ref]


def _move_card_zone_fallback(
    state: Any,
    card: Any,
    destination: str,
    *,
    owner_seat: str | None = None,
    controller: str | None = None,
    to_top: bool = False,
) -> bool:
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_owner = _card_owner(card)
    old_ctrl = _card_controller(card)
    for seat_key in (old_owner, old_ctrl):
        pstate = players.get(seat_key)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict) and old_zone in zones and isinstance(zones[old_zone], list):
            _remove_from_zone_list(zones[old_zone], card)

    dst_seat = owner_seat or old_owner
    if destination == "battlefield" and controller:
        dst_seat = controller
    dst_pstate = players.get(dst_seat) or players.get(old_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.get(destination)
            if isinstance(dst_list, list):
                _remove_from_zone_list(dst_list, card)
                if to_top:
                    dst_list.insert(0, oid)
                else:
                    dst_list.append(oid)
    card.zone = destination
    if destination == "battlefield":
        card.controller = controller or old_owner
        card.tapped = False
    return True


def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
    to_top: bool = False,
) -> bool:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    if destination == "library" and to_top:
        return _move_card_zone_fallback(
            state, card, "library", owner_seat=_card_owner(card), to_top=True
        )
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        if destination == "exile":
            owner.move_card(oid, "exile", exiling_controller=exiling_controller)
        elif destination == "battlefield":
            owner.move_card(oid, "battlefield", controller=controller or _card_owner(card))
        else:
            owner.move_card(oid, destination)
        return True
    except Exception:
        pass
    return _move_card_zone_fallback(
        state,
        card,
        destination,
        owner_seat=_card_owner(card),
        controller=controller,
        to_top=to_top,
    )


def _top_library_card(state: Any, seat: str) -> Any | None:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, Mapping):
        return None
    lib = zones.get("library")
    if not isinstance(lib, list) or not lib:
        return None
    top_id = str(lib[0])
    return _card_by_object_id_or_ref(state, top_id)


def _place_library_card(state: Any, seat: str, card: Any, placement: str) -> str:
    """Place the revealed top card on either the top or bottom of ``seat``'s library."""
    normalized = "bottom" if str(placement).lower() == "bottom" else "top"
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return normalized
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return normalized
    lib = zones.get("library")
    if not isinstance(lib, list) or not lib:
        return normalized
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    idx = -1
    for i, entry in enumerate(lib):
        if entry == oid or entry == ref:
            idx = i
            break
    if idx >= 0:
        item = lib.pop(idx)
        if normalized == "bottom":
            lib.append(item)
        else:
            lib.insert(0, item)
    return normalized


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_creatures_for_whirlpool_whelm(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_opponents_for_clash(host_or_query: Any, actor: str) -> tuple[str, ...]:
    """Return opponent seats in APNAP order relative to ``actor``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    ordered = apnap_order(turn_order, actor) if turn_order else tuple(players.keys())
    opponents: list[str] = []
    for seat in ordered:
        if seat == actor:
            continue
        pstate = players.get(seat)
        if pstate is None:
            continue
        if getattr(pstate, "in_game", True):
            opponents.append(str(seat))
    return tuple(opponents)


def legal_graveyard_creatures_for_owner(
    host_or_query: Any,
    owner_seat: str,
) -> tuple[Any, ...]:
    """Return creature card objects in ``owner_seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    result: list[Any] = []
    for card in cards.values():
        if not _in_graveyard(card):
            continue
        if _card_owner(card) != owner_seat:
            continue
        if _is_creature_card(host_or_query, card):
            result.append(card)
    return tuple(result)


def all_hallows_eve_intervening_if(host_or_query: Any, source_ref_or_oid: str) -> bool:
    """CR 603.4: True iff All Hallow's Eve is in exile with at least 1 scream counter."""
    card = _card_by_object_id_or_ref(host_or_query, source_ref_or_oid)
    if card is None or not _in_exile(card):
        return False
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return False
    return int(counters.get(SCREAM_COUNTER_KEY, 0) or 0) >= 1


def find_active_all_hallows_eve_riders(
    host_or_query: Any,
    upkeep_seat: str,
) -> tuple[dict[str, Any], ...]:
    """Find active exiled All Hallow's Eve riders whose owner matches ``upkeep_seat``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    matches: list[dict[str, Any]] = []
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(ALL_HALLOWS_EVE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, Mapping):
                continue
            if not entry.get("active", False):
                continue
            if str(entry.get("owner") or "") != upkeep_seat:
                continue
            card_id = str(entry.get("object_id") or entry.get("card_ref") or "")
            if card_id and all_hallows_eve_intervening_if(state, card_id):
                matches.append(dict(entry))
    return tuple(matches)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WhirlpoolWhelmIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    opponent_seat: str | None
    actor_placement: str
    opponent_placement: str
    put_on_top: bool | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class WhirlpoolWhelmDestinationIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    put_on_top: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class AllHallowsEveExileIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class AllHallowsEveUpkeepIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    turn_sequence: int


P2_B5_02_INTENT_TYPES = (
    WhirlpoolWhelmIntent,
    WhirlpoolWhelmDestinationIntent,
    AllHallowsEveExileIntent,
    AllHallowsEveUpkeepIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_02_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_02_OPS:
        return None
    if raw_effect.get("p2_b5_02_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_02_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller

    source_oid = str(
        bound.get("_source_object_id")
        or getattr(item, "source_object_id", "")
        or getattr(item, "card_object_id", "")
        or ""
    )
    source_ref = str(bound.get("_source_ref") or "")
    if source_oid and not source_ref:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    if source_ref:
        bound["_source_ref"] = source_ref
    if source_oid:
        bound["_source_object_id"] = source_oid

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == WHIRLPOOL_WHELM_OP:
            for key in (
                "target_ref",
                "opponent_seat",
                "actor_placement",
                "opponent_placement",
                "put_on_top",
            ):
                if key not in bound and key in item_ctx and item_ctx[key] is not None:
                    bound[key] = item_ctx[key]
        elif op == WHIRLPOOL_WHELM_DEST_OP:
            for key in ("target_ref", "put_on_top"):
                if key not in bound and key in item_ctx and item_ctx[key] is not None:
                    bound[key] = item_ctx[key]

    targets = getattr(item, "targets", None)
    if targets and op in (WHIRLPOOL_WHELM_OP, WHIRLPOOL_WHELM_DEST_OP):
        first_target = targets[0]
        if "target_ref" not in bound and isinstance(first_target, str):
            bound["target_ref"] = first_target

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_whirlpool_whelm(
    sink: Any,
    intent: WhirlpoolWhelmIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor

    opponents = legal_opponents_for_clash(state, actor)
    opponent = intent.opponent_seat or (opponents[0] if opponents else None)

    actor_card = _top_library_card(state, actor)
    opponent_card = _top_library_card(state, opponent) if opponent else None

    actor_mv: int | None = _card_mana_value(sink, actor_card) if actor_card is not None else None
    opponent_mv: int | None = (
        _card_mana_value(sink, opponent_card) if opponent_card is not None else None
    )

    actor_placed = (
        _place_library_card(state, actor, actor_card, intent.actor_placement)
        if actor_card is not None
        else None
    )
    opponent_placed = (
        _place_library_card(state, opponent, opponent_card, intent.opponent_placement)
        if (opponent is not None and opponent_card is not None)
        else None
    )

    # CR 701.29d: A player wins if their revealed card has a higher mana value
    # than the opponent's revealed card (or if the opponent had no card to reveal
    # while the actor did reveal one).
    if actor_mv is None:
        actor_won = False
    elif opponent_mv is None:
        actor_won = True
    else:
        actor_won = actor_mv > opponent_mv

    target_ref = intent.target_ref
    moved = False
    destination: str | None = None
    reason: str | None = None

    if not target_ref:
        reason = "no_legal_creature_target"
    else:
        target = _card_by_ref(sink, target_ref)
        if target is None or not _on_battlefield(target) or not _is_creature_card(sink, target):
            reason = "illegal_or_missing_target"
        elif actor_won and intent.put_on_top is None:
            # Deferred to WhirlpoolWhelmDestinationChoiceHandler if caller chains it;
            # default safe behavior when executed directly without chaining is hand.
            destination = "hand"
            moved = _move_card_to_zone(sink, target, "hand")
            reason = "clash_won_default_hand"
        elif actor_won and intent.put_on_top is True:
            destination = "library_top"
            moved = _move_card_to_zone(sink, target, "library", to_top=True)
        else:
            destination = "hand"
            moved = _move_card_to_zone(sink, target, "hand")

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "opponent_seat": opponent,
        "actor_revealed_ref": str(getattr(actor_card, "ref", "")) if actor_card is not None else None,
        "actor_revealed_mv": actor_mv,
        "actor_placement": actor_placed,
        "opponent_revealed_ref": (
            str(getattr(opponent_card, "ref", "")) if opponent_card is not None else None
        ),
        "opponent_revealed_mv": opponent_mv,
        "opponent_placement": opponent_placed,
        "actor_won": actor_won,
        "target_ref": target_ref,
        "destination": destination,
        "moved": moved,
        "turn_sequence": intent.turn_sequence,
    }
    if reason is not None:
        details["reason"] = reason

    _log_event(
        sink,
        actor,
        WHIRLPOOL_WHELM_EVENT,
        (
            f"{WHIRLPOOL_WHELM_NAME}: clashed with {opponent} "
            f"({actor_mv} vs {opponent_mv}, won={actor_won}); "
            f"target {target_ref} -> {destination}"
        ),
        details,
    )
    return actor, details


def _execute_whirlpool_whelm_destination(
    sink: Any,
    intent: WhirlpoolWhelmDestinationIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    target_ref = intent.target_ref
    if not target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "destination": None,
            "moved": False,
            "reason": "no_legal_creature_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_ref(sink, target_ref)
    if target is None or not _on_battlefield(target) or not _is_creature_card(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "destination": None,
            "moved": False,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    if intent.put_on_top:
        destination = "library_top"
        moved = _move_card_to_zone(sink, target, "library", to_top=True)
    else:
        destination = "hand"
        moved = _move_card_to_zone(sink, target, "hand")

    details = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "put_on_top": intent.put_on_top,
        "destination": destination,
        "moved": moved,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        WHIRLPOOL_WHELM_DEST_EVENT,
        f"{WHIRLPOOL_WHELM_NAME}: moved {target_ref} to {destination}",
        details,
    )
    return actor, details


def _execute_all_hallows_eve_exile(
    sink: Any,
    intent: AllHallowsEveExileIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    card = None
    if intent.source_object_id:
        card = _card_by_object_id_or_ref(state, intent.source_object_id)
    if card is None and intent.source_ref:
        card = _card_by_ref(state, intent.source_ref)

    if card is None:
        details = {
            "source_ref": intent.source_ref,
            "exiled": False,
            "reason": "source_card_not_found",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    owner_seat = _card_owner(card) or actor
    moved = _move_card_to_zone(
        sink, card, "exile", exiling_controller=actor
    )
    counters = _ensure_counters_dict(card)
    counters[SCREAM_COUNTER_KEY] = INITIAL_SCREAM_COUNTERS

    new_oid = str(getattr(card, "object_id", "") or "")
    card_ref = str(getattr(card, "ref", "") or intent.source_ref)
    rider = {
        "kind": ALL_HALLOWS_EVE_ANNOTATION,
        "source_ref": card_ref,
        "card_ref": card_ref,
        "object_id": new_oid,
        "owner": owner_seat,
        "controller": actor,
        "scream_counters": INITIAL_SCREAM_COUNTERS,
        "active": True,
        "turn_sequence": intent.turn_sequence,
    }
    players = getattr(state, "players", None) or {}
    pstate = players.get(owner_seat) or players.get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, ALL_HALLOWS_EVE_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "exiled": moved,
    }
    _log_event(
        sink,
        actor,
        ALL_HALLOWS_EVE_EXILED_EVENT,
        f"{ALL_HALLOWS_EVE_NAME}: exiled with {INITIAL_SCREAM_COUNTERS} scream counters",
        details,
    )
    return actor, details


def _update_all_hallows_eve_rider(
    state: Any,
    card: Any,
    scream_counters: int,
    active: bool,
) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(ALL_HALLOWS_EVE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, dict):
                continue
            if (oid and entry.get("object_id") == oid) or (ref and entry.get("card_ref") == ref):
                entry["scream_counters"] = scream_counters
                entry["active"] = active


def _execute_all_hallows_eve_upkeep(
    sink: Any,
    intent: AllHallowsEveUpkeepIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    card = None
    if intent.source_object_id:
        card = _card_by_object_id_or_ref(state, intent.source_object_id)
    if card is None and intent.source_ref:
        card = _card_by_ref(state, intent.source_ref)

    if card is None or not _in_exile(card):
        details = {
            "source_ref": intent.source_ref,
            "triggered": False,
            "reason": "intervening_if_not_exiled",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    counters = _ensure_counters_dict(card)
    before = int(counters.get(SCREAM_COUNTER_KEY, 0) or 0)
    if before < 1:
        details = {
            "source_ref": intent.source_ref,
            "triggered": False,
            "scream_counters": before,
            "reason": "intervening_if_no_scream_counters",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    after = before - 1
    if after > 0:
        counters[SCREAM_COUNTER_KEY] = after
        _update_all_hallows_eve_rider(state, card, after, active=True)
        details = {
            "source_ref": str(getattr(card, "ref", "") or intent.source_ref),
            "object_id": str(getattr(card, "object_id", "") or ""),
            "scream_counters_before": before,
            "scream_counters_after": after,
            "reanimated": False,
            "returned_refs": [],
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            ALL_HALLOWS_EVE_COUNTER_EVENT,
            f"{ALL_HALLOWS_EVE_NAME}: removed a scream counter ({before} -> {after})",
            details,
        )
        return actor, details

    # Last scream counter removed: put into owner's graveyard and return all
    # creature cards from each player's graveyard to the battlefield.
    counters[SCREAM_COUNTER_KEY] = 0
    _update_all_hallows_eve_rider(state, card, 0, active=False)
    _move_card_to_zone(sink, card, "graveyard")

    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    active_seat = str(
        getattr(state, "active_player", "")
        or getattr(state, "active_seat", "")
        or actor
    )
    seat_order = apnap_order(turn_order, active_seat) if turn_order else tuple(players.keys())

    to_return: list[tuple[Any, str]] = []
    for seat in seat_order:
        for gy_card in legal_graveyard_creatures_for_owner(state, seat):
            to_return.append((gy_card, seat))

    returned_refs: list[str] = []
    if to_return:
        used_simul = False
        try:
            from ..zone_transitions import ZoneTransitionOwner

            zto = ZoneTransitionOwner(sink)
            oids = tuple(str(getattr(c, "object_id", "")) for c, _ in to_return)
            dest_ctrls = {str(getattr(c, "object_id", "")): seat for c, seat in to_return}
            zto.move_cards_simultaneously(
                oids, "battlefield", destination_controllers=dest_ctrls
            )
            used_simul = True
        except Exception:
            used_simul = False
        if not used_simul:
            for gy_card, seat in to_return:
                _move_card_zone_fallback(
                    state, gy_card, "battlefield", controller=seat
                )
        returned_refs = [str(getattr(c, "ref", "")) for c, _ in to_return]

    details = {
        "source_ref": str(getattr(card, "ref", "") or intent.source_ref),
        "object_id": str(getattr(card, "object_id", "") or ""),
        "scream_counters_before": before,
        "scream_counters_after": 0,
        "moved_to_graveyard": True,
        "reanimated": True,
        "returned_count": len(returned_refs),
        "returned_refs": returned_refs,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        ALL_HALLOWS_EVE_REANIMATE_EVENT,
        (
            f"{ALL_HALLOWS_EVE_NAME}: last scream counter removed; put into graveyard "
            f"and returned {len(returned_refs)} creature card(s) to the battlefield"
        ),
        details,
    )
    return actor, details


def execute_p2_b5_02_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, WhirlpoolWhelmIntent):
        return _execute_whirlpool_whelm(sink, intent)
    if isinstance(intent, WhirlpoolWhelmDestinationIntent):
        return _execute_whirlpool_whelm_destination(sink, intent)
    if isinstance(intent, AllHallowsEveExileIntent):
        return _execute_all_hallows_eve_exile(sink, intent)
    if isinstance(intent, AllHallowsEveUpkeepIntent):
        return _execute_all_hallows_eve_upkeep(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_02 intent: {type(intent).__name__}")
