"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-188`` (``p2-b5-08``).

Cards covered:
1. I'm a Doctor, Not a . . . (``ad1d8eca-e3bf-479f-a442-bcd8c31bfe7f``)
   - ``Put a +1/+1 counter on target creature you control. Untap it. Until end
     of turn, it gets +1/+1 and becomes a Doctor. (It loses all other creature
     types.)``

2. La'An Noonien-Singh, Security (``ed3b80eb-8915-4428-89b8-90f4278f2733``)
   - ``Whenever you attack while creatures you control have total power 8 or
     greater, target creature can't block this turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

IM_A_DOCTOR_ORACLE_ID = "ad1d8eca-e3bf-479f-a442-bcd8c31bfe7f"
IM_A_DOCTOR_NAME = "I'm a Doctor, Not a . . ."
IM_A_DOCTOR_CAPABILITY = "spell.im_a_doctor_not_a.counter_untap_pump_doctor"
IM_A_DOCTOR_TEMPLATE_ID = "p2-b5-08-im-a-doctor-not-a-v1"
IM_A_DOCTOR_OP = "p2_b5_08_im_a_doctor_not_a"
IM_A_DOCTOR_HANDLER_ID = "choice.p2_b5_08.im_a_doctor_not_a.v1"
IM_A_DOCTOR_EVENT = "p2.b5_08.im_a_doctor_not_a.resolved"
IM_A_DOCTOR_EXPIRE_EVENT = "p2.b5_08.im_a_doctor_not_a.expired"
IM_A_DOCTOR_STATS_KEY = "p2_b5_08_im_a_doctor_riders"
IM_A_DOCTOR_ANNOTATION = "p2_b5_08_im_a_doctor_not_a"

LAAN_ORACLE_ID = "ed3b80eb-8915-4428-89b8-90f4278f2733"
LAAN_NAME = "La'An Noonien-Singh, Security"
LAAN_CAPABILITY = "trigger.attacks.laan_total_power_8_cant_block"
LAAN_TEMPLATE_ID = "p2-b5-08-laan-noonien-singh-security-v1"
LAAN_OP = "p2_b5_08_laan_noonien_singh_security"
LAAN_HANDLER_ID = "choice.p2_b5_08.laan_noonien_singh_security.v1"
LAAN_EVENT = "p2.b5_08.laan_noonien_singh_security.resolved"
LAAN_EXPIRE_EVENT = "p2.b5_08.laan_noonien_singh_security.expired"
LAAN_STATS_KEY = "p2_b5_08_laan_cant_block_riders"
LAAN_ANNOTATION = "p2_b5_08_laan_noonien_singh_security"
LAAN_TOTAL_POWER_THRESHOLD = 8

P2_B5_08_ORACLE_IDS: dict[str, str] = {
    IM_A_DOCTOR_NAME: IM_A_DOCTOR_ORACLE_ID,
    LAAN_NAME: LAAN_ORACLE_ID,
}

P2_B5_08_OPS: frozenset[str] = frozenset(
    {
        IM_A_DOCTOR_OP,
        LAAN_OP,
    }
)

