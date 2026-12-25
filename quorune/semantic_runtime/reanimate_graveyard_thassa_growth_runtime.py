"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-330`` (``p2-b7-30``).

Cards covered:
1. Thassa's Intervention (Instant, {X}{U}{U})
   - ``Choose one —``
     ``• Look at the top X cards of your library. Put up to two of them into
       your hand and the rest on the bottom of your library in a random order.``
     ``• Counter target spell unless its controller pays twice {X}.``

2. Growth Cycle (Instant, {1}{G})
   - ``Target creature gets +3/+3 until end of turn. It gets an additional
     +2/+2 until end of turn for each card named Growth Cycle in your
     graveyard.``
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping

from .context import SemanticNodeError, shared_resolve_state_player
from .semantic_runtime_helpers_03 import shared_bind_controller_source_object_fields as _bind_source_object_fields
from .zone_target_queries import resolve_target_ref_from_effect_or_item as shared_resolve_target_ref_from_effect_or_item

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

THASSAS_INTERVENTION_NAME = "Thassa's Intervention"
THASSAS_INTERVENTION_TEMPLATE_ID = "p2-b7-30-thassas-intervention-v1"
THASSAS_INTERVENTION_OP = "p2_b7_30_thassas_intervention"
THASSAS_INTERVENTION_HANDLER_ID = "choice.p2_b7_30.thassas_intervention.v1"
THASSAS_INTERVENTION_CAPABILITY = (
    "spell.thassas_intervention.modal_look_x_take_two_or_counter_unless_pay_2x"
)
THASSAS_INTERVENTION_EVENT_LOOK = "p2.b7_30.thassas_intervention.look_resolved"
THASSAS_INTERVENTION_EVENT_COUNTER = "p2.b7_30.thassas_intervention.counter_resolved"
THASSAS_INTERVENTION_STATS_KEY = "p2_b7_30_thassas_intervention_records"
THASSAS_INTERVENTION_MAX_TO_HAND = 2
THASSAS_INTERVENTION_MODE_LOOK = "look_x_take_two"
THASSAS_INTERVENTION_MODE_COUNTER = "counter_unless_pay_2x"

GROWTH_CYCLE_NAME = "Growth Cycle"
GROWTH_CYCLE_TEMPLATE_ID = "p2-b7-30-growth-cycle-v1"
GROWTH_CYCLE_OP = "p2_b7_30_growth_cycle"
GROWTH_CYCLE_HANDLER_ID = "choice.p2_b7_30.growth_cycle.v1"
GROWTH_CYCLE_CAPABILITY = "spell.growth_cycle.target_creature_pump_plus_graveyard_count"
GROWTH_CYCLE_EVENT = "p2.b7_30.growth_cycle.resolved"
GROWTH_CYCLE_STATS_KEY = "p2_b7_30_growth_cycle_records"
GROWTH_CYCLE_BASE_BONUS = 3
GROWTH_CYCLE_PER_COPY_BONUS = 2

