"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-166`` (``p2-b4-46``).

Cards covered:
1. Gigantoplasm (``52fdfe4b-10a7-421d-80ea-f6c39013062b``)
   - ``You may have this creature enter as a copy of any creature on the
     battlefield, except it has "{X}: This creature has base power and
     toughness X/X."``

2. Grave Peril (``f5a74cee-6b17-4ed4-bc05-94fac53f87d7``)
   - ``When a nonblack creature enters, sacrifice this enchantment. If you do,
     destroy that creature.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GIGANTOPLASM_ORACLE_ID = "52fdfe4b-10a7-421d-80ea-f6c39013062b"
GIGANTOPLASM_NAME = "Gigantoplasm"
GIGANTOPLASM_CAPABILITY = "replacement.gigantoplasm.copy_with_x_base_pt"
GIGANTOPLASM_TEMPLATE_ID = "p2-b4-46-gigantoplasm-clone-v1"
GIGANTOPLASM_CLONE_OP = "p2_b4_46_gigantoplasm_clone"
GIGANTOPLASM_CLONE_HANDLER_ID = "choice.p2_b4_46.gigantoplasm_clone.v1"
GIGANTOPLASM_SET_PT_OP = "p2_b4_46_gigantoplasm_set_pt"
GIGANTOPLASM_SET_PT_HANDLER_ID = "choice.p2_b4_46.gigantoplasm_set_pt.v1"
GIGANTOPLASM_CLONED_EVENT = "p2.b4_46.gigantoplasm.cloned"
GIGANTOPLASM_DECLINED_EVENT = "p2.b4_46.gigantoplasm.declined"
GIGANTOPLASM_SET_PT_EVENT = "p2.b4_46.gigantoplasm.base_pt_set"
GIGANTOPLASM_SET_PT_NOOP_EVENT = "p2.b4_46.gigantoplasm.base_pt_noop"
GIGANTOPLASM_COPY_STATS_KEY = "p2_b4_46_gigantoplasm_copies"
GIGANTOPLASM_PT_OVERRIDE_STATS_KEY = "p2_b4_46_gigantoplasm_pt_overrides"
GIGANTOPLASM_ANNOTATION = "p2_b4_46_gigantoplasm"
GIGANTOPLASM_PT_OVERRIDE_ANNOTATION = "p2_b4_46_base_pt_override"
GIGANTOPLASM_X_ABILITY_TEXT = (
    "{X}: This creature has base power and toughness X/X."
)

GRAVE_PERIL_ORACLE_ID = "f5a74cee-6b17-4ed4-bc05-94fac53f87d7"
GRAVE_PERIL_NAME = "Grave Peril"
GRAVE_PERIL_CAPABILITY = "trigger.etb.grave_peril_sacrifice_destroy_nonblack"
GRAVE_PERIL_TEMPLATE_ID = "p2-b4-46-grave-peril-etb-v1"
GRAVE_PERIL_ETB_OP = "p2_b4_46_grave_peril_etb"
GRAVE_PERIL_ETB_HANDLER_ID = "choice.p2_b4_46.grave_peril_etb.v1"
GRAVE_PERIL_RESOLVED_EVENT = "p2.b4_46.grave_peril.resolved"
GRAVE_PERIL_SKIPPED_EVENT = "p2.b4_46.grave_peril.skipped"
GRAVE_PERIL_STATS_KEY = "p2_b4_46_grave_peril_resolutions"

P2_B4_46_ORACLE_IDS: dict[str, str] = {
    GIGANTOPLASM_NAME: GIGANTOPLASM_ORACLE_ID,
    GRAVE_PERIL_NAME: GRAVE_PERIL_ORACLE_ID,
}

