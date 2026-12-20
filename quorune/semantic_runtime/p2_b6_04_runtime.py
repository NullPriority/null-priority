"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-244`` (``p2-b6-04``).

Cards covered:
1. Dragon's Fire (``7237d607-2613-4786-96d6-55792c2e02b9``)
   - ``As an additional cost to cast this spell, you may reveal a Dragon card
     from your hand or choose a Dragon you control.``
   - ``Dragon's Fire deals 3 damage to target creature or planeswalker. If you
     revealed a Dragon card or chose a Dragon as you cast this spell, Dragon's
     Fire deals damage equal to the power of that card or creature instead.``

2. Pigment Storm (``89abdf4c-ba9d-4602-ae50-cf79c68ea08d``)
   - ``Pigment Storm deals 5 damage to target creature. Excess damage is dealt
     to that creature's controller instead.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DRAGONS_FIRE_ORACLE_ID = "7237d607-2613-4786-96d6-55792c2e02b9"
DRAGONS_FIRE_NAME = "Dragon's Fire"
DRAGONS_FIRE_TEMPLATE_ID = "p2-b6-04-dragons-fire-v1"
DRAGONS_FIRE_OP = "p2_b6_04_dragons_fire"
DRAGONS_FIRE_TARGET_OP = "p2_b6_04_dragons_fire_target"
DRAGONS_FIRE_HANDLER_ID = "choice.p2_b6_04.dragons_fire.v1"
DRAGONS_FIRE_TARGET_HANDLER_ID = "choice.p2_b6_04.dragons_fire_target.v1"
DRAGONS_FIRE_CAPABILITY = "spell.dragons_fire.optional_dragon_reveal_or_choose_damage"
DRAGONS_FIRE_EVENT = "p2.b6_04.dragons_fire.resolved"
DRAGONS_FIRE_STATS_KEY = "p2_b6_04_dragons_fire_riders"
DRAGONS_FIRE_OPTION_NONE = "none"
DRAGONS_FIRE_HAND_PREFIX = "hand:"
DRAGONS_FIRE_BATTLEFIELD_PREFIX = "battlefield:"
DRAGONS_FIRE_BASE_DAMAGE = 3

PIGMENT_STORM_ORACLE_ID = "89abdf4c-ba9d-4602-ae50-cf79c68ea08d"
PIGMENT_STORM_NAME = "Pigment Storm"
PIGMENT_STORM_TEMPLATE_ID = "p2-b6-04-pigment-storm-v1"
PIGMENT_STORM_OP = "p2_b6_04_pigment_storm"
PIGMENT_STORM_HANDLER_ID = "choice.p2_b6_04.pigment_storm.v1"
PIGMENT_STORM_CAPABILITY = "spell.pigment_storm.damage_excess_to_controller"
PIGMENT_STORM_EVENT = "p2.b6_04.pigment_storm.resolved"
PIGMENT_STORM_BASE_DAMAGE = 5

P2_B6_04_ORACLE_IDS: dict[str, str] = {
    DRAGONS_FIRE_NAME: DRAGONS_FIRE_ORACLE_ID,
    PIGMENT_STORM_NAME: PIGMENT_STORM_ORACLE_ID,
}

