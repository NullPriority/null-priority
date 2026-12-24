"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-173`` (``p2-b4-53``).

Cards covered:
1. Mystic Barrier (``0caf42f5-abff-48aa-9bbf-df6cba169ef3``)
   - ``When this enchantment enters and at the beginning of your upkeep,
     choose left or right.``
   - ``Each player may attack only the nearest opponent in the last chosen
     direction and planeswalkers controlled by that opponent.``

2. Order of Succession (``1b95970c-e7eb-41c4-a8d2-9889b64b3c63``)
   - ``Choose left or right. Starting with you and proceeding in the chosen
     direction, each player chooses a creature controlled by the next player
     in that direction. Each player gains control of the creature they chose.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import card_has_semantic_capability, SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

VALID_DIRECTIONS: tuple[str, ...] = ("left", "right")

MYSTIC_BARRIER_ORACLE_ID = "0caf42f5-abff-48aa-9bbf-df6cba169ef3"
MYSTIC_BARRIER_NAME = "Mystic Barrier"
MYSTIC_BARRIER_CHOOSE_CAPABILITY = "trigger.mystic_barrier.choose_left_or_right"
MYSTIC_BARRIER_RESTRICTION_CAPABILITY = (
    "static.mystic_barrier.attack_nearest_opponent_in_direction"
)
MYSTIC_BARRIER_CHOOSE_TEMPLATE_ID = "p2-b4-53-mystic-barrier-choose-v1"
MYSTIC_BARRIER_RESTRICTION_TEMPLATE_ID = "p2-b4-53-mystic-barrier-restriction-v1"
MYSTIC_BARRIER_CHOOSE_OP = "p2_b4_53_mystic_barrier_choose"
MYSTIC_BARRIER_RESTRICTION_OP = "p2_b4_53_mystic_barrier_restriction"
MYSTIC_BARRIER_CHOOSE_HANDLER_ID = "choice.p2_b4_53.mystic_barrier_choose.v1"
MYSTIC_BARRIER_RESTRICTION_HANDLER_ID = (
    "choice.p2_b4_53.mystic_barrier_restriction.v1"
)
MYSTIC_BARRIER_DIRECTION_EVENT = "p2.b4_53.mystic_barrier.direction_chosen"
MYSTIC_BARRIER_SKIPPED_EVENT = "p2.b4_53.mystic_barrier.skipped"
MYSTIC_BARRIER_STATS_KEY = "p2_b4_53_mystic_barrier_directions"
MYSTIC_BARRIER_ANNOTATION = "p2_b4_53_mystic_barrier_direction"

ORDER_OF_SUCCESSION_ORACLE_ID = "1b95970c-e7eb-41c4-a8d2-9889b64b3c63"
ORDER_OF_SUCCESSION_NAME = "Order of Succession"
ORDER_OF_SUCCESSION_CAPABILITY = (
    "spell.order_of_succession.directional_creature_control_exchange"
)
ORDER_OF_SUCCESSION_TEMPLATE_ID = "p2-b4-53-order-of-succession-v1"
ORDER_OF_SUCCESSION_DIRECTION_OP = "p2_b4_53_order_of_succession_direction"
ORDER_OF_SUCCESSION_CHOOSE_OP = "p2_b4_53_order_of_succession_choose"
ORDER_OF_SUCCESSION_DIRECTION_HANDLER_ID = (
    "choice.p2_b4_53.order_of_succession_direction.v1"
)
ORDER_OF_SUCCESSION_CHOOSE_HANDLER_ID = (
    "choice.p2_b4_53.order_of_succession_choose.v1"
)
ORDER_OF_SUCCESSION_RESOLVED_EVENT = "p2.b4_53.order_of_succession.resolved"
ORDER_OF_SUCCESSION_STATS_KEY = "p2_b4_53_order_of_succession_resolutions"
ORDER_OF_SUCCESSION_CONTROL_ANNOTATION = "p2_b4_53_control_change"

P2_B4_53_ORACLE_IDS: dict[str, str] = {
    MYSTIC_BARRIER_NAME: MYSTIC_BARRIER_ORACLE_ID,
    ORDER_OF_SUCCESSION_NAME: ORDER_OF_SUCCESSION_ORACLE_ID,
}

