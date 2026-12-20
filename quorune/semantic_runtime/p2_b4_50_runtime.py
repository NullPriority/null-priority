"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-170`` (``p2-b4-50``).

Cards covered:
1. Fiery Justice (``333809cb-e196-45f2-8a67-31374438e56e``)
   - ``Fiery Justice deals 5 damage divided as you choose among any number of
     targets. Target opponent gains 5 life.``

2. Fireball (``aa7714b0-2bfb-458a-8ebf-37ec2c53383e``)
   - ``This spell costs {1} more to cast for each target beyond the first.``
   - ``Fireball deals X damage divided evenly, rounded down, among any number
     of targets.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FIERY_JUSTICE_ORACLE_ID = "333809cb-e196-45f2-8a67-31374438e56e"
FIERY_JUSTICE_NAME = "Fiery Justice"
FIERY_JUSTICE_CAPABILITY = (
    "spell.fiery_justice.divided_damage_and_opponent_life_gain"
)
FIERY_JUSTICE_TEMPLATE_ID = "p2-b4-50-fiery-justice-v1"
FIERY_JUSTICE_OP = "p2_b4_50_fiery_justice_resolve"
FIERY_JUSTICE_HANDLER_ID = "choice.p2_b4_50.fiery_justice.v1"
FIERY_JUSTICE_EVENT = "p2.b4_50.fiery_justice.resolved"
FIERY_JUSTICE_FIZZLE_EVENT = "p2.b4_50.fiery_justice.fizzled"
FIERY_JUSTICE_STATS_KEY = "p2_b4_50_fiery_justice_resolutions"
FIERY_JUSTICE_TOTAL_DAMAGE = 5
FIERY_JUSTICE_LIFE_GAIN = 5

FIREBALL_ORACLE_ID = "aa7714b0-2bfb-458a-8ebf-37ec2c53383e"
FIREBALL_NAME = "Fireball"
FIREBALL_COST_CAPABILITY = "static.cost.fireball_additional_per_extra_target"
FIREBALL_COST_TEMPLATE_ID = "p2-b4-50-fireball-cost-v1"
FIREBALL_COST_OP = "p2_b4_50_fireball_target_cost"
FIREBALL_COST_HANDLER_ID = "choice.p2_b4_50.fireball_cost.v1"
FIREBALL_COST_EVENT = "p2.b4_50.fireball.additional_cost"
FIREBALL_COST_STATS_KEY = "p2_b4_50_fireball_costs"

FIREBALL_DAMAGE_CAPABILITY = "spell.fireball.x_damage_divided_evenly_rounded_down"
FIREBALL_DAMAGE_TEMPLATE_ID = "p2-b4-50-fireball-damage-v1"
FIREBALL_DAMAGE_OP = "p2_b4_50_fireball_resolve"
FIREBALL_DAMAGE_HANDLER_ID = "choice.p2_b4_50.fireball_damage.v1"
FIREBALL_DAMAGE_EVENT = "p2.b4_50.fireball.resolved"
FIREBALL_FIZZLE_EVENT = "p2.b4_50.fireball.fizzled"
FIREBALL_STATS_KEY = "p2_b4_50_fireball_resolutions"

P2_B4_50_ORACLE_IDS: dict[str, str] = {
    FIERY_JUSTICE_NAME: FIERY_JUSTICE_ORACLE_ID,
    FIREBALL_NAME: FIREBALL_ORACLE_ID,
}

P2_B4_50_OPS: frozenset[str] = frozenset(
    {
        FIERY_JUSTICE_OP,
        FIREBALL_COST_OP,
        FIREBALL_DAMAGE_OP,
    }
)


# ---------------------------------------------------------------------------
# Pure math / validation helpers
# ---------------------------------------------------------------------------

def fireball_additional_generic_cost(target_count: int) -> int:
    """CR 601.2f: Fireball costs {1} more for each target beyond the first."""
    return max(0, int(target_count) - 1)


def fireball_per_target_damage(x_value: int, target_count: int) -> int:
    """CR 107.3a / CR 608.2b: X damage divided evenly, rounded down."""
    count = int(target_count)
    x = int(x_value)
    if count <= 0 or x <= 0:
        return 0
    return x // count


