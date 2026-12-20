"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-190`` (``p2-b5-10``).

Cards covered:
1. Tactical Officer (``1397e7d5-4aa4-4c8d-8957-845579b775f7``)
   - ``Whenever you attack while creatures you control have total power 8 or
     greater, put a +1/+1 counter on this creature. Untap it.``

2. Battle-Scarred Goblin (``3e765710-e567-4af0-b5f5-7c182649b757``)
   - ``Whenever this creature becomes blocked, it deals 1 damage to each
     creature blocking it.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TACTICAL_OFFICER_ORACLE_ID = "1397e7d5-4aa4-4c8d-8957-845579b775f7"
TACTICAL_OFFICER_NAME = "Tactical Officer"
TACTICAL_OFFICER_CAPABILITY = (
    "trigger.attacks.tactical_officer_total_power_8_counter_untap"
)
TACTICAL_OFFICER_TEMPLATE_ID = "p2-b5-10-tactical-officer-attack-v1"
TACTICAL_OFFICER_OP = "p2_b5_10_tactical_officer"
TACTICAL_OFFICER_HANDLER_ID = "choice.p2_b5_10.tactical_officer.v1"
TACTICAL_OFFICER_EVENT = "p2.b5_10.tactical_officer.resolved"
TACTICAL_OFFICER_POWER_THRESHOLD = 8

BATTLE_SCARRED_GOBLIN_ORACLE_ID = "3e765710-e567-4af0-b5f5-7c182649b757"
BATTLE_SCARRED_GOBLIN_NAME = "Battle-Scarred Goblin"
BATTLE_SCARRED_GOBLIN_CAPABILITY = (
    "trigger.becomes_blocked.battle_scarred_goblin_damage_blockers"
)
BATTLE_SCARRED_GOBLIN_TEMPLATE_ID = "p2-b5-10-battle-scarred-goblin-blocked-v1"
BATTLE_SCARRED_GOBLIN_OP = "p2_b5_10_battle_scarred_goblin"
BATTLE_SCARRED_GOBLIN_HANDLER_ID = "choice.p2_b5_10.battle_scarred_goblin.v1"
BATTLE_SCARRED_GOBLIN_EVENT = "p2.b5_10.battle_scarred_goblin.resolved"
BATTLE_SCARRED_GOBLIN_DAMAGE = 1

P2_B5_10_ORACLE_IDS: dict[str, str] = {
    TACTICAL_OFFICER_NAME: TACTICAL_OFFICER_ORACLE_ID,
    BATTLE_SCARRED_GOBLIN_NAME: BATTLE_SCARRED_GOBLIN_ORACLE_ID,
}

