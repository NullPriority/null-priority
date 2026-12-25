"""Shared card-property and battlefield predicate helpers (Wave 16).

Extracted from ``quorune/semantic_runtime/`` modules to eliminate duplicate
card-property lookups, effective-characteristic reads, and battlefield
predicate helpers while preserving exact fallback order and semantics.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
import re
from typing import Any

from ..characteristic_evaluation import type_parts

_WUBRG: tuple[str, ...] = ("W", "U", "B", "R", "G")
_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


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


def _collect_str_set(raw: Any, *, strip: bool = False) -> set[str]:
    out: set[str] = set()
    if isinstance(raw, (list, tuple, set, frozenset)):
        for item in raw:
            val = str(item).strip().lower() if strip else str(item).lower()
            if val or not strip:
                out.add(val)
    return out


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


def shared_is_on_battlefield_in_state(
    state: Any,
    card: Any,
    *,
    check_phased_out: bool = False,
    zone_is_sufficient: bool = False,
    fallback_owner: bool = False,
    match_ref: bool = False,
    scan_all_players: bool = False,
) -> bool:
    """Return True iff ``card`` is on the battlefield according to ``state``."""
    if card is None:
        return False
    if check_phased_out and bool(getattr(card, "phased_out", False)):
        return False
    on_zone = getattr(card, "zone", None) == "battlefield"
    if zone_is_sufficient:
        if on_zone:
            return True
    elif not on_zone:
        return False
    players = getattr(state, "players", None) or {}
    oid = getattr(card, "object_id", None)
    if scan_all_players:
        for player in players.values():
            bf = player.zones.get("battlefield")
            if bf is not None and oid in bf:
                return True
        return False
    ctrl = getattr(card, "controller", None)
    if fallback_owner and not ctrl:
        ctrl = getattr(card, "owner", None)
    player = players.get(ctrl) if ctrl else None
    if player is None:
        return False
    bf = player.zones.get("battlefield", ())
    if oid in bf:
        return True
    if match_ref and getattr(card, "ref", None) in bf:
        return True
    return False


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
    name_fn: Callable[[Any], str] | None = None,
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
    if name_fn is not None:
        name = name_fn(card)
    else:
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


def _type_line_from_db(
    db: Any,
    card: Any,
    *,
    check_face: bool = False,
    check_lookup: bool = False,
    lookup_fallback_name: bool = False,
) -> str:
    if db is None:
        return ""
    oid = getattr(card, "oracle_id", None)
    if oid:
        for method in ("by_oracle_id", "lookup_oracle_id"):
            fn = getattr(db, method, None)
            if not callable(fn):
                continue
            try:
                info = fn(oid)
                if info is not None:
                    if check_face:
                        face = getattr(card, "current_face", None)
                        if face is not None:
                            for f in getattr(info, "faces", None) or ():
                                if getattr(f, "name", None) == face:
                                    return str(getattr(f, "type_line", "") or "")
                    tl = getattr(info, "type_line", None)
                    if isinstance(tl, str) and tl:
                        return tl
            except Exception:
                pass
    if check_lookup:
        name = getattr(card, "printed_name", None)
        if lookup_fallback_name and not name:
            name = getattr(card, "name", None)
        if name and hasattr(db, "lookup"):
            try:
                rec = db.lookup(name)
                if rec is not None and isinstance(getattr(rec, "type_line", None), str):
                    return rec.type_line
            except Exception:
                pass
    return ""


def shared_card_type_line_query(
    host_or_db: Any,
    card: Any,
    *,
    sources: tuple[str, ...] = ("card", "db", "ann"),
    db_is_direct: bool = False,
    check_face: bool = False,
    check_lookup: bool = False,
    lookup_fallback_name: bool = False,
    check_copied: bool = False,
    record_for_fn: Callable[[Any, Any], Any] | None = None,
) -> str:
    """Resolve a card's type line across ordered sources."""
    if card is None:
        return ""
    for source in sources:
        if source == "characteristics_of":
            chars = getattr(host_or_db, "characteristics_of", None)
            if callable(chars):
                try:
                    view = chars(card)
                    tl = getattr(view, "type_line", None)
                    if isinstance(tl, str) and tl.strip():
                        return tl
                except Exception:
                    pass
        elif source == "card":
            tl = getattr(card, "type_line", None)
            if isinstance(tl, str) and tl:
                return tl
        elif source == "card_attr":
            sub = getattr(card, "card", None)
            if sub is not None:
                tl = getattr(sub, "type_line", None)
                if isinstance(tl, str) and tl:
                    return tl
        elif source == "record_attr":
            rec = getattr(card, "card_record", None) or getattr(card, "record", None)
            if rec is not None:
                tl = getattr(rec, "type_line", None)
                if isinstance(tl, str) and tl:
                    return tl
        elif source == "db":
            db = host_or_db if db_is_direct else getattr(host_or_db, "card_db", None)
            tl = _type_line_from_db(
                db,
                card,
                check_face=check_face,
                check_lookup=check_lookup,
                lookup_fallback_name=lookup_fallback_name,
            )
            if tl:
                return tl
        elif source == "db_either":
            db = getattr(host_or_db, "db", None) or getattr(host_or_db, "card_db", None)
            tl = _type_line_from_db(
                db,
                card,
                check_face=check_face,
                check_lookup=check_lookup,
                lookup_fallback_name=lookup_fallback_name,
            )
            if tl:
                return tl
        elif source == "db_get_oid":
            db = getattr(host_or_db, "db", None)
            oid = getattr(card, "oracle_id", None)
            if db is not None and isinstance(oid, str) and oid and callable(getattr(db, "get", None)):
                try:
                    rec = db.get(oid)
                    tl = getattr(rec, "type_line", None) if rec is not None else None
                    if isinstance(tl, str) and tl.strip():
                        return tl
                except Exception:
                    pass
        elif source == "rec" and record_for_fn is not None:
            rec = record_for_fn(host_or_db, card)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        elif source == "host_card_record":
            if callable(getattr(host_or_db, "card_record", None)):
                rec = host_or_db.card_record(card)
                tl = str(getattr(rec, "type_line", None) or "")
                if tl:
                    return tl
        elif source == "eff":
            eff = getattr(host_or_db, "_effective_card_data", None)
            if callable(eff):
                try:
                    data = eff(card)
                    if isinstance(data, Mapping):
                        tl = data.get("type_line")
                        if isinstance(tl, str) and tl.strip():
                            return tl
                except Exception:
                    pass
        elif source == "db_get":
            db = getattr(host_or_db, "card_db", None)
            name = getattr(card, "printed_name", None)
            if db is not None and name and hasattr(db, "get"):
                rec = db.get(name)
                if rec is not None and getattr(rec, "type_line", None):
                    return str(rec.type_line)
        elif source == "ann":
            anns = getattr(card, "annotations", None)
            if isinstance(anns, Mapping):
                tl = anns.get("type_line")
                if isinstance(tl, str) and tl:
                    return tl
                if check_copied:
                    copied = anns.get("copied_characteristics")
                    if isinstance(copied, Mapping):
                        ctl = copied.get("type_line")
                        if isinstance(ctl, str) and ctl:
                            return ctl
    return ""


