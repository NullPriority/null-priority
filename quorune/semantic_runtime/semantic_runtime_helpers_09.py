"""Shared card-property and battlefield predicate helpers (Wave 16).

Extracted from ``quorune/semantic_runtime/`` modules to eliminate duplicate
card-property lookups, effective-characteristic reads, and battlefield
predicate helpers while preserving exact fallback order and semantics.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any


def _parse_int_stat(raw: Any, *, strip_str: bool = False) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        text = raw.strip() if strip_str else raw
        if text.lstrip("-").isdigit():
            return int(text)
    return None


def _counter_net(card: Any) -> int:
    counters = getattr(card, "counters", None) or {}
    if not isinstance(counters, Mapping):
        return 0
    plus = counters.get("+1/+1", 0)
    minus = counters.get("-1/-1", 0)
    p_val = int(plus or 0) if not isinstance(plus, bool) else 0
    m_val = int(minus or 0) if not isinstance(minus, bool) else 0
    return p_val - m_val


def shared_card_by_ref(
    host_or_state: Any,
    ref: str | None,
    *,
    unwrap_state: bool = False,
    match_object_id: bool = False,
    direct_lookup_first: bool = False,
    direct_lookup_fallback: bool = False,
    stringify: bool = False,
    return_oid: bool = False,
    require_mapping: bool = False,
) -> Any | None:
    """Find a card in ``state.cards.values()`` matching ``ref``."""
    if not ref:
        return (None, None) if return_oid else None
    state = getattr(host_or_state, "state", host_or_state) if unwrap_state else host_or_state
    cards = getattr(state, "cards", None)
    if require_mapping and not isinstance(cards, Mapping):
        return (None, None) if return_oid else None
    if not cards:
        return (None, None) if return_oid else None
    if direct_lookup_first and isinstance(cards, Mapping):
        direct = cards.get(ref)
        if direct is not None:
            return (str(getattr(direct, "object_id", ref)), direct) if return_oid else direct
    needle = str(ref) if stringify else ref
    for oid, card in cards.items():
        c_ref = getattr(card, "ref", None)
        if (str(c_ref) if stringify else c_ref) == needle:
            return (str(oid), card) if return_oid else card
        if match_object_id:
            c_oid = getattr(card, "object_id", None)
            if (str(c_oid) if stringify else c_oid) == needle:
                return (str(oid), card) if return_oid else card
    if direct_lookup_fallback and isinstance(cards, Mapping):
        fallback = cards.get(ref)
        if fallback is not None:
            return (str(getattr(fallback, "object_id", ref)), fallback) if return_oid else fallback
    return (None, None) if return_oid else None


def shared_is_on_battlefield(
    card: Any,
    *,
    casefold: bool = False,
) -> bool:
    """Return True iff ``card`` is on the battlefield and not phased out."""
    if card is None:
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    zone = getattr(card, "zone", "")
    if casefold:
        return str(zone or "").casefold() == "battlefield"
    return zone == "battlefield"


def shared_lookup_card_record(
    host_or_db: Any,
    card: Any,
    *,
    db_is_direct: bool = False,
    db_attrs: tuple[str, ...] = ("card_db",),
    check_engine_db: bool = False,
    skip_tokens: bool = False,
    lookup_order: tuple[tuple[str, str], ...] = (
        ("by_oracle_id", "oracle_id"),
        ("lookup", "name"),
    ),
    catch_all: bool = True,
    resolve_db_fn: Callable[[Any], Any] | None = None,
    check_card_record_attr: bool = False,
) -> Any | None:
    """Look up a card database record using ordered method/key pairs."""
    if card is None:
        return None
    if check_card_record_attr:
        attached = getattr(card, "card_record", None) or getattr(card, "record", None)
        if attached is not None:
            return attached
    if skip_tokens and getattr(card, "is_token", False):
        return None
    if resolve_db_fn is not None:
        db = resolve_db_fn(host_or_db)
    elif db_is_direct:
        db = host_or_db
    else:
        db = None
        for attr in db_attrs:
            db = getattr(host_or_db, attr, None)
            if db is not None:
                break
        if db is None and check_engine_db:
            engine = getattr(host_or_db, "engine", None)
            db = getattr(engine, "card_db", None)
    if db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    args = {
        "oracle_id": str(oracle_id) if oracle_id else "",
        "oracle_id_raw": oracle_id,
        "name": str(name) if name else "",
        "printed_name": getattr(card, "printed_name", None) or "",
    }
    for method_name, key_name in lookup_order:
        arg = args.get(key_name)
        if not arg:
            continue
        fn = getattr(db, method_name, None)
        if not callable(fn):
            continue
        if catch_all:
            try:
                rec = fn(arg)
                if rec is not None:
                    return rec
            except Exception:
                continue
        else:
            rec = fn(arg)
            if rec is not None:
                return rec
    return None


def _card_name_from_source(
    host_or_query: Any,
    card: Any,
    source: str,
    record_for_fn: Callable[[Any, Any], Any] | None,
) -> tuple[bool, str]:
    if source == "eff":
        eff = getattr(host_or_query, "_effective_card_data", None)
        if callable(eff):
            try:
                data = eff(card)
                if isinstance(data, Mapping):
                    val = data.get("name")
                    if isinstance(val, str) and val.strip():
                        return True, val.strip()
            except Exception:
                pass
    elif source == "ann":
        anns = getattr(card, "annotations", None)
        if isinstance(anns, Mapping):
            val = anns.get("name")
            if isinstance(val, str) and val.strip():
                return True, val.strip()
    elif source == "ann_strict":
        anns = getattr(card, "annotations", None)
        if isinstance(anns, Mapping):
            val = anns.get("name")
            if isinstance(val, str):
                return True, val.strip()
    elif source == "ann_override":
        anns = getattr(card, "annotations", None)
        if isinstance(anns, Mapping):
            override = anns.get("name_override") or anns.get("copied_name")
            if isinstance(override, str) and override:
                return True, override
    elif source == "printed":
        val = getattr(card, "printed_name", None)
        if isinstance(val, str) and val.strip():
            return True, val.strip()
    elif source == "name":
        val = getattr(card, "name", None)
        if isinstance(val, str) and val.strip():
            return True, val.strip()
    elif source == "printed_or_name":
        val = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if val:
            return True, str(val)
    elif source == "db":
        oracle_id = getattr(card, "oracle_id", None)
        card_db = getattr(host_or_query, "card_db", None)
        if oracle_id and card_db is not None:
            by_oid = getattr(card_db, "by_oracle_id", None)
            if callable(by_oid):
                try:
                    entry = by_oid(oracle_id)
                    val = getattr(entry, "name", None)
                    if isinstance(val, str) and val.strip():
                        return True, val.strip()
                except Exception:
                    pass
    elif source == "rec" and record_for_fn is not None:
        rec = record_for_fn(host_or_query, card)
        if rec is not None:
            val = getattr(rec, "name", None)
            if isinstance(val, str) and val.strip():
                return True, val.strip()
    return False, ""


def shared_card_name_query(
    host_or_query: Any,
    card: Any,
    *,
    sources: tuple[str, ...] = ("printed", "ann", "db"),
    check_face_down: bool = False,
    record_for_fn: Callable[[Any, Any], Any] | None = None,
) -> str:
    """Resolve a card's display name across ordered metadata sources."""
    if card is None:
        return ""
    if check_face_down:
        anns = getattr(card, "annotations", None)
        if isinstance(anns, Mapping) and anns.get("face_down") is True:
            return ""
    for source in sources:
        hit, value = _card_name_from_source(host_or_query, card, source, record_for_fn)
        if hit:
            return value
    return ""