P2_B4_46_OPS: frozenset[str] = frozenset(
    {
        GIGANTOPLASM_CLONE_OP,
        GIGANTOPLASM_SET_PT_OP,
        GRAVE_PERIL_ETB_OP,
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


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", None) or getattr(card, "owner", "") or "")


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", None) or getattr(card, "controller", "") or "")


def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    db = getattr(host_or_query, "db", None) or getattr(host_or_query, "card_db", None)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    name = str(getattr(card, "printed_name", "") or getattr(card, "name", "") or "")
    for fn_name, arg in (("by_oracle_id", oracle_id), ("get_by_oracle_id", oracle_id), ("by_name", name), ("get", name)):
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


def _ensure_card_annotations_dict(card: Any) -> dict[str, Any]:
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


def _emit_event(sink: Any, event_type: str, payload: dict[str, Any]) -> None:
    emit = getattr(sink, "emit_event", None) or getattr(sink, "record_event", None)
    if callable(emit):
        try:
            emit(event_type, payload)
            return
        except TypeError:
            pass
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        try:
            from ..model import GameEvent

            events.append(GameEvent(kind=event_type, payload=payload))
            return
        except Exception:
            pass
        events.append({"kind": event_type, "type": event_type, "payload": payload})


def _move_card(sink: Any, object_id: str, dest: str, *, controller: str | None = None, reason: str = "") -> bool:
    state = _resolve_state(sink)
    card = (getattr(state, "cards", None) or {}).get(object_id)
    if card is None:
        return False
    prev_zone = str(getattr(card, "zone", "") or "").lower()
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            if controller is not None:
                move_fn(object_id, dest, controller=controller, reason=reason)
            else:
                move_fn(object_id, dest, reason=reason)
            return str(getattr(card, "zone", "") or "").lower() == dest.lower()
        except TypeError:
            try:
                if controller is not None:
                    move_fn(object_id, dest, controller=controller)
                else:
                    move_fn(object_id, dest)
                return str(getattr(card, "zone", "") or "").lower() == dest.lower()
            except Exception:
                pass
    engine = getattr(sink, "engine", None)
    if engine is not None:
        eng_move = getattr(engine, "move_card", None)
        if callable(eng_move):
            try:
                eng_move(object_id, dest, controller=controller)
                return str(getattr(card, "zone", "") or "").lower() == dest.lower()
            except Exception:
                pass
    if prev_zone == dest.lower():
        return False
    setattr(card, "zone", dest.lower())
    if controller is not None:
        setattr(card, "controller", controller)
    return True


def _next_timestamp(state: Any) -> int:
    seq = int(getattr(state, "_p2_b4_46_ts", 0) or 0) + 1
    try:
        setattr(state, "_p2_b4_46_ts", seq)
    except Exception:
        pass
    return seq


def _card_type_line(host_or_query: Any, card: Any) -> str:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("type_line"):
            return str(copied["type_line"])
        if anns.get("type_line"):
            return str(anns["type_line"])
    tl = getattr(card, "type_line", None)
    if tl:
        return str(tl)
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None and getattr(rec, "type_line", None):
        return str(rec.type_line)
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        if anns.get("is_creature") is True:
            return True
    return False


def _card_colors(host_or_query: Any, card: Any) -> tuple[str, ...]:
    """Return normalized uppercase color letters (W/U/B/R/G) for ``card``."""
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("colors") is not None:
            return tuple(str(c).upper() for c in copied["colors"] if str(c).strip())
        if anns.get("colors") is not None:
            raw = anns["colors"]
            if isinstance(raw, (list, tuple, set, frozenset)):
                return tuple(str(c).upper() for c in raw if str(c).strip())
            if isinstance(raw, str) and raw.strip():
                return tuple(ch for ch in raw.upper() if ch in "WUBRG")
    raw_colors = getattr(card, "colors", None)
    if raw_colors is not None:
        if isinstance(raw_colors, (list, tuple, set, frozenset)):
            return tuple(str(c).upper() for c in raw_colors if str(c).strip())
        if isinstance(raw_colors, str) and raw_colors.strip():
            return tuple(ch for ch in raw_colors.upper() if ch in "WUBRG")
    mana_cost = str(getattr(card, "mana_cost", "") or "")
    if not mana_cost and isinstance(anns, Mapping):
        mana_cost = str(anns.get("mana_cost") or "")
    if not mana_cost:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            rec_colors = getattr(rec, "colors", None)
            if isinstance(rec_colors, (list, tuple, set, frozenset)) and rec_colors:
                return tuple(str(c).upper() for c in rec_colors if str(c).strip())
            mana_cost = str(getattr(rec, "mana_cost", "") or "")
    found: list[str] = []
    for ch in mana_cost.upper():
        if ch in "WUBRG" and ch not in found:
            found.append(ch)
    return tuple(found)


def _is_black_card(host_or_query: Any, card: Any) -> bool:
    return "B" in _card_colors(host_or_query, card)


def _is_indestructible(host_or_query: Any, card: Any) -> bool:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        if anns.get("indestructible") is True:
            return True
        kws = anns.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "indestructible" for k in kws):
                return True
    kws_attr = getattr(card, "keywords", None)
    if isinstance(kws_attr, (list, tuple, set, frozenset)):
        if any(str(k).lower() == "indestructible" for k in kws_attr):
            return True
    return False


def _parse_int_stat(raw: Any, default: int = 0) -> int:
    if raw is None:
        return default
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    s = str(raw).strip()
    if s.lstrip("-").isdigit():
        return int(s)
    return default


def _build_copiable_profile(host_or_query: Any, target: Any) -> dict[str, Any]:
    """Snapshot copiable values of ``target`` (CR 707.2).

    If ``target`` is already copying something (e.g., another Gigantoplasm),
    copies those copiable values plus any abilities gained as part of that
    copy process, NOT non-copiable Layer 7b base P/T overrides, counters,
    or tapped state.
    """
    anns = getattr(target, "annotations", None)
    existing_copy = anns.get("copied_characteristics") if isinstance(anns, Mapping) else None
    if isinstance(existing_copy, Mapping):
        profile = dict(existing_copy)
        existing_abilities = list(profile.get("gained_abilities") or ())
        if GIGANTOPLASM_X_ABILITY_TEXT not in existing_abilities:
            existing_abilities.append(GIGANTOPLASM_X_ABILITY_TEXT)
        profile["gained_abilities"] = tuple(existing_abilities)
        profile["has_gigantoplasm_x_ability"] = True
        profile["is_token"] = False
        return profile

    rec = _lookup_card_record(host_or_query, target)
    name = str(
        getattr(target, "printed_name", None)
        or getattr(target, "name", None)
        or (getattr(rec, "name", None) if rec is not None else "")
        or ""
    )
    mana_cost = str(
        getattr(target, "mana_cost", None)
        or (anns.get("mana_cost") if isinstance(anns, Mapping) else None)
        or (getattr(rec, "mana_cost", None) if rec is not None else "")
        or ""
    )
    type_line = _card_type_line(host_or_query, target)
    power = (
        getattr(target, "power", None)
        if getattr(target, "power", None) is not None
        else (
            anns.get("power")
            if isinstance(anns, Mapping) and anns.get("power") is not None
            else (getattr(rec, "power", None) if rec is not None else None)
        )
    )
    toughness = (
        getattr(target, "toughness", None)
        if getattr(target, "toughness", None) is not None
        else (
            anns.get("toughness")
            if isinstance(anns, Mapping) and anns.get("toughness") is not None
            else (getattr(rec, "toughness", None) if rec is not None else None)
        )
    )
    oracle_text = str(
        getattr(target, "oracle_text", None)
        or (anns.get("oracle_text") if isinstance(anns, Mapping) else None)
        or (getattr(rec, "oracle_text", None) if rec is not None else "")
        or ""
    )
    colors = _card_colors(host_or_query, target)
    return {
        "name": name,
        "mana_cost": mana_cost,
        "type_line": type_line,
        "power": str(power) if power is not None else None,
        "toughness": str(toughness) if toughness is not None else None,
        "oracle_text": oracle_text,
        "colors": colors,
        "gained_abilities": (GIGANTOPLASM_X_ABILITY_TEXT,),
        "has_gigantoplasm_x_ability": True,
        "is_token": False,
    }


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_copy_targets_for_gigantoplasm(
    host_or_query: Any,
    source_ref: str = "",
) -> tuple[str, ...]:
    """Return refs of all creatures currently on the battlefield excluding
    Gigantoplasm itself (non-targeting replacement effect, CR 707.5).
    """
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref == source_ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def gigantoplasm_copied_profile(
    host_or_query: Any,
    gigantoplasm_ref_or_id: str,
) -> dict[str, Any] | None:
    """Return the active copiable profile for a Gigantoplasm on the battlefield."""
    state = _resolve_state(host_or_query)
    card = _card_by_object_id_or_ref(state, gigantoplasm_ref_or_id)
    if card is None or not _on_battlefield(card):
        return None
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping):
            return dict(copied)
    return None


