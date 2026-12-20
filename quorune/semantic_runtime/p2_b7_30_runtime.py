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

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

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

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    return 0


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ref in cards:
        return cards[ref]
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def _card_by_oid(host_or_query: Any, oid: str) -> Any | None:
    if not oid:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(oid)


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                tl = getattr(entry, "type_line", None)
                if isinstance(tl, str) and tl.strip():
                    return tl
            except Exception:
                pass
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _resolve_x_value(effect: Mapping[str, Any], item: Any) -> int:
    for key in ("x_value", "chosen_x", "x", "value_x"):
        raw = effect.get(key)
        if isinstance(raw, int) and not isinstance(raw, bool):
            return max(0, raw)
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("x_value", "chosen_x", "x", "value_x"):
            raw = context.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                return max(0, raw)
    return 0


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
    for key in ("target_ref", "target_spell_ref", "target"):
        raw = effect.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    targets = effect.get("targets")
    if isinstance(targets, (list, tuple)) and targets:
        first = targets[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
        if isinstance(first, Mapping):
            for key in ("ref", "target_ref", "stack_ref", "object_id"):
                val = first.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("target_ref", "target_spell_ref", "target"):
            raw = context.get(key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
        ctx_targets = context.get("targets")
        if isinstance(ctx_targets, (list, tuple)) and ctx_targets:
            first = ctx_targets[0]
            if isinstance(first, str) and first.strip():
                return first.strip()
    return ""


def _top_library_refs(host_or_query: Any, controller: str, count: int) -> tuple[str, ...]:
    """Return refs of the top ``count`` cards in ``controller``'s library (top-first)."""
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
    # Library convention: index -1 is the top, index 0 is the bottom.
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


def _is_spell_stack_item(entry: Any) -> bool:
    if entry is None:
        return False
    kind = str(getattr(entry, "kind", "") or "").lower()
    if "ability" in kind:
        return False
    return True


def _is_uncounterable(host_or_query: Any, item: Any) -> bool:
    ann = getattr(item, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("cant_be_countered"):
        return True
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping) and ctx.get("cant_be_countered"):
        return True
    src_oid = getattr(item, "card_object_id", None) or getattr(item, "source_object_id", None)
    if src_oid:
        card = _card_by_oid(host_or_query, str(src_oid)) or _card_by_ref(host_or_query, str(src_oid))
        if card is not None:
            card_ann = getattr(card, "annotations", None)
            if isinstance(card_ann, Mapping) and card_ann.get("cant_be_countered"):
                return True
    return False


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


def _move_card_to_zone(sink: Any, card: Any, dest_zone: str, *, owner_seat: str) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if callable(getattr(sink, "active_seats", None)) and callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, dest_zone, controller=owner_seat)
        return
    if callable(getattr(sink, "move_card", None)):
        sink.move_card(oid, dest_zone, controller=owner_seat)
        return
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "")
    old_owner = str(getattr(card, "owner", "") or owner_seat)
    old_pstate = players.get(old_owner)
    if old_pstate is not None and old_zone:
        old_list = (getattr(old_pstate, "zones", None) or {}).get(old_zone)
        if isinstance(old_list, list) and oid in old_list:
            old_list.remove(oid)
    dest_pstate = players.get(owner_seat)
    if dest_pstate is not None:
        dest_zones = getattr(dest_pstate, "zones", None)
        if isinstance(dest_zones, dict):
            dest_list = dest_zones.setdefault(dest_zone, [])
            if oid not in dest_list:
                dest_list.append(oid)
    card.zone = dest_zone


def _counter_stack_entry(sink: Any, item: Any, *, countered_by: str, reason: str) -> bool:
    stack_ref = str(getattr(item, "ref", None) or getattr(item, "stack_id", "") or "")
    counter_fn = getattr(sink, "_counter_stack_item", None)
    if callable(counter_fn):
        try:
            counter_fn(stack_ref, reason=reason, countered_by=countered_by)
            return True
        except TypeError:
            pass

    state = _resolve_state(sink)
    stack = getattr(state, "stack", None)
    if not isinstance(stack, list):
        return False
    removed_idx: int | None = None
    for idx, entry in enumerate(stack):
        if entry is item or (stack_ref and str(getattr(entry, "ref", "") or "") == stack_ref):
            removed_idx = idx
            break
    if removed_idx is None:
        return False
    removed = stack.pop(removed_idx)

    if not _is_spell_stack_item(removed):
        return True

    card_oid = getattr(removed, "card_object_id", None) or getattr(removed, "source_object_id", None)
    card = _card_by_oid(sink, str(card_oid)) if card_oid else None
    if card is None and card_oid:
        card = _card_by_ref(sink, str(card_oid))
    if card is not None and getattr(card, "zone", None) == "stack":
        owner = str(getattr(card, "owner", None) or getattr(removed, "controller", "") or "")
        _move_card_to_zone(sink, card, "graveyard", owner_seat=owner)
    return True


def _count_named_in_graveyard(host_or_query: Any, controller: str, card_name: str) -> int:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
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
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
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
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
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
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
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
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id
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