P2_B5_10_OPS: frozenset[str] = frozenset(
    {
        TACTICAL_OFFICER_OP,
        BATTLE_SCARRED_GOBLIN_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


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
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def _card_record(host_or_query: Any, card: Any) -> Any | None:
    db = _resolve_card_db(host_or_query)
    if db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id and hasattr(db, "by_oracle_id"):
        rec = db.by_oracle_id(oracle_id)
        if rec is not None:
            return rec
    name = getattr(card, "printed_name", None)
    if name and hasattr(db, "lookup"):
        try:
            return db.lookup(name)
        except Exception:
            return None
    return None


def _is_creature(host_or_query: Any, card: Any) -> bool:
    type_line = getattr(card, "type_line", None) or ""
    if not type_line:
        rec = _card_record(host_or_query, card)
        if rec is not None:
            type_line = getattr(rec, "type_line", None) or ""
    if not type_line:
        return False
    types, _subtypes, _supertypes = type_parts(type_line)
    return "creature" in types


def _card_power(host_or_query: Any, card: Any) -> int:
    """Return effective power (Layer 7c) with graceful fallback."""
    query_fn = getattr(host_or_query, "_public_object_query_result", None)
    if callable(query_fn):
        try:
            row = query_fn(card, _maximum_layer=None)
            eff_p = getattr(row, "effective_power", None)
            if eff_p is not None:
                return int(eff_p)
        except Exception:
            pass
    # Fallback when _public_object_query_result is unavailable or synthetic.
    raw = getattr(card, "power", None)
    if raw is None:
        rec = _card_record(host_or_query, card)
        raw = getattr(rec, "power", None) if rec is not None else None
    try:
        base = int(raw) if raw not in (None, "", "*") else 0
    except (TypeError, ValueError):
        base = 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def _card_toughness(host_or_query: Any, card: Any) -> int:
    """Return effective toughness (Layer 7c) with graceful fallback."""
    query_fn = getattr(host_or_query, "_public_object_query_result", None)
    if callable(query_fn):
        try:
            row = query_fn(card, _maximum_layer=None)
            eff_t = getattr(row, "effective_toughness", None)
            if eff_t is not None:
                return int(eff_t)
        except Exception:
            pass
    raw = getattr(card, "toughness", None)
    if raw is None:
        rec = _card_record(host_or_query, card)
        raw = getattr(rec, "toughness", None) if rec is not None else None
    try:
        base = int(raw) if raw not in (None, "", "*") else 0
    except (TypeError, ValueError):
        base = 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def _card_keywords(host_or_query: Any, card: Any) -> frozenset[str]:
    found: set[str] = set()
    rec = _card_record(host_or_query, card)
    if rec is not None:
        for kw in getattr(rec, "keywords", None) or ():
            if kw:
                found.add(str(kw).strip().lower())
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for kw in ann.get("granted_keywords") or ():
            if kw:
                found.add(str(kw).strip().lower())
        for kw in ann.get("keywords") or ():
            if kw:
                found.add(str(kw).strip().lower())
    return frozenset(found)


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    colors: set[str] = set()
    rec = _card_record(host_or_query, card)
    if rec is not None:
        for c in getattr(rec, "colors", None) or ():
            if c:
                colors.add(str(c).strip().upper())
    if not colors and getattr(card, "printed_name", None) == BATTLE_SCARRED_GOBLIN_NAME:
        colors.add("R")
    return frozenset(colors)


def _color_label_to_code(label: str) -> str:
    mapping = {
        "WHITE": "W",
        "BLUE": "U",
        "BLACK": "B",
        "RED": "R",
        "GREEN": "G",
        "W": "W",
        "U": "U",
        "B": "B",
        "R": "R",
        "G": "G",
    }
    return mapping.get(label.strip().upper(), label.strip().upper())


def _has_protection_from_source(
    host_or_query: Any,
    target: Any,
    source: Any | None,
) -> bool:
    if source is None:
        return False
    target_kws = _card_keywords(host_or_query, target)
    source_colors = _card_colors(host_or_query, source)
    source_is_creature = _is_creature(host_or_query, source)
    for kw in target_kws:
        if not kw.startswith("protection from "):
            continue
        qual = kw[len("protection from "):].strip().lower()
        if qual in ("everything", "all"):
            return True
        if qual in ("creatures", "creature") and source_is_creature:
            return True
        code = _color_label_to_code(qual)
        if code in source_colors:
            return True
    ann = getattr(target, "annotations", None)
    if isinstance(ann, Mapping):
        prot_colors = {
            _color_label_to_code(str(c)) for c in (ann.get("protection_from") or ())
        }
        if prot_colors & source_colors:
            return True
        if "CREATURE" in prot_colors and source_is_creature:
            return True
        if "EVERYTHING" in prot_colors or "ALL" in prot_colors:
            return True
    return False


def _damage_prevented(target: Any) -> bool:
    ann = getattr(target, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("prevent_all_damage", False)):
            return True
        if bool(ann.get("prevent_noncombat_damage", False)):
            return True
    return False


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    payload = dict(details)
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, payload)
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        turn_seq = getattr(state, "turn_sequence", 0)
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = 0
        next_id = len(events) + 1
        events.append(
            Event(
                event_id=next_id,
                revision=int(getattr(state, "revision", next_id) or next_id),
                turn_sequence=turn_seq,
                active_player=getattr(state, "active_player", None) or actor,
                phase=str(getattr(state, "phase", "combat") or "combat"),
                step=str(getattr(state, "step", "declare_blockers") or "declare_blockers"),
                actor=actor,
                code=code,
                summary=summary,
                details=payload,
            )
        )


def _source_ref_from_item(host: Any, item: Any) -> str:
    source_ref = getattr(item, "source_ref", None)
    if source_ref:
        return str(source_ref)
    source_oid = getattr(item, "source_object_id", None)
    if source_oid:
        card = _card_by_object_id_or_ref(host, str(source_oid))
        if card is not None and getattr(card, "ref", None):
            return str(card.ref)
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping) and ctx.get("source_ref"):
        return str(ctx["source_ref"])
    return ""