def shared_effective_card_data_query(
    host_or_query: Any,
    card: Any,
    *,
    token_ann_first: bool = False,
    include_mana: bool = True,
    ann_fallback: bool = False,
    ann_effective_fallback: bool = False,
    minimal: bool = False,
) -> dict[str, Any]:
    """Resolve effective card data dict from host, DB, annotations, or card."""
    annotations = getattr(card, "annotations", None)
    if token_ann_first and isinstance(annotations, Mapping) and annotations.get("is_token"):
        return {
            "name": str(getattr(card, "printed_name", "") or annotations.get("name") or ""),
            "type_line": str(annotations.get("type_line") or getattr(card, "type_line", "") or ""),
            "power": annotations.get("power"),
            "toughness": annotations.get("toughness"),
            "mana_cost": str(annotations.get("mana_cost") or ""),
            "mana_value": annotations.get("mana_value", 0),
            "keywords": list(annotations.get("keywords") or ()),
            "colors": list(annotations.get("colors") or ()),
        }
    getter = getattr(host_or_query, "_effective_card_data", None)
    if callable(getter):
        data = getter(card)
        if isinstance(data, Mapping):
            return dict(data)
    if minimal:
        if hasattr(host_or_query, "card_record"):
            rec = host_or_query.card_record(card)
            if rec is not None:
                return {
                    "name": getattr(rec, "name", ""),
                    "mana_cost": getattr(rec, "mana_cost", "") or "",
                    "type_line": getattr(rec, "type_line", "") or "",
                }
        return {
            "name": getattr(card, "name", ""),
            "mana_cost": getattr(card, "mana_cost", "") or "",
            "type_line": getattr(card, "type_line", "") or "",
        }
    card_db = getattr(host_or_query, "card_db", None)
    name = str(getattr(card, "printed_name", "") or "")
    if card_db is not None and name:
        try:
            rec = card_db.lookup(name)
        except Exception:
            rec = None
        if rec is not None:
            out: dict[str, Any] = {
                "name": rec.name,
                "type_line": rec.type_line or "",
                "power": rec.power,
                "toughness": rec.toughness,
                "keywords": list(getattr(rec, "keywords", ()) or ()),
                "colors": list(getattr(rec, "colors", ()) or ()),
            }
            if include_mana:
                out["mana_cost"] = rec.mana_cost or ""
                out["mana_value"] = rec.mana_value
            return out
    ann_map = annotations if isinstance(annotations, Mapping) else {}
    if ann_fallback:
        out = {
            "name": name,
            "type_line": str(ann_map.get("type_line") or getattr(card, "type_line", "") or ""),
            "power": ann_map.get("power", getattr(card, "printed_power", None)),
            "toughness": ann_map.get("toughness", getattr(card, "printed_toughness", None)),
            "keywords": list(ann_map.get("keywords") or getattr(card, "keywords", ()) or ()),
            "colors": list(ann_map.get("colors") or getattr(card, "colors", ()) or ()),
        }
        if include_mana:
            out["mana_cost"] = str(ann_map.get("mana_cost") or getattr(card, "mana_cost", "") or "")
            out["mana_value"] = ann_map.get("mana_value", getattr(card, "mana_value", None))
        return out
    ann_tl = str(ann_map.get("effective_type_line" if ann_effective_fallback else "type_line") or "")
    out = {
        "name": name,
        "type_line": str(ann_tl or getattr(card, "type_line", "") or "") if ann_effective_fallback else str(getattr(card, "type_line", "") or ann_tl or ""),
        "power": ann_map.get("base_power", getattr(card, "printed_power", None)) if ann_effective_fallback else getattr(card, "printed_power", None),
        "toughness": ann_map.get("base_toughness", getattr(card, "printed_toughness", None)) if ann_effective_fallback else getattr(card, "printed_toughness", None),
        "keywords": list(getattr(card, "keywords", ()) or ()),
        "colors": list(getattr(card, "colors", ()) or ()),
    }
    if include_mana:
        out["mana_cost"] = str(getattr(card, "mana_cost", "") or "")
        out["mana_value"] = getattr(card, "mana_value", None)
    return out