P2_B7_30_OPS: frozenset[str] = frozenset(
    {THASSAS_INTERVENTION_OP, GROWTH_CYCLE_OP}
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_6554e55c as _current_turn_sequence


from .semantic_runtime_helpers_01 import shared_ensure_stats_list_f4d5c2a5 as _ensure_stats_list


from .semantic_runtime_helpers_01 import shared_log_event_94dfe0c7 as _log_event


from .semantic_runtime_helpers_02 import shared_card_by_ref_e07b1332 as _card_by_ref


from .semantic_runtime_helpers_02 import shared_card_by_oid_687b2761 as _card_by_oid




from ..characteristic_evaluation import type_parts
from .semantic_runtime_helpers_01 import shared_card_type_line_09ca151d as _card_type_line


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


from .query_effect_amounts import resolve_x_value as _resolve_x_value


def _resolve_mode(effect: Mapping[str, Any], item: Any) -> str:
    raw_sources: list[Any] = [effect]
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        raw_sources.append(context)
    for src in raw_sources:
        raw_mode = src.get("mode")
        if isinstance(raw_mode, str):
            norm = raw_mode.strip().lower()
            if norm in (THASSAS_INTERVENTION_MODE_LOOK, "look", "0", "mode_0"):
                return THASSAS_INTERVENTION_MODE_LOOK
            if norm in (THASSAS_INTERVENTION_MODE_COUNTER, "counter", "1", "mode_1"):
                return THASSAS_INTERVENTION_MODE_COUNTER
        if isinstance(raw_mode, int) and not isinstance(raw_mode, bool):
            if raw_mode == 0:
                return THASSAS_INTERVENTION_MODE_LOOK
            if raw_mode == 1:
                return THASSAS_INTERVENTION_MODE_COUNTER
        selected_modes = src.get("selected_modes") or src.get("modes")
        if isinstance(selected_modes, (list, tuple)) and selected_modes:
            first = selected_modes[0]
            if first in (0, "0", "look", THASSAS_INTERVENTION_MODE_LOOK):
                return THASSAS_INTERVENTION_MODE_LOOK
            if first in (1, "1", "counter", THASSAS_INTERVENTION_MODE_COUNTER):
                return THASSAS_INTERVENTION_MODE_COUNTER
        # If a target spell ref is explicitly present and mode wasn't set, infer counter mode.
        target_ref = src.get("target_spell_ref") or src.get("target_ref")
        if isinstance(target_ref, str) and target_ref.strip():
            return THASSAS_INTERVENTION_MODE_COUNTER
    return THASSAS_INTERVENTION_MODE_LOOK


def _resolve_target_ref(effect: Mapping[str, Any], item: Any) -> str:
    return shared_resolve_target_ref_from_effect_or_item(
        effect, item,
        top_keys=("target_ref", "target_spell_ref", "target"),
        target_map_keys=("ref", "target_ref", "stack_ref", "object_id"),
    )


def _top_library_refs(host_or_query: Any, controller: str, count: int) -> tuple[str, ...]:
    if count <= 0:
        return ()
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library") or []
    cards = getattr(state, "cards", None) or {}
    take = min(count, len(library))
    if take <= 0:
        return ()
    top_oids = list(reversed(library[-take:]))
    refs: list[str] = []
    for oid in top_oids:
        card = cards.get(oid)
        if card is not None:
            refs.append(str(getattr(card, "ref", oid)))
    return tuple(refs)


def _find_stack_item(host_or_query: Any, target_ref: str) -> tuple[int, Any] | tuple[None, None]:
    if not target_ref:
        return None, None
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None)
    if not isinstance(stack, list):
        return None, None
    for idx, entry in enumerate(stack):
        ref = str(getattr(entry, "ref", "") or "")
        sid = str(getattr(entry, "stack_id", "") or "")
        if ref == target_ref or sid == target_ref:
            return idx, entry
    return None, None


from .semantic_runtime_helpers_02 import shared_is_spell_stack_item_f321c337 as _is_spell_stack_item


from .semantic_runtime_helpers_03 import shared_is_uncounterable_7e8d8301 as _is_uncounterable


def _can_pay_generic_mana(host_or_query: Any, seat: str, amount: int) -> bool:
    if amount <= 0:
        return True
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return False
    from ..util import normalize_mana_bundle, spendable_total

    pool = normalize_mana_bundle(getattr(player, "mana_pool", None) or {})
    return spendable_total(pool) >= amount


def _spend_generic_mana(sink: Any, seat: str, amount: int, *, context: str) -> bool:
    if amount <= 0:
        return True
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return False
    from ..mana_provenance import ManaProvenanceError, spend_mana
    from ..util import normalize_mana_bundle, pay_mana_from_pool, spendable_total

    pool = normalize_mana_bundle(getattr(player, "mana_pool", None) or {})
    if spendable_total(pool) < amount:
        return False
    remaining, spent = pay_mana_from_pool(pool, {"GENERIC": amount})
    try:
        spend_mana(
            player,
            spent,
            snow_payment=None,
            restriction_allows=lambda _origin, _ctx: True,
            spend_context=context,
        )
    except ManaProvenanceError:
        player.mana_pool = remaining
    return True


