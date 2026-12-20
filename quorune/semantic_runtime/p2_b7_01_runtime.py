"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-301`` (``p2-b7-01``).

Cards covered:
1. Tainted Indulgence (Instant)
   - ``Draw two cards. Then discard a card unless there are five or more mana
     values among cards in your graveyard.``

2. Take to the Streets (Sorcery)
   - ``Creatures you control get +2/+2 until end of turn. Citizens you control
     get an additional +1/+1 and gain vigilance until end of turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TAINTED_INDULGENCE_NAME = "Tainted Indulgence"
TAINTED_INDULGENCE_TEMPLATE_ID = "p2-b7-01-tainted-indulgence-v1"
TAINTED_INDULGENCE_OP = "p2_b7_01_tainted_indulgence"
TAINTED_INDULGENCE_DISCARD_OP = "p2_b7_01_tainted_indulgence_discard"
TAINTED_INDULGENCE_HANDLER_ID = "choice.p2_b7_01.tainted_indulgence.v1"
TAINTED_INDULGENCE_DISCARD_HANDLER_ID = "choice.p2_b7_01.tainted_indulgence_discard.v1"
TAINTED_INDULGENCE_CAPABILITY = "spell.tainted_indulgence.draw_two_conditional_discard"
TAINTED_INDULGENCE_DRAW_EVENT = "p2.b7_01.tainted_indulgence.drew"
TAINTED_INDULGENCE_DISCARD_EVENT = "p2.b7_01.tainted_indulgence.discarded"
TAINTED_INDULGENCE_STATS_KEY = "p2_b7_01_tainted_indulgence_records"
TAINTED_INDULGENCE_MV_THRESHOLD = 5

TAKE_TO_THE_STREETS_NAME = "Take to the Streets"
TAKE_TO_THE_STREETS_TEMPLATE_ID = "p2-b7-01-take-to-the-streets-v1"
TAKE_TO_THE_STREETS_OP = "p2_b7_01_take_to_the_streets"
TAKE_TO_THE_STREETS_HANDLER_ID = "choice.p2_b7_01.take_to_the_streets.v1"
TAKE_TO_THE_STREETS_CAPABILITY = "spell.take_to_the_streets.team_pump_citizen_bonus_vigilance"
TAKE_TO_THE_STREETS_EVENT = "p2.b7_01.take_to_the_streets.resolved"
TAKE_TO_THE_STREETS_STATS_KEY = "p2_b7_01_take_to_the_streets_records"
TAKE_TO_THE_STREETS_ANNOTATION = "p2_b7_01_take_to_the_streets_buffs"

P2_B7_01_OPS: frozenset[str] = frozenset(
    {
        TAINTED_INDULGENCE_OP,
        TAINTED_INDULGENCE_DISCARD_OP,
        TAKE_TO_THE_STREETS_OP,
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


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        found.update(t.lower() for t in types)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added = ann.get("added_types")
        if isinstance(added, (list, tuple, set, frozenset)):
            found.update(str(t).strip().lower() for t in added if str(t).strip())
    return frozenset(found)


def _card_subtypes(host_or_query: Any, card: Any) -> frozenset[str]:
    found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        _, subtypes, _ = type_parts(tl)
        found.update(st.lower() for st in subtypes)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("added_subtypes", "subtypes"):
            extra = ann.get(key)
            if isinstance(extra, (list, tuple, set, frozenset)):
                found.update(str(st).strip().lower() for st in extra if str(st).strip())
    return frozenset(found)


def _is_citizen(host_or_query: Any, card: Any) -> bool:
    if "citizen" in _card_subtypes(host_or_query, card):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and bool(ann.get("all_creature_types")):
        return True
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        kws = getattr(rec, "keywords", ()) or ()
        if any(str(kw).strip().lower() == "changeling" for kw in kws):
            return True
    return False


def _card_mana_value(host_or_query: Any, card: Any) -> int | float:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and "mana_value" in ann:
        raw_mv = ann["mana_value"]
        if isinstance(raw_mv, (int, float)) and not isinstance(raw_mv, bool):
            fval = float(raw_mv)
            return int(fval) if fval.is_integer() else round(fval, 4)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        raw_mv = getattr(rec, "mana_value", None)
        if isinstance(raw_mv, (int, float)) and not isinstance(raw_mv, bool):
            fval = float(raw_mv)
            return int(fval) if fval.is_integer() else round(fval, 4)
    return 0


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


def _move_card_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    owner_seat: str,
) -> None:
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(str(card.object_id), destination)
        return
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "")
    old_owner = str(getattr(card, "owner", owner_seat) or owner_seat)
    old_pstate = players.get(old_owner)
    oid = str(card.object_id)
    if old_pstate is not None and old_zone:
        src_list = getattr(old_pstate, "zones", {}).get(old_zone)
        if isinstance(src_list, list) and oid in src_list:
            src_list.remove(oid)
    dst_pstate = players.get(old_owner)
    if dst_pstate is not None:
        dst_list = dst_pstate.zones.setdefault(destination, [])
        if oid not in dst_list:
            dst_list.append(oid)
    card.zone = destination