def shared_card_type_set_query(
    host: Any,
    card: Any,
    *,
    kind: str = "types",
    battlefield_only: bool = False,
    chars_keys: tuple[str, ...] = ("types",),
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    type_line_fn: Callable[[Any, Any], str] | None = None,
) -> set[str]:
    """Return casefolded card ``types`` or ``subtypes`` from public query, characteristics, or fallback."""
    public_query = getattr(host, "_public_object_query_result", None)
    if callable(public_query) and (not battlefield_only or getattr(card, "zone", None) == "battlefield"):
        try:
            result = public_query(card)
            vals = getattr(result, kind, None)
            if vals is not None:
                return {str(v).casefold() for v in vals if v}
        except Exception:
            pass
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        for key in chars_keys:
            raw = chars.get(key)
            if raw:
                return {str(v).casefold() for v in raw if v}
        if type_line_fn is None:
            tl = str(chars.get("type_line") or "")
            if tl:
                types, subs, _ = type_parts(tl)
                parts = types if kind == "types" else subs
                return {str(v).casefold() for v in parts if v}
    if type_line_fn is not None:
        tl = type_line_fn(host, card)
    elif record_for_fn is not None:
        rec = record_for_fn(host, card)
        tl = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    else:
        tl = ""
    if tl:
        types, subs, _ = type_parts(tl)
        parts = types if kind == "types" else subs
        return {str(v).casefold() for v in parts if v}
    return set()


def shared_card_subtypes_with_annotations(
    host_or_query: Any,
    card: Any,
    *,
    type_line_fn: Callable[[Any, Any], str],
    ann_keys: tuple[str, ...] = ("added_subtypes", "subtypes"),
    preserve_order: bool = False,
) -> frozenset[str] | tuple[str, ...]:
    """Return lowercase subtypes from type line plus annotation buckets."""
    tl = type_line_fn(host_or_query, card)
    ordered: list[str] = []
    seen: set[str] = set()
    if tl:
        _, subs, _ = type_parts(tl)
        for st in subs:
            val = str(st).lower()
            if val and val not in seen:
                seen.add(val)
                ordered.append(val)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ann_keys:
            raw = ann.get(key)
            if isinstance(raw, (list, tuple, set, frozenset)):
                for st in raw:
                    val = str(st).strip().lower()
                    if val and val not in seen:
                        seen.add(val)
                        ordered.append(val)
    return tuple(ordered) if preserve_order else frozenset(seen)


def shared_card_types_and_subtypes_query(
    host_or_query: Any,
    card: Any,
    *,
    type_line_fn: Callable[[Any, Any], str] | None = None,
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    ann_type_keys: tuple[str, ...] = (),
    ann_subtype_keys: tuple[str, ...] = (),
    split_faces: bool = False,
    em_dash_subtypes: bool = False,
    ann_first: bool = False,
    ann_only_if_no_tl: bool = False,
    return_frozenset: bool = False,
) -> tuple[set[str] | frozenset[str], set[str] | frozenset[str]]:
    """Return lowercase ``(types, subtypes)`` sets/frozensets with configurable layering."""
    if card is None:
        return (frozenset(), frozenset()) if return_frozenset else (set(), set())
    types_out: set[str] = set()
    subs_out: set[str] = set()
    ann = getattr(card, "annotations", None)
    if ann_first and isinstance(ann, Mapping):
        for k in ann_type_keys:
            types_out.update(_collect_str_set(ann.get(k), strip=True))
        for k in ann_subtype_keys:
            subs_out.update(_collect_str_set(ann.get(k), strip=True))
        tl_ann = ann.get("type_line")
        if isinstance(tl_ann, str) and tl_ann.strip():
            t_p, s_p, _ = type_parts(tl_ann)
            types_out.update(t_p)
            subs_out.update(s_p)
    tl = type_line_fn(host_or_query, card) if type_line_fn is not None else ""
    if not tl and record_for_fn is not None:
        rec = record_for_fn(host_or_query, card)
        tl = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if tl:
        segments = tl.split("//") if split_faces else [tl]
        for seg in segments:
            s = seg.strip()
            if not s:
                continue
            if em_dash_subtypes:
                left, _, right = s.partition("\u2014")
                t_p, _, _ = type_parts(left)
                types_out.update(str(t).strip().lower() for t in t_p if t)
                for tok in right.replace("-", " ").split():
                    if tok.strip():
                        subs_out.add(tok.strip().lower())
            else:
                t_p, s_p, _ = type_parts(s)
                types_out.update(t.lower() for t in t_p)
                subs_out.update(st.lower() for st in s_p)
    if not ann_first and isinstance(ann, Mapping) and (not ann_only_if_no_tl or not tl):
        for k in ann_type_keys:
            types_out.update(_collect_str_set(ann.get(k), strip=True))
        for k in ann_subtype_keys:
            subs_out.update(_collect_str_set(ann.get(k), strip=True))
    if return_frozenset:
        return frozenset(types_out), frozenset(subs_out)
    return types_out, subs_out