from .semantic_runtime_helpers_02 import shared_move_card_to_zone_6f84c6d5 as _move_card_to_zone


from .semantic_runtime_helpers_03 import shared_counter_stack_entry_f0e15e04 as _counter_stack_entry


def _count_named_in_graveyard(host_or_query: Any, controller: str, card_name: str) -> int:
    state, pstate = shared_resolve_state_player(host_or_query, controller, _resolve_state)
    if pstate is None:
        return 0
    zones = getattr(pstate, "zones", None) or {}
    graveyard = zones.get("graveyard") or []
    cards = getattr(state, "cards", None) or {}
    target_norm = card_name.strip().lower()
    count = 0
    for oid in graveyard:
        card = cards.get(oid)
        if card is None:
            continue
        printed = str(getattr(card, "printed_name", "") or "").strip().lower()
        if printed == target_norm:
            count += 1
            continue
        anns = getattr(card, "annotations", None) or {}
        if isinstance(anns, Mapping):
            alt_name = str(anns.get("name") or "").strip().lower()
            if alt_name == target_norm:
                count += 1
    return count


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ThassasInterventionLookIntent:
    controller: str
    source_ref: str
    source_object_id: str
    x_value: int
    looked_refs: tuple[str, ...]
    hand_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ThassasInterventionCounterIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str
    x_value: int
    pay_tax: bool


@dataclass(frozen=True, slots=True)
class GrowthCyclePumpIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str