def shared_has_keyword_local(
    card: Any, keyword: str, *, host_or_query: Any = None,
    record_for_fn: Callable[[Any, Any], Any] | None = None, db: Any = None,
    check_card_flag: bool = False, check_granted_attr: bool = False,
    check_effective_data: bool = False, check_effective_keywords: bool = False,
    strip: bool = False, ann_truthy: bool = False, ann_first: bool = True,
) -> bool:
    """Return True iff ``card`` has ``keyword`` across configured metadata sources."""
    needle = keyword.casefold()
    norm = (lambda k: str(k).strip().casefold()) if strip else (lambda k: str(k).casefold())
    _seq = lambda s: isinstance(s, (list, tuple, set, frozenset)) and any(norm(k) == needle for k in s)
    if check_effective_keywords and host_or_query is not None:
        kw_fn = getattr(host_or_query, "_effective_keywords", None)
        if callable(kw_fn):
            try:
                if _seq(kw_fn(card)):
                    return True
            except Exception:
                pass
    if check_card_flag and bool(getattr(card, needle, False)):
        return True
    anns = getattr(card, "annotations", None)
    ann_hit = isinstance(anns, Mapping) and (
        (bool(anns.get(needle)) if ann_truthy else (anns.get(needle) is True)) or _seq(anns.get("keywords"))
    )
    attrs = ("keywords", "granted_keywords") if check_granted_attr else ("keywords",)
    attr_hit = any(_seq(getattr(card, a, None)) for a in attrs)
    if (ann_first and ann_hit) or attr_hit or (not ann_first and ann_hit):
        return True
    if check_effective_data and host_or_query is not None and callable(getattr(host_or_query, "_effective_card_data", None)):
        data = host_or_query._effective_card_data(card)
        if isinstance(data, Mapping) and _seq(data.get("keywords")):
            return True
    if record_for_fn is not None and host_or_query is not None:
        rec = record_for_fn(host_or_query, card)
        if rec is not None and _seq(getattr(rec, "keywords", None)):
            return True
    if db is not None and (name := getattr(card, "printed_name", None) or getattr(card, "name", None)):
        if callable(getattr(db, "lookup", None)):
            try:
                rec = db.lookup(name)
                if rec is not None and _seq(getattr(rec, "keywords", None)):
                    return True
            except Exception:
                pass
    return False


