"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-250`` (``p2-b6-10``).

Cards covered:
1. Insatiable Appetite (Instant)
   - ``You may sacrifice a Food. If you do, target creature gets +5/+5 until
     end of turn. Otherwise, that creature gets +3/+3 until end of turn.``

2. Killing Glare (Instant)
   - ``Destroy target creature with power X or less.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .semantic_runtime_helpers_03 import shared_bind_controller_source_fields as _bind_source_fields

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

INSATIABLE_APPETITE_NAME = "Insatiable Appetite"
INSATIABLE_APPETITE_TEMPLATE_ID = "p2-b6-10-insatiable-appetite-v1"
INSATIABLE_APPETITE_OP = "p2_b6_10_insatiable_appetite"
INSATIABLE_APPETITE_FOOD_OP = "p2_b6_10_insatiable_appetite_food"
INSATIABLE_APPETITE_HANDLER_ID = "choice.p2_b6_10.insatiable_appetite.v1"
INSATIABLE_APPETITE_FOOD_HANDLER_ID = "choice.p2_b6_10.insatiable_appetite_food.v1"
INSATIABLE_APPETITE_CAPABILITY = "spell.insatiable_appetite.optional_sacrifice_food_pump"
INSATIABLE_APPETITE_EVENT = "p2.b6_10.insatiable_appetite.resolved"
INSATIABLE_APPETITE_PUMP_ANNOTATION = "p2_b6_10_insatiable_appetite_pump"
INSATIABLE_APPETITE_STATS_KEY = "p2_b6_10_insatiable_appetite_riders"
INSATIABLE_APPETITE_DECLINE = "decline"

KILLING_GLARE_NAME = "Killing Glare"
KILLING_GLARE_TEMPLATE_ID = "p2-b6-10-killing-glare-v1"
KILLING_GLARE_OP = "p2_b6_10_killing_glare"
KILLING_GLARE_HANDLER_ID = "choice.p2_b6_10.killing_glare.v1"
KILLING_GLARE_CAPABILITY = "spell.killing_glare.destroy_creature_power_le_x"
KILLING_GLARE_EVENT = "p2.b6_10.killing_glare.resolved"