P2_B7_30_INTENT_TYPES = (
    ThassasInterventionLookIntent,
    ThassasInterventionCounterIntent,
    GrowthCyclePumpIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_thassas_intervention_look(
    sink: Any,
    intent: ThassasInterventionLookIntent,
) -> tuple[str, dict[str, Any]]:
    state, pstate = shared_resolve_state_player(sink, intent.controller, _resolve_state)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        zones = {}
        pstate.zones = zones
    library = zones.setdefault("library", [])
    hand = zones.setdefault("hand", [])

    # Determine the looked top X slice from the current library (top = end).
    take = min(max(0, intent.x_value), len(library))
    if intent.looked_refs:
        looked_cards: list[Any] = []
        seen_oids: set[str] = set()
        for ref in intent.looked_refs:
            card = _card_by_ref(sink, ref)
            if card is not None and card.object_id in library and card.object_id not in seen_oids:
                looked_cards.append(card)
                seen_oids.add(str(card.object_id))
    else:
        top_oids = list(reversed(library[-take:])) if take > 0 else []
        looked_cards = [c for oid in top_oids if (c := _card_by_oid(sink, oid)) is not None]

    # Clamp hand selection to at most 2 cards from the looked slice.
    looked_by_ref = {str(getattr(c, "ref", c.object_id)): c for c in looked_cards}
    chosen_hand_cards: list[Any] = []
    chosen_oids: set[str] = set()
    for ref in intent.hand_refs:
        if len(chosen_hand_cards) >= THASSAS_INTERVENTION_MAX_TO_HAND:
            break
        card = looked_by_ref.get(ref)
        if card is not None and str(card.object_id) not in chosen_oids:
            chosen_hand_cards.append(card)
            chosen_oids.add(str(card.object_id))

    bottom_cards = [c for c in looked_cards if str(c.object_id) not in chosen_oids]

    # Move chosen cards to hand.
    hand_refs_moved: list[str] = []
    for card in chosen_hand_cards:
        _move_card_to_zone(sink, card, "hand", owner_seat=intent.controller)
        # Ensure card is present in hand list even if fake move_card doesn't handle it.
        if card.object_id in library:
            library.remove(card.object_id)
        if card.object_id not in hand:
            hand.append(card.object_id)
        card.zone = "hand"
        hand_refs_moved.append(str(getattr(card, "ref", card.object_id)))

    # Put remaining looked cards on bottom of library (index 0) in a random order.
    bottom_oids = [str(c.object_id) for c in bottom_cards]
    for oid in bottom_oids:
        if oid in library:
            library.remove(oid)
    if len(bottom_oids) > 1:
        rng = getattr(sink, "rng", None)
        if isinstance(rng, random.Random):
            rng.shuffle(bottom_oids)
        else:
            seed = f"p2_b7_30:{intent.controller}:{intent.source_ref}:{len(bottom_oids)}:{_current_turn_sequence(sink)}"
            random.Random(seed).shuffle(bottom_oids)
    if bottom_oids:
        library[:0] = bottom_oids
    bottom_refs_moved = [
        str(getattr(_card_by_oid(sink, oid), "ref", oid)) for oid in bottom_oids
    ]

    details: dict[str, Any] = {
        "card_name": THASSAS_INTERVENTION_NAME,
        "mode": THASSAS_INTERVENTION_MODE_LOOK,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "x_value": intent.x_value,
        "looked_count": len(looked_cards),
        "hand_refs": hand_refs_moved,
        "bottom_refs": bottom_refs_moved,
    }
    _ensure_stats_list(pstate, THASSAS_INTERVENTION_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        THASSAS_INTERVENTION_EVENT_LOOK,
        f"{THASSAS_INTERVENTION_NAME}: looked at {len(looked_cards)}, put {len(hand_refs_moved)} into hand, {len(bottom_refs_moved)} on bottom in random order",
        details,
    )
    return intent.controller, details


def _execute_thassas_intervention_counter(
    sink: Any,
    intent: ThassasInterventionCounterIntent,
) -> tuple[str, dict[str, Any]]:
    state, pstate = shared_resolve_state_player(sink, intent.controller, _resolve_state)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    tax = max(0, 2 * int(intent.x_value))
    _idx, target_item = _find_stack_item(sink, intent.target_ref)
    if target_item is None or not _is_spell_stack_item(target_item):
        details: dict[str, Any] = {
            "card_name": THASSAS_INTERVENTION_NAME,
            "mode": THASSAS_INTERVENTION_MODE_COUNTER,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "x_value": intent.x_value,
            "tax": tax,
            "fizzled": True,
            "paid": False,
            "countered": False,
        }
        _ensure_stats_list(pstate, THASSAS_INTERVENTION_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            THASSAS_INTERVENTION_EVENT_COUNTER,
            f"{THASSAS_INTERVENTION_NAME}: target spell '{intent.target_ref}' no longer on stack (fizzled)",
            details,
        )
        return intent.controller, details

    target_controller = str(getattr(target_item, "controller", "") or "")
    paid = False
    countered = False
    uncounterable = False

    if tax == 0:
        if intent.pay_tax:
            paid = True
    elif intent.pay_tax and target_controller and _can_pay_generic_mana(sink, target_controller, tax):
        paid = _spend_generic_mana(
            sink,
            target_controller,
            tax,
            context=f"{THASSAS_INTERVENTION_TEMPLATE_ID}:pay_tax",
        )

    if not paid:
        if _is_uncounterable(sink, target_item):
            uncounterable = True
        else:
            countered = _counter_stack_entry(
                sink,
                target_item,
                countered_by=intent.controller,
                reason=THASSAS_INTERVENTION_TEMPLATE_ID,
            )

    details = {
        "card_name": THASSAS_INTERVENTION_NAME,
        "mode": THASSAS_INTERVENTION_MODE_COUNTER,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_ref": intent.target_ref,
        "target_controller": target_controller,
        "x_value": intent.x_value,
        "tax": tax,
        "fizzled": False,
        "paid": paid,
        "tax_paid": tax if paid else 0,
        "uncounterable": uncounterable,
        "countered": countered,
    }
    _ensure_stats_list(pstate, THASSAS_INTERVENTION_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        THASSAS_INTERVENTION_EVENT_COUNTER,
        f"{THASSAS_INTERVENTION_NAME}: tax={tax}, paid={paid}, countered={countered}",
        details,
    )
    return intent.controller, details


def _execute_growth_cycle_pump(
    sink: Any,
    intent: GrowthCyclePumpIntent,
) -> tuple[str, dict[str, Any]]:
    state, pstate = shared_resolve_state_player(sink, intent.controller, _resolve_state)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    target = _card_by_ref(sink, intent.target_ref) or _card_by_oid(sink, intent.target_ref)
    if (
        target is None
        or str(getattr(target, "zone", "") or "") != "battlefield"
        or not _is_creature_card(sink, target)
    ):
        details: dict[str, Any] = {
            "card_name": GROWTH_CYCLE_NAME,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "fizzled": True,
            "graveyard_count": 0,
            "power_delta": 0,
            "toughness_delta": 0,
        }
        _ensure_stats_list(pstate, GROWTH_CYCLE_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            GROWTH_CYCLE_EVENT,
            f"{GROWTH_CYCLE_NAME}: target '{intent.target_ref}' illegal on resolution (fizzled)",
            details,
        )
        return intent.controller, details

    graveyard_count = _count_named_in_graveyard(sink, intent.controller, GROWTH_CYCLE_NAME)
    bonus = GROWTH_CYCLE_BASE_BONUS + GROWTH_CYCLE_PER_COPY_BONUS * graveyard_count

    anns = getattr(target, "annotations", None)
    if not isinstance(anns, dict):
        anns = dict(anns) if isinstance(anns, Mapping) else {}
        target.annotations = anns

    anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + bonus
    anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + bonus

    temp_mods = anns.get("temporary_modifiers")
    if not isinstance(temp_mods, list):
        temp_mods = []
        anns["temporary_modifiers"] = temp_mods
    temp_mods.append(
        {
            "source_ref": intent.source_ref,
            "power_delta": bonus,
            "toughness_delta": bonus,
            "duration": "until_end_of_turn",
            "source_tag": GROWTH_CYCLE_TEMPLATE_ID,
            "turn_sequence": _current_turn_sequence(sink),
        }
    )

    details = {
        "card_name": GROWTH_CYCLE_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_ref": intent.target_ref,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_controller": str(getattr(target, "controller", "") or ""),
        "fizzled": False,
        "graveyard_count": graveyard_count,
        "power_delta": bonus,
        "toughness_delta": bonus,
        "turn_sequence": _current_turn_sequence(sink),
    }
    _ensure_stats_list(pstate, GROWTH_CYCLE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        GROWTH_CYCLE_EVENT,
        f"{GROWTH_CYCLE_NAME}: +{bonus}/+{bonus} until end of turn ({graveyard_count} in graveyard)",
        details,
    )
    return intent.controller, details


def execute_p2_b7_30_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ThassasInterventionLookIntent):
        return _execute_thassas_intervention_look(sink, intent)
    if isinstance(intent, ThassasInterventionCounterIntent):
        return _execute_thassas_intervention_counter(sink, intent)
    if isinstance(intent, GrowthCyclePumpIntent):
        return _execute_growth_cycle_pump(sink, intent)
    raise TypeError(f"Unsupported p2_b7_30 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_30_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_30_OPS:
        return None
    controller, source_ref, source_object_id, bound = _bind_source_object_fields(item, raw_effect, op)
    if op == THASSAS_INTERVENTION_OP:
        bound["x_value"] = _resolve_x_value(raw_effect, item)
        bound["mode"] = _resolve_mode(raw_effect, item)
        target_ref = _resolve_target_ref(raw_effect, item)
        if target_ref:
            bound["target_ref"] = target_ref
    elif op == GROWTH_CYCLE_OP:
        target_ref = _resolve_target_ref(raw_effect, item)
        if target_ref:
            bound["target_ref"] = target_ref
    return bound