# ---------------------------------------------------------------------------
# 1. Tactical Officer helpers & intent
# ---------------------------------------------------------------------------

def total_controlled_creature_power(host_or_query: Any, controller: str) -> int:
    """Return the total effective power (Layer 7c) of creatures controlled by
    ``controller`` on the battlefield.
    """
    if not controller:
        return 0
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    total = 0
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        if not _is_creature(host_or_query, card):
            continue
        total += _card_power(host_or_query, card)
    return total


def should_trigger_tactical_officer(
    host_or_query: Any,
    source_ref_or_oid: str,
    attacking_player: str,
) -> bool:
    """Return True iff Tactical Officer is on the battlefield under
    ``attacking_player``'s control and their creatures have total power >= 8.
    """
    card = _card_by_object_id_or_ref(host_or_query, source_ref_or_oid)
    if card is None or not _on_battlefield(card):
        return False
    if _card_controller(card) != attacking_player:
        return False
    return total_controlled_creature_power(host_or_query, attacking_player) >= (
        TACTICAL_OFFICER_POWER_THRESHOLD
    )


@dataclass(frozen=True, slots=True)
class TacticalOfficerIntent:
    """Put a +1/+1 counter on Tactical Officer and untap it.

    Per rulings (2026-10-07), the total-power-8-or-greater condition is checked
    only when attackers are declared, never re-checked on resolution.
    """

    actor: str
    source_ref: str
    power_at_trigger: int | None = None
    condition_met_at_trigger: bool = True


def _execute_tactical_officer(
    sink: Any,
    intent: TacticalOfficerIntent,
) -> tuple[str, dict[str, Any]]:
    card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    details: dict[str, Any] = {
        "card_name": TACTICAL_OFFICER_NAME,
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "power_at_trigger": intent.power_at_trigger,
        "condition_met_at_trigger": intent.condition_met_at_trigger,
        "counter_added": False,
        "untapped": False,
        "resolved_no_op": False,
    }
    if not intent.condition_met_at_trigger:
        details["resolved_no_op"] = True
        details["reason"] = "condition_not_met_at_trigger"
        _log_event(
            sink,
            intent.actor,
            TACTICAL_OFFICER_EVENT,
            f"{TACTICAL_OFFICER_NAME} did not meet power {TACTICAL_OFFICER_POWER_THRESHOLD}+ at declare attackers",
            details,
        )
        return TACTICAL_OFFICER_EVENT, details

    if card is None or not _on_battlefield(card):
        details["resolved_no_op"] = True
        details["reason"] = "left_battlefield"
        _log_event(
            sink,
            intent.actor,
            TACTICAL_OFFICER_EVENT,
            f"{TACTICAL_OFFICER_NAME} left the battlefield before its trigger resolved",
            details,
        )
        return TACTICAL_OFFICER_EVENT, details

    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        new_count = int(counters.get("+1/+1", 0) or 0) + 1
        counters["+1/+1"] = new_count
        details["counter_added"] = True
        details["plus_one_counters"] = new_count

    was_tapped = bool(getattr(card, "tapped", False))
    details["was_tapped"] = was_tapped
    if was_tapped:
        card.tapped = False
        details["untapped"] = True

    _log_event(
        sink,
        intent.actor,
        TACTICAL_OFFICER_EVENT,
        f"{TACTICAL_OFFICER_NAME} gained a +1/+1 counter and {'untapped' if was_tapped else 'was already untapped'}",
        details,
    )
    return TACTICAL_OFFICER_EVENT, details


# ---------------------------------------------------------------------------
# 2. Battle-Scarred Goblin helpers & intent
# ---------------------------------------------------------------------------

