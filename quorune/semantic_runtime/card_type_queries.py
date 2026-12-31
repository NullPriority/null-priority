"""Card record, type-line, type-parts, and creature-check queries for semantic_runtime."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Mapping as TypingMapping

from ..characteristic_evaluation import type_parts
from .state_access import resolve_card_db


def card_has_type_via_parts(
    host: Any,
    card: Any,
    card_type: str,
    *,
    card_type_line_fn: Callable[[Any, Any], str],
    type_parts_fn: Callable[[str], tuple[Any, Any, Any]],
) -> bool:
    """Return whether ``card`` has ``card_type`` using ``card_type_line_fn`` and ``type_parts_fn``."""
    if card is None:
        return False
    tl = card_type_line_fn(host, card)
    if tl:
        types, _, _ = type_parts_fn(tl)
        return card_type in types
    return False


def card_types_and_subtypes_lower_frozen(
    host_or_query: Any,
    card: Any,
    *,
    card_type_line_fn: Callable[[Any, Any], str],
    type_parts_fn: Callable[[str], tuple[Any, Any, Any]],
) -> tuple[frozenset[str], frozenset[str]]:
    """Return lowercased ``(types, subtypes)`` frozensets directly from ``card_type_line_fn``."""
    tl = card_type_line_fn(host_or_query, card)
    if not tl:
        return frozenset(), frozenset()
    types, subtypes, _ = type_parts_fn(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
    )


def is_card_type_or_annotation_flag(
    host_or_query: Any,
    card: Any,
    card_type: str,
    ann_key: str,
    *,
    card_type_line_fn: Callable[[Any, Any], str],
    type_parts_fn: Callable[[str], tuple[Any, Any, Any]],
) -> bool:
    """Return True if ``card_type`` is in ``type_parts(tl)[0]`` or ``card.annotations[ann_key] is True``."""
    tl = card_type_line_fn(host_or_query, card)
    if tl and card_type in type_parts_fn(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get(ann_key) is True:
        return True
    return False


def card_record_for(
    host_or_query: Any, card: Any, *,
    require_card: bool = False, require_str_oracle_id: bool = False,
    by_oid_mode: str = "callable", by_oid_catch: bool = True, lookup_mode: str = "callable",
) -> Any | None:
    """Resolve a card's DB record via ``by_oracle_id`` then ``lookup``."""
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None or (require_card and card is None):
        return None
    oid = getattr(card, "oracle_id", None)
    if oid and (not require_str_oracle_id or isinstance(oid, str)):
        if by_oid_mode in ("callable", "callable_or_mapping", "mapping"):
            by_oid = getattr(card_db, "by_oracle_id", None)
            if by_oid_mode != "mapping" and callable(by_oid):
                try:
                    rec = by_oid(oid)
                except Exception:
                    if not by_oid_catch:
                        raise
                    rec = None
                if rec is not None:
                    return rec
            elif by_oid_mode in ("callable_or_mapping", "mapping") and isinstance(by_oid, Mapping) and oid in by_oid:
                return by_oid[oid]
        elif by_oid_mode == "direct" or (by_oid_mode == "hasattr" and hasattr(card_db, "by_oracle_id")):
            try:
                rec = card_db.by_oracle_id(oid)
            except Exception:
                if not by_oid_catch:
                    raise
                rec = None
            if rec is not None:
                return rec
    if lookup_mode == "none":
        return None
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    if lookup_mode == "callable":
        lookup = getattr(card_db, "lookup", None)
        if not callable(lookup):
            return None
        try:
            return lookup(name)
        except Exception:
            return None
    if lookup_mode == "hasattr" and not hasattr(card_db, "lookup"):
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _coerce_tl(val: Any, require_str: bool, require_strip: bool, strip_return: bool) -> str:
    if require_str:
        if isinstance(val, str) and (val.strip() if require_strip else bool(val)):
            return val.strip() if strip_return else val
        return ""
    if not val:
        return ""
    text = str(val)
    return "" if (require_strip and not text.strip()) else (text.strip() if strip_return else text)


def _entry_tl(entry: Any, allow_mapping: bool, req_str: bool, req_strip: bool, strip_ret: bool) -> str:
    if entry is None:
        return ""
    val = getattr(entry, "type_line", None)
    if not val and allow_mapping and isinstance(entry, Mapping):
        val = entry.get("type_line")
    return _coerce_tl(val, req_str, req_strip, strip_ret)