# Common non-creature subtypes preserved when a creature "becomes a Doctor"
# (CR 205.1b: only other creature types are lost).
_NON_CREATURE_SUBTYPES: frozenset[str] = frozenset(
    {
        "aura",
        "background",
        "blood",
        "bobblehead",
        "cartouche",
        "case",
        "class",
        "clue",
        "curse",
        "desert",
        "equipment",
        "food",
        "fortification",
        "forest",
        "gate",
        "gold",
        "incubator",
        "island",
        "junk",
        "lair",
        "locus",
        "map",
        "mine",
        "mountain",
        "plains",
        "power-plant",
        "powerstone",
        "role",
        "rune",
        "saga",
        "shrine",
        "sphere",
        "swamp",
        "tower",
        "treasure",
        "urza's",
        "vehicle",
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


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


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
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        override_tl = ann.get("effective_type_line")
        if isinstance(override_tl, str) and override_tl.strip():
            return override_tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl.strip():
            return rec_tl
    return ""


def _split_type_line_raw(type_line: str) -> tuple[list[str], list[str]]:
    """Split a type line preserving capitalization into (left_parts, subtypes)."""
    raw = (type_line or "").strip()
    if not raw:
        return [], []
    for sep in ("\u2014", "—", "--", " - "):
        if sep in raw:
            left, right = raw.split(sep, 1)
            return left.split(), right.split()
    return raw.split(), []


def _format_type_line(left_parts: list[str], subtypes: list[str]) -> str:
    left = " ".join(p for p in left_parts if p).strip()
    if not subtypes:
        return left
    right = " ".join(s for s in subtypes if s).strip()
    return f"{left} \u2014 {right}" if left else right


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if "creature" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_creature") is True:
            return True
        if ann.get("token_types") and "creature" in {
            str(t).lower() for t in ann.get("token_types") or ()
        }:
            return True
    return False


def _card_keywords(host_or_query: Any, card: Any) -> set[str]:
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
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if rec_kws:
            for k in rec_kws:
                kws.add(str(k).strip().lower())
    return kws


def _is_targetable_by_im_a_doctor(
    host_or_query: Any,
    card: Any,
) -> bool:
    """Respect shroud and protection from green / instants / everything.
    Hexproof does not prevent targeting a creature you control."""
    kws = _card_keywords(host_or_query, card)
    if "shroud" in kws:
        return False
    if (
        "protection from green" in kws
        or "protection from instants" in kws
        or "protection from everything" in kws
    ):
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("shroud") is True:
            return False
        prot = ann.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"green", "g", "instant", "instants", "everything"}:
                return False
    return True


def _is_targetable_by_laan(
    host_or_query: Any,
    card: Any,
    actor: str,
) -> bool:
    """Respect shroud, hexproof (for opponents), and protection from red /
    creatures / everything."""
    kws = _card_keywords(host_or_query, card)
    if "shroud" in kws:
        return False
    controller = _card_controller(card)
    if controller != actor and "hexproof" in kws:
        return False
    if (
        "protection from red" in kws
        or "protection from creatures" in kws
        or "protection from everything" in kws
    ):
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("shroud") is True:
            return False
        if controller != actor and ann.get("hexproof") is True:
            return False
        prot = ann.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"red", "r", "creature", "creatures", "everything"}:
                return False
    return True


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if not isinstance(anns, list):
        anns = []
        state.annotations = anns
    return anns


def _ensure_card_annotations_dict(card: Any) -> dict[str, Any]:
    anns = getattr(card, "annotations", None)
    if not isinstance(anns, dict):
        anns = dict(anns) if isinstance(anns, Mapping) else {}
        card.annotations = anns
    return anns


