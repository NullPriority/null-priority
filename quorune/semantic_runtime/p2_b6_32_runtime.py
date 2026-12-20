"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-272`` (``p2-b6-32``).

Cards covered:
1. Nimble Hobbit
   - ``Whenever this creature attacks, you may sacrifice a Food or pay {2}{W}.
     When you do, tap target creature an opponent controls.``

2. Pippin's Bravery
   - ``You may sacrifice a Food. If you do, target creature gets +4/+4 until
     end of turn. Otherwise, that creature gets +2/+2 until end of turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

NIMBLE_HOBBIT_NAME = "Nimble Hobbit"
NIMBLE_HOBBIT_TEMPLATE_ID = "p2-b6-32-nimble-hobbit-v1"
NIMBLE_HOBBIT_OP = "p2_b6_32_nimble_hobbit"
NIMBLE_HOBBIT_TAP_OP = "p2_b6_32_nimble_hobbit_tap"
NIMBLE_HOBBIT_HANDLER_ID = "choice.p2_b6_32.nimble_hobbit.v1"
NIMBLE_HOBBIT_TAP_HANDLER_ID = "choice.p2_b6_32.nimble_hobbit_tap.v1"
NIMBLE_HOBBIT_CAPABILITY = "triggered.nimble_hobbit.attack_sac_food_or_pay_tap_opponent_creature"
NIMBLE_HOBBIT_COST_EVENT = "p2.b6_32.nimble_hobbit.cost_paid"
NIMBLE_HOBBIT_TAP_EVENT = "p2.b6_32.nimble_hobbit.tapped"
NIMBLE_HOBBIT_STATS_KEY = "p2_b6_32_nimble_hobbit_riders"

PIPPINS_BRAVERY_NAME = "Pippin's Bravery"
PIPPINS_BRAVERY_TEMPLATE_ID = "p2-b6-32-pippins-bravery-v1"
PIPPINS_BRAVERY_OP = "p2_b6_32_pippins_bravery"
PIPPINS_BRAVERY_FOOD_OP = "p2_b6_32_pippins_bravery_food"
PIPPINS_BRAVERY_HANDLER_ID = "choice.p2_b6_32.pippins_bravery.v1"
PIPPINS_BRAVERY_FOOD_HANDLER_ID = "choice.p2_b6_32.pippins_bravery_food.v1"
PIPPINS_BRAVERY_CAPABILITY = "spell.pippins_bravery.optional_sac_food_pump_4_or_2"
PIPPINS_BRAVERY_EVENT = "p2.b6_32.pippins_bravery.resolved"
PIPPINS_BRAVERY_PUMP_ANNOTATION = "p2_b6_32_pippins_bravery_pump"
PIPPINS_BRAVERY_STATS_KEY = "p2_b6_32_pippins_bravery_riders"

OPTION_DECLINE = "decline"
OPTION_PAY_MANA = "pay_2W"
SACRIFICE_FOOD_PREFIX = "sacrifice_food:"

