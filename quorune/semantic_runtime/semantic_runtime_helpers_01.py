"""Shared exact-clone helpers consolidated from p2_b*_runtime.py (module semantic_runtime_helpers_01)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Mapping as TypingMapping, Sequence as TypingSequence

from ..characteristic_evaluation import type_parts
from ..entity_models import Event

def shared_card_record_for_1d70c5ca(host_or_query: Any, card: Any) -> Any | None:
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


def shared_resolve_card_db_d6935d21(host_or_query: Any) -> Any | None:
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


def shared_card_type_line_80ceb73c(host: Any, card: Any) -> str:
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


def shared_ensure_stats_list_f4d5c2a5(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def shared_log_event_94dfe0c7(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def shared_log_event_01936d56(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def shared_ensure_stats_list_789c30e6(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, list):
        entry = []
        stats[key] = entry
    return entry


def shared_ensure_stats_list_e1f1ea9e(pstate: Any, key: str) -> list[dict[str, Any]]:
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


def shared_resolve_state_87928090(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def shared_card_type_line_09ca151d(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                tl = getattr(entry, "type_line", None)
                if isinstance(tl, str) and tl.strip():
                    return tl
            except Exception:
                pass
    return ""


def shared_card_record_for_371592cf(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def shared_ensure_stats_list_09d7b894(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.setdefault(key, [])
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def shared_effective_card_data_0d486ff2(host_or_query: Any, card: Any) -> dict[str, Any]:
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
                "name": rec.name,
                "type_line": rec.type_line or "",
                "power": rec.power,
                "toughness": rec.toughness,
                "keywords": list(getattr(rec, "keywords", ()) or ()),
                "colors": list(getattr(rec, "colors", ()) or ()),
            }
    return {
        "name": name,
        "type_line": str(getattr(card, "type_line", "") or ""),
        "power": getattr(card, "printed_power", None),
        "toughness": getattr(card, "printed_toughness", None),
        "keywords": list(getattr(card, "keywords", ()) or ()),
        "colors": list(getattr(card, "colors", ()) or ()),
    }


def shared_emit_event_6db84374(
    sink: Any,
    code: str,
    summary: str,
    details: dict[str, Any],
    *,
    changed_players: list[str] | tuple[str, ...] = (),
    actor: str | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            code,
            summary,
            dict(details),
            importance=2,
            changed_players=list(changed_players),
        )
        return
    emit = getattr(sink, "_emit", None) or getattr(sink, "emit", None)
    if callable(emit):
        try:
            emit(code, summary, details, changed_players=list(changed_players))
            return
        except TypeError:
            try:
                emit(code, summary, details)
                return
            except TypeError:
                pass
    if actor and hasattr(sink.state, "annotations") and isinstance(sink.state.annotations, list):
        sink.state.annotations.append({"code": code, "actor": actor, **details})


def shared_card_type_line_7f5749e7(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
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
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    return ""


def shared_lookup_card_record_21d55f0a(host_or_query: Any, card: Any) -> Any | None:
    db = getattr(host_or_query, "card_db", None) or getattr(host_or_query, "db", None)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    name = str(getattr(card, "printed_name", "") or getattr(card, "name", "") or "")
    for fn_name, arg in (
        ("by_oracle_id", oracle_id),
        ("get_by_oracle_id", oracle_id),
        ("lookup", name),
        ("by_name", name),
        ("get", name),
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


def shared_log_event_4de3b2dd(sink: Any, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, details)


def shared_card_by_ref_974c62ad(sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
        None,
    )


def shared_card_record_for_232dc343(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oid = getattr(card, "oracle_id", None)
    if oid and callable(getattr(card_db, "by_oracle_id", None)):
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


def shared_ensure_annotations_list_bd992ab6(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        return anns
    anns = []
    setattr(state, "annotations", anns)
    return anns


def shared_ensure_stats_list_ab9b1f3a(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        player_state.stats = stats
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def shared_card_type_parts_49d1f2cf(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    """Return casefolded ``(types, subtypes, supertypes)`` for ``card``."""
    eff_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            eff = eff_fn(card)
            if isinstance(eff, Mapping):
                raw_tl = str(eff.get("type_line") or "")
                types, subtypes, supertypes = type_parts(raw_tl)
                t_set = {str(t).casefold() for t in types if t}
                s_set = {str(s).casefold() for s in subtypes if s}
                sup_set = {str(p).casefold() for p in supertypes if p}
                if eff.get("types"):
                    t_set |= {str(t).casefold() for t in eff["types"] if t}
                if eff.get("subtypes"):
                    s_set |= {str(s).casefold() for s in eff["subtypes"] if s}
                if eff.get("supertypes"):
                    sup_set |= {str(p).casefold() for p in eff["supertypes"] if p}
                if t_set or s_set:
                    return t_set, s_set, sup_set
        except Exception:
            pass

    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        t_set = {str(t).casefold() for t in (chars.get("types") or ()) if t}
        s_set = {str(s).casefold() for s in (chars.get("subtypes") or ()) if s}
        sup_set = {str(p).casefold() for p in (chars.get("supertypes") or ()) if p}
        tl = str(chars.get("type_line") or "")
        if tl:
            types, subtypes, supertypes = type_parts(tl)
            t_set |= {str(t).casefold() for t in types if t}
            s_set |= {str(s).casefold() for s in subtypes if s}
            sup_set |= {str(p).casefold() for p in supertypes if p}
        if t_set or s_set:
            return t_set, s_set, sup_set

    card_db = getattr(host, "card_db", None)
    if card_db is not None and not getattr(card, "is_token", False):
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name and hasattr(card_db, "lookup"):
            try:
                rec = card_db.lookup(str(name))
                if rec is not None:
                    tl = str(getattr(rec, "type_line", "") or "")
                    if tl:
                        types, subtypes, supertypes = type_parts(tl)
                        return (
                            {str(t).casefold() for t in types if t},
                            {str(s).casefold() for s in subtypes if s},
                            {str(p).casefold() for p in supertypes if p},
                        )
            except Exception:
                pass
    return set(), set(), set()


def shared_on_battlefield_b40dc9a3(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def shared_card_controller_0e92d43a(card: Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def shared_ensure_annotations_list_9b07a60a(state: Any) -> list[dict[str, Any]]:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, list):
        annotations = list(annotations or ())
        state.annotations = annotations
    return annotations


def shared_ensure_stats_list_8efb1da7(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = dict(stats or {})
        player_state.stats = stats
    entries = stats.get(key)
    if not isinstance(entries, list):
        entries = list(entries or ())
        stats[key] = entries
    return entries


def shared_extract_target_ref_8673c423(item: Any, effect: Mapping[str, Any]) -> str:
    for key in ("target_ref", "selected_target_ref"):
        val = effect.get(key)
        if isinstance(val, str) and val:
            return val
    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        for key in ("target_ref", "selected_target_ref"):
            val = item_ctx.get(key)
            if isinstance(val, str) and val:
                return val
        targets = item_ctx.get("targets")
        if isinstance(targets, (list, tuple)) and targets:
            first = targets[0]
            if isinstance(first, str) and first:
                return first
            if isinstance(first, Mapping):
                ref = first.get("ref") or first.get("target_ref")
                if isinstance(ref, str) and ref:
                    return ref
    return ""


def shared_card_by_ref_ffdf602a(host: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    state = getattr(host, "state", None)
    if state is None:
        return None
    return next(
        (card for card in state.cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def shared_card_record_for_cd29ebf8(host_or_query: Any, card: Any) -> Any | None:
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


def shared_ensure_counters_dict_dac18e34(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    new_counters: dict[str, int] = {}
    if isinstance(counters, Mapping):
        for k, v in counters.items():
            new_counters[str(k)] = int(v)
    setattr(card, "counters", new_counters)
    return new_counters


def shared_ensure_stats_dict_c290c436(pstate: Any, key: str) -> dict[str, Any]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, dict):
        entry = {}
        stats[key] = entry
    return entry


def shared_card_owner_b8fc6491(card: Any) -> str:
    return str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")


def shared_remove_from_all_zones_d4d1c28f(state: Any, object_id: str) -> None:
    for pstate in (getattr(state, "players", None) or {}).values():
        zones = getattr(pstate, "zones", None)
        if not isinstance(zones, Mapping):
            continue
        for zone_list in zones.values():
            if isinstance(zone_list, list) and object_id in zone_list:
                zone_list.remove(object_id)


def shared_effective_card_data_08a00de1(host_or_query: Any, card: Any) -> dict[str, Any]:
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
                "name": rec.name,
                "type_line": rec.type_line or "",
                "power": rec.power,
                "toughness": rec.toughness,
                "mana_cost": rec.mana_cost or "",
                "mana_value": rec.mana_value,
                "keywords": list(getattr(rec, "keywords", ()) or ()),
                "colors": list(getattr(rec, "colors", ()) or ()),
            }
    return {
        "name": name,
        "type_line": str(getattr(card, "type_line", "") or ""),
        "power": getattr(card, "printed_power", None),
        "toughness": getattr(card, "printed_toughness", None),
        "mana_cost": str(getattr(card, "mana_cost", "") or ""),
        "mana_value": getattr(card, "mana_value", None),
        "keywords": list(getattr(card, "keywords", ()) or ()),
        "colors": list(getattr(card, "colors", ()) or ()),
    }


def shared_emit_event_404cca7f(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    changed_objects: list[str] | tuple[str, ...] = (),
    changed_players: list[str] | tuple[str, ...] = (),
    visibility: str = "public",
) -> Event:
    state = sink.state
    state.event_sequence = int(getattr(state, "event_sequence", 0)) + 1
    event = Event(
        event_id=state.event_sequence,
        revision=int(getattr(state, "revision", 0)),
        turn_sequence=int(getattr(state, "turn_sequence", 0)),
        active_player=getattr(state, "active_player", None),
        phase=str(getattr(state, "phase", "")),
        step=str(getattr(state, "step", "")),
        actor=actor,
        code=code,
        summary=summary,
        details=dict(details),
        visibility=visibility,
        importance=1,
        changed_objects=list(changed_objects),
        changed_players=list(changed_players),
    )
    state.events.append(event)
    updater = getattr(sink, "_update_yield_change_epochs", None)
    if callable(updater):
        updater(event)
    return event


def shared_resolve_x_value_0c7b331e(effect: Mapping[str, Any], item: Any) -> int:
    for key in ("x_value", "chosen_x", "x", "value_x"):
        raw = effect.get(key)
        if isinstance(raw, int) and not isinstance(raw, bool):
            return max(0, raw)
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("x_value", "chosen_x", "x", "value_x"):
            raw = context.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                return max(0, raw)
    return 0


def shared_emit_log_fbd20abb(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def shared_card_type_line_0336cdd9(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
        except Exception:
            pass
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


def shared_parse_optional_int_d6d574f3(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        return int(raw)
    if isinstance(raw, str):
        stripped = raw.strip()
        if stripped.lstrip("-").isdigit():
            return int(stripped)
    return None


def shared_ensure_annotations_list_4cc3399d(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if not isinstance(anns, list):
        anns = []
        state.annotations = anns
    return anns


def shared_ensure_annotations_list_290c0436(state: Any) -> list[dict[str, Any]]:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, list):
        annotations = []
        state.annotations = annotations
    return annotations


def shared_ensure_card_annotations_dict_904696f3(card: Any) -> dict[str, Any]:
    anns = getattr(card, "annotations", None)
    if not isinstance(anns, dict):
        anns = dict(anns) if isinstance(anns, Mapping) else {}
        card.annotations = anns
    return anns


def shared_card_db_entry_39b59279(host_or_query: Any, card: Any) -> Any | None:
    if card is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                return by_oid(oracle_id)
            except Exception:
                return None
    return None


def shared_ensure_card_annotations_dict_5ba8cda9(card: Any) -> dict[str, Any]:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, dict):
        return anns
    if anns is None:
        created: dict[str, Any] = {}
        setattr(card, "annotations", created)
        return created
    if isinstance(anns, Mapping):
        created = dict(anns)
        setattr(card, "annotations", created)
        return created
    return {}


def shared_game_seed_2e1c8756(host: Any) -> Any:
    config = getattr(host, "config", None)
    if config is not None and getattr(config, "seed", None) is not None:
        return config.seed
    state = getattr(host, "state", None)
    if state is not None:
        cfg = getattr(state, "config", None)
        if cfg is not None and getattr(cfg, "seed", None) is not None:
            return cfg.seed
        seed = getattr(state, "seed", None)
        if seed is not None:
            return seed
    return 0


def shared_is_on_battlefield_b6fce5b8(sink: Any, card: Any) -> bool:
    if card is None:
        return False
    zone = getattr(card, "zone", None)
    if zone == "battlefield":
        return True
    controller = getattr(card, "controller", None)
    if controller and controller in sink.state.players:
        bf = sink.state.players[controller].zones.get("battlefield")
        if bf is not None and card.object_id in bf:
            return True
    return False


def shared_card_type_line_774c7385(host_or_query: Any, card: Any) -> str:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        engine = getattr(host_or_query, "engine", None)
        card_db = getattr(engine, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        lookup = getattr(card_db, "by_oracle_id", None)
        if callable(lookup):
            entry = lookup(str(oracle_id))
            if entry is not None:
                tl = getattr(entry, "type_line", None)
                if not tl and isinstance(entry, Mapping):
                    tl = entry.get("type_line")
                if isinstance(tl, str) and tl:
                    return tl
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        tl = annotations.get("type_line")
        if isinstance(tl, str) and tl:
            return tl
    return ""


def shared_emit_event_cc2a4e4c(
    sink: Any,
    code: str,
    summary: str,
    details: dict[str, Any],
    *,
    changed_players: list[str] | tuple[str, ...] = (),
    actor: str | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            code,
            summary,
            dict(details),
            importance=2,
            changed_players=list(changed_players),
        )
        return
    if actor and hasattr(sink.state, "annotations") and isinstance(sink.state.annotations, list):
        sink.state.annotations.append({"code": code, "actor": actor, **details})


def shared_card_record_for_63731859(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oid = getattr(card, "oracle_id", None)
    if isinstance(oid, str) and oid:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                rec = by_oid(oid)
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


def shared_ensure_card_annotations_dict_4c40e4e9(card: Any) -> dict[str, Any]:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, dict):
        return anns
    if anns is None:
        new_anns: dict[str, Any] = {}
        setattr(card, "annotations", new_anns)
        return new_anns
    new_anns = dict(anns)
    setattr(card, "annotations", new_anns)
    return new_anns


def shared_apply_damage_to_planeswalker_4ef69fda(target: Any, amount: int) -> int:
    """Remove ``amount`` loyalty counters from a planeswalker, returning removed count."""
    if amount <= 0:
        return 0
    counters = getattr(target, "counters", None)
    if isinstance(counters, dict) and "loyalty" in counters:
        current = int(counters.get("loyalty", 0) or 0)
        new_val = max(0, current - amount)
        counters["loyalty"] = new_val
        return current - new_val
    loyalty = getattr(target, "loyalty", None)
    if isinstance(loyalty, int) and not isinstance(loyalty, bool):
        new_val = max(0, loyalty - amount)
        target.loyalty = new_val
        return loyalty - new_val
    if counters is None:
        counters = {}
        setattr(target, "counters", counters)
    counters["loyalty"] = 0
    return amount


def shared_card_type_line_f231ae35(host: Any, card: Any) -> str:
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
    card_db = getattr(host, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        rec = card_db.by_oracle_id(oracle_id)
        if rec is not None and getattr(rec, "type_line", None):
            return str(rec.type_line)
    return ""


def shared_card_record_for_53d234fe(host_or_query: Any, card: Any) -> Any | None:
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


def shared_emit_event_2a9fd694(
    sink: Any,
    kind: str,
    message: str,
    details: Mapping[str, Any],
    *,
    actor: str | None = None,
    changed_players: list[str] | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            kind,
            message,
            dict(details),
            importance=2,
            changed_players=changed_players or [],
        )


def shared_ensure_stats_dict_a85c4446(player_state: Any, key: str) -> dict[str, Any]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, dict):
        bucket = {}
        stats[key] = bucket
    return bucket


def shared_ensure_stats_list_1e099dcd(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def shared_find_card_ac293d47(host: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    card = host.state.cards.get(ref)
    if card is not None:
        return card
    for candidate in host.state.cards.values():
        if candidate.ref == ref:
            return candidate
    return None


def shared_is_in_game_player_22edccac(state: Any, seat: str) -> bool:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    return pstate is not None and bool(getattr(pstate, "in_game", True))


def shared_card_record_9acac491(host_or_query: Any, card: Any) -> Any | None:
    getter = getattr(host_or_query, "card_record", None)
    if callable(getter):
        rec = getter(card)
        if rec is not None:
            return rec
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        card_db = getattr(host_or_query, "db", None)
    if card_db is not None:
        lookup = getattr(card_db, "lookup", None)
        if callable(lookup):
            try:
                return lookup(card.printed_name)
            except Exception:
                return None
    return None


def shared_log_event_45ea2672(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))


def shared_turn_seed_e8fc1f29(state: Any) -> Any:
    config = getattr(state, "config", None)
    if config is not None and getattr(config, "seed", None) is not None:
        return config.seed
    return getattr(state, "seed", 0)


def shared_card_db_b94565c3(host_or_query: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        engine = getattr(host_or_query, "engine", None)
        card_db = getattr(engine, "card_db", None)
    return card_db


def shared_is_battlefield_permanent_dba5647e(card: Any) -> bool:
    return card is not None and getattr(card, "zone", None) == "battlefield"


def shared_card_by_ref_b9c5f501(host: Any, ref: str) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in host.state.cards.values() if card.ref == ref),
        None,
    )


def shared_effective_type_line_fc9c1fb1(card_db: Any, card: CardInstance) -> str:
    ann = card.annotations if isinstance(card.annotations, Mapping) else {}
    tl = ann.get("type_line")
    if isinstance(tl, str) and tl.strip():
        return tl
    if card_db is not None:
        try:
            rec = card_db.lookup(card.printed_name)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def shared_find_card_by_ref_06f9170c(state: Any, ref: str | None) -> CardInstance | None:
    if not ref:
        return None
    for card in state.cards.values():
        if getattr(card, "ref", None) == ref or getattr(card, "object_id", None) == ref:
            return card
    return None


def shared_source_ids_from_item_272b61e2(host: Any, item: Any) -> tuple[str, str]:
    src_oid = str(getattr(item, "source_object_id", None) or "")
    src_lid = str(
        getattr(item, "source_logical_object_id", None)
        or (item.context or {}).get("source_logical_object_id")
        or ""
    )
    if src_oid and not src_lid:
        src_card = host.state.cards.get(src_oid)
        if src_card is not None:
            src_lid = src_card.logical_object_id
    return src_oid, src_lid


def shared_ensure_annotations_1c056b46(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = dict(ann) if isinstance(ann, Mapping) else {}
        card.annotations = ann
    return ann


def shared_is_on_battlefield_73fef024(card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and not bool(getattr(card, "phased_out", False))
    )


def shared_stack_source_ids_f6bcfd86(host: Any, item: Any) -> tuple[str | None, str | None]:
    src_oid = item.source_object_id
    src_lid = item.context.get("source_logical_object_id") if isinstance(item.context, Mapping) else None
    if not src_lid and src_oid:
        source_card = host.state.cards.get(src_oid)
        if source_card is not None:
            src_lid = source_card.logical_object_id
    return (
        src_oid if isinstance(src_oid, str) and src_oid else None,
        src_lid if isinstance(src_lid, str) and src_lid else None,
    )


def shared_card_record_3a375d06(card_db: Any, card: Any) -> Any | None:
    if card_db is None:
        return None
    oid = getattr(card, "oracle_id", None)
    if not oid:
        return None
    try:
        return card_db.by_oracle_id(oid)
    except Exception:
        return None


# Compatibility readers keep their collection, fallback and tuple-order contracts.


def shared_state_cards_list_tuple(host_or_query: Any) -> list[Any]:
    state = shared_resolve_state_87928090(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, TypingMapping):
        return list(cards.values())
    if isinstance(cards, (list, tuple)):
        return list(cards)
    return []


def shared_current_turn_sequence_with_default(host_or_query: Any, explicit: int | None = None) -> int:
    if explicit is not None:
        return int(explicit)
    state = shared_resolve_state_87928090(host_or_query)
    if state is None:
        return 1
    for attr in ("turn_sequence", "turn_number", "turn"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            return val
    return 1


def shared_player_state(host_or_query: Any, seat: str) -> Any | None:
    state = shared_resolve_state_87928090(host_or_query)
    if state is None or not seat:
        return None
    players = getattr(state, "players", None)
    if isinstance(players, TypingMapping):
        return players.get(seat)
    return None


def shared_current_turn_sequence_or_none(host_or_query: Any, fallback: Any = None) -> int | None:
    if isinstance(fallback, int) and not isinstance(fallback, bool):
        return fallback
    state = shared_resolve_state_87928090(host_or_query)
    if state is None:
        return None
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    return None


def shared_player_is_active(host_or_query: Any, seat: str) -> bool:
    state = shared_resolve_state_87928090(host_or_query)
    if state is None or not seat:
        return False
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    if not bool(getattr(pstate, "in_game", True)):
        return False
    if bool(getattr(pstate, "eliminated", False)):
        return False
    active_seats = getattr(host_or_query, "active_seats", None)
    if active_seats is not None and seat not in {str(s) for s in active_seats}:
        return False
    return True


def shared_state_cards_sequence(host_or_query: Any) -> list[Any]:
    state = shared_resolve_state_87928090(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, TypingMapping):
        return list(cards.values())
    if isinstance(cards, TypingSequence) and not isinstance(cards, (str, bytes)):
        return list(cards)
    return []


def shared_active_seats(host_or_query: Any) -> tuple[str, ...]:
    active = getattr(host_or_query, "active_seats", None)
    if active:
        return tuple(str(s) for s in active)
    state = shared_resolve_state_87928090(host_or_query)
    if state is None:
        return ()
    turn_order = getattr(state, "turn_order", None)
    if turn_order:
        return tuple(str(s) for s in turn_order)
    players = getattr(state, "players", None)
    if isinstance(players, TypingMapping):
        return tuple(str(s) for s in players.keys())
    return ()