def _ensure_card_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters) if isinstance(counters, Mapping) else {}
        card.counters = counters
    return counters


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        event_id = len(events) + 1
        events.append(
            Event(
                event_id=event_id,
                revision=int(getattr(state, "revision", event_id) or event_id),
                turn_sequence=_current_turn_sequence(sink),
                active_player=getattr(state, "active_player", actor) or actor,
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _parse_int_stat(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text and (text.isdigit() or (text[0] in "+-" and text[1:].isdigit())):
            return int(text)
    return None


def _creature_effective_power(host_or_query: Any, card: Any) -> int:
    """Compute a creature's effective power using the characteristic engine
    when available, falling back cleanly to base power + counters + bonuses."""
    db = _resolve_card_db(host_or_query)
    if db is not None:
        try:
            from ..characteristic_evaluation import effective_power

            rec = _lookup_card_record(host_or_query, card)
            if rec is not None:
                val = effective_power(card, rec, _maximum_layer=None)
                parsed = _parse_int_stat(val)
                if parsed is not None:
                    ann = getattr(card, "annotations", None)
                    temp_bonus = 0
                    if isinstance(ann, Mapping):
                        temp_bonus += int(ann.get("temp_power_bonus") or 0)
                        temp_bonus += int(ann.get("power_bonus") or 0)
                    return parsed + temp_bonus
        except Exception:
            pass

    base = _parse_int_stat(getattr(card, "power", None))
    if base is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            base = _parse_int_stat(ann.get("power"))
    if base is None:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            base = _parse_int_stat(getattr(rec, "power", None))
    if base is None:
        base = 0

    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1") or 0) if isinstance(counters, Mapping) else 0
    minus = int(counters.get("-1/-1") or 0) if isinstance(counters, Mapping) else 0

    ann = getattr(card, "annotations", None)
    temp_bonus = 0
    if isinstance(ann, Mapping):
        temp_bonus += int(ann.get("temp_power_bonus") or 0)
        temp_bonus += int(ann.get("power_bonus") or 0)
        ueot = ann.get("until_end_of_turn")
        if isinstance(ueot, Mapping):
            temp_bonus += int(ueot.get("power_delta") or 0)

    return base + plus - minus + temp_bonus


def _creature_effective_toughness(host_or_query: Any, card: Any) -> int:
    """Compute a creature's effective toughness with Layer 7c temp bonus."""
    db = _resolve_card_db(host_or_query)
    if db is not None:
        try:
            from ..characteristic_evaluation import effective_toughness

            rec = _lookup_card_record(host_or_query, card)
            if rec is not None:
                val = effective_toughness(card, rec, _maximum_layer=None)
                parsed = _parse_int_stat(val)
                if parsed is not None:
                    ann = getattr(card, "annotations", None)
                    temp_bonus = 0
                    if isinstance(ann, Mapping):
                        temp_bonus += int(ann.get("temp_toughness_bonus") or 0)
                        temp_bonus += int(ann.get("toughness_bonus") or 0)
                    return parsed + temp_bonus
        except Exception:
            pass

    base = _parse_int_stat(getattr(card, "toughness", None))
    if base is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            base = _parse_int_stat(ann.get("toughness"))
    if base is None:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            base = _parse_int_stat(getattr(rec, "toughness", None))
    if base is None:
        base = 0

    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1") or 0) if isinstance(counters, Mapping) else 0
    minus = int(counters.get("-1/-1") or 0) if isinstance(counters, Mapping) else 0

    ann = getattr(card, "annotations", None)
    temp_bonus = 0
    if isinstance(ann, Mapping):
        temp_bonus += int(ann.get("temp_toughness_bonus") or 0)
        temp_bonus += int(ann.get("toughness_bonus") or 0)
        ueot = ann.get("until_end_of_turn")
        if isinstance(ueot, Mapping):
            temp_bonus += int(ueot.get("toughness_delta") or 0)

    return base + plus - minus + temp_bonus


# ---------------------------------------------------------------------------
# Legal query helpers
# ---------------------------------------------------------------------------

def legal_im_a_doctor_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of creatures controlled by ``actor`` that are legal targets
    for I'm a Doctor, Not a . . . (tapped or untapped)."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != actor:
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by_im_a_doctor(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def total_controlled_creature_power(
    host_or_query: Any,
    controller: str,
) -> int:
    """Return the total effective power of all creatures controlled by
    ``controller`` on the battlefield (negative powers subtract per CR 107.1b)."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    total = 0
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        if not _is_creature(host_or_query, card):
            continue
        total += _creature_effective_power(host_or_query, card)
    return total


def laan_trigger_condition_met(
    host_or_query: Any,
    controller: str,
    threshold: int = LAAN_TOTAL_POWER_THRESHOLD,
) -> bool:
    """Return True iff creatures controlled by ``controller`` have total
    effective power >= ``threshold`` (default 8)."""
    return total_controlled_creature_power(host_or_query, controller) >= threshold


def legal_laan_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of creatures on the battlefield that are legal targets for
    La'An Noonien-Singh, Security's triggered ability."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by_laan(host_or_query, card, actor):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def can_creature_block(
    host_or_query: Any,
    card_ref_or_oid: str,
) -> bool:
    """Return False if a creature has an active cant_block_this_turn rider."""
    card = _card_by_object_id_or_ref(host_or_query, card_ref_or_oid)
    if card is None or not _on_battlefield(card):
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("cant_block_this_turn") is True:
            return False
        sources = ann.get("cant_block_sources")
        if isinstance(sources, list) and sources:
            return False
    return True


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ImADoctorNotAIntent:
    actor: str
    source_ref: str = ""
    target_ref: str = ""
    turn_sequence: int = 0


@dataclass(frozen=True)
class LaAnNoonienSinghIntent:
    actor: str
    source_ref: str = ""
    target_ref: str = ""
    trigger_condition_met: bool = True
    turn_sequence: int = 0


P2_B5_08_INTENT_TYPES = (
    ImADoctorNotAIntent,
    LaAnNoonienSinghIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_08_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_08_OPS:
        return None
    if raw_effect.get("p2_b5_08_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_08_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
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
        if "target_ref" not in bound and item_ctx.get("target_ref") is not None:
            bound["target_ref"] = str(item_ctx["target_ref"] or "")
        if op == LAAN_OP:
            if (
                "trigger_condition_met" not in bound
                and item_ctx.get("trigger_condition_met") is not None
            ):
                bound["trigger_condition_met"] = bool(
                    item_ctx["trigger_condition_met"]
                )

    return bound


# ---------------------------------------------------------------------------
# Executors & lifecycle helpers
# ---------------------------------------------------------------------------

def _execute_im_a_doctor_not_a(
    sink: Any,
    intent: ImADoctorNotAIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    target_ref = intent.target_ref
    if not target_ref:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "resolved": False,
            "reason": "no_target",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, IM_A_DOCTOR_EVENT, f"{IM_A_DOCTOR_NAME} had no target", details)
        return IM_A_DOCTOR_EVENT, details

    card = _card_by_ref(sink, target_ref)
    if card is None or not _on_battlefield(card):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "not_on_battlefield",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            IM_A_DOCTOR_EVENT,
            f"{IM_A_DOCTOR_NAME} fizzled (not on battlefield)",
            details,
        )
        return IM_A_DOCTOR_EVENT, details

    if _card_controller(card) != actor:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "not_controlled_by_actor",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            IM_A_DOCTOR_EVENT,
            f"{IM_A_DOCTOR_NAME} fizzled (no longer controlled by actor)",
            details,
        )
        return IM_A_DOCTOR_EVENT, details

    if not _is_creature(sink, card):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "not_a_creature",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            IM_A_DOCTOR_EVENT,
            f"{IM_A_DOCTOR_NAME} fizzled (not a creature)",
            details,
        )
        return IM_A_DOCTOR_EVENT, details

    if not _is_targetable_by_im_a_doctor(sink, card):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "no_longer_targetable",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            IM_A_DOCTOR_EVENT,
            f"{IM_A_DOCTOR_NAME} fizzled (not targetable)",
            details,
        )
        return IM_A_DOCTOR_EVENT, details

    # 1. Put a +1/+1 counter on it (permanent; survives cleanup).
    counters = _ensure_card_counters_dict(card)
    prev_counters = int(counters.get("+1/+1") or 0)
    counters["+1/+1"] = prev_counters + 1

    # 2. Untap it (idempotent if already untapped).
    was_tapped = bool(getattr(card, "tapped", False))
    card.tapped = False

    # 3. Until end of turn, it gets +1/+1 (Layer 7c).
    card_anns = _ensure_card_annotations_dict(card)
    prev_temp_p = int(card_anns.get("temp_power_bonus") or 0)
    prev_temp_t = int(card_anns.get("temp_toughness_bonus") or 0)
    card_anns["temp_power_bonus"] = prev_temp_p + 1
    card_anns["temp_toughness_bonus"] = prev_temp_t + 1

    # 4. Until end of turn, it becomes a Doctor (loses all other creature types,
    #    preserving any non-creature subtypes per CR 205.1b).
    original_type_line = _card_type_line(sink, card)
    left_parts, orig_subtypes = _split_type_line_raw(original_type_line)
    preserved_non_creature = [
        s for s in orig_subtypes if s.lower() in _NON_CREATURE_SUBTYPES
    ]
    new_subtypes = list(preserved_non_creature) + ["Doctor"]
    new_type_line = _format_type_line(left_parts, new_subtypes)
    card_anns["effective_type_line"] = new_type_line
    card_anns["set_creature_subtypes_eot"] = ["Doctor"]

    target_oid = str(getattr(card, "object_id", "") or "")
    source_tag = (
        f"{IM_A_DOCTOR_ANNOTATION}:{source_oid or intent.source_ref}:"
        f"{target_oid}:{turn_seq}"
    )

    rider = {
        "source_object_id": source_oid,
        "source_ref": intent.source_ref,
        "target_object_id": target_oid,
        "target_ref": str(card.ref),
        "controller": actor,
        "source_tag": source_tag,
        "power_bonus": 1,
        "toughness_bonus": 1,
        "previous_type_line": original_type_line,
        "applied_type_line": new_type_line,
        "previous_effective_type_line": (
            original_type_line if "effective_type_line" in card_anns else None
        ),
        "duration": "until_end_of_turn",
        "turn_sequence": turn_seq,
        "active": True,
        "ended_reason": None,
    }
    if actor_pstate is not None:
        _ensure_stats_list(actor_pstate, IM_A_DOCTOR_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(
        {
            "kind": IM_A_DOCTOR_ANNOTATION,
            **rider,
        }
    )

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "target_ref": str(card.ref),
        "target_object_id": target_oid,
        "counters_plus_one": counters["+1/+1"],
        "was_tapped": was_tapped,
        "untapped": True,
        "temp_power_bonus": 1,
        "temp_toughness_bonus": 1,
        "previous_type_line": original_type_line,
        "new_type_line": new_type_line,
        "preserved_non_creature_subtypes": preserved_non_creature,
        "resolved": True,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        IM_A_DOCTOR_EVENT,
        f"{IM_A_DOCTOR_NAME} put a +1/+1 counter on {card.ref}, untapped it, gave +1/+1, and made it a Doctor until end of turn",
        details,
    )
    return IM_A_DOCTOR_EVENT, details


def expire_im_a_doctor_at_cleanup(
    sink: Any,
    *,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    """Expire active I'm a Doctor, Not a . . . temporary +1/+1 pump and Doctor
    subtype replacement during cleanup (CR 514.2), preserving the +1/+1 counter."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    results: list[dict[str, Any]] = []

    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(IM_A_DOCTOR_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict) or not rider.get("active", False):
                continue
            if turn_sequence is not None and rider.get("turn_sequence") != turn_sequence:
                continue

            target_oid = str(rider.get("target_object_id") or "")
            target_ref = str(rider.get("target_ref") or "")
            card = _card_by_object_id_or_ref(sink, target_oid) or _card_by_ref(
                sink, target_ref
            )
            if (
                card is None
                or not _on_battlefield(card)
                or str(getattr(card, "object_id", "") or "") != target_oid
            ):
                rider["active"] = False
                rider["ended_reason"] = "left_battlefield"
                results.append(
                    {
                        "target_ref": target_ref,
                        "ended_reason": "left_battlefield",
                    }
                )
                continue

            card_anns = _ensure_card_annotations_dict(card)
            p_bonus = int(rider.get("power_bonus") or 1)
            t_bonus = int(rider.get("toughness_bonus") or 1)
            card_anns["temp_power_bonus"] = max(
                0, int(card_anns.get("temp_power_bonus") or 0) - p_bonus
            )
            card_anns["temp_toughness_bonus"] = max(
                0, int(card_anns.get("temp_toughness_bonus") or 0) - t_bonus
            )
            card_anns.pop("effective_type_line", None)
            card_anns.pop("set_creature_subtypes_eot", None)

            rider["active"] = False
            rider["ended_reason"] = "cleanup"
            exp_details = {
                "target_ref": str(card.ref),
                "target_object_id": target_oid,
                "controller": str(rider.get("controller") or seat),
                "ended_reason": "cleanup",
                "turn_sequence": rider.get("turn_sequence", 0),
                "counters_retained": int(
                    (getattr(card, "counters", None) or {}).get("+1/+1") or 0
                ),
            }
            _log_event(
                sink,
                str(rider.get("controller") or seat),
                IM_A_DOCTOR_EXPIRE_EVENT,
                f"{IM_A_DOCTOR_NAME} temporary +1/+1 and Doctor subtype expired at cleanup on {card.ref}",
                exp_details,
            )
            results.append(exp_details)

    return results


def _execute_laan_noonien_singh(
    sink: Any,
    intent: LaAnNoonienSinghIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    current_total_power = total_controlled_creature_power(sink, actor)

    if not intent.trigger_condition_met:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "total_power": current_total_power,
            "resolved": False,
            "reason": "total_power_below_8",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            LAAN_EVENT,
            f"{LAAN_NAME} did not trigger (total power {current_total_power} < {LAAN_TOTAL_POWER_THRESHOLD})",
            details,
        )
        return LAAN_EVENT, details

    target_ref = intent.target_ref
    if not target_ref:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "total_power": current_total_power,
            "resolved": False,
            "reason": "no_target",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, LAAN_EVENT, f"{LAAN_NAME} had no target", details)
        return LAAN_EVENT, details

    card = _card_by_ref(sink, target_ref)
    if card is None or not _on_battlefield(card):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "total_power": current_total_power,
            "resolved": False,
            "reason": "not_on_battlefield",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            LAAN_EVENT,
            f"{LAAN_NAME} fizzled (not on battlefield)",
            details,
        )
        return LAAN_EVENT, details

    if not _is_creature(sink, card):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "total_power": current_total_power,
            "resolved": False,
            "reason": "not_a_creature",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            LAAN_EVENT,
            f"{LAAN_NAME} fizzled (not a creature)",
            details,
        )
        return LAAN_EVENT, details

    if not _is_targetable_by_laan(sink, card, actor):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "total_power": current_total_power,
            "resolved": False,
            "reason": "no_longer_targetable",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            LAAN_EVENT,
            f"{LAAN_NAME} fizzled (not targetable)",
            details,
        )
        return LAAN_EVENT, details

    target_oid = str(getattr(card, "object_id", "") or "")
    source_tag = (
        f"{LAAN_ANNOTATION}:{source_oid or intent.source_ref}:"
        f"{target_oid}:{turn_seq}"
    )

    card_anns = _ensure_card_annotations_dict(card)
    card_anns["cant_block_this_turn"] = True
    sources = card_anns.get("cant_block_sources")
    if not isinstance(sources, list):
        sources = []
    if source_tag not in sources:
        sources.append(source_tag)
    card_anns["cant_block_sources"] = sources

    rider = {
        "source_object_id": source_oid,
        "source_ref": intent.source_ref,
        "target_object_id": target_oid,
        "target_ref": str(card.ref),
        "controller": actor,
        "source_tag": source_tag,
        "total_power_at_resolution": current_total_power,
        "duration": "until_end_of_turn",
        "turn_sequence": turn_seq,
        "active": True,
        "ended_reason": None,
    }
    if actor_pstate is not None:
        _ensure_stats_list(actor_pstate, LAAN_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(
        {
            "kind": LAAN_ANNOTATION,
            **rider,
        }
    )

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "target_ref": str(card.ref),
        "target_object_id": target_oid,
        "total_power_at_resolution": current_total_power,
        "cant_block_this_turn": True,
        "resolved": True,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        LAAN_EVENT,
        f"{LAAN_NAME} prevented {card.ref} from blocking this turn",
        details,
    )
    return LAAN_EVENT, details