def _lookup_db_type_line(
    host: Any, card: Any, *,
    db_attrs: tuple[str, ...], db_fn: Callable[[Any], Any] | None, db_engine_fallback: bool,
    skip_tokens: bool, db_lookups: tuple[str, ...], require_str_oid: bool,
    db_oid_mode: str, db_lookup_mode: str, db_lookup_only_if_rec_none: bool,
    name_fallback_to_name: bool, allow_mapping_entry: bool, db_catch: bool,
    req_str: bool, req_strip: bool, strip_ret: bool,
) -> str:
    db = db_fn(host) if db_fn is not None else None
    if db is None:
        db = next((c for a in db_attrs if (c := getattr(host, a, None)) is not None), None)
    if db is None and db_engine_fallback:
        db = getattr(getattr(host, "engine", None), "card_db", None)
    if db is None or (skip_tokens and getattr(card, "is_token", False)):
        return ""
    oid = getattr(card, "oracle_id", None)
    name = getattr(card, "printed_name", None) or (getattr(card, "name", None) if name_fallback_to_name else None)
    got_oid_rec = False
    for m in db_lookups:
        if m in ("by_oracle_id", "lookup_by_oracle_id", "lookup_oracle_id", "get_by_oracle_id"):
            if not oid or (require_str_oid and not isinstance(oid, str)):
                continue
            fn = getattr(db, m, None)
            if (db_oid_mode == "callable" and not callable(fn)) or (db_oid_mode == "hasattr" and not hasattr(db, m)):
                continue
            try:
                rec = fn(oid) if db_oid_mode == "callable" else getattr(db, m)(oid)
            except Exception:
                if not db_catch:
                    raise
                rec = None
            if rec is not None:
                got_oid_rec = True
                if tl := _entry_tl(rec, allow_mapping_entry, req_str, req_strip, strip_ret):
                    return tl
        elif m == "lookup":
            if (db_lookup_only_if_rec_none and got_oid_rec) or not name:
                continue
            fn = getattr(db, "lookup", None)
            if (db_lookup_mode == "callable" and not callable(fn)) or (db_lookup_mode == "hasattr" and not hasattr(db, "lookup")):
                continue
            try:
                rec = fn(str(name)) if db_lookup_mode == "callable" else db.lookup(str(name))
            except Exception:
                if not db_catch:
                    raise
                rec = None
            if tl := _entry_tl(rec, allow_mapping_entry, req_str, req_strip, strip_ret):
                return tl
    return ""