def gigantoplasm_effective_base_pt(
    host_or_query: Any,
    gigantoplasm_ref_or_id: str,
) -> tuple[int, int] | None:
    """Return Gigantoplasm's effective base (power, toughness).

    Applies any non-copiable Layer 7b base P/T override from its activated
    ability ONLY while the permanent is a creature (ruling 2015-11-04).
    """
    state = _resolve_state(host_or_query)
    card = _card_by_object_id_or_ref(state, gigantoplasm_ref_or_id)
    if card is None or not _on_battlefield(card):
        return None
    if not _is_creature_card(host_or_query, card):
        return None
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        override = anns.get(GIGANTOPLASM_PT_OVERRIDE_ANNOTATION)
        if isinstance(override, Mapping) and override.get("x_value") is not None:
            x = int(override["x_value"])
            return (x, x)
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping):
            return (
                _parse_int_stat(copied.get("power"), 0),
                _parse_int_stat(copied.get("toughness"), 0),
            )
    return (
        _parse_int_stat(getattr(card, "power", None), 0),
        _parse_int_stat(getattr(card, "toughness", None), 0),
    )


def grave_peril_should_trigger(
    host_or_query: Any,
    entering_card_ref_or_id: str,
) -> bool:
    """Return True iff the entering permanent is a nonblack creature."""
    state = _resolve_state(host_or_query)
    card = _card_by_object_id_or_ref(state, entering_card_ref_or_id)
    if card is None:
        return False
    if not _is_creature_card(host_or_query, card):
        return False
    return not _is_black_card(host_or_query, card)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GigantoplasmCloneIntent:
    controller: str
    source_ref: str
    source_object_id: str
    chosen_ref: str | None = None
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class GigantoplasmSetPtIntent:
    controller: str
    source_ref: str
    source_object_id: str
    x_value: int = 0
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class GravePerilEtbIntent:
    controller: str
    source_ref: str
    source_object_id: str
    entering_ref: str
    entering_object_id: str
    turn_sequence: int = 0


