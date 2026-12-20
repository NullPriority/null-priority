"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-280`` (``p2-b6-40``).

Cards covered:
1. Tandem Takedown (Instant, ``{1}{G}{G}``)
   - ``Up to two target creatures you control each get +1/+0 until end of turn.
     They each deal damage equal to their power to another target creature,
     planeswalker, or battle.``

2. Porcelain Zealot (Creature — Phyrexian Soldier, ``{3}{W}``, 2/3)
   - ``At the beginning of combat on your turn, target creature you control gets
     +1/+1 until end of turn. If that creature has toxic, instead it gets +2/+2
     until end of turn.``
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TANDEM_TAKEDOWN_NAME = "Tandem Takedown"
TANDEM_TAKEDOWN_TEMPLATE_ID = "p2-b6-40-tandem-takedown-v1"
TANDEM_TAKEDOWN_OP = "p2_b6_40_tandem_takedown"
TANDEM_TAKEDOWN_TARGET_OP = "p2_b6_40_tandem_takedown_target"
TANDEM_TAKEDOWN_HANDLER_ID = "choice.p2_b6_40.tandem_takedown.v1"
TANDEM_TAKEDOWN_TARGET_HANDLER_ID = "choice.p2_b6_40.tandem_takedown_target.v1"
TANDEM_TAKEDOWN_CAPABILITY = "spell.tandem_takedown.up_to_two_pump_bite_permanent"
TANDEM_TAKEDOWN_EVENT = "p2.b6_40.tandem_takedown.resolved"
TANDEM_TAKEDOWN_PUMP_ANNOTATION = "p2_b6_40_tandem_takedown_pump"
TANDEM_TAKEDOWN_STATS_KEY = "p2_b6_40_tandem_takedown_riders"

PORCELAIN_ZEALOT_NAME = "Porcelain Zealot"
PORCELAIN_ZEALOT_TEMPLATE_ID = "p2-b6-40-porcelain-zealot-v1"
PORCELAIN_ZEALOT_OP = "p2_b6_40_porcelain_zealot"
PORCELAIN_ZEALOT_HANDLER_ID = "choice.p2_b6_40.porcelain_zealot.v1"
PORCELAIN_ZEALOT_CAPABILITY = "trigger.porcelain_zealot.begin_combat_pump_toxic"
PORCELAIN_ZEALOT_EVENT = "p2.b6_40.porcelain_zealot.resolved"
PORCELAIN_ZEALOT_PUMP_ANNOTATION = "p2_b6_40_porcelain_zealot_pump"
PORCELAIN_ZEALOT_STATS_KEY = "p2_b6_40_porcelain_zealot_riders"

_TOXIC_PATTERN = re.compile(r"\btoxic\b(?:\s+\d+)?", re.IGNORECASE)

P2_B6_40_OPS: frozenset[str] = frozenset(
    {
        TANDEM_TAKEDOWN_OP,
        TANDEM_TAKEDOWN_TARGET_OP,
        PORCELAIN_ZEALOT_OP,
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
    if isinstance(oid, str) and oid and hasattr(card_db, "by_oracle_id"):
        try:
            rec = card_db.by_oracle_id(oid)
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


def _card_keywords_lower(host_or_query: Any, card: Any) -> set[str]:
    keywords: set[str] = set()
    raw = getattr(card, "keywords", None)
    if isinstance(raw, (list, tuple, set, frozenset)):
        keywords.update(str(k).lower() for k in raw)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in ann_kw)
        for flag in ("deathtouch", "indestructible", "haste", "toxic"):
            if ann.get(flag):
                keywords.add(flag)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in rec_kw)
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        for kw in ("deathtouch", "indestructible", "haste"):
            if kw in ot:
                keywords.add(kw)
        if _TOXIC_PATTERN.search(ot):
            keywords.add("toxic")
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(host_or_query)
    target_ref = str(getattr(card, "ref", "") or "")
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            granted = entry.get("granted_keywords")
            if isinstance(granted, (list, tuple, set, frozenset)):
                keywords.update(str(k).lower() for k in granted)
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        for entries in stats.values():
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, Mapping):
                    continue
                if entry.get("target_ref") != target_ref:
                    continue
                if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                    continue
                granted = entry.get("granted_keywords")
                if isinstance(granted, (list, tuple, set, frozenset)):
                    keywords.update(str(k).lower() for k in granted)
    return keywords


