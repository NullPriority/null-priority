"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-185`` (``p2-b5-05``).

Cards covered:
1. A Good Day to Die (``4c4559a5-a7a4-4a40-8a8f-e7375c741748``)
   - ``Target creature gets +2/+0 until end of turn. When that creature dies
     this turn, you draw a card.``

2. Cantankerous Captain (``2375e6e4-bea2-4fa2-b0d5-467e3076962c``)
   - ``At the beginning of combat on your turn, target creature you control gets
     +1/+0 until end of turn. Then that creature gains menace until end of turn
     if creatures you control have total power 8 or greater.``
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

A_GOOD_DAY_TO_DIE_ORACLE_ID = "4c4559a5-a7a4-4a40-8a8f-e7375c741748"
A_GOOD_DAY_TO_DIE_NAME = "A Good Day to Die"
A_GOOD_DAY_TO_DIE_CAPABILITY = "spell.a_good_day_to_die.pump_delayed_death_draw"
A_GOOD_DAY_TO_DIE_TEMPLATE_ID = "p2-b5-05-a-good-day-to-die-v1"
A_GOOD_DAY_TO_DIE_OP = "p2_b5_05_a_good_day_to_die"
A_GOOD_DAY_TO_DIE_HANDLER_ID = "choice.p2_b5_05.a_good_day_to_die.v1"
A_GOOD_DAY_TO_DIE_EVENT = "p2.b5_05.a_good_day_to_die.resolved"
A_GOOD_DAY_TO_DIE_ANNOTATION = "p2_b5_05_a_good_day_to_die_rider"
A_GOOD_DAY_TO_DIE_STATS_KEY = "p2_b5_05_a_good_day_to_die_riders"

A_GOOD_DAY_TO_DIE_DRAW_OP = "p2_b5_05_a_good_day_to_die_draw"
A_GOOD_DAY_TO_DIE_DRAW_HANDLER_ID = "choice.p2_b5_05.a_good_day_to_die_draw.v1"
A_GOOD_DAY_TO_DIE_DRAW_EVENT = "p2.b5_05.a_good_day_to_die.drawn"

CANTANKEROUS_CAPTAIN_ORACLE_ID = "2375e6e4-bea2-4fa2-b0d5-467e3076962c"
CANTANKEROUS_CAPTAIN_NAME = "Cantankerous Captain"
CANTANKEROUS_CAPTAIN_CAPABILITY = (
    "trigger.begin_combat.cantankerous_captain_pump_ferocious_menace"
)
CANTANKEROUS_CAPTAIN_TEMPLATE_ID = "p2-b5-05-cantankerous-captain-v1"
CANTANKEROUS_CAPTAIN_OP = "p2_b5_05_cantankerous_captain"
CANTANKEROUS_CAPTAIN_HANDLER_ID = "choice.p2_b5_05.cantankerous_captain.v1"
CANTANKEROUS_CAPTAIN_EVENT = "p2.b5_05.cantankerous_captain.resolved"
CANTANKEROUS_CAPTAIN_ANNOTATION = "p2_b5_05_cantankerous_captain_rider"
CANTANKEROUS_CAPTAIN_STATS_KEY = "p2_b5_05_cantankerous_captain_riders"

P2_B5_05_ORACLE_IDS: dict[str, str] = {
    A_GOOD_DAY_TO_DIE_NAME: A_GOOD_DAY_TO_DIE_ORACLE_ID,
    CANTANKEROUS_CAPTAIN_NAME: CANTANKEROUS_CAPTAIN_ORACLE_ID,
}

P2_B5_05_OPS: frozenset[str] = frozenset(
    {
        A_GOOD_DAY_TO_DIE_OP,
        A_GOOD_DAY_TO_DIE_DRAW_OP,
        CANTANKEROUS_CAPTAIN_OP,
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


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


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


def _card_printed_power(host_or_query: Any, card: Any) -> int:
    raw = getattr(card, "power", None)
    if raw is None:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            raw = annotations.get("power")
    if raw is None:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, "power", None)
    if raw is None:
        return 0
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    s = str(raw).strip()
    if s.lstrip("-").isdigit():
        return int(s)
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
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=_current_turn_sequence(state),
            )
        )