def shared_is_creature_predicate(
    host_or_query: Any,
    card: Any,
    *,
    type_line_fn: Callable[[Any, Any], str] | None = None,
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    check_ann_is_creature: bool = False,
    check_added_types: bool = False,
    check_copied: bool = False,
    check_raw_types: bool = False,
    check_face_down: bool = False,
    check_ann_types: bool = False,
    check_card_types_attr: bool = False,
) -> bool:
    """Return True if ``card`` has card type Creature under the requested checks."""
    if card is None:
        return False
    if check_face_down and getattr(card, "face_down", False):
        return True
    tl = type_line_fn(host_or_query, card) if type_line_fn is not None else ""
    if tl:
        types, _, _ = type_parts(tl)
        if "creature" in {t.casefold() for t in types}:
            return True
    if check_raw_types:
        raw_types = getattr(card, "types", None)
        if raw_types and "creature" in {str(t).strip().casefold() for t in raw_types}:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if check_ann_is_creature and ann.get("is_creature") is True:
            return True
        if check_ann_types:
            raw = ann.get("types")
            if isinstance(raw, (list, tuple, set, frozenset)):
                if any(str(t).strip().lower() == "creature" for t in raw):
                    return True
        if check_added_types:
            added = ann.get("added_types")
            if isinstance(added, (list, tuple, set, frozenset)):
                if any(str(t).strip().lower() == "creature" for t in added):
                    return True
        if check_copied:
            copied = ann.get("copied_characteristics")
            if isinstance(copied, Mapping):
                ctl = str(copied.get("type_line") or "")
                if ctl and "creature" in type_parts(ctl)[0]:
                    return True
    if record_for_fn is not None:
        rec = record_for_fn(host_or_query, card)
        if rec is not None:
            rec_tl = str(getattr(rec, "type_line", "") or "")
            if rec_tl and "creature" in type_parts(rec_tl)[0]:
                return True
    if check_card_types_attr:
        raw_ct = getattr(card, "card_types", None)
        if isinstance(raw_ct, (list, tuple, set, frozenset)):
            if any(str(t).strip().lower() == "creature" for t in raw_ct):
                return True
    return False


def shared_card_colors_extended(
    host_or_query: Any,
    card: Any,
    *,
    sources: tuple[str, ...] = ("ann", "card", "rec"),
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    wubrg_order: bool = False,
    color_aliases: Mapping[str, str] | None = None,
    check_mana_cost: bool = False,
    include_added_colors: bool = False,
    empty_ann_returns_empty: bool = False,
    return_tuple: bool = False,
    combine_ann_and_card: bool = False,
    mana_cost_fn: Callable[[Any, Any], str] | None = None,
) -> frozenset[str] | tuple[str, ...]:
    """Resolve card colors with optional mana-cost fallback and WUBRG ordering."""
    if card is None:
        return () if return_tuple else frozenset()
    found_list: list[str] = []
    seen: set[str] = set()

    def _add(val: Any) -> None:
        s = str(val).strip().upper()
        if not s:
            return
        if color_aliases is not None:
            s = color_aliases.get(s, "")
            if not s:
                return
        if s not in seen:
            seen.add(s)
            found_list.append(s)

    def _from_mc(mc: Any) -> None:
        if not isinstance(mc, str) or not mc:
            return
        for tok in _MANA_SYMBOL_RE.findall(mc):
            for ch in tok.upper():
                if ch in _WUBRG:
                    _add(ch)

    anns = getattr(card, "annotations", None)
    for source in sources:
        if source == "ann" and isinstance(anns, Mapping):
            raw = anns.get("colors")
            if isinstance(raw, (list, tuple, set, frozenset)):
                for c in raw:
                    _add(c)
                if empty_ann_returns_empty and "colors" in anns:
                    break
            if include_added_colors:
                for c in anns.get("added_colors") or ():
                    _add(c)
            if check_mana_cost and not found_list:
                _from_mc(anns.get("mana_cost"))
        elif source == "card":
            raw = getattr(card, "colors", None)
            if isinstance(raw, (list, tuple, set, frozenset)):
                for c in raw:
                    _add(c)
        elif source == "rec" and record_for_fn is not None:
            rec = record_for_fn(host_or_query, card)
            if rec is not None:
                raw = getattr(rec, "colors", None)
                if isinstance(raw, (list, tuple, set, frozenset)):
                    for c in raw:
                        _add(c)
                if check_mana_cost and not found_list:
                    _from_mc(getattr(rec, "mana_cost", None))
        if found_list and not include_added_colors:
            if not (combine_ann_and_card and source == "ann"):
                break
    if check_mana_cost and not found_list and mana_cost_fn is not None:
        _from_mc(mana_cost_fn(host_or_query, card))
    if wubrg_order:
        ordered = tuple(c for c in _WUBRG if c in seen)
        return ordered if return_tuple else frozenset(ordered)
    return tuple(found_list) if return_tuple else frozenset(seen)