# ---------------------------------------------------------------------------
# Public legality & query helpers
# ---------------------------------------------------------------------------

def legal_hand_cards(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and getattr(card, "zone", None) == "hand"
        and str(getattr(card, "owner", getattr(card, "controller", "")) or "") == controller
    ]
    return tuple(sorted(set(refs)))


def distinct_graveyard_mana_values(
    host_or_query: Any,
    controller: str,
) -> tuple[int | float, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    mvs: set[int | float] = set()
    for card in cards.values():
        if getattr(card, "zone", None) != "graveyard":
            continue
        owner = str(getattr(card, "owner", getattr(card, "controller", "")) or "")
        if owner != controller:
            continue
        mvs.add(_card_mana_value(host_or_query, card))
    return tuple(sorted(mvs))


def controlled_battlefield_creatures(
    host_or_query: Any,
    controller: str,
) -> tuple[Any, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    found = [
        card
        for card in cards.values()
        if getattr(card, "zone", None) == "battlefield"
        and str(getattr(card, "controller", "") or "") == controller
        and "creature" in _card_types(host_or_query, card)
    ]
    found.sort(key=lambda c: str(getattr(c, "ref", "") or getattr(c, "object_id", "")))
    return tuple(found)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TaintedIndulgenceDrawIntent:
    controller: str
    source_ref: str
    count: int = 2
    capability: str = TAINTED_INDULGENCE_CAPABILITY


@dataclass(frozen=True)
class TaintedIndulgenceDiscardIntent:
    controller: str
    source_ref: str
    discard_ref: str
    capability: str = TAINTED_INDULGENCE_CAPABILITY


@dataclass(frozen=True)
class TakeToTheStreetsIntent:
    controller: str
    source_ref: str
    turn_sequence: int = 0
    capability: str = TAKE_TO_THE_STREETS_CAPABILITY


P2_B7_01_INTENT_TYPES = (
    TaintedIndulgenceDrawIntent,
    TaintedIndulgenceDiscardIntent,
    TakeToTheStreetsIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_tainted_indulgence_draw(
    sink: Any,
    intent: TaintedIndulgenceDrawIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    cards = getattr(state, "cards", None) or {}

    drawn_refs: list[str] = []
    empty_library_draws = 0
    for _ in range(max(0, int(intent.count))):
        if pstate is None:
            empty_library_draws += 1
            continue
        lib = pstate.zones.setdefault("library", [])
        if not lib:
            empty_library_draws += 1
            continue
        top_oid = lib[-1]
        card = cards.get(top_oid)
        if card is None:
            lib.pop()
            empty_library_draws += 1
            continue
        _move_card_zone(sink, card, "hand", owner_seat=intent.controller)
        drawn_refs.append(str(card.ref))

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "step": "draw",
        "requested": int(intent.count),
        "cards_drawn": len(drawn_refs),
        "drawn_refs": drawn_refs,
        "empty_library_draws": empty_library_draws,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, TAINTED_INDULGENCE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        TAINTED_INDULGENCE_DRAW_EVENT,
        f"{TAINTED_INDULGENCE_NAME}: drew {len(drawn_refs)} card(s)",
        details,
    )
    return intent.controller, details


def _execute_tainted_indulgence_discard(
    sink: Any,
    intent: TaintedIndulgenceDiscardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    card = _card_by_ref(sink, intent.discard_ref)
    distinct_mvs = distinct_graveyard_mana_values(sink, intent.controller)

    discarded = False
    if (
        card is not None
        and getattr(card, "zone", None) == "hand"
        and str(getattr(card, "owner", getattr(card, "controller", "")) or "") == intent.controller
    ):
        _move_card_zone(sink, card, "graveyard", owner_seat=intent.controller)
        discarded = True

    post_mvs = distinct_graveyard_mana_values(sink, intent.controller)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "step": "discard",
        "discard_ref": intent.discard_ref,
        "discarded": discarded,
        "pre_distinct_mv_count": len(distinct_mvs),
        "post_distinct_mv_count": len(post_mvs),
        "post_distinct_mvs": list(post_mvs),
    }
    if pstate is not None:
        _ensure_stats_list(pstate, TAINTED_INDULGENCE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        TAINTED_INDULGENCE_DISCARD_EVENT,
        f"{TAINTED_INDULGENCE_NAME}: discarded={discarded} ({intent.discard_ref})",
        details,
    )
    return intent.controller, details


def _execute_take_to_the_streets(
    sink: Any,
    intent: TakeToTheStreetsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    turn_seq = int(intent.turn_sequence or _current_turn_sequence(state))

    creatures = controlled_battlefield_creatures(sink, intent.controller)
    affected_refs: list[str] = []
    citizen_refs: list[str] = []
    non_citizen_refs: list[str] = []

    for card in creatures:
        ref = str(getattr(card, "ref", "") or "")
        is_cit = _is_citizen(sink, card)
        power_delta = 3 if is_cit else 2
        toughness_delta = 3 if is_cit else 2
        granted_keywords = ("vigilance",) if is_cit else ()

        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            ann = dict(ann) if isinstance(ann, Mapping) else {}
            card.annotations = ann

        buffs = ann.get(TAKE_TO_THE_STREETS_ANNOTATION)
        if not isinstance(buffs, list):
            buffs = list(buffs) if isinstance(buffs, (tuple,)) else []
            ann[TAKE_TO_THE_STREETS_ANNOTATION] = buffs
        buffs.append(
            {
                "source_ref": intent.source_ref,
                "power_delta": power_delta,
                "toughness_delta": toughness_delta,
                "granted_keywords": list(granted_keywords),
                "is_citizen": is_cit,
                "duration": "until_end_of_turn",
                "turn_sequence": turn_seq,
            }
        )

        ann["temp_power_bonus"] = int(ann.get("temp_power_bonus", 0) or 0) + power_delta
        ann["temp_toughness_bonus"] = int(ann.get("temp_toughness_bonus", 0) or 0) + toughness_delta

        if granted_keywords:
            existing_kw = ann.get("granted_keywords")
            if not isinstance(existing_kw, list):
                existing_kw = (
                    list(existing_kw)
                    if isinstance(existing_kw, (tuple, set, frozenset))
                    else []
                )
                ann["granted_keywords"] = existing_kw
            for kw in granted_keywords:
                if kw not in [str(x).strip().lower() for x in existing_kw]:
                    existing_kw.append(kw)

        affected_refs.append(ref)
        if is_cit:
            citizen_refs.append(ref)
        else:
            non_citizen_refs.append(ref)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "turn_sequence": turn_seq,
        "affected_refs": affected_refs,
        "citizen_refs": citizen_refs,
        "non_citizen_refs": non_citizen_refs,
        "non_citizen_bonus": "+2/+2",
        "citizen_bonus": "+3/+3+vigilance",
    }
    if pstate is not None:
        _ensure_stats_list(pstate, TAKE_TO_THE_STREETS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        TAKE_TO_THE_STREETS_EVENT,
        f"{TAKE_TO_THE_STREETS_NAME}: buffed {len(affected_refs)} creature(s) ({len(citizen_refs)} Citizen(s))",
        details,
    )
    return intent.controller, details


def execute_p2_b7_01_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TaintedIndulgenceDrawIntent):
        return _execute_tainted_indulgence_draw(sink, intent)
    if isinstance(intent, TaintedIndulgenceDiscardIntent):
        return _execute_tainted_indulgence_discard(sink, intent)
    if isinstance(intent, TakeToTheStreetsIntent):
        return _execute_take_to_the_streets(sink, intent)
    raise TypeError(f"Unsupported p2_b7_01 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_01_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_01_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