def card_has_toxic(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` currently has the toxic keyword (CR 702.164)."""
    if card is None:
        return False
    kws = _card_keywords_lower(host_or_query, card)
    return any(k == "toxic" or k.startswith("toxic ") for k in kws)


def _rider_deltas(
    host_or_query: Any,
    card: Any,
    stat: str,
) -> int:
    """Sum active Layer 7c deltas from PlayerState.stats (deduped against state.annotations)."""
    delta = 0
    delta_key = f"{stat}_delta"
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(host_or_query)
    target_ref = str(getattr(card, "ref", "") or "")
    seen_keys: set[tuple[Any, ...]] = set()

    def _accumulate(entry: Any) -> None:
        nonlocal delta
        if not isinstance(entry, Mapping):
            return
        if entry.get("target_ref") != target_ref:
            return
        if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
            return
        d = entry.get(delta_key)
        if not isinstance(d, int) or isinstance(d, bool):
            return
        rider_id = (
            entry.get("kind"),
            entry.get("source_ref"),
            entry.get("target_ref"),
            entry.get("turn_sequence"),
            entry.get("rider_seq"),
        )
        if rider_id in seen_keys:
            return
        seen_keys.add(rider_id)
        delta += d

    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        for key in (TANDEM_TAKEDOWN_STATS_KEY, PORCELAIN_ZEALOT_STATS_KEY):
            bucket = stats.get(key)
            if isinstance(bucket, list):
                for entry in bucket:
                    _accumulate(entry)

    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        for entry in state_ann:
            _accumulate(entry)
    elif isinstance(state_ann, Mapping):
        bucket = state_ann.get("p2_b6_40_riders")
        if isinstance(bucket, list):
            for entry in bucket:
                _accumulate(entry)

    return delta


def _effective_int_stat(host_or_query: Any, card: Any, stat: str) -> int:
    """Compute effective power/toughness including counters and active pump riders."""
    base: int | None = None
    eff_fn = getattr(host_or_query, f"effective_{stat}", None)
    oid = str(getattr(card, "object_id", "") or "")
    if callable(eff_fn) and oid:
        try:
            val = eff_fn(oid)
            if isinstance(val, int) and not isinstance(val, bool):
                base = val
        except Exception:
            base = None
    if base is None:
        raw = getattr(card, stat, None)
        if isinstance(raw, int) and not isinstance(raw, bool):
            base = raw
        elif isinstance(raw, str) and raw.lstrip("-").isdigit():
            base = int(raw)
    if base is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            raw = ann.get(stat)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, stat, None)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        base = 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus + _rider_deltas(host_or_query, card, stat)


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if isinstance(ann, dict):
        bucket = ann.setdefault("p2_b6_40_riders", [])
        if not isinstance(bucket, list):
            bucket = []
            ann["p2_b6_40_riders"] = bucket
        return bucket
    return []


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.setdefault(key, [])
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _is_battlefield_permanent(card: Any) -> bool:
    return card is not None and getattr(card, "zone", None) == "battlefield"


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    return "creature" in _card_types(host_or_query, card)


def _is_legal_bite_target(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    types = _card_types(host_or_query, card)
    return bool(types & {"creature", "planeswalker", "battle"})


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_own_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_legal_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_tandem_takedown_targets(
    host_or_query: Any,
    excluded_refs: tuple[str, ...] = (),
) -> tuple[str, ...]:
    """Return sorted legal defender refs (creature, planeswalker, or battle)
    excluding ``excluded_refs`` ("another target")."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    excluded = set(excluded_refs)
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and str(card.ref) not in excluded
        and _is_legal_bite_target(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TandemTakedownIntent:
    controller: str
    source_ref: str
    own_creature_refs: tuple[str, ...]
    target_ref: str
    turn_sequence: int
    capability: str = TANDEM_TAKEDOWN_CAPABILITY


@dataclass(frozen=True)
class PorcelainZealotIntent:
    controller: str
    source_ref: str
    target_ref: str
    turn_sequence: int
    capability: str = PORCELAIN_ZEALOT_CAPABILITY


P2_B6_40_INTENT_TYPES = (
    TandemTakedownIntent,
    PorcelainZealotIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _apply_damage_to_permanent(
    host_or_query: Any,
    target: Any,
    amount: int,
    *,
    has_deathtouch: bool = False,
) -> dict[str, int]:
    """Apply ``amount`` noncombat damage to a creature, planeswalker, or battle."""
    applied: dict[str, int] = {}
    if amount <= 0:
        return applied
    types = _card_types(host_or_query, target)
    if "creature" in types:
        target.marked_damage = int(getattr(target, "marked_damage", 0) or 0) + amount
        if has_deathtouch:
            target.deathtouch_damage = True
        applied["marked_damage"] = amount
    if "planeswalker" in types:
        counters = getattr(target, "counters", None)
        if counters is None:
            counters = {}
            setattr(target, "counters", counters)
        current = int(counters.get("loyalty", 0) or 0)
        removed = min(current, amount)
        counters["loyalty"] = max(0, current - amount)
        applied["loyalty_removed"] = removed
    if "battle" in types:
        counters = getattr(target, "counters", None)
        if counters is None:
            counters = {}
            setattr(target, "counters", counters)
        current = int(counters.get("defense", 0) or 0)
        removed = min(current, amount)
        counters["defense"] = max(0, current - amount)
        applied["defense_removed"] = removed
    return applied


def _execute_tandem_takedown(
    sink: Any,
    intent: TandemTakedownIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller

    legal_own_cards: list[Any] = []
    seen_own: set[str] = set()
    for ref in intent.own_creature_refs[:2]:
        if ref in seen_own:
            continue
        seen_own.add(ref)
        card = _card_by_object_id_or_ref(sink, ref)
        if (
            card is not None
            and getattr(card, "controller", None) == actor
            and _is_legal_battlefield_creature(sink, card)
        ):
            legal_own_cards.append(card)

    target_card = _card_by_object_id_or_ref(sink, intent.target_ref)
    target_legal = (
        target_card is not None
        and str(getattr(target_card, "ref", "")) not in {str(c.ref) for c in legal_own_cards}
        and _is_legal_bite_target(sink, target_card)
    )

    # CR 608.2b: if all chosen targets became illegal, spell fizzles.
    if not legal_own_cards and not target_legal:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "own_creature_refs": list(intent.own_creature_refs),
            "target_ref": intent.target_ref,
            "pumped_refs": [],
            "damage_dealt": {},
            "total_damage": 0,
            "turn_sequence": intent.turn_sequence,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            TANDEM_TAKEDOWN_EVENT,
            f"{TANDEM_TAKEDOWN_NAME}: fizzled (all targets illegal)",
            details,
        )
        return actor, details

    pstate = getattr(state, "players", {}).get(actor)
    stats_bucket = _ensure_stats_list(pstate, TANDEM_TAKEDOWN_STATS_KEY) if pstate is not None else None
    ann_list = _ensure_annotations_list(state)

    pumped_refs: list[str] = []
    for own_card in legal_own_cards:
        rider_seq = len(stats_bucket) if stats_bucket is not None else len(ann_list)
        rider = {
            "kind": TANDEM_TAKEDOWN_PUMP_ANNOTATION,
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_object_id": str(getattr(own_card, "object_id", "") or ""),
            "target_ref": str(own_card.ref),
            "power_delta": 1,
            "toughness_delta": 0,
            "granted_keywords": [],
            "expires": "end_of_turn",
            "turn_sequence": intent.turn_sequence,
            "rider_seq": rider_seq,
        }
        if stats_bucket is not None:
            stats_bucket.append(rider)
        ann_list.append(dict(rider))
        pumped_refs.append(str(own_card.ref))

    damage_dealt: dict[str, int] = {}
    total_damage = 0
    if target_legal and target_card is not None:
        for own_card in legal_own_cards:
            own_power = _effective_int_stat(sink, own_card, "power")
            if own_power <= 0:
                damage_dealt[str(own_card.ref)] = 0
                continue
            own_has_dt = "deathtouch" in _card_keywords_lower(sink, own_card)
            _apply_damage_to_permanent(
                sink,
                target_card,
                own_power,
                has_deathtouch=own_has_dt,
            )
            damage_dealt[str(own_card.ref)] = own_power
            total_damage += own_power

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "own_creature_refs": list(intent.own_creature_refs),
        "target_ref": intent.target_ref,
        "target_legal": target_legal,
        "pumped_refs": pumped_refs,
        "damage_dealt": damage_dealt,
        "total_damage": total_damage,
        "turn_sequence": intent.turn_sequence,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        TANDEM_TAKEDOWN_EVENT,
        f"{TANDEM_TAKEDOWN_NAME}: pumped {len(pumped_refs)}, total_damage={total_damage}",
        details,
    )
    return actor, details


def _execute_porcelain_zealot(
    sink: Any,
    intent: PorcelainZealotIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)

    if (
        target is None
        or getattr(target, "controller", None) != actor
        or not _is_legal_battlefield_creature(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "has_toxic": False,
            "power_delta": 0,
            "toughness_delta": 0,
            "turn_sequence": intent.turn_sequence,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            PORCELAIN_ZEALOT_EVENT,
            f"{PORCELAIN_ZEALOT_NAME}: fizzled (target {intent.target_ref} not a legal creature you control)",
            details,
        )
        return actor, details

    has_toxic = card_has_toxic(sink, target)
    bonus = 2 if has_toxic else 1

    pstate = getattr(state, "players", {}).get(actor)
    stats_bucket = _ensure_stats_list(pstate, PORCELAIN_ZEALOT_STATS_KEY) if pstate is not None else None
    ann_list = _ensure_annotations_list(state)
    rider_seq = len(stats_bucket) if stats_bucket is not None else len(ann_list)
    rider = {
        "kind": PORCELAIN_ZEALOT_PUMP_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "power_delta": bonus,
        "toughness_delta": bonus,
        "has_toxic": has_toxic,
        "granted_keywords": [],
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
        "rider_seq": rider_seq,
    }
    if stats_bucket is not None:
        stats_bucket.append(rider)
    ann_list.append(dict(rider))

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "has_toxic": has_toxic,
        "power_delta": bonus,
        "toughness_delta": bonus,
        "turn_sequence": intent.turn_sequence,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        PORCELAIN_ZEALOT_EVENT,
        f"{PORCELAIN_ZEALOT_NAME}: gave {target.ref} +{bonus}/+{bonus} until end of turn (toxic={has_toxic})",
        details,
    )
    return actor, details


def execute_p2_b6_40_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TandemTakedownIntent):
        return _execute_tandem_takedown(sink, intent)
    if isinstance(intent, PorcelainZealotIntent):
        return _execute_porcelain_zealot(sink, intent)
    raise TypeError(f"Unsupported p2_b6_40 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_40_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_40_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