P2_B4_46_INTENT_TYPES = (
    GigantoplasmCloneIntent,
    GigantoplasmSetPtIntent,
    GravePerilEtbIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_gigantoplasm_clone(sink: Any, intent: GigantoplasmCloneIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    source = _card_by_object_id_or_ref(state, intent.source_object_id or intent.source_ref)
    if source is None:
        return {"status": "missing_source", "copied": False}

    if not intent.chosen_ref:
        _emit_event(
            sink,
            GIGANTOPLASM_DECLINED_EVENT,
            {
                "controller": intent.controller,
                "source_object_id": str(getattr(source, "object_id", "")),
                "source_ref": str(getattr(source, "ref", "")),
                "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
            },
        )
        return {"status": "declined", "copied": False}

    target = _card_by_ref(state, intent.chosen_ref)
    if target is None or not _on_battlefield(target) or not _is_creature_card(sink, target):
        _emit_event(
            sink,
            GIGANTOPLASM_DECLINED_EVENT,
            {
                "controller": intent.controller,
                "source_object_id": str(getattr(source, "object_id", "")),
                "source_ref": str(getattr(source, "ref", "")),
                "reason": "invalid_target",
                "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
            },
        )
        return {"status": "invalid_target", "copied": False}

    if str(getattr(target, "ref", "")) == str(getattr(source, "ref", "")):
        return {"status": "self_copy_disallowed", "copied": False}

    profile = _build_copiable_profile(sink, target)
    anns = _ensure_card_annotations_dict(source)
    anns["copied_characteristics"] = profile
    anns[GIGANTOPLASM_ANNOTATION] = {
        "copied_object_id": str(getattr(target, "object_id", "")),
        "copied_ref": str(getattr(target, "ref", "")),
        "copied_name": profile["name"],
        "has_gigantoplasm_x_ability": True,
        "x_ability_text": GIGANTOPLASM_X_ABILITY_TEXT,
    }
    anns.pop(GIGANTOPLASM_PT_OVERRIDE_ANNOTATION, None)

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        records = _ensure_stats_list(pstate, GIGANTOPLASM_COPY_STATS_KEY)
        records.append(
            {
                "source_object_id": str(getattr(source, "object_id", "")),
                "source_ref": str(getattr(source, "ref", "")),
                "controller": intent.controller,
                "copied_object_id": str(getattr(target, "object_id", "")),
                "copied_ref": str(getattr(target, "ref", "")),
                "copied_name": profile["name"],
                "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
            }
        )

    payload = {
        "controller": intent.controller,
        "source_object_id": str(getattr(source, "object_id", "")),
        "source_ref": str(getattr(source, "ref", "")),
        "copied_object_id": str(getattr(target, "object_id", "")),
        "copied_ref": str(getattr(target, "ref", "")),
        "copied_name": profile["name"],
        "copied_type_line": profile["type_line"],
        "copied_power": profile["power"],
        "copied_toughness": profile["toughness"],
        "has_gigantoplasm_x_ability": True,
        "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
    }
    _emit_event(sink, GIGANTOPLASM_CLONED_EVENT, payload)
    return {"status": "cloned", "copied": True, **payload}


def _execute_gigantoplasm_set_pt(sink: Any, intent: GigantoplasmSetPtIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    source = _card_by_object_id_or_ref(state, intent.source_object_id or intent.source_ref)
    if source is None or not _on_battlefield(source):
        return {"status": "missing_source", "applied": False}

    # CR 400.7 guard: match object_id if explicitly provided.
    if intent.source_object_id and str(getattr(source, "object_id", "")) != intent.source_object_id:
        return {"status": "object_changed", "applied": False}

    if not _is_creature_card(sink, source):
        payload = {
            "controller": intent.controller,
            "source_object_id": str(getattr(source, "object_id", "")),
            "source_ref": str(getattr(source, "ref", "")),
            "x_value": max(0, int(intent.x_value)),
            "reason": "not_a_creature",
            "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
        }
        _emit_event(sink, GIGANTOPLASM_SET_PT_NOOP_EVENT, payload)
        return {"status": "noop_not_creature", "applied": False, **payload}

    x = max(0, int(intent.x_value))
    ts = _next_timestamp(state)
    anns = _ensure_card_annotations_dict(source)
    anns[GIGANTOPLASM_PT_OVERRIDE_ANNOTATION] = {
        "x_value": x,
        "power": x,
        "toughness": x,
        "timestamp": ts,
        "copiable": False,
    }

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        records = _ensure_stats_list(pstate, GIGANTOPLASM_PT_OVERRIDE_STATS_KEY)
        records.append(
            {
                "source_object_id": str(getattr(source, "object_id", "")),
                "source_ref": str(getattr(source, "ref", "")),
                "controller": intent.controller,
                "x_value": x,
                "timestamp": ts,
                "copiable": False,
                "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
            }
        )

    payload = {
        "controller": intent.controller,
        "source_object_id": str(getattr(source, "object_id", "")),
        "source_ref": str(getattr(source, "ref", "")),
        "x_value": x,
        "power": x,
        "toughness": x,
        "timestamp": ts,
        "turn_sequence": intent.turn_sequence or _current_turn_sequence(sink),
    }
    _emit_event(sink, GIGANTOPLASM_SET_PT_EVENT, payload)
    return {"status": "applied", "applied": True, **payload}


def _execute_grave_peril_etb(sink: Any, intent: GravePerilEtbIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    source = _card_by_object_id_or_ref(state, intent.source_object_id or intent.source_ref)

    # CR 400.7: Grave Peril must still be on the battlefield under its controller.
    if (
        source is None
        or not _on_battlefield(source)
        or (intent.source_object_id and str(getattr(source, "object_id", "")) != intent.source_object_id)
        or _card_controller(source) != intent.controller
    ):
        payload = {
            "controller": intent.controller,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "entering_object_id": intent.entering_object_id,
            "entering_ref": intent.entering_ref,
            "sacrificed": False,
            "destroyed": False,
            "reason": "source_left_battlefield",
            "turn_sequence": turn_seq,
        }
        _emit_event(sink, GRAVE_PERIL_SKIPPED_EVENT, payload)
        return {"status": "skipped", **payload}

    source_oid = str(getattr(source, "object_id", ""))
    sacrificed = _move_card(sink, source_oid, "graveyard", controller=_card_owner(source), reason="sacrifice")
    destroyed = False
    destroy_reason = "not_sacrificed"

    if sacrificed:
        entering = _card_by_object_id_or_ref(state, intent.entering_object_id or intent.entering_ref)
        if entering is None or not _on_battlefield(entering):
            destroy_reason = "creature_left_battlefield"
        elif intent.entering_object_id and str(getattr(entering, "object_id", "")) != intent.entering_object_id:
            destroy_reason = "creature_object_changed"
        elif _is_indestructible(sink, entering):
            destroy_reason = "indestructible"
        else:
            entering_oid = str(getattr(entering, "object_id", ""))
            destroyed = _move_card(
                sink,
                entering_oid,
                "graveyard",
                controller=_card_owner(entering),
                reason="destroy",
            )
            destroy_reason = "destroyed" if destroyed else "destroy_failed"

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        records = _ensure_stats_list(pstate, GRAVE_PERIL_STATS_KEY)
        records.append(
            {
                "source_object_id": source_oid,
                "source_ref": str(getattr(source, "ref", "")),
                "entering_object_id": intent.entering_object_id,
                "entering_ref": intent.entering_ref,
                "sacrificed": sacrificed,
                "destroyed": destroyed,
                "destroy_reason": destroy_reason,
                "turn_sequence": turn_seq,
            }
        )

    payload = {
        "controller": intent.controller,
        "source_object_id": source_oid,
        "source_ref": str(getattr(source, "ref", "")),
        "entering_object_id": intent.entering_object_id,
        "entering_ref": intent.entering_ref,
        "sacrificed": sacrificed,
        "destroyed": destroyed,
        "destroy_reason": destroy_reason,
        "turn_sequence": turn_seq,
    }
    _emit_event(sink, GRAVE_PERIL_RESOLVED_EVENT, payload)
    return {"status": "resolved", **payload}


def execute_p2_b4_46_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, GigantoplasmCloneIntent):
        return _execute_gigantoplasm_clone(sink, intent)
    if isinstance(intent, GigantoplasmSetPtIntent):
        return _execute_gigantoplasm_set_pt(sink, intent)
    if isinstance(intent, GravePerilEtbIntent):
        return _execute_grave_peril_etb(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_46 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_46_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_46_OPS:
        return None
    controller = str(raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_oid = str(raw_effect.get("_source_object_id") or getattr(item, "source_object_id", "") or "")
    source_ref = str(raw_effect.get("_source_ref") or "")
    if not source_ref and source_oid:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    bound = dict(raw_effect)
    bound["player"] = controller
    bound["_source_object_id"] = source_oid
    bound["_source_ref"] = source_ref
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        for key in ("chosen_ref", "selected_ref", "x_value", "entering_ref", "entering_object_id"):
            if key in ctx and key not in bound:
                bound[key] = ctx[key]
    return bound


__all__ = [
    "GIGANTOPLASM_ORACLE_ID",
    "GIGANTOPLASM_NAME",
    "GIGANTOPLASM_CAPABILITY",
    "GIGANTOPLASM_TEMPLATE_ID",
    "GIGANTOPLASM_CLONE_OP",
    "GIGANTOPLASM_CLONE_HANDLER_ID",
    "GIGANTOPLASM_SET_PT_OP",
    "GIGANTOPLASM_SET_PT_HANDLER_ID",
    "GIGANTOPLASM_CLONED_EVENT",
    "GIGANTOPLASM_DECLINED_EVENT",
    "GIGANTOPLASM_SET_PT_EVENT",
    "GIGANTOPLASM_SET_PT_NOOP_EVENT",
    "GIGANTOPLASM_COPY_STATS_KEY",
    "GIGANTOPLASM_PT_OVERRIDE_STATS_KEY",
    "GIGANTOPLASM_ANNOTATION",
    "GIGANTOPLASM_PT_OVERRIDE_ANNOTATION",
    "GIGANTOPLASM_X_ABILITY_TEXT",
    "GRAVE_PERIL_ORACLE_ID",
    "GRAVE_PERIL_NAME",
    "GRAVE_PERIL_CAPABILITY",
    "GRAVE_PERIL_TEMPLATE_ID",
    "GRAVE_PERIL_ETB_OP",
    "GRAVE_PERIL_ETB_HANDLER_ID",
    "GRAVE_PERIL_RESOLVED_EVENT",
    "GRAVE_PERIL_SKIPPED_EVENT",
    "GRAVE_PERIL_STATS_KEY",
    "P2_B4_46_ORACLE_IDS",
    "P2_B4_46_OPS",
    "P2_B4_46_INTENT_TYPES",
    "GigantoplasmCloneIntent",
    "GigantoplasmSetPtIntent",
    "GravePerilEtbIntent",
    "legal_copy_targets_for_gigantoplasm",
    "gigantoplasm_copied_profile",
    "gigantoplasm_effective_base_pt",
    "grave_peril_should_trigger",
    "execute_p2_b4_46_intent",
    "bind_p2_b4_46_effect",
]
