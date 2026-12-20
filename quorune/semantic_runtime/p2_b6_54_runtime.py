"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-294`` (``p2-b6-54``).

Cards covered:
1. Triskaidekaphobia (Enchantment)
   - ``At the beginning of your upkeep, choose one —
     • Each player with exactly 13 life loses the game, then each player gains 1 life.
     • Each player with exactly 13 life loses the game, then each player loses 1 life.``

2. Tawnos's Tinkering (Instant)
   - ``Put two +1/+1 counters on target artifact, creature, or land you control.
     Untap that permanent. If it isn't a creature, it becomes a 0/0 creature
     in addition to its other types.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TRISKAIDEKAPHOBIA_NAME = "Triskaidekaphobia"
TRISKAIDEKAPHOBIA_TEMPLATE_ID = "p2-b6-54-triskaidekaphobia-v1"
TRISKAIDEKAPHOBIA_OP = "p2_b6_54_triskaidekaphobia"
TRISKAIDEKAPHOBIA_HANDLER_ID = "choice.p2_b6_54.triskaidekaphobia.v1"
TRISKAIDEKAPHOBIA_CAPABILITY = "trigger.triskaidekaphobia.upkeep_modal_thirteen_life"
TRISKAIDEKAPHOBIA_EVENT = "p2.b6_54.triskaidekaphobia.resolved"
TRISKAIDEKAPHOBIA_STATS_KEY = "p2_b6_54_triskaidekaphobia_records"
TRISKAIDEKAPHOBIA_MODES: tuple[str, ...] = ("gain_1", "lose_1")

TAWNOSS_NAME = "Tawnos's Tinkering"
TAWNOSS_TEMPLATE_ID = "p2-b6-54-tawnoss-tinkering-v1"
TAWNOSS_OP = "p2_b6_54_tawnoss_tinkering"
TAWNOSS_HANDLER_ID = "choice.p2_b6_54.tawnoss_tinkering.v1"
TAWNOSS_CAPABILITY = "spell.tawnoss_tinkering.counters_untap_animate"
TAWNOSS_EVENT = "p2.b6_54.tawnoss_tinkering.resolved"
TAWNOSS_STATS_KEY = "p2_b6_54_tawnoss_tinkering_records"
TAWNOSS_ANIMATION_ANNOTATION = "p2_b6_54_tawnoss_tinkering_animation"
_TAWNOSS_TARGET_TYPES: frozenset[str] = frozenset({"artifact", "creature", "land"})

P2_B6_54_OPS: frozenset[str] = frozenset(
    {
        TRISKAIDEKAPHOBIA_OP,
        TAWNOSS_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

from .p2_runtime_helpers_1 import shared_resolve_state_87928090 as _resolve_state


from .p2_runtime_helpers_2 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence


from .p2_runtime_helpers_2 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .p2_runtime_helpers_1 import shared_card_record_for_1d70c5ca as _card_record_for


from .p2_runtime_helpers_2 import shared_card_type_line_e0a3a392 as _card_type_line


from .p2_runtime_helpers_3 import shared_card_types_f2200280 as _card_types


def _is_controlled_tawnos_target(
    host_or_query: Any,
    card: Any,
    controller: str,
) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and str(getattr(card, "controller", "") or "") == controller
        and bool(_card_types(host_or_query, card) & _TAWNOSS_TARGET_TYPES)
    )


from .p2_runtime_helpers_1 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list


from .p2_runtime_helpers_3 import shared_log_event_1bf4bccd as _log_event


def _ordered_seats(state: Any, active_seat: str) -> tuple[str, ...]:
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    if not turn_order:
        return tuple(players.keys())
    if active_seat in turn_order:
        return apnap_order(turn_order, active_seat)
    return turn_order


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_tawnoss_tinkering_targets(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_controlled_tawnos_target(host_or_query, card, controller)
    ]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TriskaidekaphobiaIntent:
    controller: str
    source_ref: str
    mode: str
    capability: str = TRISKAIDEKAPHOBIA_CAPABILITY


@dataclass(frozen=True)
class TawnossTinkeringIntent:
    controller: str
    source_ref: str
    target_ref: str
    counters: int = 2
    capability: str = TAWNOSS_CAPABILITY


P2_B6_54_INTENT_TYPES = (
    TriskaidekaphobiaIntent,
    TawnossTinkeringIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_triskaidekaphobia(
    sink: Any,
    intent: TriskaidekaphobiaIntent,
) -> tuple[str, dict[str, Any]]:
    if intent.mode not in TRISKAIDEKAPHOBIA_MODES:
        raise SemanticNodeError(
            f"Unsupported mode for {TRISKAIDEKAPHOBIA_NAME}: {intent.mode!r}"
        )
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    active_seat = str(getattr(state, "active_player", intent.controller) or intent.controller)
    order = _ordered_seats(state, active_seat)

    eliminated: list[str] = []
    for seat in order:
        pstate = players.get(seat)
        if pstate is None or not getattr(pstate, "in_game", False):
            continue
        if int(getattr(pstate, "life", 0)) == 13:
            pstate.in_game = False
            eliminated.append(seat)

    delta = 1 if intent.mode == "gain_1" else -1
    life_changes: dict[str, int] = {}
    for seat in order:
        pstate = players.get(seat)
        if pstate is None or not getattr(pstate, "in_game", False):
            continue
        pstate.life = int(getattr(pstate, "life", 0)) + delta
        life_changes[seat] = delta

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "mode": intent.mode,
        "delta": delta,
        "eliminated_seats": eliminated,
        "life_changes": life_changes,
    }
    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, TRISKAIDEKAPHOBIA_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        TRISKAIDEKAPHOBIA_EVENT,
        f"{TRISKAIDEKAPHOBIA_NAME}: mode={intent.mode}, eliminated={eliminated}",
        details,
    )
    return intent.controller, details


