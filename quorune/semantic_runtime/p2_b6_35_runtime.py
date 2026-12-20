"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-275`` (``p2-b6-35``).

Cards covered:
1. Unseal the Necropolis (Instant)
   - ``Each player mills three cards. Then you return up to two creature cards
     from your graveyard to your hand.``

2. Elrond, Master of Healing (Legendary Creature — Elf Noble)
   - ``Whenever you scry, put a +1/+1 counter on each of up to X target
     creatures, where X is the number of cards looked at while scrying this
     way.``
   - ``Whenever a creature you control with a +1/+1 counter on it becomes the
     target of a spell or ability an opponent controls, you may draw a card.``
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

UNSEAL_THE_NECROPOLIS_NAME = "Unseal the Necropolis"
UNSEAL_THE_NECROPOLIS_TEMPLATE_ID = "p2-b6-35-unseal-the-necropolis-v1"
UNSEAL_THE_NECROPOLIS_OP = "p2_b6_35_unseal_the_necropolis"
UNSEAL_THE_NECROPOLIS_RETURN_OP = "p2_b6_35_unseal_the_necropolis_return"
UNSEAL_THE_NECROPOLIS_HANDLER_ID = "choice.p2_b6_35.unseal_the_necropolis.v1"
UNSEAL_THE_NECROPOLIS_RETURN_HANDLER_ID = (
    "choice.p2_b6_35.unseal_the_necropolis_return.v1"
)
UNSEAL_THE_NECROPOLIS_CAPABILITY = (
    "spell.unseal_the_necropolis.each_player_mills_three_return_up_to_two_creatures"
)
UNSEAL_THE_NECROPOLIS_MILL_EVENT = "p2.b6_35.unseal_the_necropolis.milled"
UNSEAL_THE_NECROPOLIS_EVENT = "p2.b6_35.unseal_the_necropolis.resolved"
UNSEAL_THE_NECROPOLIS_STATS_KEY = "p2_b6_35_unseal_the_necropolis_records"
UNSEAL_MILL_COUNT = 3
UNSEAL_MAX_RETURN = 2

ELROND_NAME = "Elrond, Master of Healing"
ELROND_SCRY_TEMPLATE_ID = "p2-b6-35-elrond-scry-counters-v1"
ELROND_TARGET_TEMPLATE_ID = "p2-b6-35-elrond-target-draw-v1"
ELROND_SCRY_OP = "p2_b6_35_elrond_scry_counters"
ELROND_TARGET_OP = "p2_b6_35_elrond_target_draw"
ELROND_SCRY_HANDLER_ID = "choice.p2_b6_35.elrond_scry_counters.v1"
ELROND_TARGET_HANDLER_ID = "choice.p2_b6_35.elrond_target_draw.v1"
ELROND_SCRY_CAPABILITY = (
    "triggered.elrond_master_of_healing.scry_put_plus_one_counters"
)
ELROND_TARGET_CAPABILITY = (
    "triggered.elrond_master_of_healing.targeted_with_counter_may_draw"
)
ELROND_SCRY_EVENT = "p2.b6_35.elrond_master_of_healing.scry_counters"
ELROND_TARGET_EVENT = "p2.b6_35.elrond_master_of_healing.target_draw"
ELROND_STATS_KEY = "p2_b6_35_elrond_records"

