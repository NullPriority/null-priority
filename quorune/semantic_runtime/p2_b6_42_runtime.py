"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-282`` (``p2-b6-42``).

Cards covered:
1. Hexgold Slash (Instant)
   - ``Hexgold Slash deals 2 damage to target creature. If that creature has
     toxic, Hexgold Slash deals 4 damage to that creature instead.``

2. Chandra's Pyreling (Creature — Elemental Lizard)
   - ``Whenever a source you control deals noncombat damage to an opponent,
     this creature gets +1/+0 and gains double strike until end of turn.``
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

HEXGOLD_SLASH_NAME = "Hexgold Slash"
HEXGOLD_SLASH_TEMPLATE_ID = "p2-b6-42-hexgold-slash-v1"
HEXGOLD_SLASH_OP = "p2_b6_42_hexgold_slash"
HEXGOLD_SLASH_HANDLER_ID = "choice.p2_b6_42.hexgold_slash.v1"
HEXGOLD_SLASH_CAPABILITY = "spell.hexgold_slash.damage_creature_toxic_double"
HEXGOLD_SLASH_EVENT = "p2.b6_42.hexgold_slash.resolved"
HEXGOLD_SLASH_BASE_DAMAGE = 2
HEXGOLD_SLASH_TOXIC_DAMAGE = 4

CHANDRAS_PYRELING_NAME = "Chandra's Pyreling"
CHANDRAS_PYRELING_TEMPLATE_ID = "p2-b6-42-chandras-pyreling-v1"
CHANDRAS_PYRELING_OP = "p2_b6_42_chandras_pyreling"
CHANDRAS_PYRELING_HANDLER_ID = "choice.p2_b6_42.chandras_pyreling.v1"
CHANDRAS_PYRELING_CAPABILITY = "trigger.chandras_pyreling.noncombat_damage_pump_double_strike"
CHANDRAS_PYRELING_EVENT = "p2.b6_42.chandras_pyreling.resolved"
CHANDRAS_PYRELING_STATS_KEY = "p2_b6_42_chandras_pyreling_eot"
CHANDRAS_PYRELING_PUMP_KEY = "p2_b6_42_pyreling_eot"

P2_B6_42_OPS: frozenset[str] = frozenset(
    {
        HEXGOLD_SLASH_OP,
        CHANDRAS_PYRELING_OP,
    }
)

_TOXIC_TEXT_RE = re.compile(r"\btoxic(?:\s+\d+)?\b", re.IGNORECASE)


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
    if hasattr(card_db, "lookup"):
        try:
            return card_db.lookup(name)
        except Exception:
            return None
    return None


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        raw_types = ann.get("types")
        if isinstance(raw_types, (list, tuple, set, frozenset)):
            if any(str(t).lower() == "creature" for t in raw_types):
                return True
        if ann.get("is_creature"):
            return True
    rec = _card_record_for(host_or_query, card)
    type_line = getattr(rec, "type_line", None) if rec is not None else None
    if isinstance(type_line, str) and type_line:
        types, _subtypes, _supertypes = type_parts(type_line)
        return "creature" in types
    return False


def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if _is_battlefield_creature(host_or_query, card) and getattr(card, "ref", None)
    ]
    return tuple(sorted(set(refs)))


def _keyword_collection_has_toxic(keywords: Any) -> bool:
    if isinstance(keywords, Mapping):
        for k, v in keywords.items():
            if "toxic" in str(k).lower():
                if isinstance(v, bool):
                    if v:
                        return True
                elif isinstance(v, (int, float)):
                    if v > 0:
                        return True
                elif v is not None:
                    return True
        return False
    if isinstance(keywords, (list, tuple, set, frozenset)):
        for item in keywords:
            if "toxic" in str(item).lower():
                return True
    return False


