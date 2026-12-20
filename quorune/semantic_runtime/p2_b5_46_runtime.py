"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-226`` (``p2-b5-46``).

Cards covered:
1. Roku's Mastery (``e5659c45-e064-4690-b90a-24ffe3793d4d``)
   - ``Roku's Mastery deals X damage to target creature. If X is 4 or more,
     scry 2.``

2. Stand United (``5a05ee6e-1812-4792-ad00-6df8fa4fd85f``)
   - ``Target creature gets +2/+2 until end of turn. If it's an Ally, scry 2.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ROKUS_MASTERY_ORACLE_ID = "e5659c45-e064-4690-b90a-24ffe3793d4d"
ROKUS_MASTERY_NAME = "Roku's Mastery"
ROKUS_MASTERY_CAPABILITY = "spell.rokus_mastery.x_damage_target_creature_conditional_scry_2"
ROKUS_MASTERY_TEMPLATE_ID = "p2-b5-46-rokus-mastery-v1"
ROKUS_MASTERY_OP = "p2_b5_46_rokus_mastery"
ROKUS_MASTERY_HANDLER_ID = "choice.p2_b5_46.rokus_mastery.v1"
ROKUS_MASTERY_EVENT = "p2.b5_46.rokus_mastery.resolved"
ROKUS_MASTERY_SCRY_THRESHOLD = 4
ROKUS_MASTERY_SCRY_AMOUNT = 2

STAND_UNITED_ORACLE_ID = "5a05ee6e-1812-4792-ad00-6df8fa4fd85f"
STAND_UNITED_NAME = "Stand United"
STAND_UNITED_CAPABILITY = "spell.stand_united.pump_creature_ally_conditional_scry_2"
STAND_UNITED_TEMPLATE_ID = "p2-b5-46-stand-united-v1"
STAND_UNITED_OP = "p2_b5_46_stand_united"
STAND_UNITED_HANDLER_ID = "choice.p2_b5_46.stand_united.v1"
STAND_UNITED_EVENT = "p2.b5_46.stand_united.resolved"
STAND_UNITED_POWER_DELTA = 2
STAND_UNITED_TOUGHNESS_DELTA = 2
STAND_UNITED_SUBTYPE = "ally"
STAND_UNITED_SCRY_AMOUNT = 2

P2_B5_46_ORACLE_IDS: dict[str, str] = {
    ROKUS_MASTERY_NAME: ROKUS_MASTERY_ORACLE_ID,
    STAND_UNITED_NAME: STAND_UNITED_ORACLE_ID,
}