def _draw_one_card(sink: Any, actor: str) -> tuple[bool, str | None]:
    """Draw a single card for ``actor`` using engine API when available."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return False, None
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return False, None
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return False, None

    top_id = str(library[-1])
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        try:
            draw_fn(actor, 1)
            return True, top_id
        except Exception:
            pass

    library.pop()
    hand = zones.get("hand")
    if not isinstance(hand, list):
        hand = []
        zones["hand"] = hand
    hand.append(top_id)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(top_id)
    if card is not None:
        card.zone = "hand"
        card.controller = actor
    return True, top_id


def _effective_power_raw(host_or_query: Any, card: Any) -> int:
    if _on_battlefield(card):
        query_fn = getattr(host_or_query, "_public_object_query_result", None)
        if callable(query_fn):
            try:
                row = query_fn(card, _maximum_layer=None)
                eff_p = getattr(row, "effective_power", None)
                if eff_p is not None:
                    return int(eff_p)
            except Exception:
                pass
    base = _card_printed_power(host_or_query, card)
    counters = getattr(card, "counters", None)
    plus = 0
    minus = 0
    if isinstance(counters, Mapping):
        plus = int(counters.get("+1/+1", 0) or 0)
        minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def _rider_matches_card(entry: Mapping[str, Any], card: Any) -> bool:
    card_oid = str(getattr(card, "object_id", "") or "")
    card_ref = str(getattr(card, "ref", "") or "")
    entry_oid = str(entry.get("target_object_id") or "")
    if entry_oid:
        return entry_oid == card_oid
    return bool(card_ref) and entry.get("target_ref") == card_ref


# ---------------------------------------------------------------------------
# Public CR 400.7-aware query & cleanup helpers
# ---------------------------------------------------------------------------

def a_good_day_to_die_power_bonus(
    host_or_query: Any,
    card_or_ref: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return total active +2/+0 power bonus from A Good Day to Die on ``card_or_ref``."""
    state = _resolve_state(host_or_query)
    card = (
        _card_by_object_id_or_ref(state, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None or not _on_battlefield(card):
        return 0
    total = 0
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(A_GOOD_DAY_TO_DIE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, Mapping):
                continue
            if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
                continue
            if _rider_matches_card(entry, card):
                total += int(entry.get("power_bonus", 0) or 0)
    return total


def cantankerous_captain_power_bonus(
    host_or_query: Any,
    card_or_ref: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return total active +1/+0 power bonus from Cantankerous Captain on ``card_or_ref``."""
    state = _resolve_state(host_or_query)
    card = (
        _card_by_object_id_or_ref(state, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None or not _on_battlefield(card):
        return 0
    total = 0
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(CANTANKEROUS_CAPTAIN_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, Mapping):
                continue
            if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
                continue
            if _rider_matches_card(entry, card):
                total += int(entry.get("power_bonus", 0) or 0)
    return total


def cantankerous_captain_has_menace(
    host_or_query: Any,
    card_or_ref: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return whether ``card_or_ref`` currently has menace from Cantankerous Captain."""
    state = _resolve_state(host_or_query)
    card = (
        _card_by_object_id_or_ref(state, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None or not _on_battlefield(card):
        return False
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(CANTANKEROUS_CAPTAIN_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, Mapping):
                continue
            if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
                continue
            if _rider_matches_card(entry, card) and bool(entry.get("gains_menace")):
                return True
    return False


def p2_b5_05_effective_power(
    host_or_query: Any,
    card_or_ref: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return a creature's effective power including active p2-b5-05 riders."""
    state = _resolve_state(host_or_query)
    card = (
        _card_by_object_id_or_ref(state, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None:
        return 0
    return (
        _effective_power_raw(host_or_query, card)
        + a_good_day_to_die_power_bonus(host_or_query, card, turn_sequence=turn_sequence)
        + cantankerous_captain_power_bonus(host_or_query, card, turn_sequence=turn_sequence)
    )


def total_controlled_creature_power(
    host_or_query: Any,
    controller_seat: str,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return the total effective power of creatures controlled by ``controller_seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    total = 0
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller_seat:
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        total += p2_b5_05_effective_power(
            host_or_query, card, turn_sequence=turn_sequence
        )
    return total


def legal_creatures_for_a_good_day_to_die(host_or_query: Any) -> tuple[str, ...]:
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


def legal_controlled_creatures_for_cantankerous_captain(
    host_or_query: Any,
    controller_seat: str,
) -> tuple[str, ...]:
    """Return refs of all creatures on the battlefield controlled by ``controller_seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller_seat:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def check_a_good_day_to_die_death_triggers(
    host_or_query: Any,
    dying_object_id_or_ref: str,
    *,
    turn_sequence: int | None = None,
) -> tuple[dict[str, Any], ...]:
    """Find and mark unfired A Good Day to Die delayed death-draw riders matching
    the dying creature this turn (CR 400.7, CR 603.7), ordered in APNAP order.
    """
    state = _resolve_state(host_or_query)
    seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    card = _card_by_object_id_or_ref(state, dying_object_id_or_ref)
    dying_oid = str(getattr(card, "object_id", "") or dying_object_id_or_ref)
    dying_ref = str(getattr(card, "ref", "") or "")

    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    active_seat = str(
        getattr(state, "active_player", "")
        or getattr(state, "active_seat", "")
        or (turn_order[0] if turn_order else "")
    )
    seat_order = (
        apnap_order(turn_order, active_seat) if turn_order else tuple(players.keys())
    )

    fired_effects: list[dict[str, Any]] = []
    for seat in seat_order:
        pstate = players.get(seat)
        if pstate is None:
            continue
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(A_GOOD_DAY_TO_DIE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, dict):
                continue
            if entry.get("triggered"):
                continue
            if entry.get("turn_sequence") != seq:
                continue
            entry_oid = str(entry.get("target_object_id") or "")
            entry_ref = str(entry.get("target_ref") or "")
            if entry_oid:
                if entry_oid != dying_oid:
                    continue
            elif not dying_ref or entry_ref != dying_ref:
                continue
            entry["triggered"] = True
            fired_effects.append(
                {
                    "op": A_GOOD_DAY_TO_DIE_DRAW_OP,
                    "p2_b5_05_version": 1,
                    "_actor": str(entry.get("controller") or seat),
                    "_source_ref": str(entry.get("source_ref") or ""),
                    "dead_object_id": dying_oid,
                }
            )
    return tuple(fired_effects)


def _cleanup_stats_and_annotations(
    host_or_query: Any,
    stats_key: str,
    annotation_kind: str,
    *,
    turn_sequence: int | None = None,
) -> int:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    removed = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(stats_key)
        if not isinstance(riders, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in riders:
            if not isinstance(entry, Mapping):
                removed += 1
                continue
            if turn_sequence is None or entry.get("turn_sequence") == turn_sequence:
                removed += 1
            else:
                kept.append(dict(entry))
        stats[stats_key] = kept
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        kept_anns = []
        for ann in anns:
            if (
                isinstance(ann, Mapping)
                and ann.get("kind") == annotation_kind
                and (turn_sequence is None or ann.get("turn_sequence") == turn_sequence)
            ):
                continue
            kept_anns.append(ann)
        state.annotations = kept_anns
    return removed


def cleanup_a_good_day_to_die_eot_effects(
    host_or_query: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Remove expired A Good Day to Die riders at end of turn."""
    return _cleanup_stats_and_annotations(
        host_or_query,
        A_GOOD_DAY_TO_DIE_STATS_KEY,
        A_GOOD_DAY_TO_DIE_ANNOTATION,
        turn_sequence=turn_sequence,
    )


def cleanup_cantankerous_captain_eot_effects(
    host_or_query: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Remove expired Cantankerous Captain riders at end of turn."""
    return _cleanup_stats_and_annotations(
        host_or_query,
        CANTANKEROUS_CAPTAIN_STATS_KEY,
        CANTANKEROUS_CAPTAIN_ANNOTATION,
        turn_sequence=turn_sequence,
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AGoodDayToDieIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class AGoodDayToDieDrawIntent:
    actor: str
    source_ref: str
    dead_object_id: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class CantankerousCaptainIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


P2_B5_05_INTENT_TYPES = (
    AGoodDayToDieIntent,
    AGoodDayToDieDrawIntent,
    CantankerousCaptainIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_05_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_05_OPS:
        return None
    if raw_effect.get("p2_b5_05_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_05_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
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
        if op in (A_GOOD_DAY_TO_DIE_OP, CANTANKEROUS_CAPTAIN_OP):
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == A_GOOD_DAY_TO_DIE_DRAW_OP:
            if "dead_object_id" not in bound and item_ctx.get("dead_object_id"):
                bound["dead_object_id"] = str(item_ctx["dead_object_id"])

    targets = getattr(item, "targets", None)
    if targets:
        first_target = targets[0]
        if (
            op in (A_GOOD_DAY_TO_DIE_OP, CANTANKEROUS_CAPTAIN_OP)
            and "target_ref" not in bound
            and isinstance(first_target, str)
        ):
            bound["target_ref"] = first_target

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_a_good_day_to_die(
    sink: Any,
    intent: AGoodDayToDieIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "applied": False,
            "reason": "no_legal_creature_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_ref(sink, intent.target_ref)
    if target is None or not _on_battlefield(target) or not _is_creature_card(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "applied": False,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target_oid = str(getattr(target, "object_id", "") or "")
    rider = {
        "kind": A_GOOD_DAY_TO_DIE_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": target_oid,
        "target_ref": str(target.ref),
        "power_bonus": 2,
        "toughness_bonus": 0,
        "expires": "end_of_turn",
        "triggered": False,
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, A_GOOD_DAY_TO_DIE_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "applied": True,
    }
    _log_event(
        sink,
        actor,
        A_GOOD_DAY_TO_DIE_EVENT,
        f"{A_GOOD_DAY_TO_DIE_NAME}: {target.ref} gets +2/+0 until end of turn; draw a card when it dies this turn",
        details,
    )
    return actor, details


def _execute_a_good_day_to_die_draw(
    sink: Any,
    intent: AGoodDayToDieDrawIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    drew, drawn_object_id = _draw_one_card(sink, actor)
    details = {
        "source_ref": intent.source_ref,
        "dead_object_id": intent.dead_object_id,
        "drew": drew,
        "drawn_object_id": drawn_object_id,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        A_GOOD_DAY_TO_DIE_DRAW_EVENT,
        f"{A_GOOD_DAY_TO_DIE_NAME}: {actor} drew a card after {intent.dead_object_id} died",
        details,
    )
    return actor, details


def _execute_cantankerous_captain(
    sink: Any,
    intent: CantankerousCaptainIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "applied": False,
            "reason": "no_legal_creature_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_ref(sink, intent.target_ref)
    if (
        target is None
        or not _on_battlefield(target)
        or _card_controller(target) != actor
        or not _is_creature_card(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "applied": False,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target_oid = str(getattr(target, "object_id", "") or "")
    rider: dict[str, Any] = {
        "kind": CANTANKEROUS_CAPTAIN_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": target_oid,
        "target_ref": str(target.ref),
        "power_bonus": 1,
        "toughness_bonus": 0,
        "gains_menace": False,
        "total_power": 0,
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, CANTANKEROUS_CAPTAIN_STATS_KEY).append(rider)
    ann_copy = dict(rider)
    _ensure_annotations_list(state).append(ann_copy)

    # Apply the +1/+0 first, then check whether creatures you control have total power 8 or greater.
    total_power = total_controlled_creature_power(
        sink, actor, turn_sequence=intent.turn_sequence
    )
    gains_menace = total_power >= 8
    rider["total_power"] = total_power
    rider["gains_menace"] = gains_menace
    ann_copy["total_power"] = total_power
    ann_copy["gains_menace"] = gains_menace

    details = {
        **rider,
        "applied": True,
    }
    menace_note = " and gains menace" if gains_menace else ""
    _log_event(
        sink,
        actor,
        CANTANKEROUS_CAPTAIN_EVENT,
        (
            f"{CANTANKEROUS_CAPTAIN_NAME}: {target.ref} gets +1/+0{menace_note} "
            f"until end of turn (total power {total_power})"
        ),
        details,
    )
    return actor, details


def execute_p2_b5_05_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, AGoodDayToDieIntent):
        return _execute_a_good_day_to_die(sink, intent)
    if isinstance(intent, AGoodDayToDieDrawIntent):
        return _execute_a_good_day_to_die_draw(sink, intent)
    if isinstance(intent, CantankerousCaptainIntent):
        return _execute_cantankerous_captain(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_05 intent: {type(intent).__name__}")
