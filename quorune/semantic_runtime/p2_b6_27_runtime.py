"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-267`` (``p2-b6-27``).

Cards covered:
1. Elrond, Lord of Rivendell (``099ae8f2-5c84-43ab-aaa1-ea69f2bba784``)
   - ``Whenever Elrond or another creature you control enters, scry 1. If this
     is the second time this ability has resolved this turn, the Ring tempts
     you.``

2. Fear, Fire, Foes! (``35a0e085-df04-454d-b4d3-42db387bbad0``)
   - ``Damage can't be prevented this turn. Fear, Fire, Foes! deals X damage to
     target creature and 1 damage to each other creature with the same
     controller.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ELROND_NAME = "Elrond, Lord of Rivendell"
ELROND_TEMPLATE_ID = "p2-b6-27-elrond-lord-of-rivendell-v1"
ELROND_OP = "p2_b6_27_elrond_lord_of_rivendell"
ELROND_RING_BEARER_OP = "p2_b6_27_elrond_ring_bearer"
ELROND_HANDLER_ID = "choice.p2_b6_27.elrond_lord_of_rivendell.v1"
ELROND_RING_BEARER_HANDLER_ID = "choice.p2_b6_27.elrond_ring_bearer.v1"
ELROND_CAPABILITY = (
    "triggered.elrond_lord_of_rivendell.creature_enters_scry_1_second_ring_tempts"
)
ELROND_EVENT = "p2.b6_27.elrond_lord_of_rivendell.resolved"
ELROND_RESOLUTION_STATS_KEY = "p2_b6_27_elrond_resolution_counts"
ELROND_RING_STATE_STATS_KEY = "p2_b6_27_ring_state"
ELROND_SCRY_TOP = "top"
ELROND_SCRY_BOTTOM = "bottom"
ELROND_SECOND_RESOLUTION = 2

FEAR_FIRE_FOES_NAME = "Fear, Fire, Foes!"
FEAR_FIRE_FOES_TEMPLATE_ID = "p2-b6-27-fear-fire-foes-v1"
FEAR_FIRE_FOES_OP = "p2_b6_27_fear_fire_foes"
FEAR_FIRE_FOES_HANDLER_ID = "choice.p2_b6_27.fear_fire_foes.v1"
FEAR_FIRE_FOES_CAPABILITY = (
    "spell.fear_fire_foes.cant_prevent_damage_x_and_1_same_controller"
)
FEAR_FIRE_FOES_EVENT = "p2.b6_27.fear_fire_foes.resolved"
DAMAGE_CANT_BE_PREVENTED_STATS_KEY = "p2_b6_27_damage_cant_be_prevented_turns"

P2_B6_27_OPS: frozenset[str] = frozenset(
    {
        ELROND_OP,
        ELROND_RING_BEARER_OP,
        FEAR_FIRE_FOES_OP,
    }
)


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


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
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


def _card_type_parts_lower(
    host_or_query: Any, card: Any
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return (frozenset(), frozenset(), frozenset())
    types, subtypes, supertypes = type_parts(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
        frozenset(p.lower() for p in supertypes),
    )


def _ensure_stats_dict(player_state: Any, key: str) -> dict[str, Any]:
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, dict):
        bucket = {}
        stats[key] = bucket
    return bucket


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


def resolve_x_value(
    item: Any = None, effect: Mapping[str, Any] | None = None
) -> int:
    """Extract non-negative X value from effect or stack item context/x_value."""
    sources: list[Mapping[str, Any]] = []
    if isinstance(effect, Mapping):
        sources.append(effect)
    ctx = getattr(item, "context", None) if item is not None else None
    if isinstance(ctx, Mapping):
        sources.append(ctx)
    for src in sources:
        for key in ("x_value", "chosen_x", "x", "X"):
            raw = src.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                return max(0, raw)
            if isinstance(raw, str) and raw.lstrip("-").isdigit():
                return max(0, int(raw))
    item_x = getattr(item, "x_value", None) if item is not None else None
    if isinstance(item_x, int) and not isinstance(item_x, bool):
        return max(0, item_x)
    return 0


# ---------------------------------------------------------------------------
# Query helpers
# ---------------------------------------------------------------------------

def legal_battlefield_creatures(
    host_or_query: Any,
    *,
    controller: str | None = None,
) -> tuple[str, ...]:
    """Return sorted refs of battlefield creature permanents (optionally filtered by controller)."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if controller is not None and getattr(card, "controller", None) != controller:
            continue
        types, _, _ = _card_type_parts_lower(host_or_query, card)
        if "creature" in types:
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    refs.sort()
    return tuple(refs)


def controller_library_top_ref(host_or_query: Any, controller: str) -> str:
    """Return the ref (or object_id) of the top card of ``controller``'s library, or empty string."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ""
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, Mapping):
        return ""
    lib = zones.get("library")
    if not lib:
        return ""
    top_oid = str(lib[0])
    card = (getattr(state, "cards", None) or {}).get(top_oid)
    if card is not None:
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            return ref
    return top_oid