def collect_blocking_creature_refs(
    host_or_query: Any,
    source_ref_or_oid: str,
    explicit_blockers: Any = None,
) -> tuple[str, ...]:
    """Return deduplicated refs of creatures blocking ``source_ref_or_oid``,
    preserving order.
    """
    raw_items: list[str] = []
    if explicit_blockers:
        if isinstance(explicit_blockers, str):
            raw_items.append(explicit_blockers)
        elif isinstance(explicit_blockers, (list, tuple, set)):
            for entry in explicit_blockers:
                if entry:
                    raw_items.append(str(entry))

    state = _resolve_state(host_or_query)
    if not raw_items:
        source_card = _card_by_object_id_or_ref(host_or_query, source_ref_or_oid)
        source_oid = (
            str(getattr(source_card, "object_id", "") or "")
            if source_card is not None
            else source_ref_or_oid
        )
        source_ref = (
            str(getattr(source_card, "ref", "") or "")
            if source_card is not None
            else source_ref_or_oid
        )
        combat = getattr(state, "combat", None)
        blockers_map = getattr(combat, "blockers", None) if combat is not None else None
        if isinstance(blockers_map, Mapping):
            # Support both attacker_oid -> [blocker_oids] and blocker_oid -> attacker_oid.
            matched = False
            for key in (source_oid, source_ref):
                if key and key in blockers_map:
                    val = blockers_map[key]
                    if isinstance(val, (list, tuple, set)):
                        for b in val:
                            if b:
                                raw_items.append(str(b))
                        matched = True
                    elif isinstance(val, str) and val:
                        raw_items.append(val)
                        matched = True
            if not matched:
                for b_id, att_id in blockers_map.items():
                    if isinstance(att_id, str) and att_id in (source_oid, source_ref):
                        raw_items.append(str(b_id))

    result: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        card = _card_by_object_id_or_ref(host_or_query, item)
        ref = str(getattr(card, "ref", "") or "") if card is not None else item
        if ref and ref not in seen:
            seen.add(ref)
            result.append(ref)
    return tuple(result)


@dataclass(frozen=True, slots=True)
class BattleScarredGoblinIntent:
    """Deal 1 damage from Battle-Scarred Goblin to each creature blocking it.

    Per rulings (2023-06-16):
    - Triggers only once regardless of how many creatures block it.
    - Deals damage before combat damage.
    - Even if all blocking creatures are destroyed, Battle-Scarred Goblin
      remains blocked (does not become unblocked).
    """

    actor: str
    source_ref: str
    blocker_refs: tuple[str, ...] = ()
    damage_amount: int = BATTLE_SCARRED_GOBLIN_DAMAGE