def creature_has_toxic(host_or_query: Any, card: Any) -> bool:
    """Return True if *card* currently has toxic (keyword, annotation, or DB)."""
    if card is None:
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("toxic") is True:
            return True
        toxic_val = ann.get("toxic")
        if isinstance(toxic_val, (int, float)) and not isinstance(toxic_val, bool) and toxic_val > 0:
            return True
        toxic_n = ann.get("toxic_value")
        if isinstance(toxic_n, (int, float)) and not isinstance(toxic_n, bool) and toxic_n > 0:
            return True
        if _keyword_collection_has_toxic(ann.get("keywords")):
            return True
        if _keyword_collection_has_toxic(ann.get("granted_keywords")):
            return True
    for attr in ("keywords", "granted_keywords"):
        val = getattr(card, attr, None)
        if val is not None and _keyword_collection_has_toxic(val):
            return True
    if hasattr(host_or_query, "effective_keywords"):
        try:
            eff_kws = host_or_query.effective_keywords(card)
            if _keyword_collection_has_toxic(eff_kws):
                return True
        except Exception:
            pass
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        if _keyword_collection_has_toxic(getattr(rec, "keywords", None)):
            return True
        oracle_text = getattr(rec, "oracle_text", None)
        if isinstance(oracle_text, str) and _TOXIC_TEXT_RE.search(oracle_text):
            return True
    return False


def noncombat_damage_triggers_pyreling(
    controller: str,
    *,
    source_controller: str,
    damaged_player: str,
    amount: int,
    is_combat: bool = False,
) -> bool:
    """Return True when a damage event should trigger Chandra's Pyreling."""
    if is_combat:
        return False
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
        return False
    if not controller or source_controller != controller:
        return False
    if not damaged_player or damaged_player == controller:
        return False
    return True


def _ensure_stats_dict(pstate: Any, key: str) -> dict[str, Any]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, dict):
        entry = {}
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
            event_id=f"{code}-{next_id}",
            revision=next_id,
            turn_sequence=_current_turn_sequence(sink),
            active_player=str(getattr(state, "active_player", None) or actor),
            phase=str(getattr(state, "phase", None) or "main"),
            step=str(getattr(state, "step", None) or "main"),
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
    )


