"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-281`` (``p2-b6-41``).

Cards covered:
1. Anoint with Affliction (Instant)
   - ``Exile target creature if it has mana value 3 or less.
     Corrupted — Exile that creature instead if its controller has three or
     more poison counters.``

2. Compleat Devotion (Instant)
   - ``Target creature you control gets +2/+2 until end of turn. If that
     creature has toxic, draw a card.``
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ANOINT_NAME = "Anoint with Affliction"
ANOINT_TEMPLATE_ID = "p2-b6-41-anoint-with-affliction-v1"
ANOINT_OP = "p2_b6_41_anoint_with_affliction"
ANOINT_HANDLER_ID = "choice.p2_b6_41.anoint_with_affliction.v1"
ANOINT_CAPABILITY = "spell.anoint_with_affliction.exile_mv_le3_or_corrupted"
ANOINT_EVENT = "p2.b6_41.anoint_with_affliction.resolved"
ANOINT_STATS_KEY = "p2_b6_41_anoint_with_affliction_records"

COMPLEAT_NAME = "Compleat Devotion"
COMPLEAT_TEMPLATE_ID = "p2-b6-41-compleat-devotion-v1"
COMPLEAT_OP = "p2_b6_41_compleat_devotion"
COMPLEAT_HANDLER_ID = "choice.p2_b6_41.compleat_devotion.v1"
COMPLEAT_CAPABILITY = "spell.compleat_devotion.pump_plus2_toxic_draw"
COMPLEAT_EVENT = "p2.b6_41.compleat_devotion.resolved"
COMPLEAT_STATS_KEY = "p2_b6_41_compleat_devotion_records"
COMPLEAT_PUMP_ANNOTATION = "p2_b6_41_compleat_devotion_eot"

_TOXIC_TEXT_RE = re.compile(r"\btoxic(?:\s+\d+)?\b", re.IGNORECASE)

P2_B6_41_OPS: frozenset[str] = frozenset(
    {
        ANOINT_OP,
        COMPLEAT_OP,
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
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and "creature" in _card_types(host_or_query, card)
    )


def _card_mana_value(host_or_query: Any, card: Any) -> int:
    raw = getattr(card, "mana_value", None)
    if raw is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            raw = ann.get("mana_value")
    if raw is None:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, "mana_value", None)
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return int(raw)
    if isinstance(raw, str):
        try:
            return int(float(raw.strip()))
        except ValueError:
            return 0
    return 0


def _player_poison(state: Any, seat: str) -> int:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return 0
    raw = getattr(pstate, "poison", 0)
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return 0


def _creature_has_toxic(host_or_query: Any, card: Any) -> bool:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("toxic"):
            return True
        kws = ann.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).strip().lower().startswith("toxic") for k in kws):
                return True
        granted = ann.get("granted_keywords")
        if isinstance(granted, (list, tuple, set, frozenset)):
            if any(str(k).strip().lower().startswith("toxic") for k in granted):
                return True
    card_kws = getattr(card, "keywords", None)
    if isinstance(card_kws, (list, tuple, set, frozenset)):
        if any(str(k).strip().lower().startswith("toxic") for k in card_kws):
            return True
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if isinstance(rec_kws, (list, tuple, set, frozenset)):
            if any(str(k).strip().lower().startswith("toxic") for k in rec_kws):
                return True
        oracle_text = getattr(rec, "oracle_text", None)
        if isinstance(oracle_text, str) and _TOXIC_TEXT_RE.search(oracle_text):
            return True
    return False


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


def _move_card_to_exile(
    sink: Any,
    card: Any,
    exiling_controller: str,
) -> None:
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or exiling_controller)
    if hasattr(sink, "move_card"):
        try:
            from ..zone_transitions import ZoneTransitionOwner

            ZoneTransitionOwner(sink).move_card(
                oid,
                "exile",
                controller=owner,
                exiling_controller=exiling_controller,
            )
            return
        except Exception:
            pass
    state = _resolve_state(sink)
    old_zone = str(getattr(card, "zone", ""))
    old_controller = str(getattr(card, "controller", "") or owner)
    players = getattr(state, "players", {}) or {}
    for pseat in (old_controller, owner, exiling_controller):
        ps = players.get(pseat)
        if ps is not None and old_zone in ps.zones:
            while oid in ps.zones[old_zone]:
                ps.zones[old_zone].remove(oid)
    card.zone = "exile"
    card.controller = owner
    card.tapped = False
    owner_ps = players.get(owner)
    if owner_ps is not None:
        exile_zone = owner_ps.zones.setdefault("exile", [])
        if oid not in exile_zone:
            exile_zone.append(oid)