P2_B6_35_OPS: frozenset[str] = frozenset(
    {
        UNSEAL_THE_NECROPOLIS_OP,
        UNSEAL_THE_NECROPOLIS_RETURN_OP,
        ELROND_SCRY_OP,
        ELROND_TARGET_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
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


def _active_seat(host_or_query: Any) -> str:
    state = _resolve_state(host_or_query)
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    current_turn = getattr(state, "current_turn", None)
    seat = getattr(current_turn, "active_player", None)
    if isinstance(seat, str) and seat in turn_order:
        return seat
    return turn_order[0] if turn_order else ""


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


def _card_type_line(host_or_query: Any, card: Any) -> str:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl.strip():
            return rec_tl
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _is_phased_out(card: Any) -> bool:
    if bool(getattr(card, "phased_out", False)):
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and bool(annotations.get("phased_out")):
        return True
    return False


def _remove_from_all_zones(state: Any, oid: str) -> None:
    players = getattr(state, "players", {}) or {}
    for pstate in players.values():
        zones = getattr(pstate, "zones", None) or {}
        for zone_list in zones.values():
            while oid in zone_list:
                zone_list.remove(oid)


def _move_card_to_zone(
    host_or_sink: Any,
    card: Any,
    destination_zone: str,
    destination_player: str,
) -> None:
    state = _resolve_state(host_or_sink)
    oid = card.object_id
    _remove_from_all_zones(state, oid)
    card.zone = destination_zone
    card.controller = destination_player
    if destination_zone in ("hand", "graveyard", "library", "exile"):
        card.marked_damage = 0
        if hasattr(card, "tapped"):
            card.tapped = False
    players = getattr(state, "players", {}) or {}
    pstate = players.get(destination_player)
    if pstate is not None:
        pstate.zones.setdefault(destination_zone, []).append(oid)


def _append_player_stat(state: Any, seat: str, key: str, entry: dict[str, Any]) -> None:
    players = getattr(state, "players", {}) or {}
    pstate = players.get(seat)
    if pstate is None:
        return
    stats = getattr(pstate, "stats", None)
    if isinstance(stats, dict):
        bucket = stats.setdefault(key, [])
        if isinstance(bucket, list):
            bucket.append(entry)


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


def _nonneg_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return max(0, value)
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(0, parsed)


def _extract_scry_count(effect: Mapping[str, Any], item: Any = None) -> int:
    for key in ("scry_count", "cards_looked_at", "looked_at", "x", "amount"):
        if key in effect and effect[key] is not None:
            return _nonneg_int(effect[key], 0)
    if item is not None:
        ctx = getattr(item, "context", None)
        if isinstance(ctx, Mapping):
            for key in ("scry_count", "cards_looked_at", "looked_at", "x"):
                if key in ctx and ctx[key] is not None:
                    return _nonneg_int(ctx[key], 0)
    return 0


def _plus_one_counter_count(card: Any) -> int:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return 0
    val = counters.get("+1/+1", 0)
    return _nonneg_int(val, 0)


# ---------------------------------------------------------------------------
# Legal query helpers
# ---------------------------------------------------------------------------

def legal_graveyard_creature_cards(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "graveyard":
            continue
        owner = getattr(card, "owner", None) or getattr(card, "controller", None)
        if owner != controller:
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ref = getattr(card, "ref", None)
        if isinstance(ref, str) and ref and ref not in refs:
            refs.append(ref)
    return tuple(sorted(refs))


def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if _is_phased_out(card):
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ref = getattr(card, "ref", None)
        if isinstance(ref, str) and ref and ref not in refs:
            refs.append(ref)
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class UnsealTheNecropolisMillIntent:
    source_ref: str
    controller: str
    mill_count: int = UNSEAL_MILL_COUNT
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class UnsealTheNecropolisReturnIntent:
    source_ref: str
    controller: str
    return_refs: tuple[str, ...] = ()
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class ElrondScryCountersIntent:
    source_ref: str
    controller: str
    scry_count: int = 0
    target_refs: tuple[str, ...] = ()
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class ElrondTargetDrawIntent:
    source_ref: str
    controller: str
    target_ref: str = ""
    targeting_controller: str = ""
    draw: bool = False
    turn_sequence: int = 0


P2_B6_35_INTENT_TYPES: tuple[type, ...] = (
    UnsealTheNecropolisMillIntent,
    UnsealTheNecropolisReturnIntent,
    ElrondScryCountersIntent,
    ElrondTargetDrawIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_unseal_mill(
    sink: Any,
    intent: UnsealTheNecropolisMillIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", {}) or {}
    cards = getattr(state, "cards", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    order = apnap_order(turn_order, _active_seat(sink)) if turn_order else ()

    milled_by_player: dict[str, list[str]] = {}
    mill_count = max(0, int(intent.mill_count))

    for seat in order:
        pstate = players.get(seat)
        if pstate is None or not getattr(pstate, "in_game", True):
            continue
        library = pstate.zones.setdefault("library", [])
        milled_refs: list[str] = []
        for _ in range(mill_count):
            if not library:
                break
            top_oid = library[-1]
            card = cards.get(top_oid)
            if card is None:
                library.pop()
                continue
            owner = getattr(card, "owner", None) or seat
            _move_card_to_zone(sink, card, "graveyard", owner)
            ref = getattr(card, "ref", None)
            if isinstance(ref, str) and ref:
                milled_refs.append(ref)
        milled_by_player[seat] = milled_refs

    details = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "mill_count": mill_count,
        "milled_by_player": milled_by_player,
        "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
    }
    _log_event(
        sink,
        intent.controller,
        UNSEAL_THE_NECROPOLIS_MILL_EVENT,
        f"{UNSEAL_THE_NECROPOLIS_NAME}: Each player mills {mill_count} cards.",
        details,
    )
    return intent.controller, details


def _execute_unseal_return(
    sink: Any,
    intent: UnsealTheNecropolisReturnIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    returned_refs: list[str] = []
    selected = tuple(intent.return_refs)

    if len(selected) > UNSEAL_MAX_RETURN:
        raise SemanticNodeError(
            f"{UNSEAL_THE_NECROPOLIS_NAME}: Cannot return more than {UNSEAL_MAX_RETURN} creature cards."
        )
    if len(selected) != len(set(selected)):
        raise SemanticNodeError(
            f"{UNSEAL_THE_NECROPOLIS_NAME}: Return target refs must be distinct."
        )

    for ref in selected:
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if getattr(card, "zone", None) != "graveyard":
            continue
        owner = getattr(card, "owner", None) or getattr(card, "controller", None)
        if owner != actor:
            continue
        if not _is_creature_card(sink, card):
            continue
        _move_card_to_zone(sink, card, "hand", actor)
        returned_refs.append(ref)

    record = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "returned_refs": tuple(returned_refs),
        "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
    }
    _append_player_stat(state, actor, UNSEAL_THE_NECROPOLIS_STATS_KEY, record)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "returned_refs": list(returned_refs),
        "returned_count": len(returned_refs),
        "turn_sequence": record["turn_sequence"],
    }
    _log_event(
        sink,
        actor,
        UNSEAL_THE_NECROPOLIS_EVENT,
        f"{UNSEAL_THE_NECROPOLIS_NAME}: Returned {len(returned_refs)} creature card(s) to hand.",
        details,
    )
    return actor, details


def _execute_elrond_scry_counters(
    sink: Any,
    intent: ElrondScryCountersIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    scry_count = max(0, int(intent.scry_count))
    selected = tuple(intent.target_refs)

    if len(selected) > scry_count:
        raise SemanticNodeError(
            f"{ELROND_NAME}: Cannot target more than {scry_count} creatures."
        )
    if len(selected) != len(set(selected)):
        raise SemanticNodeError(
            f"{ELROND_NAME}: Target creature refs must be distinct."
        )

    countered_refs: list[str] = []
    for ref in selected:
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if getattr(card, "zone", None) != "battlefield" or _is_phased_out(card):
            continue
        if not _is_creature_card(sink, card):
            continue
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict):
            counters["+1/+1"] = _nonneg_int(counters.get("+1/+1", 0), 0) + 1
        countered_refs.append(ref)

    record = {
        "kind": "scry_counters",
        "source_ref": intent.source_ref,
        "controller": actor,
        "scry_count": scry_count,
        "countered_refs": tuple(countered_refs),
        "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
    }
    _append_player_stat(state, actor, ELROND_STATS_KEY, record)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "scry_count": scry_count,
        "countered_refs": list(countered_refs),
        "turn_sequence": record["turn_sequence"],
    }
    _log_event(
        sink,
        actor,
        ELROND_SCRY_EVENT,
        f"{ELROND_NAME}: Put a +1/+1 counter on {len(countered_refs)} creature(s).",
        details,
    )
    return actor, details


def _execute_elrond_target_draw(
    sink: Any,
    intent: ElrondTargetDrawIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    drawn_ref: str | None = None

    if intent.draw:
        players = getattr(state, "players", {}) or {}
        pstate = players.get(actor)
        cards = getattr(state, "cards", None) or {}
        if pstate is not None:
            library = pstate.zones.setdefault("library", [])
            while library:
                top_oid = library[-1]
                card = cards.get(top_oid)
                if card is None:
                    library.pop()
                    continue
                _move_card_to_zone(sink, card, "hand", actor)
                ref = getattr(card, "ref", None)
                drawn_ref = str(ref) if ref else top_oid
                break

    record = {
        "kind": "target_draw",
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "targeting_controller": intent.targeting_controller,
        "draw": bool(intent.draw),
        "drawn_ref": drawn_ref,
        "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
    }
    _append_player_stat(state, actor, ELROND_STATS_KEY, record)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "targeting_controller": intent.targeting_controller,
        "draw": bool(intent.draw),
        "drawn_ref": drawn_ref,
        "turn_sequence": record["turn_sequence"],
    }
    _log_event(
        sink,
        actor,
        ELROND_TARGET_EVENT,
        f"{ELROND_NAME}: {'Drew a card' if drawn_ref else 'Did not draw a card'}.",
        details,
    )
    return actor, details


def execute_p2_b6_35_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, UnsealTheNecropolisMillIntent):
        return _execute_unseal_mill(sink, intent)
    if isinstance(intent, UnsealTheNecropolisReturnIntent):
        return _execute_unseal_return(sink, intent)
    if isinstance(intent, ElrondScryCountersIntent):
        return _execute_elrond_scry_counters(sink, intent)
    if isinstance(intent, ElrondTargetDrawIntent):
        return _execute_elrond_target_draw(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b6-35 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b6_35_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_35_OPS:
        return None
    controller = str(
        raw_effect.get("controller")
        or getattr(item, "controller", "")
        or ""
    )
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op == UNSEAL_THE_NECROPOLIS_OP:
        bound.setdefault("mill_count", UNSEAL_MILL_COUNT)
    elif op == ELROND_SCRY_OP:
        bound["scry_count"] = _extract_scry_count(raw_effect, item)
    return bound
