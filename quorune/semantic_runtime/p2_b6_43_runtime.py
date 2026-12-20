"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-283`` (``p2-b6-43``).

Cards covered:
1. Enlarge (``405cd74a-6b44-4a80-b53c-ff1406d8ff45``)
   - ``Target creature gets +7/+7 and gains trample until end of turn. It must
     be blocked this turn if able.``

2. Crypt Rats (``104095ed-55e3-408e-bf70-4fe06bb16d2f``)
   - ``{X}: This creature deals X damage to each creature and each player. Spend
     only black mana on X.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ENLARGE_ORACLE_ID = "405cd74a-6b44-4a80-b53c-ff1406d8ff45"
ENLARGE_NAME = "Enlarge"
ENLARGE_TEMPLATE_ID = "p2-b6-43-enlarge-v1"
ENLARGE_OP = "p2_b6_43_enlarge"
ENLARGE_HANDLER_ID = "choice.p2_b6_43.enlarge.v1"
ENLARGE_CAPABILITY = "spell.enlarge.pump_7_7_trample_must_be_blocked"
ENLARGE_EVENT = "p2.b6_43.enlarge.resolved"
ENLARGE_RIDER_KIND = "p2_b6_43_enlarge_pump"
ENLARGE_STATS_KEY = "p2_b6_43_enlarge_riders"

CRYPT_RATS_ORACLE_ID = "104095ed-55e3-408e-bf70-4fe06bb16d2f"
CRYPT_RATS_NAME = "Crypt Rats"
CRYPT_RATS_TEMPLATE_ID = "p2-b6-43-crypt-rats-v1"
CRYPT_RATS_OP = "p2_b6_43_crypt_rats"
CRYPT_RATS_HANDLER_ID = "choice.p2_b6_43.crypt_rats.v1"
CRYPT_RATS_CAPABILITY = "activated.crypt_rats.x_black_only_damage_all_creatures_players"
CRYPT_RATS_EVENT = "p2.b6_43.crypt_rats.resolved"

P2_B6_43_ORACLE_IDS: dict[str, str] = {
    ENLARGE_NAME: ENLARGE_ORACLE_ID,
    CRYPT_RATS_NAME: CRYPT_RATS_ORACLE_ID,
}

P2_B6_43_OPS: frozenset[str] = frozenset(
    {
        ENLARGE_OP,
        CRYPT_RATS_OP,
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
    if isinstance(oid, str) and oid:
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
    if card is None:
        return keywords
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in ann_kw)
        for kw in ("deathtouch", "lifelink", "trample", "indestructible"):
            if ann.get(kw):
                keywords.add(kw)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in rec_kw)
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        for kw in ("deathtouch", "lifelink", "trample", "indestructible"):
            if kw in ot:
                keywords.add(kw)
    return keywords


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    return "creature" in _card_types(host_or_query, card)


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


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if ann is None:
        new_list: list[dict[str, Any]] = []
        setattr(state, "annotations", new_list)
        return new_list
    if isinstance(ann, dict):
        bucket = ann.setdefault("p2_b6_43_riders", [])
        if not isinstance(bucket, list):
            bucket = []
            ann["p2_b6_43_riders"] = bucket
        return bucket
    return []


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _player_mana_pool(state: Any, seat: str) -> dict[str, int]:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return {}
    pool = getattr(pstate, "mana_pool", None)
    if isinstance(pool, dict):
        return pool
    return {}


# ---------------------------------------------------------------------------
# Public legality & query helpers
# ---------------------------------------------------------------------------

