"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-308`` (``p2-b7-08``).

Cards covered:
1. Closing Statement (Instant, {3}{W}{B})
   - ``This spell costs {2} less to cast during your end step.``
   - ``Destroy target creature or planeswalker you don't control. Put a +1/+1
     counter on up to one target creature you control.``

2. Contact Other Plane (Instant, {3}{U})
   - ``Roll a d20.``
     ``1—9 | Draw two cards.``
     ``10—19 | Scry 2, then draw two cards.``
     ``20 | Scry 3, then draw three cards.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.die_roll_occurrence import plan_fixed_die_roll, publish_roll_event
from ..rules.random_selection import log_numeric_result
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CLOSING_STATEMENT_NAME = "Closing Statement"
CLOSING_STATEMENT_TEMPLATE_ID = "p2-b7-08-closing-statement-v1"
CLOSING_STATEMENT_COST_TEMPLATE_ID = "p2-b7-08-closing-statement-cost-v1"
CLOSING_STATEMENT_OP = "p2_b7_08_closing_statement"
CLOSING_STATEMENT_COST_OP = "p2_b7_08_closing_statement_cost_reduction"
CLOSING_STATEMENT_HANDLER_ID = "choice.p2_b7_08.closing_statement.v1"
CLOSING_STATEMENT_CAPABILITY = "spell.closing_statement.end_step_cost_reduction_destroy_counter"
CLOSING_STATEMENT_EVENT = "p2.b7_08.closing_statement.resolved"
CLOSING_STATEMENT_STATS_KEY = "p2_b7_08_closing_statement_records"
CLOSING_STATEMENT_BASE_COST: dict[str, int] = {"generic": 3, "W": 1, "B": 1}
CLOSING_STATEMENT_END_STEP_REDUCTION = 2

CONTACT_OTHER_PLANE_NAME = "Contact Other Plane"
CONTACT_OTHER_PLANE_TEMPLATE_ID = "p2-b7-08-contact-other-plane-v1"
CONTACT_OTHER_PLANE_OP = "p2_b7_08_contact_other_plane"
CONTACT_OTHER_PLANE_HANDLER_ID = "choice.p2_b7_08.contact_other_plane.v1"
CONTACT_OTHER_PLANE_CAPABILITY = "spell.contact_other_plane.d20_scry_draw_table"
CONTACT_OTHER_PLANE_EVENT = "p2.b7_08.contact_other_plane.resolved"
CONTACT_OTHER_PLANE_STATS_KEY = "p2_b7_08_contact_other_plane_records"
CONTACT_OTHER_PLANE_DIE_SIDES = 20

P2_B7_08_OPS: frozenset[str] = frozenset({
    CLOSING_STATEMENT_OP,
    CLOSING_STATEMENT_COST_OP,
    CONTACT_OTHER_PLANE_OP,
})