def card_type_line_ordered(
    host_or_query: Any, card: Any, *,
    steps: tuple[str, ...], record_for_fn: Callable[[Any, Any], Any] | None = None,
    eff_fn: Callable[[Any, Any], Any] | None = None, eff_catch: bool = True,
    ann_keys: tuple[str, ...] = ("type_line",), ann_overlay_key: str | None = None,
    db_attrs: tuple[str, ...] = ("card_db", "db"), db_fn: Callable[[Any], Any] | None = None,
    db_engine_fallback: bool = False, skip_tokens: bool = False,
    db_lookups: tuple[str, ...] = ("by_oracle_id", "lookup"), require_str_oid: bool = False,
    db_oid_mode: str = "callable", db_lookup_mode: str = "callable",
    db_lookup_only_if_rec_none: bool = False, name_fallback_to_name: bool = False,
    allow_mapping_entry: bool = False, db_catch: bool = True,
    require_card: bool = False, require_str: bool = True,
    require_strip: bool = True, strip_return: bool = False,
) -> str:
    """Resolve a card's ``type_line`` across ordered fallback ``steps``."""
    if require_card and card is None:
        return ""
    for step in steps:
        if step == "eff":
            data = eff_fn(host_or_query, card) if eff_fn is not None else None
            if eff_fn is None and callable(eff := getattr(host_or_query, "_effective_card_data", None)):
                try:
                    data = eff(card)
                except Exception:
                    if not eff_catch:
                        raise
                    data = None
            if isinstance(data, Mapping) and (tl := _coerce_tl(data.get("type_line"), require_str, require_strip, strip_return)):
                return tl
        elif step == "chars":
            if isinstance(chars := getattr(card, "characteristics", None), Mapping):
                if tl := _coerce_tl(chars.get("type_line"), require_str, require_strip, strip_return):
                    return tl
        elif step in ("ann", "ann_copied", "ann_copy_overlay", "ann_copy_overrides", "ann_effective", "ann_overlay"):
            ann = getattr(card, "annotations", None)
            if not isinstance(ann, Mapping):
                continue
            if step == "ann":
                for key in ann_keys:
                    if tl := _coerce_tl(ann.get(key), require_str, require_strip, strip_return):
                        return tl
            elif step == "ann_effective":
                if tl := _coerce_tl(ann.get("effective_type_line"), require_str, require_strip, strip_return):
                    return tl
            else:
                subkey = {"ann_copied": "copied_characteristics", "ann_copy_overlay": "copy_overlay", "ann_copy_overrides": "copy_overrides"}.get(step, ann_overlay_key or "")
                sub = ann.get(subkey) if subkey else None
                if isinstance(sub, Mapping) and (tl := _coerce_tl(sub.get("type_line"), require_str, require_strip, strip_return)):
                    return tl
        elif step == "card":
            if tl := _coerce_tl(getattr(card, "type_line", None), require_str, require_strip, strip_return):
                return tl
        elif step in ("card_record_attr", "printing"):
            obj = getattr(card, "card_record" if step == "card_record_attr" else "printing", None)
            if tl := _entry_tl(obj, allow_mapping_entry, require_str, require_strip, strip_return):
                return tl
        elif step == "rec" and record_for_fn is not None:
            if tl := _entry_tl(record_for_fn(host_or_query, card), allow_mapping_entry, require_str, require_strip, strip_return):
                return tl
        elif step == "db":
            tl = _lookup_db_type_line(
                host_or_query, card, db_attrs=db_attrs, db_fn=db_fn,
                db_engine_fallback=db_engine_fallback, skip_tokens=skip_tokens,
                db_lookups=db_lookups, require_str_oid=require_str_oid,
                db_oid_mode=db_oid_mode, db_lookup_mode=db_lookup_mode,
                db_lookup_only_if_rec_none=db_lookup_only_if_rec_none,
                name_fallback_to_name=name_fallback_to_name,
                allow_mapping_entry=allow_mapping_entry, db_catch=db_catch,
                req_str=require_str, req_strip=require_strip, strip_ret=strip_return,
            )
            if tl:
                return tl
        elif step == "card_fallback_str":
            return str(getattr(card, "type_line", "") or "")
    return ""


def _pack_parts(types: Any, subtypes: Any, supertypes: Any, container: str, normalize: str, skip_empty: bool) -> tuple[Any, Any, Any]:
    wrap = set if container == "set" else tuple if container == "tuple" else frozenset
    norm = (lambda x: str(x).casefold()) if normalize == "casefold" else (lambda x: str(x).lower()) if normalize == "lower" else (lambda x: x)
    return tuple(wrap(v for x in seq if (not skip_empty or x) and (v := norm(x)) is not None and (not skip_empty or v)) for seq in (types, subtypes, supertypes))


def card_type_parts_resolved(
    host_or_query: Any, card: Any, *,
    steps: tuple[str, ...], type_parts_fn: Callable[[str], Any],
    type_line_fn: Callable[[Any, Any], str] | None = None,
    record_for_fn: Callable[[Any, Any], Any] | None = None,
    require_card: bool = False, eff_catch: bool = True, eff_require_strip: bool = False,
    ann_parts_fallback: bool = False, container: str = "frozenset",
    normalize: str = "casefold", ann_mapping_cls: type = Mapping,
) -> tuple[Any, Any, Any]:
    """Resolve ``(types, subtypes, supertypes)`` across ordered fallback ``steps``."""
    empty = (set(), set(), set()) if container == "set" else ((), (), ()) if container == "tuple" else (frozenset(), frozenset(), frozenset())
    if require_card and card is None:
        return empty
    type_line = ""
    for step in steps:
        if type_line:
            break
        if step == "eff" and callable(eff := getattr(host_or_query, "_effective_card_data", None)):
            try:
                data = eff(card)
            except Exception:
                if not eff_catch:
                    raise
                data = None
            if isinstance(data, Mapping):
                raw = data.get("type_line")
                type_line = (raw.strip() if isinstance(raw, str) and raw.strip() else "") if eff_require_strip else str(raw or "")
        elif step == "type_line_fn" and type_line_fn is not None:
            type_line = type_line_fn(host_or_query, card)
        elif step == "rec" and record_for_fn is not None:
            rec = record_for_fn(host_or_query, card)
            type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
        elif step == "ann" and isinstance(ann := getattr(card, "annotations", None), ann_mapping_cls):
            type_line = str(ann.get("type_line") or "")
        elif step == "card":
            type_line = str(getattr(card, "type_line", "") or "")
    if type_line:
        return _pack_parts(*type_parts_fn(type_line), container, normalize, False)
    if ann_parts_fallback and isinstance(ann := getattr(card, "annotations", None), ann_mapping_cls):
        return _pack_parts(ann.get("types") or (), ann.get("subtypes") or (), ann.get("supertypes") or (), container, "casefold" if normalize == "none" else normalize, True)
    return empty