P2_B6_10_OPS: frozenset[str] = frozenset(
    {
        INSATIABLE_APPETITE_OP,
        INSATIABLE_APPETITE_FOOD_OP,
        KILLING_GLARE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from ..target_predicates import battlefield_creature_refs_from_cards


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence




from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref


from .semantic_runtime_helpers_01 import shared_card_record_for_371592cf as _card_record_for





def _card_types_and_subtypes(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str]]:
    from ..characteristic_evaluation import type_parts as _type_parts
    from .semantic_runtime_helpers_02 import shared_card_type_line_57c22133

    tl = shared_card_type_line_57c22133(host_or_query, card)
    if not tl:
        return frozenset(), frozenset()
    types, subtypes, _ = _type_parts(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
    )



def _card_keywords_lower(host_or_query: Any, card: Any) -> set[str]:
    keywords: set[str] = set()
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in ann_kw)
        if ann.get("indestructible"):
            keywords.add("indestructible")
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in rec_kw)
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        if "indestructible" in ot:
            keywords.add("indestructible")
    state = _resolve_state(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = _current_turn_sequence(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            granted = entry.get("granted_keywords")
            if isinstance(granted, (list, tuple, set, frozenset)):
                keywords.update(str(k).lower() for k in granted)
    return keywords


from .semantic_runtime_helpers_01 import shared_card_record_for_371592cf
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090

def _effective_int_stat(host_or_query: Any, card: Any, stat: str) -> int:
    """Compute effective power/toughness including Layer 7c deltas on annotations."""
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
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            raw = ann.get(stat)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        rec = shared_card_record_for_371592cf(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, stat, None)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        base = 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    delta = plus - minus
    state = shared_resolve_state_87928090(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = shared_current_turn_sequence_3606e6e2(host_or_query)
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



def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if ann is None:
        new_list: list[dict[str, Any]] = []
        setattr(state, "annotations", new_list)
        return new_list
    if isinstance(ann, dict):
        bucket = ann.setdefault("p2_b6_10_riders", [])
        if not isinstance(bucket, list):
            bucket = []
            ann["p2_b6_10_riders"] = bucket
        return bucket
    return []


from .semantic_runtime_helpers_01 import shared_ensure_stats_list_09d7b894 as _ensure_stats_list


from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event


from .semantic_runtime_helpers_01 import shared_is_battlefield_permanent_dba5647e as _is_battlefield_permanent



def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    from .semantic_runtime_helpers_01 import shared_is_battlefield_permanent_dba5647e

    if not shared_is_battlefield_permanent_dba5647e(card):
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types



def _is_legal_controlled_food(host_or_query: Any, card: Any, controller: str) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    if getattr(card, "controller", None) != controller:
        return False
    _, subtypes = _card_types_and_subtypes(host_or_query, card)
    if "food" in subtypes:
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_subtypes = ann.get("subtypes")
        if isinstance(ann_subtypes, (list, tuple, set, frozenset)):
            if any(str(s).lower() == "food" for s in ann_subtypes):
                return True
        if ann.get("is_food"):
            return True
    return False


from .semantic_runtime_helpers_02 import shared_move_card_to_graveyard_aed72672 as _move_card_to_graveyard


def extract_x_value(item: Any, effect: Mapping[str, Any]) -> int:
    """Extract non-negative X value from effect or stack item context (CR 107.1b / 107.3)."""
    for mapping in (effect, getattr(item, "context", None)):
        if isinstance(mapping, Mapping):
            for key in ("x_value", "x", "chosen_x"):
                if key in mapping:
                    val = mapping.get(key)
                    if type(val) is int:
                        return max(0, val)
    return 0


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    return battlefield_creature_refs_from_cards(
        host_or_query,
        is_bf_creature_fn=_is_legal_battlefield_creature,
    )


def legal_controlled_foods(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and _is_legal_controlled_food(host_or_query, card, controller)
    ]
    return tuple(sorted(set(refs)))


def legal_killing_glare_targets(host_or_query: Any, x_value: int) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures with effective power <= ``x_value``."""
    clamped_x = max(0, int(x_value))
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_legal_battlefield_creature(host_or_query, card)
        and _effective_int_stat(host_or_query, card, "power") <= clamped_x
    ]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class InsatiableAppetiteIntent:
    controller: str
    source_ref: str
    target_creature_ref: str
    food_ref: str
    turn_sequence: int
    capability: str = INSATIABLE_APPETITE_CAPABILITY


@dataclass(frozen=True)
class KillingGlareIntent:
    controller: str
    source_ref: str
    target_creature_ref: str
    x_value: int
    capability: str = KILLING_GLARE_CAPABILITY


P2_B6_10_INTENT_TYPES = (
    InsatiableAppetiteIntent,
    KillingGlareIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_insatiable_appetite(
    sink: Any,
    intent: InsatiableAppetiteIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_creature_ref)

    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_creature_ref": intent.target_creature_ref,
            "food_ref": intent.food_ref,
            "sacrificed_food": False,
            "power_delta": 0,
            "toughness_delta": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            INSATIABLE_APPETITE_EVENT,
            f"{INSATIABLE_APPETITE_NAME}: fizzled (target creature {intent.target_creature_ref} illegal)",
            details,
        )
        return actor, details

    sacrificed_food = False
    sacrificed_food_ref = ""
    if intent.food_ref:
        food = _card_by_object_id_or_ref(sink, intent.food_ref)
        if _is_legal_controlled_food(sink, food, actor):
            sacrificed_food_ref = str(getattr(food, "ref", intent.food_ref))
            _move_card_to_graveyard(sink, food, actor)
            sacrificed_food = True

    delta = 5 if sacrificed_food else 3
    rider = {
        "kind": INSATIABLE_APPETITE_PUMP_ANNOTATION,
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
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, INSATIABLE_APPETITE_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_creature_ref": str(target.ref),
        "food_ref": sacrificed_food_ref,
        "sacrificed_food": sacrificed_food,
        "power_delta": delta,
        "toughness_delta": delta,
        "turn_sequence": intent.turn_sequence,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        INSATIABLE_APPETITE_EVENT,
        f"{INSATIABLE_APPETITE_NAME}: {target.ref} gets +{delta}/+{delta} (sacrificed_food={sacrificed_food})",
        details,
    )
    return actor, details


def _execute_killing_glare(
    sink: Any,
    intent: KillingGlareIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    clamped_x = max(0, int(intent.x_value))
    target = _card_by_object_id_or_ref(sink, intent.target_creature_ref)

    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_creature_ref": intent.target_creature_ref,
            "x_value": clamped_x,
            "destroyed": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            KILLING_GLARE_EVENT,
            f"{KILLING_GLARE_NAME}: fizzled (target {intent.target_creature_ref} not a creature on battlefield)",
            details,
        )
        return actor, details

    current_power = _effective_int_stat(sink, target, "power")
    if current_power > clamped_x:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_creature_ref": str(target.ref),
            "x_value": clamped_x,
            "target_power": current_power,
            "destroyed": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            KILLING_GLARE_EVENT,
            f"{KILLING_GLARE_NAME}: fizzled ({target.ref} power {current_power} > X={clamped_x})",
            details,
        )
        return actor, details

    if "indestructible" in _card_keywords_lower(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_creature_ref": str(target.ref),
            "x_value": clamped_x,
            "target_power": current_power,
            "destroyed": False,
            "indestructible": True,
            "fizzled": False,
        }
        _log_event(
            sink,
            actor,
            KILLING_GLARE_EVENT,
            f"{KILLING_GLARE_NAME}: {target.ref} is indestructible and was not destroyed",
            details,
        )
        return actor, details

    _move_card_to_graveyard(sink, target, actor)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_creature_ref": str(target.ref),
        "x_value": clamped_x,
        "target_power": current_power,
        "destroyed": True,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        KILLING_GLARE_EVENT,
        f"{KILLING_GLARE_NAME}: destroyed {target.ref} (power {current_power} <= X={clamped_x})",
        details,
    )
    return actor, details


def execute_p2_b6_10_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, InsatiableAppetiteIntent):
        return _execute_insatiable_appetite(sink, intent)
    if isinstance(intent, KillingGlareIntent):
        return _execute_killing_glare(sink, intent)
    raise TypeError(f"Unsupported p2_b6_10 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_10_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_10_OPS:
        return None
    controller, source_ref, bound = _bind_source_fields(item, raw_effect, op)
    if op == KILLING_GLARE_OP and "x_value" not in bound:
        bound["x_value"] = extract_x_value(item, raw_effect)
    return bound