_END_STEP_NAMES: frozenset[str] = frozenset({"end", "end_step", "ending"})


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
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        engine = getattr(host_or_query, "engine", None)
        card_db = getattr(engine, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        lookup = getattr(card_db, "by_oracle_id", None)
        if callable(lookup):
            entry = lookup(str(oracle_id))
            if entry is not None:
                tl = getattr(entry, "type_line", None)
                if not tl and isinstance(entry, Mapping):
                    tl = entry.get("type_line")
                if isinstance(tl, str) and tl:
                    return tl
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        tl = annotations.get("type_line")
        if isinstance(tl, str) and tl:
            return tl
    return ""


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    return type_parts(tl)


def _card_has_indestructible(host_or_query: Any, card: Any) -> bool:
    keywords = getattr(card, "keywords", None)
    if isinstance(keywords, (set, frozenset, list, tuple)):
        if any(str(k).strip().lower() == "indestructible" for k in keywords):
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("indestructible") is True:
            return True
        ann_kw = annotations.get("keywords")
        if isinstance(ann_kw, (set, frozenset, list, tuple)):
            if any(str(k).strip().lower() == "indestructible" for k in ann_kw):
                return True
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        engine = getattr(host_or_query, "engine", None)
        card_db = getattr(engine, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        lookup = getattr(card_db, "by_oracle_id", None)
        if callable(lookup):
            entry = lookup(str(oracle_id))
            if entry is not None:
                entry_kw = getattr(entry, "keywords", None)
                if isinstance(entry_kw, (set, frozenset, list, tuple)):
                    if any(str(k).strip().lower() == "indestructible" for k in entry_kw):
                        return True
                oracle_text = getattr(entry, "oracle_text", None) or ""
                if isinstance(oracle_text, str):
                    for line in oracle_text.splitlines():
                        cleaned = line.split("(", 1)[0].strip().lower()
                        if cleaned == "indestructible" or cleaned.startswith("indestructible,"):
                            return True
    return False


def _move_card_to_graveyard(sink: Any, card: Any, fallback_owner: str) -> None:
    oid = str(getattr(card, "object_id", ""))
    owner_seat = str(getattr(card, "owner", fallback_owner) or fallback_owner)
    used_owner = False
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        try:
            ZoneTransitionOwner(sink).move_card(oid, "graveyard")
            used_owner = True
        except Exception:
            used_owner = False
    if not used_owner:
        state = _resolve_state(sink)
        players = getattr(state, "players", None) or {}
        old_zone = getattr(card, "zone", None)
        old_controller = getattr(card, "controller", owner_seat)
        if old_zone and old_controller in players:
            old_list = players[old_controller].zones.get(old_zone)
            if isinstance(old_list, list) and oid in old_list:
                old_list.remove(oid)
        if old_zone and owner_seat in players and owner_seat != old_controller:
            old_list = players[owner_seat].zones.get(old_zone)
            if isinstance(old_list, list) and oid in old_list:
                old_list.remove(oid)
        if owner_seat in players:
            gy = players[owner_seat].zones.get("graveyard")
            if not isinstance(gy, list):
                gy = []
                players[owner_seat].zones["graveyard"] = gy
            if oid not in gy:
                gy.append(oid)
        card.zone = "graveyard"
        card.controller = owner_seat


def _add_plus_one_counter(card: Any, count: int = 1) -> int:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        card.counters = counters
    new_val = int(counters.get("+1/+1", 0)) + count
    counters["+1/+1"] = new_val
    return new_val


# ---------------------------------------------------------------------------
# Closing Statement helpers & cost reduction
# ---------------------------------------------------------------------------

def is_controllers_end_step(
    host_or_query: Any,
    controller: str,
    context: Mapping[str, Any] | None = None,
) -> bool:
    """Return True iff the current game state is inside ``controller``'s end step."""
    if isinstance(context, Mapping):
        ctx_active = context.get("active_seat") or context.get("turn_player")
        ctx_step = context.get("step") or context.get("phase")
        if ctx_active is not None and ctx_step is not None:
            return (
                str(ctx_active) == controller
                and str(ctx_step).strip().lower() in _END_STEP_NAMES
            )
    state = _resolve_state(host_or_query)
    turn = getattr(state, "current_turn", None)
    if turn is not None:
        active = (
            getattr(turn, "active_seat", None)
            or getattr(turn, "active_player", None)
            or getattr(turn, "player", None)
        )
        step = getattr(turn, "step", None) or getattr(turn, "phase", None)
        step_str = str(getattr(step, "value", step) or "").strip().lower()
        if active is not None and step_str:
            return str(active) == controller and step_str in _END_STEP_NAMES
    active = getattr(state, "active_seat", None) or getattr(state, "active_player", None)
    step = getattr(state, "step", None) or getattr(state, "phase", None)
    step_str = str(getattr(step, "value", step) or "").strip().lower()
    if active is not None and step_str:
        return str(active) == controller and step_str in _END_STEP_NAMES
    return False


def closing_statement_cost_reduction(
    host_or_query: Any,
    controller: str,
    context: Mapping[str, Any] | None = None,
) -> int:
    """Generic mana reduction for Closing Statement (2 during your end step, else 0)."""
    if is_controllers_end_step(host_or_query, controller, context=context):
        return CLOSING_STATEMENT_END_STEP_REDUCTION
    return 0


def closing_statement_effective_mana_cost(
    host_or_query: Any,
    controller: str,
    context: Mapping[str, Any] | None = None,
) -> dict[str, int]:
    """Effective mana cost dict for Closing Statement ({1}{W}{B} in own end step, else {3}{W}{B})."""
    reduction = closing_statement_cost_reduction(host_or_query, controller, context=context)
    return {
        "generic": max(0, CLOSING_STATEMENT_BASE_COST["generic"] - reduction),
        "W": CLOSING_STATEMENT_BASE_COST["W"],
        "B": CLOSING_STATEMENT_BASE_COST["B"],
    }


def _legal_closing_statement_destroy_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "") or "") == controller:
            continue
        types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
        if "creature" in types or "planeswalker" in types:
            refs.append(str(getattr(card, "ref", "")))
    return tuple(sorted(r for r in refs if r))