def _merge_mapping_type_parts(mapping: Mapping[str, Any], type_parts_fn: Callable[[str], Any]) -> tuple[set[str], set[str], set[str]]:
    t_set, s_set, sup_set = set(), set(), set()
    for key, bucket in (("types", t_set), ("subtypes", s_set), ("supertypes", sup_set)):
        if vals := mapping.get(key):
            bucket |= {str(v).casefold() for v in vals if v}
    if tl := str(mapping.get("type_line") or ""):
        for raw, bucket in zip(type_parts_fn(tl), (t_set, s_set, sup_set)):
            bucket |= {str(x).casefold() for x in raw if x}
    return t_set, s_set, sup_set


def card_type_parts_merged(
    host: Any, card: Any, *,
    sources: tuple[str, ...], type_parts_fn: Callable[[str], Any],
    require_supertypes_for_return: bool = False, fallback_mode: str = "card_db_lookup",
) -> tuple[set[str], set[str], set[str]]:
    """Return merged casefolded ``(types, subtypes, supertypes)`` sets from layered sources."""
    for source in sources:
        mapping: Any = None
        if source == "eff" and callable(eff_fn := getattr(host, "_effective_card_data", None)):
            try:
                mapping = eff_fn(card)
            except Exception:
                mapping = None
        elif source != "eff":
            mapping = getattr(card, "characteristics" if source in ("chars", "chars_or_ann") else "annotations", None)
            if source == "chars_or_ann" and not isinstance(mapping, Mapping):
                mapping = getattr(card, "annotations", None)
        if isinstance(mapping, Mapping):
            t_set, s_set, sup_set = _merge_mapping_type_parts(mapping, type_parts_fn)
            if t_set or s_set or (require_supertypes_for_return and sup_set):
                return t_set, s_set, sup_set
    tl = ""
    if fallback_mode == "card_tl_ann_db":
        tl = str(getattr(card, "type_line", "") or "")
        if not tl and isinstance(ann := getattr(card, "annotations", None), Mapping):
            tl = str(ann.get("type_line") or "")
        if not tl:
            lookup = getattr(getattr(host, "db", None), "lookup", None)
            name = str(getattr(card, "printed_name", "") or "")
            if callable(lookup) and name:
                try:
                    tl = str(getattr(lookup(name), "type_line", "") or "")
                except Exception:
                    tl = ""
    elif fallback_mode == "card_db_lookup":
        card_db = getattr(host, "card_db", None)
        if card_db is not None and not getattr(card, "is_token", False):
            name = getattr(card, "printed_name", None) or getattr(card, "name", None)
            if name and hasattr(card_db, "lookup"):
                try:
                    rec = card_db.lookup(str(name))
                    tl = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
                except Exception:
                    tl = ""
    return _pack_parts(*type_parts_fn(tl), "set", "casefold", True) if tl else (set(), set(), set())