def pyreling_eot_state(
    host_or_query: Any,
    controller: str,
    source_object_id: str,
    source_ref: str,
) -> dict[str, Any]:
    """Return the current-turn EOT pump/double-strike state for a Pyreling."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    key = f"{source_object_id}:{source_ref}"
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, Mapping):
            records = stats.get(CHANDRAS_PYRELING_STATS_KEY)
            if isinstance(records, Mapping):
                entry = records.get(key)
                if isinstance(entry, Mapping) and entry.get("turn_sequence") == turn_seq:
                    return {
                        "power_bonus": int(entry.get("power_bonus", 0)),
                        "toughness_bonus": int(entry.get("toughness_bonus", 0)),
                        "double_strike": bool(entry.get("double_strike", False)),
                        "trigger_count": int(entry.get("trigger_count", 0)),
                        "turn_sequence": turn_seq,
                    }
    return {
        "power_bonus": 0,
        "toughness_bonus": 0,
        "double_strike": False,
        "trigger_count": 0,
        "turn_sequence": turn_seq,
    }


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class HexgoldSlashIntent:
    controller: str
    source_object_id: str
    source_ref: str
    target_ref: str = ""
    stack_ref: str = ""


@dataclass(frozen=True)
class ChandrasPyrelingIntent:
    controller: str
    source_object_id: str
    source_ref: str
    stack_ref: str = ""
    damage_source_ref: str = ""
    damaged_player: str = ""
    damage_amount: int = 0
    is_combat: bool = False


P2_B6_42_INTENT_TYPES: tuple[type, ...] = (
    HexgoldSlashIntent,
    ChandrasPyrelingIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_hexgold_slash(
    sink: Any,
    intent: HexgoldSlashIntent,
) -> tuple[str, dict[str, Any]]:
    details: dict[str, Any] = {
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "damage_dealt": 0,
        "had_toxic": False,
        "resolved": False,
    }
    card = _card_by_ref(sink, intent.target_ref) if intent.target_ref else None
    if card is not None and _is_battlefield_creature(sink, card):
        has_toxic = creature_has_toxic(sink, card)
        damage = HEXGOLD_SLASH_TOXIC_DAMAGE if has_toxic else HEXGOLD_SLASH_BASE_DAMAGE
        current_damage = getattr(card, "marked_damage", 0)
        if not isinstance(current_damage, int) or isinstance(current_damage, bool):
            current_damage = 0
        card.marked_damage = current_damage + damage
        details["had_toxic"] = has_toxic
        details["damage_dealt"] = damage
        details["marked_damage"] = int(card.marked_damage)
        details["resolved"] = True
        summary = (
            f"{HEXGOLD_SLASH_NAME} dealt {damage} damage to {getattr(card, 'printed_name', card.ref)}"
            + (" (toxic)." if has_toxic else ".")
        )
    else:
        summary = f"{HEXGOLD_SLASH_NAME} had no legal creature target on resolution."
    _log_event(sink, intent.controller, HEXGOLD_SLASH_EVENT, summary, details)
    return intent.controller, details


def _execute_chandras_pyreling(
    sink: Any,
    intent: ChandrasPyrelingIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    details: dict[str, Any] = {
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "damage_source_ref": intent.damage_source_ref,
        "damaged_player": intent.damaged_player,
        "damage_amount": int(intent.damage_amount),
        "turn_sequence": turn_seq,
        "applied": False,
    }
    card = _card_by_object_id_or_ref(sink, intent.source_object_id or intent.source_ref)
    if (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and getattr(card, "controller", None) == intent.controller
        and (not intent.source_ref or getattr(card, "ref", None) == intent.source_ref)
    ):
        obj_id = str(getattr(card, "object_id", None) or intent.source_object_id)
        obj_ref = str(getattr(card, "ref", None) or intent.source_ref)
        key = f"{obj_id}:{obj_ref}"

        # Track per-object-instance, per-turn bonus on PlayerState.stats (CR 400.7)
        players = getattr(state, "players", None) or {}
        pstate = players.get(intent.controller)
        prev_bonus = 0
        prev_count = 0
        if pstate is not None:
            records = _ensure_stats_dict(pstate, CHANDRAS_PYRELING_STATS_KEY)
            existing = records.get(key)
            if isinstance(existing, Mapping) and existing.get("turn_sequence") == turn_seq:
                prev_bonus = int(existing.get("power_bonus", 0))
                prev_count = int(existing.get("trigger_count", 0))
            records[key] = {
                "turn_sequence": turn_seq,
                "power_bonus": prev_bonus + 1,
                "toughness_bonus": 0,
                "double_strike": True,
                "trigger_count": prev_count + 1,
            }

        # Apply EOT annotation on the card instance
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            ann = dict(ann) if isinstance(ann, Mapping) else {}
            card.annotations = ann
        eot = ann.get(CHANDRAS_PYRELING_PUMP_KEY)
        if isinstance(eot, Mapping) and eot.get("turn_sequence") == turn_seq:
            ann_power = int(eot.get("power_bonus", 0)) + 1
            ann_count = int(eot.get("trigger_count", 0)) + 1
        else:
            ann_power = 1
            ann_count = 1
        ann[CHANDRAS_PYRELING_PUMP_KEY] = {
            "turn_sequence": turn_seq,
            "power_bonus": ann_power,
            "toughness_bonus": 0,
            "double_strike": True,
            "trigger_count": ann_count,
        }
        # Mirror additive power_bonus and double strike keyword on annotations
        base_bonus = ann.get("power_bonus", 0)
        if not isinstance(base_bonus, int) or isinstance(base_bonus, bool):
            base_bonus = 0
        ann["power_bonus"] = base_bonus + 1
        kws = ann.get("keywords")
        kw_list = list(kws) if isinstance(kws, (list, tuple, set, frozenset)) else []
        if not any(str(k).lower() == "double strike" for k in kw_list):
            kw_list.append("double strike")
        ann["keywords"] = kw_list

        details["applied"] = True
        details["power_bonus"] = ann_power
        details["toughness_bonus"] = 0
        details["double_strike"] = True
        details["trigger_count"] = ann_count
        summary = (
            f"{CHANDRAS_PYRELING_NAME} gets +1/+0 (total +{ann_power}/+0) and "
            "gains double strike until end of turn."
        )
    else:
        summary = f"{CHANDRAS_PYRELING_NAME} left the battlefield; trigger resolved with no effect."
    _log_event(sink, intent.controller, CHANDRAS_PYRELING_EVENT, summary, details)
    return intent.controller, details


def execute_p2_b6_42_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, HexgoldSlashIntent):
        return _execute_hexgold_slash(sink, intent)
    if isinstance(intent, ChandrasPyrelingIntent):
        return _execute_chandras_pyreling(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b6-42 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b6_42_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_42_OPS:
        return None
    controller = str(getattr(item, "controller", None) or raw_effect.get("player") or "")
    source_object_id = str(getattr(item, "source_object_id", None) or "")
    source_ref = str(getattr(item, "ref", None) or "")
    context = getattr(item, "context", None) or {}
    if isinstance(context, Mapping):
        if context.get("source_ref"):
            source_ref = str(context["source_ref"])
        if context.get("source_object_id"):
            source_object_id = str(context["source_object_id"])
    bound: dict[str, Any] = {
        **dict(raw_effect),
        "player": controller,
        "source_object_id": source_object_id,
        "source_ref": source_ref,
        "stack_ref": str(getattr(item, "ref", None) or ""),
    }
    if op == HEXGOLD_SLASH_OP and isinstance(context, Mapping):
        targets = context.get("targets")
        if isinstance(targets, (list, tuple)) and targets:
            bound["target_ref"] = str(targets[0])
        elif context.get("target_ref"):
            bound["target_ref"] = str(context["target_ref"])
    if op == CHANDRAS_PYRELING_OP and isinstance(context, Mapping):
        for key in ("damage_source_ref", "damaged_player", "damage_amount", "is_combat"):
            if key in context:
                bound[key] = context[key]
    return bound


__all__ = [
    "CHANDRAS_PYRELING_CAPABILITY",
    "CHANDRAS_PYRELING_EVENT",
    "CHANDRAS_PYRELING_HANDLER_ID",
    "CHANDRAS_PYRELING_NAME",
    "CHANDRAS_PYRELING_OP",
    "CHANDRAS_PYRELING_PUMP_KEY",
    "CHANDRAS_PYRELING_STATS_KEY",
    "CHANDRAS_PYRELING_TEMPLATE_ID",
    "ChandrasPyrelingIntent",
    "HEXGOLD_SLASH_BASE_DAMAGE",
    "HEXGOLD_SLASH_CAPABILITY",
    "HEXGOLD_SLASH_EVENT",
    "HEXGOLD_SLASH_HANDLER_ID",
    "HEXGOLD_SLASH_NAME",
    "HEXGOLD_SLASH_OP",
    "HEXGOLD_SLASH_TEMPLATE_ID",
    "HEXGOLD_SLASH_TOXIC_DAMAGE",
    "HexgoldSlashIntent",
    "P2_B6_42_INTENT_TYPES",
    "P2_B6_42_OPS",
    "bind_p2_b6_42_effect",
    "creature_has_toxic",
    "execute_p2_b6_42_intent",
    "legal_battlefield_creatures",
    "noncombat_damage_triggers_pyreling",
    "pyreling_eot_state",
]