def legal_enlarge_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all legal creature targets on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def enlarge_active_riders_for(host_or_query: Any, target_ref: str) -> list[dict[str, Any]]:
    """Return active Enlarge riders for ``target_ref`` on the current turn."""
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(host_or_query)
    result: list[dict[str, Any]] = []
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None) or {}
        riders = stats.get(ENLARGE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("kind") != ENLARGE_RIDER_KIND:
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            result.append(dict(entry))
    return result


def enlarge_stat_bonus(host_or_query: Any, target_ref: str) -> tuple[int, int]:
    """Return cumulative ``(power_delta, toughness_delta)`` from active Enlarge riders."""
    riders = enlarge_active_riders_for(host_or_query, target_ref)
    p = sum(int(r.get("power_delta", 0) or 0) for r in riders)
    t = sum(int(r.get("toughness_delta", 0) or 0) for r in riders)
    return (p, t)


def has_enlarge_trample(host_or_query: Any, target_ref: str) -> bool:
    """Return True if ``target_ref`` has an active Enlarge trample grant."""
    for r in enlarge_active_riders_for(host_or_query, target_ref):
        granted = r.get("granted_keywords")
        if isinstance(granted, (list, tuple, set, frozenset)) and "trample" in (
            str(k).lower() for k in granted
        ):
            return True
    return False


def must_be_blocked_this_turn(host_or_query: Any, target_ref: str) -> bool:
    """Return True if ``target_ref`` must be blocked this turn if able (CR 509.1c)."""
    return any(bool(r.get("must_be_blocked")) for r in enlarge_active_riders_for(host_or_query, target_ref))


def available_black_mana(host_or_query: Any, controller: str) -> int:
    """Return the amount of black mana (``'B'``) in ``controller``'s mana pool."""
    state = _resolve_state(host_or_query)
    pool = _player_mana_pool(state, controller)
    raw = pool.get("B", 0)
    if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
        return raw
    return 0


def can_activate_crypt_rats(
    host_or_query: Any,
    source_card: Any,
    controller: str,
) -> bool:
    """Return True if ``source_card`` can activate Crypt Rats's ability.

    No tap symbol and no sorcery-speed restriction; requires source on
    battlefield under ``controller``'s control.
    """
    if source_card is None or getattr(source_card, "zone", None) != "battlefield":
        return False
    return getattr(source_card, "controller", None) == controller


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class EnlargeIntent:
    controller: str
    source_ref: str
    target_ref: str
    turn_sequence: int
    capability: str = ENLARGE_CAPABILITY


@dataclass(frozen=True)
class CryptRatsIntent:
    controller: str
    source_ref: str
    x_value: int
    pay_mana: bool = True
    capability: str = CRYPT_RATS_CAPABILITY


P2_B6_43_INTENT_TYPES = (
    EnlargeIntent,
    CryptRatsIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_enlarge(
    sink: Any,
    intent: EnlargeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "applied": False,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            ENLARGE_EVENT,
            f"{ENLARGE_NAME}: fizzled ({intent.target_ref} is not a creature on the battlefield)",
            details,
        )
        return actor, details

    rider = {
        "kind": ENLARGE_RIDER_KIND,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "power_delta": 7,
        "toughness_delta": 7,
        "granted_keywords": ["trample"],
        "must_be_blocked": True,
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, ENLARGE_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "power_delta": 7,
        "toughness_delta": 7,
        "granted_keywords": ["trample"],
        "must_be_blocked": True,
        "applied": True,
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        ENLARGE_EVENT,
        f"{ENLARGE_NAME}: {target.ref} gets +7/+7, gains trample, and must be blocked this turn if able",
        details,
    )
    return actor, details


def _execute_crypt_rats(
    sink: Any,
    intent: CryptRatsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    x = int(intent.x_value)
    if x < 0:
        raise ValueError(f"Crypt Rats X must be non-negative, got {x}")

    mana_spent = 0
    if intent.pay_mana and x > 0:
        pool = _player_mana_pool(state, actor)
        avail_b = pool.get("B", 0)
        if not isinstance(avail_b, int) or isinstance(avail_b, bool) or avail_b < x:
            raise ValueError(
                f"Crypt Rats requires {x} black mana; controller {actor} only has {avail_b} black mana"
            )
        pool["B"] = avail_b - x
        mana_spent = x

    source = _card_by_object_id_or_ref(sink, intent.source_ref)
    source_keywords = _card_keywords_lower(sink, source)
    has_deathtouch = "deathtouch" in source_keywords
    has_lifelink = "lifelink" in source_keywords

    damaged_creatures: list[str] = []
    damaged_players: list[str] = []
    total_damage = 0

    if x > 0:
        cards = getattr(state, "cards", None) or {}
        for card in cards.values():
            if _is_battlefield_creature(sink, card):
                card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + x
                if has_deathtouch and hasattr(card, "deathtouch_damage"):
                    card.deathtouch_damage = True
                damaged_creatures.append(str(getattr(card, "ref", getattr(card, "object_id", ""))))
                total_damage += x

        players = getattr(state, "players", None) or {}
        for seat, pstate in players.items():
            if not bool(getattr(pstate, "in_game", True)):
                continue
            life = getattr(pstate, "life", None)
            if isinstance(life, int) and not isinstance(life, bool):
                pstate.life = life - x
            damaged_players.append(str(seat))
            total_damage += x

        if has_lifelink and total_damage > 0:
            ctrl_state = players.get(actor)
            if ctrl_state is not None:
                ctrl_life = getattr(ctrl_state, "life", None)
                if isinstance(ctrl_life, int) and not isinstance(ctrl_life, bool):
                    ctrl_state.life = ctrl_life + total_damage

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "x_value": x,
        "mana_spent_black": mana_spent,
        "damaged_creatures": sorted(damaged_creatures),
        "damaged_players": sorted(damaged_players),
        "total_damage": total_damage,
        "lifelink_gained": total_damage if has_lifelink else 0,
    }
    _log_event(
        sink,
        actor,
        CRYPT_RATS_EVENT,
        f"{CRYPT_RATS_NAME}: dealt {x} damage to {len(damaged_creatures)} creature(s) and {len(damaged_players)} player(s)",
        details,
    )
    return actor, details


def execute_p2_b6_43_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, EnlargeIntent):
        return _execute_enlarge(sink, intent)
    if isinstance(intent, CryptRatsIntent):
        return _execute_crypt_rats(sink, intent)
    raise TypeError(f"Unsupported p2_b6_43 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_43_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_43_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