def is_creature_card_checked(
    host_or_query: Any, card: Any, *,
    type_line_fn: Callable[[Any, Any], str], type_parts_fn: Callable[[str], Any],
    require_card: bool = False, require_battlefield: bool = False,
    check_card_tl_fallback: bool = False, split_double_face: bool = False,
    check_ann_types: bool = False,
    check_ann_added_types: bool = False,
) -> bool:
    """Return True if ``card`` is a creature according to enabled checks."""
    if (require_card and card is None) or (require_battlefield and getattr(card, "zone", None) != "battlefield"):
        return False
    tl = type_line_fn(host_or_query, card)
    if not tl and check_card_tl_fallback:
        tl = str(getattr(card, "type_line", "") or "")
    if tl:
        if split_double_face:
            return any("creature" in type_parts_fn(ln.partition("\u2014")[0].partition("--")[0])[0] for ln in str(tl).split("//"))
        if any(str(t).lower() == "creature" for t in type_parts_fn(tl)[0]):
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for enabled, key, do_strip in ((check_ann_types, "types", False), (check_ann_added_types, "added_types", True)):
            if enabled and isinstance(vals := ann.get(key), (list, tuple, set, frozenset)):
                if any((str(t).strip().lower() if do_strip else str(t).lower()) == "creature" for t in vals):
                    return True
    return False


# --- P4 canonical card record, type-line, keyword, and predicate queries ---


def card_record_for_oid_hasattr(host_or_query: Any, card: Any) -> Any | None:
    return card_record_for(host_or_query, card, by_oid_mode="hasattr", lookup_mode="direct")


def card_record_for_name_lookup(host_or_query: Any, card: Any) -> Any | None:
    return card_record_for(host_or_query, card, by_oid_mode="none", lookup_mode="direct")


def card_record_for_oid_callable(host_or_query: Any, card: Any) -> Any | None:
    return card_record_for(host_or_query, card, by_oid_mode="callable", lookup_mode="direct")


def card_record_for_str_oid_hasattr(host_or_query: Any, card: Any) -> Any | None:
    return card_record_for(
        host_or_query, card, require_str_oracle_id=True, by_oid_mode="hasattr", lookup_mode="direct",
    )


def card_db_entry_by_oracle_id(host_or_query: Any, card: Any) -> Any | None:
    return card_record_for(
        host_or_query, card, require_card=True, by_oid_mode="callable", lookup_mode="none",
    )


def lookup_card_record_multi(host_or_query: Any, card: Any) -> Any | None:
    db = getattr(host_or_query, "card_db", None) or getattr(host_or_query, "db", None)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    name = str(getattr(card, "printed_name", "") or getattr(card, "name", "") or "")
    for fn_name, arg in (
        ("by_oracle_id", oracle_id), ("get_by_oracle_id", oracle_id),
        ("lookup", name), ("by_name", name), ("get", name),
    ):
        if not arg:
            continue
        fn = getattr(db, fn_name, None)
        if callable(fn):
            try:
                rec = fn(arg)
                if rec is not None:
                    return rec
            except Exception:
                continue
    return None


def lookup_card_record_with_attr(host_or_query: Any, card: Any) -> Any | None:
    rec = getattr(card, "card_record", None) or getattr(card, "record", None)
    if rec is not None:
        return rec
    db = resolve_card_db(host_or_query)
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


def effective_card_data(host_or_query: Any, card: Any) -> dict[str, Any]:
    getter = getattr(host_or_query, "_effective_card_data", None)
    if callable(getter):
        data = getter(card)
        if isinstance(data, Mapping):
            return dict(data)
    card_db = getattr(host_or_query, "card_db", None)
    name = str(getattr(card, "printed_name", "") or "")
    if card_db is not None and name:
        try:
            rec = card_db.lookup(name)
        except Exception:
            rec = None
        if rec is not None:
            return {
                "name": rec.name, "type_line": rec.type_line or "",
                "power": rec.power, "toughness": rec.toughness,
                "keywords": list(getattr(rec, "keywords", ()) or ()),
                "colors": list(getattr(rec, "colors", ()) or ()),
            }
    return {
        "name": name, "type_line": str(getattr(card, "type_line", "") or ""),
        "power": getattr(card, "printed_power", None),
        "toughness": getattr(card, "printed_toughness", None),
        "keywords": list(getattr(card, "keywords", ()) or ()),
        "colors": list(getattr(card, "colors", ()) or ()),
    }