def _execute_battle_scarred_goblin(
    sink: Any,
    intent: BattleScarredGoblinIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_kws = _card_keywords(sink, source) if source is not None else frozenset()
    has_deathtouch = "deathtouch" in source_kws
    has_lifelink = "lifelink" in source_kws
    has_wither = "wither" in source_kws
    has_infect = "infect" in source_kws

    damaged: list[dict[str, Any]] = []
    prevented: list[str] = []
    skipped: list[dict[str, str]] = []
    total_dealt = 0

    for ref in intent.blocker_refs:
        target = _card_by_ref(sink, ref)
        if target is None or not _on_battlefield(target):
            skipped.append({"ref": ref, "reason": "not_on_battlefield"})
            continue
        if not _is_creature(sink, target):
            skipped.append({"ref": ref, "reason": "not_a_creature"})
            continue
        if _has_protection_from_source(sink, target, source):
            prevented.append(ref)
            continue
        if _damage_prevented(target):
            prevented.append(ref)
            continue

        amount = max(0, int(intent.damage_amount))
        if amount == 0:
            continue

        if has_wither or has_infect:
            counters = getattr(target, "counters", None)
            if isinstance(counters, dict):
                counters["-1/-1"] = int(counters.get("-1/-1", 0) or 0) + amount
        else:
            current_marked = int(getattr(target, "marked_damage", 0) or 0)
            target.marked_damage = current_marked + amount

        total_dealt += amount
        toughness = _card_toughness(sink, target)
        lethal = (
            (has_deathtouch and amount > 0)
            or (int(getattr(target, "marked_damage", 0) or 0) >= toughness and toughness > 0)
            or (toughness <= 0 and (has_wither or has_infect))
        )
        damaged.append(
            {
                "ref": ref,
                "name": getattr(target, "printed_name", ref),
                "damage": amount,
                "marked_damage": int(getattr(target, "marked_damage", 0) or 0),
                "deathtouch": has_deathtouch,
                "wither_or_infect": has_wither or has_infect,
                "lethal": lethal,
            }
        )

    if has_lifelink and total_dealt > 0:
        players = getattr(state, "players", None) or {}
        controller_state = players.get(intent.actor)
        if controller_state is not None and hasattr(controller_state, "life"):
            controller_state.life = int(controller_state.life) + total_dealt

    # CR 509.1h: Battle-Scarred Goblin remains blocked even if every blocker
    # takes lethal damage and is destroyed before combat damage.
    details: dict[str, Any] = {
        "card_name": BATTLE_SCARRED_GOBLIN_NAME,
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "blocker_refs": list(intent.blocker_refs),
        "damaged": damaged,
        "prevented": prevented,
        "skipped": skipped,
        "total_damage_dealt": total_dealt,
        "lifelink_gained": total_dealt if has_lifelink else 0,
        "remains_blocked": bool(intent.blocker_refs),
    }
    _log_event(
        sink,
        intent.actor,
        BATTLE_SCARRED_GOBLIN_EVENT,
        f"{BATTLE_SCARRED_GOBLIN_NAME} dealt {total_dealt} damage across {len(damaged)} blocking creature(s)",
        details,
    )
    return BATTLE_SCARRED_GOBLIN_EVENT, details


# ---------------------------------------------------------------------------
# Stack effect binder & intent dispatcher
# ---------------------------------------------------------------------------

def bind_p2_b5_10_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_10_OPS:
        return None
    if raw_effect.get("p2_b5_10_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_10_version for {op!r}")

    bound = dict(raw_effect)
    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = actor
    source_ref = str(
        raw_effect.get("_source_ref")
        or _source_ref_from_item(host, item)
        or ""
    )
    bound["_source_ref"] = source_ref
    ctx = getattr(item, "context", None) if item is not None else None

    if op == TACTICAL_OFFICER_OP:
        power_at_trigger: int | None = None
        if raw_effect.get("power_at_trigger") is not None:
            power_at_trigger = int(raw_effect["power_at_trigger"])
        elif isinstance(ctx, Mapping) and ctx.get("total_power_at_trigger") is not None:
            power_at_trigger = int(ctx["total_power_at_trigger"])
        elif isinstance(ctx, Mapping) and ctx.get("power_at_trigger") is not None:
            power_at_trigger = int(ctx["power_at_trigger"])
        if power_at_trigger is not None:
            bound["power_at_trigger"] = power_at_trigger
            bound["condition_met_at_trigger"] = (
                power_at_trigger >= TACTICAL_OFFICER_POWER_THRESHOLD
            )
        elif "condition_met_at_trigger" in raw_effect:
            bound["condition_met_at_trigger"] = bool(raw_effect["condition_met_at_trigger"])
        else:
            bound["condition_met_at_trigger"] = True
        return bound

    if op == BATTLE_SCARRED_GOBLIN_OP:
        explicit = (
            raw_effect.get("blocker_refs")
            or (ctx.get("blocker_refs") if isinstance(ctx, Mapping) else None)
            or (ctx.get("blocking_creature_refs") if isinstance(ctx, Mapping) else None)
            or (ctx.get("blockers") if isinstance(ctx, Mapping) else None)
        )
        blocker_refs = collect_blocking_creature_refs(host, source_ref, explicit)
        bound["blocker_refs"] = list(blocker_refs)
        return bound

    return None


P2_B5_10_INTENT_TYPES: tuple[type, ...] = (
    TacticalOfficerIntent,
    BattleScarredGoblinIntent,
)


def execute_p2_b5_10_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TacticalOfficerIntent):
        return _execute_tactical_officer(sink, intent)
    if isinstance(intent, BattleScarredGoblinIntent):
        return _execute_battle_scarred_goblin(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_10 intent: {type(intent).__name__}")