def shared_card_toughness_query(
    host_or_query: Any,
    card: Any,
    *,
    record_for_fn: Callable[[Any, Any], Any],
    use_public_query: bool = False,
    add_counters: bool = False,
    check_override: bool = False,
) -> int:
    """Resolve effective card toughness with optional public query and counters."""
    if check_override:
        ann = getattr(card, "annotations", None) or {}
        if isinstance(ann, Mapping) and "toughness_override" in ann:
            try:
                return int(ann["toughness_override"])
            except (TypeError, ValueError):
                pass
    if use_public_query:
        query_fn = getattr(host_or_query, "_public_object_query_result", None)
        if callable(query_fn):
            try:
                row = query_fn(card, _maximum_layer=None)
                eff_t = getattr(row, "effective_toughness", None)
                if eff_t is not None:
                    return int(eff_t)
            except Exception:
                pass
    raw = getattr(card, "toughness", None) if not check_override else None
    if raw is None:
        rec = record_for_fn(host_or_query, card)
        raw = getattr(rec, "toughness", None) if rec is not None else None
    parsed = _parse_int_stat(raw, strip_str=True)
    base = parsed if parsed is not None else 0
    return base + _counter_net(card) if add_counters else base


def shared_effective_int_stat_with_riders(
    host_or_query: Any,
    card: Any,
    stat: str,
    *,
    record_for_fn: Callable[[Any, Any], Any],
    resolve_state_fn: Callable[[Any], Any] | None = None,
    current_turn_fn: Callable[[Any], Any] | None = None,
    rider_deltas_fn: Callable[[Any, Any, str], int] | None = None,
    short_circuit_eff: bool = True,
    strip_str: bool = False,
) -> int:
    """Compute effective power/toughness including counters and turn-scoped deltas."""
    base: int | None = None
    eff_fn = getattr(host_or_query, f"effective_{stat}", None)
    oid = str(getattr(card, "object_id", "") or "")
    if callable(eff_fn) and oid:
        try:
            val = eff_fn(oid)
            if isinstance(val, int) and not isinstance(val, bool):
                if short_circuit_eff:
                    return val
                base = val
        except Exception:
            base = None
    if base is None:
        for src in (card, getattr(card, "annotations", None), record_for_fn(host_or_query, card)):
            if src is None:
                continue
            raw = src.get(stat) if isinstance(src, Mapping) else getattr(src, stat, None)
            parsed = _parse_int_stat(raw, strip_str=strip_str)
            if parsed is not None:
                base = parsed
                break
    total = (base if base is not None else 0) + _counter_net(card)
    if rider_deltas_fn is not None:
        return total + rider_deltas_fn(host_or_query, card, stat)
    if resolve_state_fn is not None and current_turn_fn is not None:
        state = resolve_state_fn(host_or_query)
        state_ann = getattr(state, "annotations", None)
        if isinstance(state_ann, list):
            cur_turn = current_turn_fn(host_or_query)
            target_ref = str(getattr(card, "ref", "") or "")
            delta_key = f"{stat}_delta"
            for entry in state_ann:
                if not isinstance(entry, Mapping):
                    continue
                if entry.get("target_ref") != target_ref:
                    continue
                if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                    continue
                d = entry.get(delta_key)
                if isinstance(d, int) and not isinstance(d, bool):
                    total += d
    return total


def shared_is_battlefield_creature(
    host_or_query: Any,
    card: Any,
    *,
    check_phased_out: bool = False,
    casefold_zone: bool = False,
    types_fn: Callable[[Any, Any], Any] | None = None,
    type_parts_fn: Callable[[Any, Any], tuple[Any, ...]] | None = None,
    is_creature_fn: Callable[[Any, Any], bool] | None = None,
    card_data_fn: Callable[[Any, Any], Mapping[str, Any]] | None = None,
    check_ann_is_creature: bool = False,
    ann_card_types_fallback: bool = False,
    ann_added_types_fallback: bool = False,
) -> bool:
    """Return True iff ``card`` is a creature currently on the battlefield."""
    if card is None:
        return False
    zone = getattr(card, "zone", None)
    if (str(zone or "").casefold() if casefold_zone else zone) != "battlefield":
        return False
    if check_phased_out and bool(getattr(card, "phased_out", False)):
        return False
    if is_creature_fn is not None:
        return is_creature_fn(host_or_query, card)
    if card_data_fn is not None:
        tl = str(card_data_fn(host_or_query, card).get("type_line") or "")
        return bool(tl) and "creature" in type_parts(tl)[0]
    if type_parts_fn is not None:
        types = type_parts_fn(host_or_query, card)[0]
        if "creature" in types:
            return True
    elif types_fn is not None:
        res = types_fn(host_or_query, card)
        types = res[0] if isinstance(res, tuple) else res
        if "creature" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if check_ann_is_creature and bool(ann.get("is_creature", False)):
            return True
        if ann_card_types_fallback:
            extra = ann.get("card_types") or ()
            if any(str(t).casefold() == "creature" for t in extra):
                return True
        if ann_added_types_fallback:
            extra = ann.get("added_types")
            if isinstance(extra, (list, tuple, set, frozenset)):
                if any(str(t).casefold() == "creature" for t in extra):
                    return True
    return False