def _execute_tawnoss_tinkering(
    sink: Any,
    intent: TawnossTinkeringIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    card = _card_by_ref(sink, intent.target_ref)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "resolved": False,
        "counters_added": 0,
        "untapped": False,
        "was_creature": False,
        "animated": False,
        "base_power": None,
        "base_toughness": None,
        "reason": "",
    }
    if not _is_controlled_tawnos_target(sink, card, intent.controller):
        details["reason"] = "target_no_longer_legal"
    else:
        counters = getattr(card, "counters", None)
        if not isinstance(counters, dict):
            counters = dict(counters) if isinstance(counters, Mapping) else {}
            card.counters = counters
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + int(intent.counters)
        details["counters_added"] = int(intent.counters)

        was_tapped = bool(getattr(card, "tapped", False))
        card.tapped = False
        details["untapped"] = was_tapped

        was_creature = "creature" in _card_types(sink, card)
        details["was_creature"] = was_creature
        if not was_creature:
            ann = getattr(card, "annotations", None)
            if not isinstance(ann, dict):
                ann = dict(ann) if isinstance(ann, Mapping) else {}
                card.annotations = ann
            added_types = ann.get("added_types")
            if not isinstance(added_types, list):
                added_types = list(added_types) if isinstance(added_types, (tuple, set, frozenset)) else []
                ann["added_types"] = added_types
            if "creature" not in [str(t).strip().lower() for t in added_types]:
                added_types.append("creature")
            ann["base_power"] = 0
            ann["base_toughness"] = 0
            ann[TAWNOSS_ANIMATION_ANNOTATION] = {
                "source_ref": intent.source_ref,
                "base_power": 0,
                "base_toughness": 0,
                "in_addition": True,
                "duration": "indefinite",
            }
            details["animated"] = True
            details["base_power"] = 0
            details["base_toughness"] = 0
            details["reason"] = "counters_untapped_and_animated"
        else:
            details["reason"] = "counters_untapped_already_creature"
        details["resolved"] = True

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, TAWNOSS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        TAWNOSS_EVENT,
        f"{TAWNOSS_NAME}: {details['reason']} ({intent.target_ref})",
        details,
    )
    return intent.controller, details


def execute_p2_b6_54_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TriskaidekaphobiaIntent):
        return _execute_triskaidekaphobia(sink, intent)
    if isinstance(intent, TawnossTinkeringIntent):
        return _execute_tawnoss_tinkering(sink, intent)
    raise TypeError(f"Unsupported p2_b6_54 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_54_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_54_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