def expire_laan_at_cleanup(
    sink: Any,
    *,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    """Expire active La'An Noonien-Singh cant_block_this_turn riders at cleanup."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    results: list[dict[str, Any]] = []

    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(LAAN_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict) or not rider.get("active", False):
                continue
            if turn_sequence is not None and rider.get("turn_sequence") != turn_sequence:
                continue

            target_oid = str(rider.get("target_object_id") or "")
            target_ref = str(rider.get("target_ref") or "")
            source_tag = str(rider.get("source_tag") or "")
            card = _card_by_object_id_or_ref(sink, target_oid) or _card_by_ref(
                sink, target_ref
            )
            if card is not None and str(getattr(card, "object_id", "") or "") == target_oid:
                card_anns = _ensure_card_annotations_dict(card)
                sources = card_anns.get("cant_block_sources")
                if isinstance(sources, list):
                    remaining = [s for s in sources if s != source_tag]
                    card_anns["cant_block_sources"] = remaining
                    if not remaining:
                        card_anns["cant_block_this_turn"] = False
                else:
                    card_anns["cant_block_this_turn"] = False

            rider["active"] = False
            rider["ended_reason"] = "cleanup"
            exp_details = {
                "target_ref": target_ref,
                "target_object_id": target_oid,
                "controller": str(rider.get("controller") or seat),
                "ended_reason": "cleanup",
                "turn_sequence": rider.get("turn_sequence", 0),
            }
            _log_event(
                sink,
                str(rider.get("controller") or seat),
                LAAN_EXPIRE_EVENT,
                f"{LAAN_NAME} can't-block restriction expired at cleanup on {target_ref}",
                exp_details,
            )
            results.append(exp_details)

    return results


def execute_p2_b5_08_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ImADoctorNotAIntent):
        return _execute_im_a_doctor_not_a(sink, intent)
    if isinstance(intent, LaAnNoonienSinghIntent):
        return _execute_laan_noonien_singh(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_08 intent: {type(intent).__name__}")