def validate_fiery_justice_division(
    division: Mapping[str, Any] | Iterable[tuple[str, Any]] | None,
    *,
    total: int = FIERY_JUSTICE_TOTAL_DAMAGE,
) -> dict[str, int]:
    """Validate Fiery Justice damage division per CR 601.2d.

    - Empty division is allowed (0 damage targets).
    - Otherwise each chosen target must receive an integer >= 1 damage,
      with no duplicate target keys, and the sum must equal ``total`` (5).
    """
    if division is None:
        return {}
    if isinstance(division, Mapping):
        items = list(division.items())
    else:
        items = list(division)
    if not items:
        return {}
    cleaned: dict[str, int] = {}
    running = 0
    for raw_target, raw_amount in items:
        target_key = str(raw_target or "")
        if not target_key:
            raise SemanticNodeError("Damage division target key must be non-empty")
        if target_key in cleaned:
            raise SemanticNodeError(f"Duplicate damage target: {target_key}")
        if isinstance(raw_amount, bool) or not isinstance(raw_amount, int):
            raise SemanticNodeError(
                f"Damage amount for {target_key} must be an integer"
            )
        if raw_amount < 1:
            raise SemanticNodeError(
                f"Each chosen target must receive at least 1 damage (CR 601.2d): "
                f"{target_key} got {raw_amount}"
            )
        cleaned[target_key] = raw_amount
        running += raw_amount
    if running != total:
        raise SemanticNodeError(
            f"{FIERY_JUSTICE_NAME} damage division must sum to {total}, got {running}"
        )
    return cleaned


# ---------------------------------------------------------------------------
# State inspection helpers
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


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return next(
        (c for c in cards.values() if getattr(c, "ref", None) == identifier),
        None,
    )


def _card_type_line(host_or_query: Any, card: Any) -> str:
    tl = getattr(card, "type_line", None)
    if tl:
        return str(tl)
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping) and anns.get("type_line"):
        return str(anns["type_line"])
    db = getattr(host_or_query, "db", None) or getattr(host_or_query, "card_db", None)
    if db is not None:
        oid = getattr(card, "oracle_id", None)
        name = getattr(card, "printed_name", None)
        rec = None
        if oid and hasattr(db, "lookup_oracle_id"):
            rec = db.lookup_oracle_id(oid)
        if rec is None and name and hasattr(db, "lookup"):
            try:
                rec = db.lookup(name)
            except Exception:
                rec = None
        if rec is not None and getattr(rec, "type_line", None):
            return str(rec.type_line)
    return ""


def _is_damageable_permanent(host_or_query: Any, card: Any) -> bool:
    if getattr(card, "zone", None) != "battlefield":
        return False
    tl = _card_type_line(host_or_query, card)
    card_types, _subtypes, _supertypes = type_parts(tl)
    return any(t in card_types for t in ("creature", "planeswalker", "battle"))


def _player_is_in_game(state: Any, seat: str) -> bool:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    return bool(getattr(pstate, "in_game", True))


def legal_opponent_targets(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted tuple of in-game opponents of ``controller``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    opps = [
        str(seat)
        for seat, pstate in players.items()
        if str(seat) != str(controller) and bool(getattr(pstate, "in_game", True))
    ]
    return tuple(sorted(opps))


def legal_damage_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return legal damage targets (in-game players + battlefield creatures/planeswalkers/battles)."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    player_targets = sorted(
        str(seat)
        for seat, pstate in players.items()
        if bool(getattr(pstate, "in_game", True))
    )
    cards = getattr(state, "cards", None) or {}
    perm_targets: list[str] = []
    seen: set[str] = set(player_targets)
    for card in cards.values():
        if _is_damageable_permanent(host_or_query, card):
            ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")
            if ref and ref not in seen:
                seen.add(ref)
                perm_targets.append(ref)
    perm_targets.sort()
    return tuple(player_targets + perm_targets)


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


def _log_event(
    sink: Any,
    actor: str,
    event_type: str,
    message: str,
    details: dict[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, event_type, message, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=event_type,
                summary=message,
                details=dict(details),
            )
        )