P2_B5_46_OPS: frozenset[str] = frozenset(
    {
        ROKUS_MASTERY_OP,
        STAND_UNITED_OP,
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


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _has_creature_subtype(host_or_query: Any, card: Any, subtype: str) -> bool:
    wanted = subtype.strip().lower()
    if not wanted:
        return False
    tl = _card_type_line(host_or_query, card)
    if tl:
        subtypes = type_parts(tl)[1]
        if wanted in subtypes:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("all_creature_types") is True or annotations.get("changeling") is True:
            return True
        for key in ("subtypes", "added_subtypes"):
            raw = annotations.get(key)
            if isinstance(raw, (list, tuple, set, frozenset)):
                if any(str(s).strip().lower() == wanted for s in raw):
                    return True
    return False


def legal_creature_targets(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if _on_battlefield(card) and _is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(sorted(refs))


def _extract_x_value(mapping: Mapping[str, Any]) -> int:
    for key in ("x_value", "chosen_x", "x"):
        if key in mapping and mapping[key] is not None:
            raw = mapping[key]
            if isinstance(raw, bool):
                raise ValueError(f"Invalid boolean X value for {ROKUS_MASTERY_NAME}")
            return max(0, int(raw))
    return 0


def _ensure_card_annotations_dict(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        return ann
    new_ann = dict(ann) if isinstance(ann, Mapping) else {}
    card.annotations = new_ann
    return new_ann


def _apply_temp_pt_mod(
    card: Any,
    power_delta: int,
    toughness_delta: int,
    source_tag: str,
    turn_seq: int,
) -> dict[str, Any]:
    anns = _ensure_card_annotations_dict(card)
    mods = anns.get("pt_modifiers")
    if not isinstance(mods, list):
        mods = list(mods) if isinstance(mods, (tuple, list)) else []
    entry = {
        "power_delta": int(power_delta),
        "toughness_delta": int(toughness_delta),
        "layer": "7c",
        "duration": "until_end_of_turn",
        "source_tag": source_tag,
        "turn_sequence": turn_seq,
    }
    mods.append(entry)
    anns["pt_modifiers"] = mods
    anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + int(power_delta)
    anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + int(toughness_delta)
    return entry


def _apply_scry(
    sink: Any,
    seat: str,
    amount: int,
    top_order: Sequence[str] = (),
    bottom_refs: Sequence[str] = (),
) -> tuple[list[str], list[str]]:
    """Apply scry ``amount`` for ``seat`` returning ``(top_refs, bottom_refs)``."""
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None or amount <= 0:
        return [], []
    library = player.zones.setdefault("library", [])
    if not library:
        return [], []
    cards = getattr(state, "cards", None) or {}
    count = min(amount, len(library))
    looked_ids = list(library[:count])
    remaining = list(library[count:])

    ref_to_oid = {
        str(getattr(cards.get(oid), "ref", oid)): oid for oid in looked_ids
    }
    oid_set = set(looked_ids)

    bottom_ids: list[str] = []
    for raw in bottom_refs:
        oid = raw if raw in oid_set else ref_to_oid.get(str(raw))
        if oid and oid not in bottom_ids:
            bottom_ids.append(oid)

    top_ids: list[str] = []
    for raw in top_order:
        oid = raw if raw in oid_set else ref_to_oid.get(str(raw))
        if oid and oid not in bottom_ids and oid not in top_ids:
            top_ids.append(oid)

    for oid in looked_ids:
        if oid not in bottom_ids and oid not in top_ids:
            top_ids.append(oid)

    library[:] = top_ids + remaining + bottom_ids
    top_out = [str(getattr(cards.get(oid), "ref", oid)) for oid in top_ids]
    bottom_out = [str(getattr(cards.get(oid), "ref", oid)) for oid in bottom_ids]
    return top_out, bottom_out


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RokusMasteryIntent:
    actor: str
    source_ref: str
    target_ref: str
    x_value: int
    scry_threshold: int
    scry_amount: int
    scry_top_order: tuple[str, ...]
    scry_bottom_refs: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class StandUnitedIntent:
    actor: str
    source_ref: str
    target_ref: str
    power_delta: int
    toughness_delta: int
    required_subtype: str
    scry_amount: int
    scry_top_order: tuple[str, ...]
    scry_bottom_refs: tuple[str, ...]
    turn_sequence: int


P2_B5_46_INTENT_TYPES = (
    RokusMasteryIntent,
    StandUnitedIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_46_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_46_OPS:
        return None
    if raw_effect.get("p2_b5_46_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_46_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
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
        if op == ROKUS_MASTERY_OP:
            for key in ("target_ref", "x_value", "chosen_x", "x", "scry_top_order", "scry_bottom_refs"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == STAND_UNITED_OP:
            for key in ("target_ref", "scry_top_order", "scry_bottom_refs"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_rokus_mastery(
    sink: Any,
    intent: RokusMasteryIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target_ref = intent.target_ref
    x_value = max(0, int(intent.x_value))

    target = _card_by_object_id_or_ref(state, target_ref)
    target_legal = target is not None and _on_battlefield(target) and _is_creature(sink, target)

    damage_dealt = 0
    marked_after = 0
    scry_triggered = False
    scry_top: list[str] = []
    scry_bottom: list[str] = []

    if target_legal:
        assert target is not None
        target_ref = str(getattr(target, "ref", target_ref))
        if x_value > 0:
            old_marked = int(getattr(target, "marked_damage", 0) or 0)
            target.marked_damage = old_marked + x_value
            damage_dealt = x_value
        marked_after = int(getattr(target, "marked_damage", 0) or 0)

        if x_value >= intent.scry_threshold and intent.scry_amount > 0:
            scry_triggered = True
            scry_top, scry_bottom = _apply_scry(
                sink,
                actor,
                intent.scry_amount,
                intent.scry_top_order,
                intent.scry_bottom_refs,
            )

    details = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "target_legal": target_legal,
        "x_value": x_value,
        "damage_dealt": damage_dealt,
        "marked_damage_after": marked_after,
        "scry_triggered": scry_triggered,
        "scry_top": scry_top,
        "scry_bottom": scry_bottom,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{ROKUS_MASTERY_NAME}: target={target_ref} X={x_value} "
        f"damage={damage_dealt} scry={scry_triggered}"
        if target_legal
        else f"{ROKUS_MASTERY_NAME}: fizzled (illegal target {target_ref})"
    )
    _log_event(sink, actor, ROKUS_MASTERY_EVENT, summary, details)
    return actor, details


def _execute_stand_united(
    sink: Any,
    intent: StandUnitedIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target_ref = intent.target_ref

    target = _card_by_object_id_or_ref(state, target_ref)
    target_legal = target is not None and _on_battlefield(target) and _is_creature(sink, target)

    pumped = False
    is_ally = False
    scry_triggered = False
    scry_top: list[str] = []
    scry_bottom: list[str] = []

    if target_legal:
        assert target is not None
        target_ref = str(getattr(target, "ref", target_ref))
        _apply_temp_pt_mod(
            target,
            intent.power_delta,
            intent.toughness_delta,
            source_tag=f"p2_b5_46_stand_united:{intent.source_ref}",
            turn_seq=intent.turn_sequence,
        )
        pumped = True
        is_ally = _has_creature_subtype(sink, target, intent.required_subtype)
        if is_ally and intent.scry_amount > 0:
            scry_triggered = True
            scry_top, scry_bottom = _apply_scry(
                sink,
                actor,
                intent.scry_amount,
                intent.scry_top_order,
                intent.scry_bottom_refs,
            )

    details = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "target_legal": target_legal,
        "pumped": pumped,
        "power_delta": intent.power_delta if pumped else 0,
        "toughness_delta": intent.toughness_delta if pumped else 0,
        "is_ally": is_ally,
        "scry_triggered": scry_triggered,
        "scry_top": scry_top,
        "scry_bottom": scry_bottom,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{STAND_UNITED_NAME}: target={target_ref} "
        f"+{intent.power_delta}/+{intent.toughness_delta} is_ally={is_ally} scry={scry_triggered}"
        if target_legal
        else f"{STAND_UNITED_NAME}: fizzled (illegal target {target_ref})"
    )
    _log_event(sink, actor, STAND_UNITED_EVENT, summary, details)
    return actor, details


def execute_p2_b5_46_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RokusMasteryIntent):
        return _execute_rokus_mastery(sink, intent)
    if isinstance(intent, StandUnitedIntent):
        return _execute_stand_united(sink, intent)
    raise TypeError(f"Unsupported p2_b5_46 intent type: {type(intent).__name__}")