P2_B6_32_OPS: frozenset[str] = frozenset(
    {
        NIMBLE_HOBBIT_OP,
        NIMBLE_HOBBIT_TAP_OP,
        PIPPINS_BRAVERY_OP,
        PIPPINS_BRAVERY_FOOD_OP,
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
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    return ""


def _card_types_and_subtypes(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset(), frozenset()
    types, subtypes, _ = type_parts(tl)
    return frozenset(t.lower() for t in types), frozenset(s.lower() for s in subtypes)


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


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if ann is None:
        new_list: list[dict[str, Any]] = []
        setattr(state, "annotations", new_list)
        return new_list
    if isinstance(ann, dict):
        bucket = ann.setdefault("p2_b6_32_riders", [])
        if not isinstance(bucket, list):
            bucket = []
            ann["p2_b6_32_riders"] = bucket
        return bucket
    return []


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _is_battlefield_permanent(card: Any) -> bool:
    return card is not None and getattr(card, "zone", None) == "battlefield"


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def _is_food_permanent(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    _, subtypes = _card_types_and_subtypes(host_or_query, card)
    return "food" in subtypes


def _move_card_to_graveyard(sink: Any, card: Any, actor: str) -> None:
    """Move ``card`` to its owner's graveyard using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "graveyard", controller=owner)
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("graveyard", [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = "graveyard"
    card.controller = owner
    card.tapped = False


# ---------------------------------------------------------------------------
# Mana payment helpers for {2}{W}
# ---------------------------------------------------------------------------

def _mana_pool_for(host_or_query: Any, seat: str) -> Mapping[str, Any]:
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return {}
    pool = getattr(pstate, "mana_pool", None)
    return pool if isinstance(pool, Mapping) else {}


def _mana_count(pool: Mapping[str, Any], color: str) -> int:
    val = pool.get(color, 0)
    return int(val) if isinstance(val, int) and not isinstance(val, bool) and val > 0 else 0


def can_pay_two_white(host_or_query: Any, seat: str) -> bool:
    """Return True if ``seat``'s mana pool can pay ``{2}{W}``."""
    pool = _mana_pool_for(host_or_query, seat)
    white = _mana_count(pool, "W")
    if white < 1:
        return False
    total = sum(
        int(v)
        for v in pool.values()
        if isinstance(v, int) and not isinstance(v, bool) and v > 0
    )
    return total >= 3


def _deduct_two_white(state: Any, seat: str) -> dict[str, int] | None:
    """Spend ``{2}{W}`` from ``seat``'s mana pool, returning the spent dict or None."""
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return None
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict):
        return None
    if _mana_count(pool, "W") < 1:
        return None
    total = sum(
        int(v)
        for v in pool.values()
        if isinstance(v, int) and not isinstance(v, bool) and v > 0
    )
    if total < 3:
        return None
    spent: dict[str, int] = {"W": 1}
    pool["W"] = pool.get("W", 0) - 1
    remaining_generic = 2
    # Prefer colorless "C" first, then other colors deterministically.
    order = ["C", "U", "B", "R", "G", "W"]
    extra_keys = sorted(k for k in pool.keys() if k not in order)
    for key in (*order, *extra_keys):
        if remaining_generic <= 0:
            break
        avail = _mana_count(pool, key)
        if avail <= 0:
            continue
        take = min(avail, remaining_generic)
        pool[key] = avail - take
        spent[key] = spent.get(key, 0) + take
        remaining_generic -= take
    return spent


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_controlled_foods(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield Food permanents controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_food_permanent(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all battlefield creatures."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_opponent_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures controlled by opponents."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) != controller
        and getattr(card, "ref", None)
        and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_nimble_hobbit_options(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return legal cost-payment options for Nimble Hobbit's attack trigger."""
    options: list[str] = [OPTION_DECLINE]
    if can_pay_two_white(host_or_query, controller):
        options.append(OPTION_PAY_MANA)
    for food_ref in legal_controlled_foods(host_or_query, controller):
        options.append(f"{SACRIFICE_FOOD_PREFIX}{food_ref}")
    return tuple(options)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class NimbleHobbitCostIntent:
    controller: str
    source_ref: str
    mode: str  # "decline" | "pay_2W" | "sacrifice_food"
    food_ref: str = ""
    capability: str = NIMBLE_HOBBIT_CAPABILITY


@dataclass(frozen=True)
class NimbleHobbitTapIntent:
    controller: str
    source_ref: str
    target_ref: str
    capability: str = NIMBLE_HOBBIT_CAPABILITY


@dataclass(frozen=True)
class PippinsBraveryIntent:
    controller: str
    source_ref: str
    target_ref: str
    food_ref: str
    turn_sequence: int
    capability: str = PIPPINS_BRAVERY_CAPABILITY


P2_B6_32_INTENT_TYPES = (
    NimbleHobbitCostIntent,
    NimbleHobbitTapIntent,
    PippinsBraveryIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_nimble_hobbit_cost(
    sink: Any,
    intent: NimbleHobbitCostIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    cost_paid = False
    mana_spent: dict[str, int] = {}
    sacrificed_food = ""

    if intent.mode == "sacrifice_food" and intent.food_ref:
        food = _card_by_object_id_or_ref(sink, intent.food_ref)
        if (
            food is not None
            and getattr(food, "controller", None) == actor
            and _is_food_permanent(sink, food)
        ):
            sacrificed_food = str(food.ref)
            pstate = (getattr(state, "players", None) or {}).get(actor)
            if pstate is not None:
                _ensure_stats_list(pstate, NIMBLE_HOBBIT_STATS_KEY).append(
                    {
                        "kind": "sacrificed_food",
                        "source_ref": intent.source_ref,
                        "food_ref": sacrificed_food,
                        "food_object_id": str(getattr(food, "object_id", "")),
                    }
                )
            _move_card_to_graveyard(sink, food, actor)
            cost_paid = True
    elif intent.mode == OPTION_PAY_MANA:
        spent = _deduct_two_white(state, actor)
        if spent is not None:
            mana_spent = spent
            cost_paid = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": intent.mode,
        "cost_paid": cost_paid,
        "mana_spent": mana_spent,
        "sacrificed_food": sacrificed_food,
    }
    _log_event(
        sink,
        actor,
        NIMBLE_HOBBIT_COST_EVENT,
        f"{NIMBLE_HOBBIT_NAME}: mode={intent.mode}, paid={cost_paid}",
        details,
    )
    return actor, details


def _execute_nimble_hobbit_tap(
    sink: Any,
    intent: NimbleHobbitTapIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if (
        target is None
        or getattr(target, "controller", None) == actor
        or not _is_battlefield_creature(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "tapped": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            NIMBLE_HOBBIT_TAP_EVENT,
            f"{NIMBLE_HOBBIT_NAME}: tap fizzled ({intent.target_ref})",
            details,
        )
        return actor, details

    already_tapped = bool(getattr(target, "tapped", False))
    target.tapped = True
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "tapped": True,
        "already_tapped": already_tapped,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        NIMBLE_HOBBIT_TAP_EVENT,
        f"{NIMBLE_HOBBIT_NAME}: tapped {target.ref}",
        details,
    )
    return actor, details


def _execute_pippins_bravery(
    sink: Any,
    intent: PippinsBraveryIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)

    if not _is_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "sacrificed_food": False,
            "food_ref": "",
            "power_delta": 0,
            "toughness_delta": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            PIPPINS_BRAVERY_EVENT,
            f"{PIPPINS_BRAVERY_NAME}: fizzled (target {intent.target_ref} not a creature on battlefield)",
            details,
        )
        return actor, details

    sacrificed_food = False
    sacrificed_food_ref = ""
    if intent.food_ref:
        food = _card_by_object_id_or_ref(sink, intent.food_ref)
        if (
            food is not None
            and getattr(food, "controller", None) == actor
            and _is_food_permanent(sink, food)
        ):
            sacrificed_food_ref = str(food.ref)
            pstate = (getattr(state, "players", None) or {}).get(actor)
            if pstate is not None:
                _ensure_stats_list(pstate, PIPPINS_BRAVERY_STATS_KEY).append(
                    {
                        "kind": "sacrificed_food",
                        "source_ref": intent.source_ref,
                        "food_ref": sacrificed_food_ref,
                        "food_object_id": str(getattr(food, "object_id", "")),
                    }
                )
            _move_card_to_graveyard(sink, food, actor)
            sacrificed_food = True

    delta = 4 if sacrificed_food else 2
    rider = {
        "kind": PIPPINS_BRAVERY_PUMP_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "power_delta": delta,
        "toughness_delta": delta,
        "granted_keywords": [],
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
        "sacrificed_food": sacrificed_food,
    }
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, PIPPINS_BRAVERY_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "sacrificed_food": sacrificed_food,
        "food_ref": sacrificed_food_ref,
        "power_delta": delta,
        "toughness_delta": delta,
        "turn_sequence": intent.turn_sequence,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        PIPPINS_BRAVERY_EVENT,
        f"{PIPPINS_BRAVERY_NAME}: {target.ref} gets +{delta}/+{delta} until end of turn (sacrificed_food={sacrificed_food})",
        details,
    )
    return actor, details


def execute_p2_b6_32_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, NimbleHobbitCostIntent):
        return _execute_nimble_hobbit_cost(sink, intent)
    if isinstance(intent, NimbleHobbitTapIntent):
        return _execute_nimble_hobbit_tap(sink, intent)
    if isinstance(intent, PippinsBraveryIntent):
        return _execute_pippins_bravery(sink, intent)
    raise TypeError(f"Unsupported p2_b6_32 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_32_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_32_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