def shared_has_keyword_local(
    card: Any, keyword: str, *, host_or_query: Any = None,
    record_for_fn: Callable[[Any, Any], Any] | None = None, db: Any = None,
    check_card_flag: bool = False, check_granted_attr: bool = False,
    check_effective_data: bool = False, check_effective_keywords: bool = False,
    check_state_granted: bool = False, resolve_state_fn: Callable[[Any], Any] | None = None,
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
    if check_state_granted and resolve_state_fn is not None and host_or_query is not None:
        oid, ref = str(getattr(card, "object_id", "") or ""), str(getattr(card, "ref", "") or "")
        for ann in getattr(resolve_state_fn(host_or_query), "annotations", None) or ():
            if isinstance(ann, Mapping) and (ann.get("target_object_id") == oid or ann.get("target_ref") == ref):
                if _seq(ann.get("granted_keywords")):
                    return True
    return False


def shared_card_types_normalized(
    host_or_query: Any,
    card: Any,
    *,
    type_line_fn: Callable[[Any, Any], str] | None = None,
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    check_ann_types: bool = True,
    allowed_types: frozenset[str] | set[str] | None = None,
    tribal_to_kindred: bool = False,
) -> frozenset[str]:
    """Return casefolded card types from type line, record, or annotations."""
    if card is None:
        return frozenset()
    tl = type_line_fn(host_or_query, card) if type_line_fn is not None else ""
    if not tl and record_for_fn is not None:
        rec = record_for_fn(host_or_query, card)
        tl = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    ann = getattr(card, "annotations", None)
    if not tl and isinstance(ann, Mapping):
        tl = str(ann.get("type_line") or "")
    raw_types: list[str] = []
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        raw_types.extend(str(t).casefold() for t in types if str(t))
    elif check_ann_types and isinstance(ann, Mapping):
        for t in ann.get("types") or ():
            val = str(t).casefold()
            if val:
                raw_types.append(val)
    if allowed_types is None and not tribal_to_kindred:
        return frozenset(raw_types)
    out: set[str] = set()
    for t in raw_types:
        if allowed_types is not None and t not in allowed_types:
            continue
        out.add("kindred" if (tribal_to_kindred and t == "tribal") else t)
    return frozenset(out)


def shared_card_type_parts_query(
    host_or_query: Any,
    card: Any,
    *,
    type_line_fn: Callable[[Any, Any], str],
    use_frozenset: bool = False,
    lowercase: bool = True,
    drop_supertypes: bool = False,
) -> tuple[Any, ...]:
    """Parse ``type_line_fn(host_or_query, card)`` into normalized type tuples."""
    tl = type_line_fn(host_or_query, card)
    factory = frozenset if use_frozenset else set
    if not tl:
        return (factory(), factory()) if drop_supertypes else (factory(), factory(), factory())
    parsed = type_parts(tl)
    raw_t, raw_s = parsed[0], parsed[1]
    raw_sup = parsed[2] if len(parsed) >= 3 else ()
    norm = (lambda x: str(x).casefold()) if lowercase else str
    t_out = factory(norm(x) for x in raw_t)
    s_out = factory(norm(x) for x in raw_s)
    if drop_supertypes:
        return t_out, s_out
    return t_out, s_out, factory(norm(x) for x in raw_sup)


def shared_card_has_type(
    host_or_query: Any, card: Any, card_type: str, *,
    effective_data_fn: Callable[[Any, Any], Mapping[str, Any]] | None = None,
    type_line_fn: Callable[[Any, Any], str] | None = None,
    check_earthbent: bool = False, check_added_types: bool = False,
    check_is_flag: bool = False, lowercase: bool = True,
) -> bool:
    """Return True iff ``card`` has ``card_type`` using configured sources."""
    if card is None:
        return False
    target = card_type.lower() if lowercase else card_type
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if check_earthbent and target in ("creature", "land") and ann.get("earthbent"):
            return True
        if check_added_types and isinstance(ann.get("added_types"), (list, tuple, set, frozenset)):
            if target in {str(t).lower() for t in ann["added_types"]}:
                return True
    if type_line_fn is not None:
        tl = type_line_fn(host_or_query, card)
    elif effective_data_fn is not None:
        tl = str(effective_data_fn(host_or_query, card).get("type_line") or getattr(card, "type_line", "") or "")
    else:
        tl = str(getattr(card, "type_line", "") or "")
    if tl and target in type_parts(tl)[0]:
        return True
    return bool(check_is_flag and isinstance(ann, Mapping) and ann.get(f"is_{target.lower()}") is True)


def shared_card_printed_power(
    host_or_query: Any, card: Any, *,
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    missing_value: int | None = 0, non_numeric_value: int = 0, mapping_only: bool = True,
) -> int | None:
    """Parse a card's printed power from card, annotations, or database record."""
    raw = getattr(card, "power", None)
    if raw is None and isinstance(ann := getattr(card, "annotations", None), Mapping if mapping_only else dict):
        raw = ann.get("power")
    if raw is None and record_for_fn is not None and (rec := record_for_fn(host_or_query, card)) is not None:
        raw = getattr(rec, "power", None)
    if raw is None:
        return missing_value
    parsed = _parse_int_stat(raw, strip_str=True)
    return parsed if parsed is not None else non_numeric_value


def shared_creature_effective_power(
    host_or_query: Any, card: Any, *,
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    use_effective_power: bool = False, use_engine_effective: bool = False,
    use_public_query: bool = False, use_chars: bool = False, check_eff_attr: bool = False,
    bonus_keys: tuple[str, ...] = (), include_ueot_delta: bool = False, min_zero: bool = False,
) -> int:
    """Compute a creature's effective power across configured layer/fallback sources."""
    if card is None:
        return 0
    _clamp = (lambda v: max(0, int(v))) if min_zero else int
    if use_effective_power:
        owners = (host_or_query, getattr(host_or_query, "engine", None)) if use_engine_effective else (host_or_query,)
        arg = getattr(card, "object_id", None) if use_engine_effective else card
        for owner in owners:
            ep_fn = getattr(owner, "effective_power", None) if owner is not None else None
            if callable(ep_fn) and arg is not None:
                try:
                    val = ep_fn(arg, _maximum_layer=None)
                    if isinstance(val, (int, float)) and not isinstance(val, bool):
                        return _clamp(val)
                except Exception:
                    pass
    if check_eff_attr and isinstance(ea := getattr(card, "effective_power", None), (int, float)) and not isinstance(ea, bool):
        return _clamp(ea)
    if use_public_query and callable(pq := getattr(host_or_query, "_public_object_query_result", None)):
        try:
            if (val := getattr(pq(card), "power", None)) is not None:
                return _clamp(val)
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    chars = getattr(card, "characteristics", None) if use_chars else None
    raw = chars.get("power") if isinstance(chars, Mapping) else getattr(card, "power", None)
    if raw is None and isinstance(ann, Mapping):
        raw = ann.get("power")
    if raw is None and record_for_fn is not None and (rec := record_for_fn(host_or_query, card)) is not None:
        raw = getattr(rec, "power", None)
    base = _parse_int_stat(raw, strip_str=True)
    if base is None and isinstance(raw, (int, float)) and not isinstance(raw, bool):
        base = int(raw)
    total = (base if base is not None else 0) + _counter_net(card)
    if isinstance(ann, Mapping):
        total += sum(v for k in bonus_keys if isinstance(v := ann.get(k), int) and not isinstance(v, bool))
        if include_ueot_delta and isinstance(ann.get("until_end_of_turn"), Mapping):
            total += int(ann["until_end_of_turn"].get("power_delta") or 0)
    return _clamp(total)


def shared_card_mana_cost(
    host_or_query: Any, card: Any, *,
    sources: tuple[str, ...] = ("card", "ann", "rec"),
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    db: Any = None, default: str | None = "",
) -> str | None:
    """Resolve a card's mana cost string across ordered metadata sources."""
    if card is None:
        return default
    for source in sources:
        mc: Any = None
        if source == "card":
            mc = getattr(card, "mana_cost", None)
        elif source == "ann" and isinstance(ann := getattr(card, "annotations", None), Mapping):
            mc = ann.get("mana_cost")
        elif source == "eff" and callable(eff := getattr(host_or_query, "_effective_card_data", None)):
            try:
                data = eff(card)
                mc = data.get("mana_cost") if isinstance(data, Mapping) else None
            except Exception:
                mc = None
        elif source == "rec" and record_for_fn is not None:
            rec = record_for_fn(host_or_query, card)
            mc = getattr(rec, "mana_cost", None) if rec is not None else None
        elif source == "db" and db is not None and (name := getattr(card, "printed_name", None)) and callable(getattr(db, "lookup", None)):
            try:
                rec = db.lookup(name)
                mc = getattr(rec, "mana_cost", None) if rec is not None else None
            except Exception:
                mc = None
        if isinstance(mc, str) and mc:
            return mc
    return default


def shared_card_keywords(
    host_or_query: Any, card: Any, *,
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    effective_data_fn: Callable[[Any, Any], Mapping[str, Any]] | None = None,
    flag_keys: tuple[str, ...] = (), replace_underscores: bool = False,
    normalize: bool = True, return_type: str = "set",
) -> set[str] | frozenset[str] | tuple[str, ...]:
    """Collect keywords from attributes, effective data, annotations, and record."""
    if card is None:
        return () if return_type == "tuple" else (frozenset() if return_type == "frozenset" else set())
    out: list[str] = []
    def _extend(raw: Any) -> None:
        if isinstance(raw, (list, tuple, set, frozenset)):
            for k in raw:
                if k is None or (not normalize and not k):
                    continue
                s = str(k).strip().casefold() if normalize else str(k)
                if not normalize or s:
                    out.append(s)
    if effective_data_fn is not None:
        _extend(effective_data_fn(host_or_query, card).get("keywords"))
    elif normalize:
        _extend(getattr(card, "keywords", None))
    if isinstance(ann := getattr(card, "annotations", None), Mapping):
        _extend(ann.get("keywords"))
        out.extend(f.replace("_", " ") if replace_underscores else f for f in flag_keys if ann.get(f) is True)
    if record_for_fn is not None and (normalize or not out) and (rec := record_for_fn(host_or_query, card)) is not None:
        _extend(getattr(rec, "keywords", None))
    return tuple(out) if return_type == "tuple" else (frozenset(out) if return_type == "frozenset" else set(out))


def shared_card_mana_value_query(
    host_or_query: Any, card: Any, *,
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    mana_value_from_cost_fn: Callable[[str], Any] | None = None,
    check_ann: bool = False, check_chars: bool = False,
    check_card_attr: bool = True, as_float: bool = False, clamp_nonneg: bool = False,
) -> int | float:
    """Resolve a card's mana value from annotations, characteristics, record, or cost."""
    _fin = (lambda v: float(v)) if as_float else ((lambda v: max(0, int(v))) if clamp_nonneg else int)
    if card is None:
        return 0.0 if as_float else 0
    ann = getattr(card, "annotations", None)
    if check_ann and isinstance(ann, Mapping) and isinstance(raw := ann.get("mana_value"), (int, float)) and not isinstance(raw, bool):
        return _fin(raw)
    if check_chars and isinstance(chars := getattr(card, "characteristics", None), Mapping) and chars.get("mana_value") is not None:
        return _fin(chars["mana_value"])
    if check_card_attr and (mv := getattr(card, "mana_value", None)) is not None:
        return _fin(mv)
    if record_for_fn is not None and (rec := record_for_fn(host_or_query, card)) is not None:
        for attr in ("mana_value", "cmc"):
            raw = getattr(rec, attr, None)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                return _fin(raw)
        if mana_value_from_cost_fn is not None and isinstance(mc := getattr(rec, "mana_cost", None), str) and mc.strip():
            return _fin(mana_value_from_cost_fn(mc))
    if mana_value_from_cost_fn is not None:
        for mc in ((ann.get("mana_cost") if check_ann and isinstance(ann, Mapping) else None), getattr(card, "mana_cost", None)):
            if isinstance(mc, str) and mc.strip():
                return _fin(mana_value_from_cost_fn(mc))
    return 0.0 if as_float else 0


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


def shared_opponent_seats_query(
    host_or_query: Any, actor: str, *,
    resolve_state_fn: Callable[[Any], Any] | None = None, exclude: str | None = None,
    order: str = "sorted", lost_check: bool = False, skip_hexproof_shroud: bool = False,
    ordered_seats_fn: Callable[[Any, str], Iterable[str]] | None = None,
    in_game_fn: Callable[[Any, str], bool] | None = None,
) -> tuple[str, ...]:
    """Return active opponent seats for ``actor`` in deterministic order."""
    state = resolve_state_fn(host_or_query) if resolve_state_fn is not None else host_or_query
    if state is None:
        return ()
    players = getattr(state, "players", None) or {}
    if ordered_seats_fn is not None:
        candidates = list(ordered_seats_fn(state, actor))
    elif order in ("turn", "apnap"):
        raw_order = tuple(str(s) for s in (getattr(state, "turn_order", None) or players.keys()) if str(s))
        if order == "apnap" and actor in raw_order:
            idx = raw_order.index(actor)
            candidates = list(raw_order[idx:] + raw_order[:idx])
        else:
            candidates = list(dict.fromkeys((*raw_order, *(str(k) for k in players.keys())))) if order == "turn" else list(raw_order)
    else:
        candidates = [str(k) for k in players.keys()]
    out: list[str] = []
    for seat in candidates:
        pstate = players.get(seat) if seat and seat != actor and seat != exclude else None
        if pstate is None:
            continue
        active = in_game_fn(host_or_query, seat) if in_game_fn is not None else (
            not (getattr(pstate, "lost", False) or getattr(pstate, "has_lost", False)) if lost_check else bool(getattr(pstate, "in_game", True))
        )
        if not active:
            continue
        if skip_hexproof_shroud and isinstance(stats := getattr(pstate, "stats", None), Mapping):
            if stats.get("hexproof") is True or stats.get("shroud") is True:
                continue
        out.append(seat)
    return tuple(sorted(out)) if order == "sorted" else tuple(out)


def shared_iter_state_cards(
    host_or_query: Any, *, resolve_state_fn: Callable[[Any], Any],
    battlefield_only: bool = False, casefold_zone: bool = False, include_objects: bool = False,
) -> list[Any]:
    """Return cards from ``state.cards`` (optionally filtered to battlefield)."""
    state = resolve_state_fn(host_or_query)
    cards = getattr(state, "cards", None) if state is not None else None
    if isinstance(cards, Mapping):
        items = list(cards.values())
    elif isinstance(cards, (list, tuple)):
        items = list(cards)
    elif include_objects and state is not None:
        objs = getattr(state, "objects", None)
        items = list(objs.values()) if isinstance(objs, Mapping) else (list(objs) if isinstance(objs, (list, tuple)) else [])
    else:
        return []
    if not battlefield_only:
        return items
    return [c for c in items if (str(getattr(c, "zone", "") or "").lower() if casefold_zone else str(getattr(c, "zone", "") or "")) == "battlefield"]


def shared_is_targetable_by(
    card: Any, actor: str, *, keywords: Iterable[str] | None = None,
    check_ann_has_flags: bool = False, fallback_owner: bool = False,
) -> bool:
    """Return True iff ``card`` is not blocked by shroud or opponent hexproof."""
    controller = getattr(card, "controller", None) or (getattr(card, "owner", None) if fallback_owner else None)
    if check_ann_has_flags:
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, Mapping):
            return True
        if ann.get("has_shroud") is True or (ann.get("has_hexproof") is True and controller != actor):
            return False
        keywords = ann.get("keywords") or ()
    kws = {str(k).strip().casefold() for k in (keywords or ())}
    return "shroud" not in kws and not ("hexproof" in kws and controller != actor)


def shared_total_controlled_creature_power(
    host_or_query: Any, controller: str, *, resolve_state_fn: Callable[[Any], Any],
    on_battlefield_fn: Callable[[Any], bool], controller_fn: Callable[[Any], str],
    is_creature_fn: Callable[[Any, Any], bool], power_fn: Callable[[Any, Any], int], sort_oids: bool = False,
) -> int:
    """Sum effective power of battlefield creatures controlled by ``controller``."""
    if not controller:
        return 0
    cards = getattr(resolve_state_fn(host_or_query), "cards", None) or {}
    seq = (cards[oid] for oid in sorted(cards.keys())) if sort_oids else cards.values()
    return sum(power_fn(host_or_query, c) for c in seq if on_battlefield_fn(c) and controller_fn(c) == controller and is_creature_fn(host_or_query, c))