def elrond_resolution_count(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return how many times Elrond's ability from ``source_ref`` has resolved this turn."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return 0
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return 0
    bucket = stats.get(ELROND_RESOLUTION_STATS_KEY)
    if not isinstance(bucket, Mapping):
        return 0
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    turn_map = bucket.get(str(cur_turn))
    if not isinstance(turn_map, Mapping):
        return 0
    raw = turn_map.get(source_ref, 0)
    return int(raw) if isinstance(raw, int) and not isinstance(raw, bool) else 0


def elrond_ring_state(host_or_query: Any, controller: str) -> dict[str, Any]:
    """Return a snapshot dict of ``controller``'s Ring temptation state."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return {"temptation_count": 0, "ring_bearer_ref": "", "has_ring_emblem": False}
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return {"temptation_count": 0, "ring_bearer_ref": "", "has_ring_emblem": False}
    ring_map = stats.get(ELROND_RING_STATE_STATS_KEY)
    if not isinstance(ring_map, Mapping):
        return {"temptation_count": 0, "ring_bearer_ref": "", "has_ring_emblem": False}
    return {
        "temptation_count": int(ring_map.get("temptation_count", 0) or 0),
        "ring_bearer_ref": str(ring_map.get("ring_bearer_ref", "") or ""),
        "has_ring_emblem": bool(ring_map.get("has_ring_emblem", False)),
    }


def is_damage_prevention_blocked(
    host_or_query: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if damage can't be prevented this turn due to Fear, Fire, Foes!."""
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    turn_key = str(cur_turn)
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        turns = stats.get(DAMAGE_CANT_BE_PREVENTED_STATS_KEY)
        if isinstance(turns, Mapping) and turns.get(turn_key):
            return True
    return False


def elrond_trigger_matches(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    entering_card: Any,
) -> bool:
    """Return True if ``entering_card`` entering triggers Elrond's ability."""
    if entering_card is None:
        return False
    if getattr(entering_card, "controller", None) != controller:
        return False
    entering_ref = str(getattr(entering_card, "ref", "") or "")
    if source_ref and entering_ref == source_ref:
        return True
    types, _, _ = _card_type_parts_lower(host_or_query, entering_card)
    return "creature" in types


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ElrondLordOfRivendellIntent:
    controller: str
    source_ref: str
    scry_placement: str = ELROND_SCRY_TOP
    ring_bearer_ref: str = ""
    turn_sequence: int = 0
    capability: str = ELROND_CAPABILITY
    event_code: str = ELROND_EVENT


@dataclass(frozen=True)
class FearFireFoesIntent:
    controller: str
    source_ref: str
    target_creature_ref: str
    x_value: int = 0
    turn_sequence: int = 0
    capability: str = FEAR_FIRE_FOES_CAPABILITY
    event_code: str = FEAR_FIRE_FOES_EVENT


P2_B6_27_INTENT_TYPES = (
    ElrondLordOfRivendellIntent,
    FearFireFoesIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_elrond_lord_of_rivendell(
    sink: Any,
    intent: ElrondLordOfRivendellIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    cur_turn = intent.turn_sequence or _current_turn_sequence(sink)
    pstate = (getattr(state, "players", None) or {}).get(actor)

    scried_card_ref = ""
    placement = intent.scry_placement if intent.scry_placement in (ELROND_SCRY_TOP, ELROND_SCRY_BOTTOM) else ELROND_SCRY_TOP
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, Mapping):
            lib = zones.get("library")
            if isinstance(lib, list) and len(lib) > 0:
                top_oid = str(lib[0])
                top_card = (getattr(state, "cards", None) or {}).get(top_oid)
                scried_card_ref = (
                    str(getattr(top_card, "ref", "") or top_oid)
                    if top_card is not None
                    else top_oid
                )
                if placement == ELROND_SCRY_BOTTOM and len(lib) > 1:
                    lib.append(lib.pop(0))

    resolution_count = 0
    ring_tempted = False
    chosen_ring_bearer = ""
    temptation_count = 0
    if pstate is not None:
        # CR 400.7 & CR 603.2i: per-source, per-turn resolution count stored in PlayerState.stats.
        bucket = _ensure_stats_dict(pstate, ELROND_RESOLUTION_STATS_KEY)
        turn_key = str(cur_turn)
        turn_map = bucket.get(turn_key)
        if not isinstance(turn_map, dict):
            turn_map = {}
            bucket[turn_key] = turn_map
        resolution_count = int(turn_map.get(intent.source_ref, 0) or 0) + 1
        turn_map[intent.source_ref] = resolution_count

        if resolution_count == ELROND_SECOND_RESOLUTION:
            ring_tempted = True
            ring_map = _ensure_stats_dict(pstate, ELROND_RING_STATE_STATS_KEY)
            temptation_count = int(ring_map.get("temptation_count", 0) or 0) + 1
            ring_map["temptation_count"] = temptation_count
            ring_map["has_ring_emblem"] = True
            if intent.ring_bearer_ref:
                candidate = _card_by_object_id_or_ref(sink, intent.ring_bearer_ref)
                if (
                    candidate is not None
                    and getattr(candidate, "zone", None) == "battlefield"
                    and getattr(candidate, "controller", None) == actor
                ):
                    types, _, _ = _card_type_parts_lower(sink, candidate)
                    if "creature" in types:
                        chosen_ring_bearer = str(getattr(candidate, "ref", "") or "")
                        ring_map["ring_bearer_ref"] = chosen_ring_bearer
        else:
            existing_ring = elrond_ring_state(sink, actor)
            temptation_count = existing_ring["temptation_count"]

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "turn_sequence": cur_turn,
        "scried_card_ref": scried_card_ref,
        "scry_placement": placement if scried_card_ref else "empty_library",
        "resolution_count": resolution_count,
        "ring_tempted": ring_tempted,
        "temptation_count": temptation_count,
        "ring_bearer_ref": chosen_ring_bearer,
    }
    _log_event(
        sink,
        actor,
        ELROND_EVENT,
        (
            f"{ELROND_NAME}: scry 1 ({details['scry_placement']}), "
            f"resolution #{resolution_count}"
            + (f", Ring tempts (count={temptation_count})" if ring_tempted else "")
        ),
        details,
    )
    return actor, details


def _execute_fear_fire_foes(
    sink: Any,
    intent: FearFireFoesIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    cur_turn = intent.turn_sequence or _current_turn_sequence(sink)
    x_val = max(0, int(intent.x_value))

    target = _card_by_object_id_or_ref(sink, intent.target_creature_ref)
    target_valid = False
    if target is not None and getattr(target, "zone", None) == "battlefield":
        types, _, _ = _card_type_parts_lower(sink, target)
        target_valid = "creature" in types

    if not target_valid:
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "turn_sequence": cur_turn,
            "x_value": x_val,
            "target_creature_ref": intent.target_creature_ref,
            "fizzled": True,
            "damage_cant_be_prevented": False,
            "target_damage": 0,
            "splash_damage_by_ref": {},
            "total_damage_dealt": 0,
        }
        _log_event(
            sink,
            actor,
            FEAR_FIRE_FOES_EVENT,
            f"{FEAR_FIRE_FOES_NAME}: fizzled (target {intent.target_creature_ref or 'none'} illegal)",
            details,
        )
        return actor, details

    # Mark damage as unpreventable for the current turn on all in-game players.
    players = getattr(state, "players", None) or {}
    turn_key = str(cur_turn)
    for pstate in players.values():
        turns = _ensure_stats_dict(pstate, DAMAGE_CANT_BE_PREVENTED_STATS_KEY)
        turns[turn_key] = True

    target_ref = str(getattr(target, "ref", "") or "")
    target_controller = str(getattr(target, "controller", "") or "")
    target_marked_before = int(getattr(target, "marked_damage", 0) or 0)
    if x_val > 0:
        target.marked_damage = target_marked_before + x_val
    total_damage = x_val

    splash_damage_by_ref: dict[str, int] = {}
    cards = getattr(state, "cards", None) or {}
    for card in sorted(cards.values(), key=lambda c: str(getattr(c, "ref", "") or "")):
        if getattr(card, "zone", None) != "battlefield":
            continue
        c_ref = str(getattr(card, "ref", "") or "")
        if not c_ref or c_ref == target_ref:
            continue
        if str(getattr(card, "controller", "") or "") != target_controller:
            continue
        types, _, _ = _card_type_parts_lower(sink, card)
        if "creature" not in types:
            continue
        card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + 1
        splash_damage_by_ref[c_ref] = 1
        total_damage += 1

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "turn_sequence": cur_turn,
        "x_value": x_val,
        "target_creature_ref": target_ref,
        "target_controller": target_controller,
        "fizzled": False,
        "damage_cant_be_prevented": True,
        "target_damage": x_val,
        "splash_damage_by_ref": splash_damage_by_ref,
        "total_damage_dealt": total_damage,
    }
    _log_event(
        sink,
        actor,
        FEAR_FIRE_FOES_EVENT,
        (
            f"{FEAR_FIRE_FOES_NAME}: damage unpreventable this turn, "
            f"{x_val} to {target_ref}, 1 each to {len(splash_damage_by_ref)} other creature(s) "
            f"controlled by {target_controller}"
        ),
        details,
    )
    return actor, details


def execute_p2_b6_27_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ElrondLordOfRivendellIntent):
        return _execute_elrond_lord_of_rivendell(sink, intent)
    if isinstance(intent, FearFireFoesIntent):
        return _execute_fear_fire_foes(sink, intent)
    raise TypeError(f"Unsupported p2_b6_27 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_27_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_27_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op == FEAR_FIRE_FOES_OP:
        bound["x_value"] = resolve_x_value(item, raw_effect)
    return bound