def _apply_damage_to_target(
    host_or_query: Any,
    state: Any,
    target_key: str,
    amount: int,
) -> dict[str, Any] | None:
    """Apply ``amount`` noncombat damage to ``target_key`` if still legal.

    Returns a summary dict if damage was applied, or ``None`` if the target
    is no longer legal (CR 608.2b).
    """
    if amount <= 0:
        # Still check legality even for 0 damage so fizzle tracking is accurate.
        pass
    players = getattr(state, "players", None) or {}
    if target_key in players:
        pstate = players[target_key]
        if not bool(getattr(pstate, "in_game", True)):
            return None
        if amount > 0:
            pstate.life = int(getattr(pstate, "life", 0)) - amount
        return {
            "target": target_key,
            "kind": "player",
            "damage": amount,
            "remaining_life": int(getattr(pstate, "life", 0)),
        }

    card = _card_by_object_id_or_ref(host_or_query, target_key)
    if card is None or not _is_damageable_permanent(host_or_query, card):
        return None
    card_types, _subtypes, _supertypes = type_parts(_card_type_line(host_or_query, card))
    result: dict[str, Any] = {
        "target": str(getattr(card, "ref", "") or target_key),
        "object_id": str(getattr(card, "object_id", "") or ""),
        "damage": amount,
    }
    if "creature" in card_types:
        current = int(getattr(card, "marked_damage", 0) or 0)
        if amount > 0:
            card.marked_damage = current + amount
        result["kind"] = "creature"
        result["marked_damage"] = int(getattr(card, "marked_damage", 0) or 0)
    elif "planeswalker" in card_types:
        counters = getattr(card, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            card.counters = counters
        current = int(counters.get("loyalty", 0) or 0)
        if amount > 0:
            counters["loyalty"] = max(0, current - amount)
        result["kind"] = "planeswalker"
        result["loyalty"] = int(counters.get("loyalty", 0) or 0)
    elif "battle" in card_types:
        counters = getattr(card, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            card.counters = counters
        current = int(counters.get("defense", 0) or 0)
        if amount > 0:
            counters["defense"] = max(0, current - amount)
        result["kind"] = "battle"
        result["defense"] = int(counters.get("defense", 0) or 0)
    else:
        return None
    return result


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FieryJusticeResolveIntent:
    actor: str
    source_ref: str
    damage_division: tuple[tuple[str, int], ...]
    life_gain_opponent: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class FireballAdditionalCostIntent:
    actor: str
    source_ref: str
    target_count: int
    additional_generic: int
    x_value: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class FireballResolveIntent:
    actor: str
    source_ref: str
    x_value: int
    target_keys: tuple[str, ...]
    turn_sequence: int


P2_B4_50_INTENT_TYPES = (
    FieryJusticeResolveIntent,
    FireballAdditionalCostIntent,
    FireballResolveIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_50_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_50_OPS:
        return None
    if raw_effect.get("p2_b4_50_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_50_version for {op}")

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
        if op == FIERY_JUSTICE_OP:
            if "damage_division" not in bound and item_ctx.get("damage_division") is not None:
                bound["damage_division"] = item_ctx["damage_division"]
            if "life_gain_opponent" not in bound and item_ctx.get("life_gain_opponent"):
                bound["life_gain_opponent"] = str(item_ctx["life_gain_opponent"])
        elif op in (FIREBALL_COST_OP, FIREBALL_DAMAGE_OP):
            if "x_value" not in bound and item_ctx.get("x_value") is not None:
                bound["x_value"] = int(item_ctx["x_value"])
            if "target_keys" not in bound and item_ctx.get("target_keys") is not None:
                bound["target_keys"] = tuple(str(t) for t in item_ctx["target_keys"])
            if "target_count" not in bound and item_ctx.get("target_count") is not None:
                bound["target_count"] = int(item_ctx["target_count"])
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_fiery_justice(
    sink: Any,
    intent: FieryJusticeResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor_state = players.get(intent.actor)

    legal_damage_applied: list[dict[str, Any]] = []
    illegal_damage_targets: list[str] = []
    for target_key, amount in intent.damage_division:
        outcome = _apply_damage_to_target(sink, state, target_key, amount)
        if outcome is None:
            illegal_damage_targets.append(target_key)
        else:
            legal_damage_applied.append(outcome)

    opponent_legal = (
        bool(intent.life_gain_opponent)
        and intent.life_gain_opponent != intent.actor
        and _player_is_in_game(state, intent.life_gain_opponent)
    )

    fizzled = (not legal_damage_applied) and (not opponent_legal)
    life_gained = 0
    if not fizzled and opponent_legal:
        opp_state = players[intent.life_gain_opponent]
        opp_state.life = int(getattr(opp_state, "life", 0)) + FIERY_JUSTICE_LIFE_GAIN
        life_gained = FIERY_JUSTICE_LIFE_GAIN

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "damage_applied": legal_damage_applied,
        "illegal_damage_targets": illegal_damage_targets,
        "life_gain_opponent": intent.life_gain_opponent,
        "opponent_legal": opponent_legal,
        "life_gained": life_gained,
        "fizzled": fizzled,
        "turn_sequence": intent.turn_sequence,
    }
    if actor_state is not None:
        _ensure_stats_list(actor_state, FIERY_JUSTICE_STATS_KEY).append(dict(details))

    if fizzled:
        _log_event(
            sink,
            intent.actor,
            FIERY_JUSTICE_FIZZLE_EVENT,
            f"{FIERY_JUSTICE_NAME} fizzled (all targets illegal)",
            details,
        )
    else:
        _log_event(
            sink,
            intent.actor,
            FIERY_JUSTICE_EVENT,
            f"{FIERY_JUSTICE_NAME} resolved: {len(legal_damage_applied)} damage target(s), {intent.life_gain_opponent} gained {life_gained} life",
            details,
        )
    return intent.actor, details


def _execute_fireball_cost(
    sink: Any,
    intent: FireballAdditionalCostIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor_state = players.get(intent.actor)

    additional = fireball_additional_generic_cost(intent.target_count)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "target_count": intent.target_count,
        "additional_generic": additional,
        "x_value": intent.x_value,
        "total_generic_cost": max(0, intent.x_value) + additional,
        "turn_sequence": intent.turn_sequence,
    }
    if actor_state is not None:
        _ensure_stats_list(actor_state, FIREBALL_COST_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.actor,
        FIREBALL_COST_EVENT,
        f"{FIREBALL_NAME} additional cost: {{{additional}}} for {intent.target_count} target(s)",
        details,
    )
    return intent.actor, details


def _execute_fireball_resolve(
    sink: Any,
    intent: FireballResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor_state = players.get(intent.actor)

    original_count = len(intent.target_keys)
    per_target = fireball_per_target_damage(intent.x_value, original_count)

    damage_applied: list[dict[str, Any]] = []
    illegal_targets: list[str] = []
    for target_key in intent.target_keys:
        outcome = _apply_damage_to_target(sink, state, target_key, per_target)
        if outcome is None:
            illegal_targets.append(target_key)
        else:
            damage_applied.append(outcome)

    fizzled = original_count > 0 and not damage_applied
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "x_value": intent.x_value,
        "original_target_count": original_count,
        "per_target_damage": per_target,
        "damage_applied": damage_applied,
        "illegal_targets": illegal_targets,
        "fizzled": fizzled,
        "turn_sequence": intent.turn_sequence,
    }
    if actor_state is not None:
        _ensure_stats_list(actor_state, FIREBALL_STATS_KEY).append(dict(details))

    if fizzled:
        _log_event(
            sink,
            intent.actor,
            FIREBALL_FIZZLE_EVENT,
            f"{FIREBALL_NAME} fizzled (all {original_count} targets illegal)",
            details,
        )
    else:
        _log_event(
            sink,
            intent.actor,
            FIREBALL_DAMAGE_EVENT,
            f"{FIREBALL_NAME} resolved: X={intent.x_value} across {original_count} target(s) -> {per_target} each",
            details,
        )
    return intent.actor, details


def execute_p2_b4_50_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, FieryJusticeResolveIntent):
        return _execute_fiery_justice(sink, intent)
    if isinstance(intent, FireballAdditionalCostIntent):
        return _execute_fireball_cost(sink, intent)
    if isinstance(intent, FireballResolveIntent):
        return _execute_fireball_resolve(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_50 intent: {type(intent).__name__}")