P2_B6_04_OPS: frozenset[str] = frozenset(
    {
        DRAGONS_FIRE_OP,
        DRAGONS_FIRE_TARGET_OP,
        PIGMENT_STORM_OP,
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
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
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


def _card_types_and_subtypes(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset(), frozenset()
    types, subtypes, _ = type_parts(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
    )


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return types


def _card_keywords_lower(host_or_query: Any, card: Any) -> set[str]:
    keywords: set[str] = set()
    raw = getattr(card, "keywords", None)
    if isinstance(raw, (list, tuple, set, frozenset)):
        keywords.update(str(k).lower() for k in raw)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in ann_kw)
        for flag in ("deathtouch", "changeling"):
            if ann.get(flag):
                keywords.add(flag)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in rec_kw)
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        for kw in ("deathtouch", "changeling"):
            if kw in ot:
                keywords.add(kw)
    return keywords


def _is_dragon_card(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has the Dragon creature type (or Changeling).

    Per rulings for Dragon's Fire, a card with "Dragon" only in its name is NOT
    a Dragon card unless it has the Dragon creature type.
    """
    if card is None:
        return False
    _, subtypes = _card_types_and_subtypes(host_or_query, card)
    if "dragon" in subtypes:
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        extra = ann.get("extra_subtypes")
        if isinstance(extra, (list, tuple, set, frozenset)):
            if any(str(s).lower() == "dragon" for s in extra):
                return True
    if "changeling" in _card_keywords_lower(host_or_query, card):
        return True
    return False


def _card_printed_power(host_or_query: Any, card: Any) -> int:
    """Return integer printed power for a card (e.g. a Dragon card in hand)."""
    for source in (card, getattr(card, "annotations", None), _card_record_for(host_or_query, card)):
        if source is None:
            continue
        raw = source.get("power") if isinstance(source, Mapping) else getattr(source, "power", None)
        if isinstance(raw, int) and not isinstance(raw, bool):
            return raw
        if isinstance(raw, str):
            stripped = raw.strip()
            if stripped.lstrip("-").isdigit():
                return int(stripped)
    return 0


def _effective_int_stat(host_or_query: Any, card: Any, stat: str) -> int:
    """Compute effective power/toughness including Layer 7c deltas."""
    base: int | None = None
    eff_fn = getattr(host_or_query, f"effective_{stat}", None)
    oid = str(getattr(card, "object_id", "") or "")
    if callable(eff_fn) and oid:
        try:
            val = eff_fn(oid)
            if isinstance(val, int) and not isinstance(val, bool):
                base = val
        except Exception:
            base = None
    if base is None:
        for source in (card, getattr(card, "annotations", None), _card_record_for(host_or_query, card)):
            if source is None:
                continue
            raw = source.get(stat) if isinstance(source, Mapping) else getattr(source, stat, None)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
                break
            if isinstance(raw, str) and raw.strip().lstrip("-").isdigit():
                base = int(raw.strip())
                break
    if base is None:
        base = 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    delta = plus - minus
    state = _resolve_state(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = _current_turn_sequence(host_or_query)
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
                delta += d
    return base + delta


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


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _is_battlefield_permanent(card: Any) -> bool:
    return card is not None and getattr(card, "zone", None) == "battlefield"


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    return "creature" in _card_types(host_or_query, card)


def _is_legal_battlefield_planeswalker(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    return "planeswalker" in _card_types(host_or_query, card)


def _is_legal_dragons_fire_target(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    types = _card_types(host_or_query, card)
    return "creature" in types or "planeswalker" in types


# ---------------------------------------------------------------------------
# Public legality & rider helpers
# ---------------------------------------------------------------------------

def legal_dragon_hand_cards(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of Dragon cards in ``controller``'s hand."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "zone", None) == "hand"
        and getattr(card, "owner", None) == controller
        and getattr(card, "ref", None)
        and _is_dragon_card(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_dragon_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of Dragon permanents ``controller`` controls."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if _is_battlefield_permanent(card)
        and getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_dragon_card(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_dragons_fire_dragon_options(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return legal additional-cost choices for Dragon's Fire."""
    options = [DRAGONS_FIRE_OPTION_NONE]
    for ref in legal_dragon_hand_cards(host_or_query, controller):
        options.append(f"{DRAGONS_FIRE_HAND_PREFIX}{ref}")
    for ref in legal_dragon_creatures(host_or_query, controller):
        options.append(f"{DRAGONS_FIRE_BATTLEFIELD_PREFIX}{ref}")
    return tuple(options)


def legal_dragons_fire_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures and planeswalkers."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_legal_dragons_fire_target(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_pigment_storm_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_legal_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def parse_dragons_fire_dragon_choice(raw_choice: str) -> tuple[str, str]:
    """Parse a Dragon's Fire additional-cost option into ``(kind, ref)``."""
    token = str(raw_choice or "").strip()
    if not token or token == DRAGONS_FIRE_OPTION_NONE:
        return (DRAGONS_FIRE_OPTION_NONE, "")
    if token.startswith(DRAGONS_FIRE_HAND_PREFIX):
        return ("hand", token[len(DRAGONS_FIRE_HAND_PREFIX):])
    if token.startswith(DRAGONS_FIRE_BATTLEFIELD_PREFIX):
        return ("battlefield", token[len(DRAGONS_FIRE_BATTLEFIELD_PREFIX):])
    return (DRAGONS_FIRE_OPTION_NONE, "")


def snapshot_dragon_power(host_or_query: Any, dragon_kind: str, dragon_ref: str) -> int | None:
    """Capture a Dragon's power for Dragon's Fire (printed for hand, effective for battlefield)."""
    if dragon_kind == DRAGONS_FIRE_OPTION_NONE or not dragon_ref:
        return None
    card = _card_by_object_id_or_ref(host_or_query, dragon_ref)
    if card is None:
        return None
    if dragon_kind == "hand":
        return _card_printed_power(host_or_query, card)
    if dragon_kind == "battlefield":
        return _effective_int_stat(host_or_query, card, "power")
    return None


def record_dragons_fire_rider(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    dragon_kind: str,
    dragon_ref: str,
    recorded_power: int | None,
) -> dict[str, Any]:
    """Record a CR 400.7 rider on ``PlayerState.stats`` for Dragon's Fire."""
    state = _resolve_state(host_or_query)
    rider = {
        "source_ref": source_ref,
        "controller": controller,
        "dragon_kind": dragon_kind,
        "dragon_ref": dragon_ref,
        "recorded_power": recorded_power,
        "turn_sequence": _current_turn_sequence(host_or_query),
    }
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is not None:
        _ensure_stats_list(pstate, DRAGONS_FIRE_STATS_KEY).append(rider)
    return rider


def _lookup_dragons_fire_rider(state: Any, controller: str, source_ref: str) -> dict[str, Any] | None:
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None) or {}
    riders = stats.get(DRAGONS_FIRE_STATS_KEY)
    if not isinstance(riders, list):
        return None
    for rider in reversed(riders):
        if isinstance(rider, Mapping) and rider.get("source_ref") == source_ref:
            return dict(rider)
    return None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DragonsFireIntent:
    controller: str
    source_ref: str
    target_ref: str
    dragon_kind: str = DRAGONS_FIRE_OPTION_NONE
    dragon_ref: str = ""
    recorded_power: int | None = None
    capability: str = DRAGONS_FIRE_CAPABILITY


@dataclass(frozen=True)
class PigmentStormIntent:
    controller: str
    source_ref: str
    target_ref: str
    total_damage: int = PIGMENT_STORM_BASE_DAMAGE
    capability: str = PIGMENT_STORM_CAPABILITY


P2_B6_04_INTENT_TYPES = (
    DragonsFireIntent,
    PigmentStormIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _apply_damage_to_planeswalker(target: Any, amount: int) -> int:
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


def _execute_dragons_fire(
    sink: Any,
    intent: DragonsFireIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_legal_dragons_fire_target(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "dragon_kind": intent.dragon_kind,
            "dragon_ref": intent.dragon_ref,
            "damage": 0,
            "used_lki": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            DRAGONS_FIRE_EVENT,
            f"{DRAGONS_FIRE_NAME}: fizzled (target {intent.target_ref} is no longer a legal creature or planeswalker)",
            details,
        )
        return actor, details

    dragon_kind = intent.dragon_kind or DRAGONS_FIRE_OPTION_NONE
    dragon_ref = intent.dragon_ref or ""
    recorded_power = intent.recorded_power
    if dragon_kind == DRAGONS_FIRE_OPTION_NONE:
        rider = _lookup_dragons_fire_rider(state, actor, intent.source_ref)
        if rider is not None and rider.get("dragon_kind") in ("hand", "battlefield"):
            dragon_kind = str(rider["dragon_kind"])
            dragon_ref = str(rider.get("dragon_ref") or "")
            raw_rp = rider.get("recorded_power")
            if isinstance(raw_rp, int) and not isinstance(raw_rp, bool):
                recorded_power = raw_rp

    used_lki = False
    if dragon_kind == "battlefield" and dragon_ref:
        dragon_card = _card_by_object_id_or_ref(sink, dragon_ref)
        if _is_battlefield_permanent(dragon_card):
            damage = max(0, _effective_int_stat(sink, dragon_card, "power"))
        else:
            used_lki = True
            if isinstance(recorded_power, int) and not isinstance(recorded_power, bool):
                damage = max(0, recorded_power)
            else:
                damage = 0
    elif dragon_kind == "hand" and dragon_ref:
        if isinstance(recorded_power, int) and not isinstance(recorded_power, bool):
            damage = max(0, recorded_power)
        else:
            dragon_card = _card_by_object_id_or_ref(sink, dragon_ref)
            damage = max(0, _card_printed_power(sink, dragon_card)) if dragon_card is not None else 0
    else:
        damage = DRAGONS_FIRE_BASE_DAMAGE

    types = _card_types(sink, target)
    is_creature = "creature" in types
    is_planeswalker = "planeswalker" in types
    loyalty_removed = 0

    if damage > 0:
        if is_creature:
            target.marked_damage = int(getattr(target, "marked_damage", 0) or 0) + damage
        if is_planeswalker:
            loyalty_removed = _apply_damage_to_planeswalker(target, damage)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_is_creature": is_creature,
        "target_is_planeswalker": is_planeswalker,
        "dragon_kind": dragon_kind,
        "dragon_ref": dragon_ref,
        "damage": damage,
        "loyalty_removed": loyalty_removed,
        "used_lki": used_lki,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        DRAGONS_FIRE_EVENT,
        f"{DRAGONS_FIRE_NAME}: dealt {damage} damage to {target.ref} (dragon_kind={dragon_kind}, used_lki={used_lki})",
        details,
    )
    return actor, details


def _compute_excess_damage(
    damage: int,
    toughness: int,
    marked_before: int,
    dt_marked_before: bool,
    source_has_deathtouch: bool = False,
) -> int:
    """Compute excess damage using native rules helper when available."""
    if damage <= 0:
        return 0
    from _quorune_rules_native import committed_lethal_excess

    raw_excess = committed_lethal_excess(
        damage,
        (toughness, marked_before, dt_marked_before),
        None,
        None,
        source_has_deathtouch,
    )
    if not isinstance(raw_excess, int) or isinstance(raw_excess, bool):
        return 0
    return max(0, min(damage, raw_excess))


def _execute_pigment_storm(
    sink: Any,
    intent: PigmentStormIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    total_damage = max(0, int(intent.total_damage))
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "target_controller": "",
            "total_damage": total_damage,
            "damage_to_creature": 0,
            "excess_damage": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            PIGMENT_STORM_EVENT,
            f"{PIGMENT_STORM_NAME}: fizzled (target {intent.target_ref} is no longer a legal creature; no damage dealt)",
            details,
        )
        return actor, details

    target_controller = str(getattr(target, "controller", None) or "")
    toughness = _effective_int_stat(sink, target, "toughness")
    marked_before = int(getattr(target, "marked_damage", 0) or 0)
    dt_marked_before = bool(getattr(target, "deathtouch_damage", False))

    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    source_has_dt = "deathtouch" in _card_keywords_lower(sink, source_card) if source_card is not None else False

    excess_damage = _compute_excess_damage(
        total_damage,
        toughness,
        marked_before,
        dt_marked_before,
        source_has_dt,
    )
    damage_to_creature = total_damage - excess_damage

    if damage_to_creature > 0:
        target.marked_damage = marked_before + damage_to_creature
        if source_has_dt:
            target.deathtouch_damage = True

    if excess_damage > 0 and target_controller:
        pstate = (getattr(state, "players", None) or {}).get(target_controller)
        if pstate is not None:
            pstate.life = int(getattr(pstate, "life", 0) or 0) - excess_damage

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_controller": target_controller,
        "total_damage": total_damage,
        "damage_to_creature": damage_to_creature,
        "excess_damage": excess_damage,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        PIGMENT_STORM_EVENT,
        f"{PIGMENT_STORM_NAME}: dealt {damage_to_creature} damage to {target.ref} and {excess_damage} excess damage to {target_controller}",
        details,
    )
    return actor, details


def execute_p2_b6_04_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DragonsFireIntent):
        return _execute_dragons_fire(sink, intent)
    if isinstance(intent, PigmentStormIntent):
        return _execute_pigment_storm(sink, intent)
    raise TypeError(f"Unsupported p2_b6_04 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_04_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_04_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