def _legal_closing_statement_counter_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "") or "") != controller:
            continue
        types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
        if "creature" in types:
            refs.append(str(getattr(card, "ref", "")))
    return tuple(sorted(r for r in refs if r))


# ---------------------------------------------------------------------------
# Contact Other Plane helpers
# ---------------------------------------------------------------------------

def contact_other_plane_outcome_for_roll(roll_result: int) -> tuple[int, int]:
    """Return ``(scry_count, draw_count)`` for a d20 roll result."""
    if roll_result <= 9:
        return (0, 2)
    if roll_result <= 19:
        return (2, 2)
    return (3, 3)


def _roll_contact_other_plane_d20(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    effect: Mapping[str, Any] | None = None,
) -> tuple[int, Any | None]:
    if isinstance(effect, Mapping) and "forced_roll" in effect:
        forced = effect.get("forced_roll")
        if isinstance(forced, int) and not isinstance(forced, bool) and 1 <= forced <= 20:
            return forced, None
    state = _resolve_state(host_or_query)
    seed: Any = None
    if isinstance(effect, Mapping) and "seed" in effect:
        seed = effect.get("seed")
    if seed is None:
        config = getattr(state, "config", None)
        seed = getattr(config, "seed", None)
    if seed is None:
        seed = 0
    instruction_key = f"p2-b7-08:{source_ref}:{controller}:d20"
    occurrence = plan_fixed_die_roll(
        CONTACT_OTHER_PLANE_DIE_SIDES,
        seed=seed,
        instruction_key=instruction_key,
        seat=controller,
    )
    return occurrence.single_result, occurrence


def _library_top_refs(
    host_or_query: Any,
    controller: str,
    count: int,
) -> tuple[str, ...]:
    """Return up to ``count`` refs from the top of ``controller``'s library (top-first order)."""
    if count <= 0:
        return ()
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    library = pstate.zones.get("library")
    if not isinstance(library, list) or not library:
        return ()
    cards = getattr(state, "cards", None) or {}
    take = min(count, len(library))
    top_oids = list(reversed(library[-take:]))
    refs: list[str] = []
    for oid in top_oids:
        card = cards.get(oid)
        if card is not None:
            ref = str(getattr(card, "ref", ""))
            if ref:
                refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ClosingStatementResolveIntent:
    controller: str
    source_ref: str
    destroy_target_ref: str
    counter_target_ref: str | None = None


@dataclass(frozen=True)
class ContactOtherPlaneResolveIntent:
    controller: str
    source_ref: str
    roll_result: int
    scry_count: int
    draw_count: int
    bottom_refs: tuple[str, ...] = ()
    top_order: tuple[str, ...] = ()