def _draw_one_card(sink: Any, seat: str) -> str | None:
    if hasattr(sink, "draw_cards"):
        try:
            state = _resolve_state(sink)
            pstate = (getattr(state, "players", None) or {}).get(seat)
            before = list(pstate.zones.get("hand", [])) if pstate is not None else []
            sink.draw_cards(seat, 1)
            after = list(pstate.zones.get("hand", [])) if pstate is not None else []
            new_oids = [oid for oid in after if oid not in before]
            return new_oids[0] if new_oids else None
        except Exception:
            pass
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return None
    library = pstate.zones.get("library")
    if not isinstance(library, list) or not library:
        return None
    oid = library.pop(0)
    hand = pstate.zones.setdefault("hand", [])
    hand.append(oid)
    card = (getattr(state, "cards", None) or {}).get(oid)
    if card is not None:
        card.zone = "hand"
        card.controller = seat
    return str(oid)


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_controlled_battlefield_creatures(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_battlefield_creature(host_or_query, card)
        and str(getattr(card, "controller", "") or "") == controller
    ]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AnointWithAfflictionIntent:
    controller: str
    source_ref: str
    target_ref: str
    capability: str = ANOINT_CAPABILITY


@dataclass(frozen=True)
class CompleatDevotionIntent:
    controller: str
    source_ref: str
    target_ref: str
    power_bonus: int = 2
    toughness_bonus: int = 2
    capability: str = COMPLEAT_CAPABILITY


P2_B6_41_INTENT_TYPES = (
    AnointWithAfflictionIntent,
    CompleatDevotionIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_anoint_with_affliction(
    sink: Any,
    intent: AnointWithAfflictionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    card = _card_by_ref(sink, intent.target_ref)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "exiled": False,
        "mana_value": None,
        "target_controller": None,
        "controller_poison": 0,
        "corrupted": False,
        "reason": "",
    }
    if card is None or not _is_battlefield_creature(sink, card):
        details["reason"] = "target_not_creature_on_battlefield"
    else:
        mv = _card_mana_value(sink, card)
        target_controller = str(getattr(card, "controller", "") or "")
        poison = _player_poison(state, target_controller)
        corrupted = poison >= 3
        details["mana_value"] = mv
        details["target_controller"] = target_controller
        details["controller_poison"] = poison
        details["corrupted"] = corrupted
        if mv <= 3 or corrupted:
            _move_card_to_exile(sink, card, intent.controller)
            details["exiled"] = True
            details["reason"] = "corrupted" if (mv > 3 and corrupted) else "mv_le_3"
        else:
            details["reason"] = "mv_gt_3_and_not_corrupted"

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, ANOINT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        ANOINT_EVENT,
        f"{ANOINT_NAME}: {'exiled' if details['exiled'] else 'did not exile'} {intent.target_ref} ({details['reason']})",
        details,
    )
    return intent.controller, details


def _execute_compleat_devotion(
    sink: Any,
    intent: CompleatDevotionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    card = _card_by_ref(sink, intent.target_ref)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "pumped": False,
        "power_bonus": int(intent.power_bonus),
        "toughness_bonus": int(intent.toughness_bonus),
        "has_toxic": False,
        "drew_card": False,
        "drawn_object_id": None,
        "reason": "",
    }
    if (
        card is None
        or not _is_battlefield_creature(sink, card)
        or str(getattr(card, "controller", "") or "") != intent.controller
    ):
        details["reason"] = "target_not_controlled_creature_on_battlefield"
    else:
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            ann = dict(ann) if isinstance(ann, Mapping) else {}
            card.annotations = ann
        ann["power_bonus"] = int(ann.get("power_bonus", 0) or 0) + int(intent.power_bonus)
        ann["toughness_bonus"] = int(ann.get("toughness_bonus", 0) or 0) + int(
            intent.toughness_bonus
        )
        eot_list = ann.get(COMPLEAT_PUMP_ANNOTATION)
        if not isinstance(eot_list, list):
            eot_list = []
            ann[COMPLEAT_PUMP_ANNOTATION] = eot_list
        eot_list.append(
            {
                "source_ref": intent.source_ref,
                "power": int(intent.power_bonus),
                "toughness": int(intent.toughness_bonus),
                "turn_sequence": _current_turn_sequence(state),
            }
        )
        details["pumped"] = True
        has_toxic = _creature_has_toxic(sink, card)
        details["has_toxic"] = has_toxic
        if has_toxic:
            drawn_oid = _draw_one_card(sink, intent.controller)
            details["drew_card"] = drawn_oid is not None
            details["drawn_object_id"] = drawn_oid
            details["reason"] = "pumped_and_drew" if drawn_oid is not None else "pumped_toxic_empty_library"
        else:
            details["reason"] = "pumped_no_toxic"

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, COMPLEAT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        COMPLEAT_EVENT,
        f"{COMPLEAT_NAME}: {details['reason']} ({intent.target_ref})",
        details,
    )
    return intent.controller, details


def execute_p2_b6_41_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, AnointWithAfflictionIntent):
        return _execute_anoint_with_affliction(sink, intent)
    if isinstance(intent, CompleatDevotionIntent):
        return _execute_compleat_devotion(sink, intent)
    raise TypeError(f"Unsupported p2_b6_41 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_41_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_41_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