def card_type_line_eff_ann_card_db(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = getattr(host, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def card_type_line_ann_db_oid(host_or_query: Any, card: Any) -> str:
    return card_type_line_ordered(
        host_or_query, card, steps=("ann", "db"), require_card=True,
        db_attrs=("card_db",), db_lookups=("by_oracle_id",), db_oid_mode="callable",
        require_str=True, require_strip=True,
    )


def _card_type_line_eff_ann_card(host_or_query: Any, card: Any) -> str:
    return card_type_line_ordered(
        host_or_query, card, steps=("eff", "ann", "card"),
        eff_catch=False, require_str=True, require_strip=True,
    )


def _card_type_line_ann_rec_oid_hasattr(host_or_query: Any, card: Any) -> str:
    return card_type_line_ordered(
        host_or_query, card, steps=("ann", "rec"), record_for_fn=card_record_for_oid_hasattr,
        require_card=True, require_str=True, require_strip=False,
    )


def card_type_line_card_ann_rec_oid_hasattr(host_or_query: Any, card: Any) -> str:
    return card_type_line_ordered(
        host_or_query, card, steps=("card", "ann", "rec"), record_for_fn=card_record_for_oid_hasattr,
        require_card=True, require_str=True, require_strip=False,
    )


def card_type_line_card_ann_rec_name(host_or_query: Any, card: Any) -> str:
    return card_type_line_ordered(
        host_or_query, card, steps=("card", "ann", "rec"), record_for_fn=card_record_for_name_lookup,
        require_card=True, require_str=True, require_strip=False,
    )


def card_type_line_ann_rec_name(host_or_query: Any, card: Any) -> str:
    return card_type_line_ordered(
        host_or_query, card, steps=("ann", "rec"), record_for_fn=card_record_for_name_lookup,
        require_card=True, require_str=True, require_strip=False,
    )


def card_type_line_card_ann_rec_str_oid(host_or_query: Any, card: Any) -> str:
    return card_type_line_ordered(
        host_or_query, card, steps=("card", "ann", "rec"), record_for_fn=card_record_for_str_oid_hasattr,
        require_card=True, require_str=True, require_strip=False,
    )


def card_type_line_copied_ann_card_multi(host_or_query: Any, card: Any) -> str:
    return card_type_line_ordered(
        host_or_query, card, steps=("ann_copied", "ann", "card", "rec"),
        record_for_fn=lookup_card_record_multi, require_str=False, require_strip=False,
    )


def card_type_line_card_ann_copied_attr(host_or_query: Any, card: Any) -> str:
    return card_type_line_ordered(
        host_or_query, card, steps=("card", "ann", "ann_copied", "rec"),
        record_for_fn=lookup_card_record_with_attr, require_str=True, require_strip=False,
    )


def card_type_line_card_ann_attr_stripped(host_or_query: Any, card: Any) -> str:
    return card_type_line_ordered(
        host_or_query, card, steps=("card", "ann", "rec"),
        record_for_fn=lookup_card_record_with_attr, require_str=True, require_strip=True,
    )


def card_types_and_subtypes_with_added(
    host_or_query: Any, card: Any,
) -> tuple[frozenset[str], frozenset[str]]:
    types_found: set[str] = set()
    subtypes_found: set[str] = set()
    tl = card_type_line_card_ann_rec_oid_hasattr(host_or_query, card)
    if tl:
        types, subtypes, _ = type_parts(tl)
        types_found.update(t.lower() for t in types)
        subtypes_found.update(s.lower() for s in subtypes)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added_types = ann.get("added_types")
        if isinstance(added_types, (list, tuple, set, frozenset)):
            types_found.update(str(t).strip().lower() for t in added_types if str(t).strip())
        added_subtypes = ann.get("added_subtypes")
        if isinstance(added_subtypes, (list, tuple, set, frozenset)):
            subtypes_found.update(str(s).strip().lower() for s in added_subtypes if str(s).strip())
    return frozenset(types_found), frozenset(subtypes_found)


def card_types_with_added(host_or_query: Any, card: Any) -> frozenset[str]:
    found: set[str] = set()
    tl = card_type_line_card_ann_rec_oid_hasattr(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        found.update(t.lower() for t in types)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added = ann.get("added_types")
        if isinstance(added, (list, tuple, set, frozenset)):
            found.update(str(t).strip().lower() for t in added if str(t).strip())
    return frozenset(found)


def card_types_name_lookup(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = card_type_line_card_ann_rec_name(host_or_query, card)
    return frozenset(t.lower() for t in type_parts(tl)[0]) if tl else frozenset()


def card_types_oid_hasattr(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = card_type_line_card_ann_rec_oid_hasattr(host_or_query, card)
    return frozenset(t.lower() for t in type_parts(tl)[0]) if tl else frozenset()


def card_keywords(host_or_query: Any, card: Any) -> set[str]:
    kws: set[str] = set()
    raw_kws = getattr(card, "keywords", None)
    if raw_kws:
        for k in raw_kws:
            kws.add(str(k).strip().lower())
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for field in ("keywords", "granted_keywords", "temporary_keywords"):
            vals = ann.get(field)
            if isinstance(vals, (list, tuple, set, frozenset)):
                for k in vals:
                    kws.add(str(k).strip().lower())
            elif isinstance(vals, Mapping):
                for k in vals.keys():
                    kws.add(str(k).strip().lower())
    rec = lookup_card_record_with_attr(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if rec_kws:
            for k in rec_kws:
                kws.add(str(k).strip().lower())
    return kws


def is_creature_eff_ann_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line_eff_ann_card(host_or_query, card)
    return bool(tl) and "creature" in type_parts(tl)[0]


def is_battlefield_creature_unphased(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield" or getattr(card, "phased_out", False):
        return False
    tl = _card_type_line_ann_rec_oid_hasattr(host_or_query, card)
    return bool(tl) and "creature" in type_parts(tl)[0]


def is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and "creature" in card_types_oid_hasattr(host_or_query, card)
    )


def is_creature_card_or_flag(host_or_query: Any, card: Any) -> bool:
    return is_card_type_or_annotation_flag(
        host_or_query, card, "creature", "is_creature",
        card_type_line_fn=card_type_line_card_ann_copied_attr, type_parts_fn=type_parts,
    )


def is_land_card_or_flag(host_or_query: Any, card: Any) -> bool:
    return is_card_type_or_annotation_flag(
        host_or_query, card, "land", "is_land",
        card_type_line_fn=card_type_line_card_ann_copied_attr, type_parts_fn=type_parts,
    )


def is_card_type_or_token_flag(host_or_query: Any, card: Any, card_type: str, ann_key: str) -> bool:
    tl = card_type_line_card_ann_attr_stripped(host_or_query, card)
    if tl and card_type in type_parts(tl)[0]:
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get(ann_key) is True:
            return True
        if ann.get("token_types") and card_type in {str(t).lower() for t in ann.get("token_types") or ()}:
            return True
    return False


def is_creature_or_token_flag(host_or_query: Any, card: Any) -> bool:
    return is_card_type_or_token_flag(host_or_query, card, "creature", "is_creature")


def is_artifact_or_token_flag(host_or_query: Any, card: Any) -> bool:
    return is_card_type_or_token_flag(host_or_query, card, "artifact", "is_artifact")


def card_type_parts_lower_frozen(
    host_or_query: Any, card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """Return casefolded ``(types, subtypes, supertypes)`` frozensets (filtering falsy annotation entries)."""
    return card_type_parts_resolved(
        host_or_query, card, steps=("type_line_fn", "rec", "ann"), type_parts_fn=type_parts,
        type_line_fn=card_type_line_card_ann_rec_oid_hasattr,
        record_for_fn=card_record_for_oid_hasattr, require_card=True,
        ann_parts_fallback=True, container="frozenset", normalize="casefold",
        ann_mapping_cls=TypingMapping,
    )


def card_supertypes_types_subtypes(
    host_or_query: Any, card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """Return casefolded ``(supertypes, types, subtypes)`` frozensets (unfiltered annotation fallback)."""
    type_line = card_type_line_card_ann_rec_oid_hasattr(host_or_query, card)
    if not type_line:
        rec = card_record_for_oid_hasattr(host_or_query, card)
        type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, TypingMapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(x).casefold() for x in supertypes),
            frozenset(str(x).casefold() for x in types),
            frozenset(str(x).casefold() for x in subtypes),
        )
    ann = getattr(card, "annotations", None)
    if isinstance(ann, TypingMapping):
        return (
            frozenset(str(x).casefold() for x in (ann.get("supertypes") or ())),
            frozenset(str(x).casefold() for x in (ann.get("types") or ())),
            frozenset(str(x).casefold() for x in (ann.get("subtypes") or ())),
        )
    return frozenset(), frozenset(), frozenset()