P2_B7_08_INTENT_TYPES: tuple[type, ...] = (
    ClosingStatementResolveIntent,
    ContactOtherPlaneResolveIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_closing_statement_resolve(
    sink: Any,
    intent: ClosingStatementResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown player seat for {CLOSING_STATEMENT_NAME}: {intent.controller!r}")

    destroy_card = _card_by_ref(sink, intent.destroy_target_ref)
    destroyed = False
    destroy_reason = "missing"
    if destroy_card is not None:
        if getattr(destroy_card, "zone", None) != "battlefield":
            destroy_reason = "left_battlefield"
        elif str(getattr(destroy_card, "controller", "") or "") == intent.controller:
            destroy_reason = "controller_changed"
        else:
            types, _subtypes, _supertypes = _card_type_parts(sink, destroy_card)
            if "creature" not in types and "planeswalker" not in types:
                destroy_reason = "no_longer_valid_type"
            elif _card_has_indestructible(sink, destroy_card):
                destroy_reason = "indestructible"
            else:
                _move_card_to_graveyard(sink, destroy_card, str(getattr(destroy_card, "owner", intent.controller)))
                destroyed = True
                destroy_reason = "destroyed"

    counter_added = False
    counter_total: int | None = None
    if intent.counter_target_ref:
        counter_card = _card_by_ref(sink, intent.counter_target_ref)
        if counter_card is not None:
            if (
                getattr(counter_card, "zone", None) == "battlefield"
                and str(getattr(counter_card, "controller", "") or "") == intent.controller
            ):
                types, _subtypes, _supertypes = _card_type_parts(sink, counter_card)
                if "creature" in types:
                    counter_total = _add_plus_one_counter(counter_card, 1)
                    counter_added = True

    details: dict[str, Any] = {
        "card_name": CLOSING_STATEMENT_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "destroy_target_ref": intent.destroy_target_ref,
        "destroyed": destroyed,
        "destroy_reason": destroy_reason,
        "counter_target_ref": intent.counter_target_ref,
        "counter_added": counter_added,
        "counter_total": counter_total,
        "turn_sequence": _current_turn_sequence(sink),
    }
    _ensure_stats_list(pstate, CLOSING_STATEMENT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        CLOSING_STATEMENT_EVENT,
        f"{CLOSING_STATEMENT_NAME}: destroy_reason={destroy_reason}, counter_added={counter_added}",
        details,
    )
    return intent.controller, details


def _execute_contact_other_plane_resolve(
    sink: Any,
    intent: ContactOtherPlaneResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown player seat for {CONTACT_OTHER_PLANE_NAME}: {intent.controller!r}")

    cards = getattr(state, "cards", None) or {}
    library = pstate.zones.get("library")
    if not isinstance(library, list):
        library = []
        pstate.zones["library"] = library
    hand = pstate.zones.get("hand")
    if not isinstance(hand, list):
        hand = []
        pstate.zones["hand"] = hand

    # Log the die roll result following repository convention
    if callable(getattr(sink, "_log", None)):
        try:
            log_numeric_result(
                sink,
                controller=intent.controller,
                stack_ref=intent.source_ref,
                sides=CONTACT_OTHER_PLANE_DIE_SIDES,
                result=intent.roll_result,
            )
        except TypeError:
            _log_event(
                sink,
                intent.controller,
                "die.roll",
                f"{intent.controller} rolled {intent.roll_result} on a d{CONTACT_OTHER_PLANE_DIE_SIDES}.",
                {
                    "player": intent.controller,
                    "sides": CONTACT_OTHER_PLANE_DIE_SIDES,
                    "result": intent.roll_result,
                    "stack": intent.source_ref,
                },
            )

    # Apply scry reordering: top of library is library[-1]
    scried_count = min(max(0, intent.scry_count), len(library))
    bottom_moved_refs: list[str] = []
    kept_top_refs: list[str] = []
    if scried_count > 0:
        top_slice_oids = list(reversed(library[-scried_count:]))
        del library[-scried_count:]
        ref_to_oid: dict[str, str] = {}
        oid_order_refs: list[str] = []
        for oid in top_slice_oids:
            card = cards.get(oid)
            ref = str(getattr(card, "ref", "")) if card is not None else str(oid)
            ref_to_oid[ref] = oid
            oid_order_refs.append(ref)

        bottom_set = set(intent.bottom_refs)
        bottom_oids: list[str] = []
        for ref in intent.bottom_refs:
            oid = ref_to_oid.get(ref)
            if oid is not None:
                bottom_oids.append(oid)
                bottom_moved_refs.append(ref)

        kept_oids: list[str] = []
        if intent.top_order:
            seen_kept: set[str] = set()
            for ref in intent.top_order:
                if ref in bottom_set or ref in seen_kept:
                    continue
                oid = ref_to_oid.get(ref)
                if oid is not None:
                    kept_oids.append(oid)
                    kept_top_refs.append(ref)
                    seen_kept.add(ref)
            for ref in oid_order_refs:
                if ref in bottom_set or ref in seen_kept:
                    continue
                kept_oids.append(ref_to_oid[ref])
                kept_top_refs.append(ref)
        else:
            for ref in oid_order_refs:
                if ref in bottom_set:
                    continue
                kept_oids.append(ref_to_oid[ref])
                kept_top_refs.append(ref)

        # Bottom cards go to index 0 (bottom of library); kept cards stay at top (end of list, reversed so index 0 of kept_oids is drawn first)
        for oid in bottom_oids:
            library.insert(0, oid)
        for oid in reversed(kept_oids):
            library.append(oid)

    # Draw cards
    drawn_refs: list[str] = []
    for _ in range(max(0, intent.draw_count)):
        if not library:
            break
        drawn_oid = library[-1]
        drawn_card = cards.get(drawn_oid)
        used_owner = False
        if callable(getattr(sink, "active_seats", None)):
            from ..zone_transitions import ZoneTransitionOwner

            try:
                ZoneTransitionOwner(sink).move_card(drawn_oid, "hand")
                used_owner = True
            except Exception:
                used_owner = False
        if not used_owner:
            library.pop()
            if drawn_oid not in hand:
                hand.append(drawn_oid)
            if drawn_card is not None:
                drawn_card.zone = "hand"
                drawn_card.controller = intent.controller
        if drawn_card is not None:
            drawn_refs.append(str(getattr(drawn_card, "ref", "")))

    details: dict[str, Any] = {
        "card_name": CONTACT_OTHER_PLANE_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "roll_result": intent.roll_result,
        "scry_count": intent.scry_count,
        "draw_count": intent.draw_count,
        "scried_bottom_refs": bottom_moved_refs,
        "scried_top_refs": kept_top_refs,
        "drawn_refs": drawn_refs,
        "cards_drawn": len(drawn_refs),
        "turn_sequence": _current_turn_sequence(sink),
    }
    _ensure_stats_list(pstate, CONTACT_OTHER_PLANE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        CONTACT_OTHER_PLANE_EVENT,
        f"{CONTACT_OTHER_PLANE_NAME}: rolled {intent.roll_result}, scry {intent.scry_count}, drew {len(drawn_refs)}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_08_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ClosingStatementResolveIntent):
        return _execute_closing_statement_resolve(sink, intent)
    if isinstance(intent, ContactOtherPlaneResolveIntent):
        return _execute_contact_other_plane_resolve(sink, intent)
    raise TypeError(f"Unsupported p2_b7_08 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_08_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_08_OPS:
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
    if op == CLOSING_STATEMENT_COST_OP:
        reduction = closing_statement_cost_reduction(
            host,
            controller,
            context=getattr(item, "context", None),
        )
        bound["computed_reduction"] = reduction
        bound["effective_mana_cost"] = closing_statement_effective_mana_cost(
            host,
            controller,
            context=getattr(item, "context", None),
        )
    elif op == CONTACT_OTHER_PLANE_OP and "roll_result" not in bound:
        roll_result, occurrence = _roll_contact_other_plane_d20(
            host,
            controller,
            source_ref,
            effect=bound,
        )
        scry_count, draw_count = contact_other_plane_outcome_for_roll(roll_result)
        bound["roll_result"] = roll_result
        bound["scry_count"] = scry_count
        bound["draw_count"] = draw_count
        if occurrence is not None and callable(getattr(host, "_dispatch_semantic_event", None)):
            try:
                publish_roll_event(host, occurrence)
            except Exception:
                pass
    return bound