P2_B4_53_OPS: frozenset[str] = frozenset(
    {
        MYSTIC_BARRIER_CHOOSE_OP,
        MYSTIC_BARRIER_RESTRICTION_OP,
        ORDER_OF_SUCCESSION_DIRECTION_OP,
        ORDER_OF_SUCCESSION_CHOOSE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence


def _next_timestamp(state: Any) -> int:
    seq = int(getattr(state, "_p2_b4_53_ts", 0) or 0) + 1
    try:
        setattr(state, "_p2_b4_53_ts", seq)
    except Exception:
        pass
    return seq


from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref


from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield


from .semantic_runtime_helpers_02 import shared_card_controller_811a1a86 as _card_controller


from .semantic_runtime_helpers_01 import shared_lookup_card_record_21d55f0a as _lookup_card_record


from .semantic_runtime_helpers_02 import shared_card_type_line_1c3f39db as _card_type_line


from .semantic_runtime_helpers_03 import shared_is_creature_card_50acf67b as _is_creature_card


def _is_planeswalker_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "planeswalker" in type_parts(tl)[0]:
        return True
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping) and anns.get("is_planeswalker") is True:
        return True
    return False


from .semantic_runtime_helpers_01 import shared_ensure_stats_list_e1f1ea9e as _ensure_stats_list


from .semantic_runtime_helpers_01 import shared_ensure_card_annotations_dict_4c40e4e9 as _ensure_card_annotations_dict


def _emit_event(sink: Any, event_type: str, payload: dict[str, Any]) -> None:
    emit = getattr(sink, "emit_event", None) or getattr(sink, "record_event", None)
    if callable(emit):
        try:
            emit(event_type, payload)
            return
        except TypeError:
            pass
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        actor = str(payload.get("controller") or payload.get("caster") or "system")
        try:
            log_fn(actor, event_type, event_type, dict(payload))
            return
        except Exception:
            pass
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        try:
            from ..entity_models import Event

            events.append(
                Event(
                    code=event_type,
                    summary=event_type,
                    details=dict(payload),
                    turn_sequence=int(payload.get("turn_sequence", 0) or 0),
                )
            )
            return
        except Exception:
            pass
        events.append({"code": event_type, "summary": event_type, "details": dict(payload)})


def normalize_direction(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    low = value.strip().lower()
    if low in VALID_DIRECTIONS:
        return low
    return None


def active_seat_order(host_or_query: Any) -> tuple[str, ...]:
    """Return living seats in table seating order (``state.turn_order``)."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    raw_order = getattr(state, "turn_order", None)
    if raw_order:
        seats = [str(s) for s in raw_order]
    else:
        seats = [str(s) for s in players.keys()]
    living: list[str] = []
    for seat in seats:
        pstate = players.get(seat)
        if pstate is None:
            continue
        if bool(getattr(pstate, "in_game", True)):
            living.append(seat)
    return tuple(living)


def seat_order_from(
    host_or_query: Any,
    start_seat: str,
    direction: str,
) -> tuple[str, ...]:
    """Return living seats starting at ``start_seat``, proceeding in ``direction``.

    In Commander / MTG seating order, ``"left"`` advances clockwise
    (``index + 1`` mod ``n``) and ``"right"`` advances counterclockwise
    (``index - 1`` mod ``n``).
    """
    norm = normalize_direction(direction)
    if norm is None:
        raise SemanticNodeError(f"Invalid direction: {direction!r}")
    living = active_seat_order(host_or_query)
    if not living:
        return ()
    if start_seat not in living:
        return living
    idx = living.index(start_seat)
    step = 1 if norm == "left" else -1
    n = len(living)
    return tuple(living[(idx + k * step) % n] for k in range(n))


def nearest_opponent_in_direction(
    host_or_query: Any,
    seat: str,
    direction: str,
) -> str | None:
    """Return the nearest living opponent to ``seat`` in ``direction``."""
    ordered = seat_order_from(host_or_query, seat, direction)
    if len(ordered) < 2:
        return None
    if ordered[0] != seat:
        return None
    return ordered[1]


# ---------------------------------------------------------------------------
# Public query helpers — Mystic Barrier
# ---------------------------------------------------------------------------

def mystic_barrier_last_direction(
    host_or_query: Any,
    barrier_ref_or_id: str,
) -> str | None:
    """Return the last chosen direction (``'left'`` or ``'right'``) for a
    Mystic Barrier currently on the battlefield, or ``None``.
    """
    state = _resolve_state(host_or_query)
    card = _card_by_object_id_or_ref(state, barrier_ref_or_id)
    if card is None or not _on_battlefield(card):
        return None
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        entry = anns.get(MYSTIC_BARRIER_ANNOTATION)
        if isinstance(entry, Mapping):
            # CR 400.7: ignore stale annotation from a previous object_id.
            recorded_oid = entry.get("source_object_id")
            cur_oid = str(getattr(card, "object_id", "") or "")
            if recorded_oid and cur_oid and str(recorded_oid) != cur_oid:
                return None
            return normalize_direction(entry.get("direction"))
    return None


def active_mystic_barriers(host_or_query: Any) -> tuple[Any, ...]:
    """Return all Mystic Barriers on the battlefield with a chosen direction."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    result: list[Any] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        oid = str(getattr(card, "oracle_id", "") or "")
        name = str(getattr(card, "printed_name", "") or getattr(card, "name", "") or "")
        if not card_has_semantic_capability(card, (MYSTIC_BARRIER_CHOOSE_CAPABILITY, MYSTIC_BARRIER_RESTRICTION_CAPABILITY)):
            continue
        if mystic_barrier_last_direction(state, str(getattr(card, "object_id", "") or getattr(card, "ref", ""))) is not None:
            result.append(card)
    return tuple(result)


def mystic_barrier_allowed_attack_defenders(
    host_or_query: Any,
    attacker_seat: str,
) -> tuple[str, ...] | None:
    """Return the allowed defender seats for ``attacker_seat`` under all active
    Mystic Barriers, or ``None`` if no Mystic Barrier with a chosen direction
    is on the battlefield.

    Multiple active Mystic Barriers intersect their allowed defenders: if one
    names ``left`` and another names ``right`` in a 3+ player game, returns
    ``()`` (no legal attack defenders).
    """
    state = _resolve_state(host_or_query)
    barriers = active_mystic_barriers(state)
    if not barriers:
        return None
    allowed: set[str] | None = None
    for barrier in barriers:
        direction = mystic_barrier_last_direction(
            state,
            str(getattr(barrier, "object_id", "") or getattr(barrier, "ref", "")),
        )
        if direction is None:
            continue
        opp = nearest_opponent_in_direction(state, attacker_seat, direction)
        candidate = {opp} if opp is not None else set()
        allowed = candidate if allowed is None else (allowed & candidate)
    if allowed is None:
        return None
    return tuple(sorted(allowed))


def mystic_barrier_can_attack(
    host_or_query: Any,
    attacker_seat: str,
    defender_seat_or_pw_ref: str,
) -> bool:
    """Return True iff ``attacker_seat`` may attack ``defender_seat_or_pw_ref``
    (a player seat or a planeswalker's ref/object_id) under all active
    Mystic Barriers.
    """
    state = _resolve_state(host_or_query)
    allowed = mystic_barrier_allowed_attack_defenders(state, attacker_seat)
    if allowed is None:
        return True
    players = getattr(state, "players", None) or {}
    if defender_seat_or_pw_ref in players:
        return defender_seat_or_pw_ref in allowed
    card = _card_by_object_id_or_ref(state, defender_seat_or_pw_ref)
    if card is not None and _on_battlefield(card) and _is_planeswalker_card(state, card):
        return _card_controller(card) in allowed
    return False


# ---------------------------------------------------------------------------
# Public query helpers — Order of Succession
# ---------------------------------------------------------------------------

def legal_creatures_for_controller(
    host_or_query: Any,
    controller_seat: str,
) -> tuple[str, ...]:
    """Return refs of all creatures currently on the battlefield controlled by
    ``controller_seat``.
    """
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller_seat:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def next_player_in_order(seat_order: tuple[str, ...] | list[str], step_index: int) -> str | None:
    if len(seat_order) < 2:
        return None
    return str(seat_order[(step_index + 1) % len(seat_order)])


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MysticBarrierChooseIntent:
    controller: str
    source_ref: str
    source_object_id: str
    direction: str
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class OrderOfSuccessionResolveIntent:
    caster: str
    source_ref: str
    source_object_id: str
    direction: str
    seat_order: tuple[str, ...]
    choices: tuple[tuple[str, str], ...]
    turn_sequence: int = 0


P2_B4_53_INTENT_TYPES = (
    MysticBarrierChooseIntent,
    OrderOfSuccessionResolveIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_mystic_barrier_choose(
    sink: Any,
    intent: MysticBarrierChooseIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    direction = normalize_direction(intent.direction)
    if direction is None:
        raise SemanticNodeError(f"Invalid direction for Mystic Barrier: {intent.direction!r}")

    source = _card_by_object_id_or_ref(state, intent.source_object_id or intent.source_ref)
    if (
        source is None
        or not _on_battlefield(source)
        or (
            intent.source_object_id
            and str(getattr(source, "object_id", "") or "") != intent.source_object_id
        )
        or _card_controller(source) != intent.controller
    ):
        payload = {
            "controller": intent.controller,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "direction": direction,
            "applied": False,
            "reason": "source_left_battlefield",
            "turn_sequence": turn_seq,
        }
        _emit_event(sink, MYSTIC_BARRIER_SKIPPED_EVENT, payload)
        return {"status": "skipped", **payload}

    ts = _next_timestamp(state)
    source_oid = str(getattr(source, "object_id", "") or "")
    source_ref = str(getattr(source, "ref", "") or "")
    anns = _ensure_card_annotations_dict(source)
    anns[MYSTIC_BARRIER_ANNOTATION] = {
        "direction": direction,
        "source_object_id": source_oid,
        "source_ref": source_ref,
        "controller": intent.controller,
        "timestamp": ts,
        "turn_sequence": turn_seq,
    }

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        records = _ensure_stats_list(pstate, MYSTIC_BARRIER_STATS_KEY)
        records.append(
            {
                "source_object_id": source_oid,
                "source_ref": source_ref,
                "controller": intent.controller,
                "direction": direction,
                "timestamp": ts,
                "turn_sequence": turn_seq,
            }
        )

    payload = {
        "controller": intent.controller,
        "source_object_id": source_oid,
        "source_ref": source_ref,
        "direction": direction,
        "timestamp": ts,
        "applied": True,
        "turn_sequence": turn_seq,
    }
    _emit_event(sink, MYSTIC_BARRIER_DIRECTION_EVENT, payload)
    return {"status": "chosen", **payload}


def _execute_order_of_succession(
    sink: Any,
    intent: OrderOfSuccessionResolveIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    direction = normalize_direction(intent.direction)
    if direction is None:
        raise SemanticNodeError(f"Invalid direction for Order of Succession: {intent.direction!r}")

    ts = _next_timestamp(state)
    # Simultaneous control change: resolve target objects first before mutating.
    resolved_transfers: list[tuple[str, Any, str]] = []
    skipped: list[dict[str, Any]] = []
    for chooser, creature_ref in intent.choices:
        if not creature_ref:
            continue
        card = _card_by_object_id_or_ref(state, creature_ref)
        if card is None or not _on_battlefield(card) or not _is_creature_card(sink, card):
            skipped.append(
                {
                    "chooser": chooser,
                    "creature_ref": creature_ref,
                    "reason": "creature_not_on_battlefield",
                }
            )
            continue
        prev_controller = _card_controller(card)
        resolved_transfers.append((chooser, card, prev_controller))

    applied: list[dict[str, Any]] = []
    for chooser, card, prev_controller in resolved_transfers:
        setattr(card, "controller", chooser)
        anns = _ensure_card_annotations_dict(card)
        anns[ORDER_OF_SUCCESSION_CONTROL_ANNOTATION] = {
            "controller": chooser,
            "previous_controller": prev_controller,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "direction": direction,
            "duration": "indefinite",
            "timestamp": ts,
            "turn_sequence": turn_seq,
        }
        applied.append(
            {
                "chooser": chooser,
                "object_id": str(getattr(card, "object_id", "") or ""),
                "ref": str(getattr(card, "ref", "") or ""),
                "previous_controller": prev_controller,
                "new_controller": chooser,
            }
        )

    pstate = (getattr(state, "players", None) or {}).get(intent.caster)
    if pstate is not None:
        records = _ensure_stats_list(pstate, ORDER_OF_SUCCESSION_STATS_KEY)
        records.append(
            {
                "caster": intent.caster,
                "source_object_id": intent.source_object_id,
                "source_ref": intent.source_ref,
                "direction": direction,
                "seat_order": list(intent.seat_order),
                "transfers": list(applied),
                "skipped": list(skipped),
                "timestamp": ts,
                "turn_sequence": turn_seq,
            }
        )

    payload = {
        "caster": intent.caster,
        "controller": intent.caster,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "direction": direction,
        "seat_order": list(intent.seat_order),
        "transfers": applied,
        "skipped": skipped,
        "timestamp": ts,
        "turn_sequence": turn_seq,
    }
    _emit_event(sink, ORDER_OF_SUCCESSION_RESOLVED_EVENT, payload)
    return {"status": "resolved", **payload}


def execute_p2_b4_53_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, MysticBarrierChooseIntent):
        return _execute_mystic_barrier_choose(sink, intent)
    if isinstance(intent, OrderOfSuccessionResolveIntent):
        return _execute_order_of_succession(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_53 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_53_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_53_OPS:
        return None
    controller = str(raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_oid = str(
        raw_effect.get("_source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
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
        for key in ("direction", "choices", "chosen_ref", "order", "step_index", "chosen_map"):
            if key in ctx and key not in bound:
                bound[key] = ctx[key]
    return bound


__all__ = [
    "MYSTIC_BARRIER_ANNOTATION",
    "MYSTIC_BARRIER_CHOOSE_CAPABILITY",
    "MYSTIC_BARRIER_CHOOSE_HANDLER_ID",
    "MYSTIC_BARRIER_CHOOSE_OP",
    "MYSTIC_BARRIER_CHOOSE_TEMPLATE_ID",
    "MYSTIC_BARRIER_DIRECTION_EVENT",
    "MYSTIC_BARRIER_NAME",
    "MYSTIC_BARRIER_ORACLE_ID",
    "MYSTIC_BARRIER_RESTRICTION_CAPABILITY",
    "MYSTIC_BARRIER_RESTRICTION_HANDLER_ID",
    "MYSTIC_BARRIER_RESTRICTION_OP",
    "MYSTIC_BARRIER_RESTRICTION_TEMPLATE_ID",
    "MYSTIC_BARRIER_SKIPPED_EVENT",
    "MYSTIC_BARRIER_STATS_KEY",
    "ORDER_OF_SUCCESSION_CAPABILITY",
    "ORDER_OF_SUCCESSION_CHOOSE_HANDLER_ID",
    "ORDER_OF_SUCCESSION_CHOOSE_OP",
    "ORDER_OF_SUCCESSION_CONTROL_ANNOTATION",
    "ORDER_OF_SUCCESSION_DIRECTION_HANDLER_ID",
    "ORDER_OF_SUCCESSION_DIRECTION_OP",
    "ORDER_OF_SUCCESSION_NAME",
    "ORDER_OF_SUCCESSION_ORACLE_ID",
    "ORDER_OF_SUCCESSION_RESOLVED_EVENT",
    "ORDER_OF_SUCCESSION_STATS_KEY",
    "ORDER_OF_SUCCESSION_TEMPLATE_ID",
    "P2_B4_53_INTENT_TYPES",
    "P2_B4_53_OPS",
    "P2_B4_53_ORACLE_IDS",
    "VALID_DIRECTIONS",
    "MysticBarrierChooseIntent",
    "OrderOfSuccessionResolveIntent",
    "active_mystic_barriers",
    "active_seat_order",
    "bind_p2_b4_53_effect",
    "execute_p2_b4_53_intent",
    "legal_creatures_for_controller",
    "mystic_barrier_allowed_attack_defenders",
    "mystic_barrier_can_attack",
    "mystic_barrier_last_direction",
    "nearest_opponent_in_direction",
    "next_player_in_order",
    "normalize_direction",
    "seat_order_from",
]