def shared_legal_battlefield_creatures(
    host_or_query: Any, *,
    resolve_state_fn: Callable[[Any], Any], is_creature_fn: Callable[[Any, Any], bool],
    on_battlefield_fn: Callable[[Any], bool] | None = None,
    check_phased_out: bool = False, return_refs: bool = False, dedupe: bool = False,
) -> tuple[Any, ...]:
    """Return sorted battlefield creatures (or their refs)."""
    cards = getattr(resolve_state_fn(host_or_query), "cards", None) or {}
    out: list[Any] = []
    seen: set[str] = set()
    for card in cards.values():
        if not (on_battlefield_fn(card) if on_battlefield_fn is not None else getattr(card, "zone", None) == "battlefield"):
            continue
        if (check_phased_out and bool(getattr(card, "phased_out", False))) or not is_creature_fn(host_or_query, card):
            continue
        if return_refs:
            ref = str(getattr(card, "ref", "") or "")
            if ref and (not dedupe or ref not in seen):
                seen.add(ref)
                out.append(ref)
        else:
            out.append(card)
    out.sort(key=(lambda r: r) if return_refs else (lambda c: str(getattr(c, "ref", ""))))
    return tuple(out)


def shared_legal_zone_card_refs(
    host_or_query: Any, seat: str, zone: str, *,
    resolve_state_fn: Callable[[Any], Any], filter_fn: Callable[[Any, Any], bool] | None = None,
    sort: bool = True, dedupe: bool = True, fallback_scan: bool = False,
    require_card_zone: bool = False, excluded_refs: frozenset[str] = frozenset(),
) -> tuple[str, ...]:
    """Return refs of cards in ``seat``'s ``zone`` with optional filtering and fallback scan."""
    state = resolve_state_fn(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    cards = getattr(state, "cards", None) or {}
    if pstate is None and not fallback_scan:
        return ()
    refs: list[str] = []
    seen: set[str] = set()
    def _maybe_add(card: Any) -> None:
        if card is None or (require_card_zone and getattr(card, "zone", None) != zone):
            return
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in excluded_refs or (dedupe and ref in seen):
            return
        if filter_fn is None or filter_fn(host_or_query, card):
            seen.add(ref)
            refs.append(ref)
    for oid in (getattr(pstate, "zones", None) or {}).get(zone) or () if pstate is not None else ():
        _maybe_add(cards.get(oid))
    if fallback_scan and not refs:
        for card in cards.values():
            if getattr(card, "zone", None) == zone and str(getattr(card, "owner", "") or "") == seat:
                _maybe_add(card)
    return tuple(sorted(refs)) if sort else tuple(refs)


