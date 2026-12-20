"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-255`` (``p2-b6-15``).

Cards covered:
1. Caparocti Sunborn (Legendary Creature — Human Soldier)
   - ``Whenever Caparocti Sunborn attacks, you may tap two untapped artifacts
     and/or creatures you control. If you do, discover 3.``

2. Case of the Crimson Pulse (Enchantment — Case)
   - ``When this Case enters, discard a card, then draw two cards.``
   - ``To solve — You have no cards in hand.``
   - ``Solved — At the beginning of your upkeep, discard your hand, then draw
     two cards.``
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

CAPAROCTI_NAME = "Caparocti Sunborn"
CAPAROCTI_TEMPLATE_ID = "p2-b6-15-caparocti-sunborn-v1"
CAPAROCTI_TAP_COST_OP = "p2_b6_15_caparocti_tap_cost"
CAPAROCTI_DISCOVER_OP = "p2_b6_15_caparocti_discover"
CAPAROCTI_TAP_COST_HANDLER_ID = "choice.p2_b6_15.caparocti_tap_cost.v1"
CAPAROCTI_DISCOVER_HANDLER_ID = "choice.p2_b6_15.caparocti_discover.v1"
CAPAROCTI_CAPABILITY = "trigger.attacks.caparocti_tap_two_discover_3"
CAPAROCTI_TAP_EVENT = "p2.b6_15.caparocti.tapped_for_discover"
CAPAROCTI_DISCOVER_EVENT = "p2.b6_15.caparocti.discover_resolved"
CAPAROCTI_DISCOVER_VALUE = 3
CAPAROCTI_OPTION_DECLINE = "decline"
CAPAROCTI_OPTION_CAST = "cast"
CAPAROCTI_OPTION_HAND = "hand"

CASE_CRIMSON_PULSE_NAME = "Case of the Crimson Pulse"
CASE_CRIMSON_PULSE_ETB_TEMPLATE_ID = "p2-b6-15-case-crimson-pulse-etb-v1"
CASE_CRIMSON_PULSE_SOLVE_TEMPLATE_ID = "p2-b6-15-case-crimson-pulse-solve-v1"
CASE_CRIMSON_PULSE_UPKEEP_TEMPLATE_ID = "p2-b6-15-case-crimson-pulse-upkeep-v1"
CASE_CRIMSON_PULSE_ETB_OP = "p2_b6_15_case_crimson_pulse_etb"
CASE_CRIMSON_PULSE_SOLVE_OP = "p2_b6_15_case_crimson_pulse_solve"
CASE_CRIMSON_PULSE_UPKEEP_OP = "p2_b6_15_case_crimson_pulse_upkeep"
CASE_CRIMSON_PULSE_ETB_HANDLER_ID = "choice.p2_b6_15.case_crimson_pulse_etb.v1"
CASE_CRIMSON_PULSE_SOLVE_HANDLER_ID = "choice.p2_b6_15.case_crimson_pulse_solve.v1"
CASE_CRIMSON_PULSE_UPKEEP_HANDLER_ID = "choice.p2_b6_15.case_crimson_pulse_upkeep.v1"
CASE_CRIMSON_PULSE_ETB_CAPABILITY = "trigger.etb.case_crimson_pulse_discard_draw_two"
CASE_CRIMSON_PULSE_SOLVE_CAPABILITY = "trigger.end_step.case_crimson_pulse_solve_empty_hand"
CASE_CRIMSON_PULSE_UPKEEP_CAPABILITY = "trigger.upkeep.case_crimson_pulse_solved_wheel"
CASE_CRIMSON_PULSE_ETB_EVENT = "p2.b6_15.case_crimson_pulse.etb_resolved"
CASE_CRIMSON_PULSE_SOLVED_EVENT = "p2.b6_15.case_crimson_pulse.solved"
CASE_CRIMSON_PULSE_UPKEEP_EVENT = "p2.b6_15.case_crimson_pulse.upkeep_resolved"
CASE_CRIMSON_PULSE_SOLVED_STATS_KEY = "p2_b6_15_solved_cases"
CASE_CRIMSON_PULSE_SOLVED_ANNOTATION = "solved"

P2_B6_15_OPS: frozenset[str] = frozenset(
    {
        CAPAROCTI_TAP_COST_OP,
        CAPAROCTI_DISCOVER_OP,
        CASE_CRIMSON_PULSE_ETB_OP,
        CASE_CRIMSON_PULSE_SOLVE_OP,
        CASE_CRIMSON_PULSE_UPKEEP_OP,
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
    oracle_id = getattr(card, "oracle_id", None)
    if isinstance(oracle_id, str) and oracle_id:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                rec = by_oid(oracle_id)
                if rec is not None:
                    return rec
            except Exception:
                pass
        elif isinstance(by_oid, Mapping) and oracle_id in by_oid:
            return by_oid[oracle_id]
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


def _card_mana_value(host_or_query: Any, card: Any) -> int:
    if card is None:
        return 0
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_mv = ann.get("mana_value")
        if isinstance(ann_mv, (int, float)) and not isinstance(ann_mv, bool):
            return int(ann_mv)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_mv = getattr(rec, "mana_value", None)
        if isinstance(rec_mv, (int, float)) and not isinstance(rec_mv, bool):
            return int(rec_mv)
    return 0


def _is_artifact_or_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    types, _subtypes, _supertypes = type_parts(_card_type_line(host_or_query, card))
    return "artifact" in types or "creature" in types


def _is_land(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    types, _subtypes, _supertypes = type_parts(_card_type_line(host_or_query, card))
    return "land" in types


def legal_caparocti_tap_targets(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of untapped artifacts and/or creatures controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in list(player.zones.get("battlefield", ())):
        card = cards.get(oid)
        if card is None:
            continue
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if bool(getattr(card, "tapped", False)):
            continue
        if not _is_artifact_or_creature(host_or_query, card):
            continue
        ref = getattr(card, "ref", None)
        if isinstance(ref, str) and ref:
            refs.append(ref)
    return tuple(refs)


def _deterministic_rng(host_or_query: Any, controller: str, salt: str) -> random.Random:
    state = _resolve_state(host_or_query)
    config = getattr(state, "config", None)
    seed = getattr(config, "seed", 0) if config is not None else 0
    turn_seq = _current_turn_sequence(host_or_query)
    rev = getattr(state, "revision", 0)
    return random.Random(f"{seed}:{turn_seq}:{rev}:{controller}:{salt}")


def preview_discover_scan(
    host_or_query: Any,
    controller: str,
    discover_value: int = CAPAROCTI_DISCOVER_VALUE,
) -> tuple[str | None, tuple[str, ...]]:
    """Inspect top of ``controller``'s library without mutating state.

    Returns ``(hit_ref_or_none, other_scanned_refs_in_order)``.
    """
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is None:
        return None, ()
    cards = getattr(state, "cards", None) or {}
    library = list(player.zones.get("library", ()))
    # Library top is the last element in Quorune convention (check empty safely).
    missed: list[str] = []
    for oid in reversed(library):
        card = cards.get(oid)
        if card is None:
            continue
        ref = str(getattr(card, "ref", None) or oid)
        if not _is_land(host_or_query, card) and _card_mana_value(host_or_query, card) <= discover_value:
            return ref, tuple(missed)
        missed.append(ref)
    return None, tuple(missed)


def legal_hand_card_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in list(player.zones.get("hand", ())):
        card = cards.get(oid)
        if card is None:
            continue
        ref = getattr(card, "ref", None)
        if isinstance(ref, str) and ref:
            refs.append(ref)
    return tuple(refs)


def is_case_solved(host_or_query: Any, case_card: Any) -> bool:
    """Return True if ``case_card`` is currently marked solved (CR 719.3)."""
    if case_card is None:
        return False
    ann = getattr(case_card, "annotations", None)
    if isinstance(ann, Mapping) and bool(ann.get(CASE_CRIMSON_PULSE_SOLVED_ANNOTATION, False)):
        return True
    state = _resolve_state(host_or_query)
    controller = getattr(case_card, "controller", None)
    oid = getattr(case_card, "object_id", None)
    if controller and oid:
        player = (getattr(state, "players", None) or {}).get(controller)
        stats = getattr(player, "stats", None) if player is not None else None
        if isinstance(stats, Mapping):
            solved = stats.get(CASE_CRIMSON_PULSE_SOLVED_STATS_KEY)
            if isinstance(solved, (list, tuple, set, frozenset)) and oid in solved:
                return True
            if isinstance(solved, Mapping) and bool(solved.get(oid, False)):
                return True
    return False


def _move_card(sink: Any, oid: str, zone: str, *, controller: str | None = None, tapped: bool | None = None) -> None:
    move = getattr(sink, "move_card", None)
    if callable(move):
        kwargs: dict[str, Any] = {}
        if controller is not None:
            kwargs["controller"] = controller
        if tapped is not None:
            kwargs["tapped"] = tapped
        move(oid, zone, **kwargs)
        return
    state = _resolve_state(sink)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(oid)
    if card is None:
        raise SemanticNodeError(f"Card not found for zone move: {oid}")
    old_zone = card.zone
    old_owner = card.controller if old_zone == "battlefield" else card.owner
    old_player = state.players.get(old_owner)
    if old_player is not None and old_zone in old_player.zones and oid in old_player.zones[old_zone]:
        old_player.zones[old_zone].remove(oid)
    new_controller = controller if controller is not None else (card.controller if zone == "battlefield" else card.owner)
    dest_owner = new_controller if zone == "battlefield" else card.owner
    dest_player = state.players[dest_owner]
    dest_player.zones.setdefault(zone, []).append(oid)
    card.zone = zone
    if zone == "battlefield":
        card.controller = new_controller
    if tapped is not None:
        card.tapped = tapped


def _draw_cards(sink: Any, controller: str, count: int) -> list[str]:
    state = _resolve_state(sink)
    player = state.players.get(controller)
    if player is None or count <= 0:
        return []
    drawn: list[str] = []
    for _ in range(count):
        library = player.zones.get("library", [])
        if not library:
            break
        top_oid = library[-1]
        _move_card(sink, top_oid, "hand")
        drawn.append(top_oid)
    return drawn


def _emit_log(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _put_cards_on_bottom_random(sink: Any, controller: str, oids: list[str], salt: str) -> list[str]:
    if not oids:
        return []
    rng = _deterministic_rng(sink, controller, salt)
    ordered = list(oids)
    rng.shuffle(ordered)
    state = _resolve_state(sink)
    player = state.players[controller]
    cards = state.cards
    library = player.zones.setdefault("library", [])
    for oid in ordered:
        card = cards.get(oid)
        if card is None:
            continue
        old_zone = card.zone
        old_owner = card.controller if old_zone == "battlefield" else card.owner
        old_player = state.players.get(old_owner)
        if old_player is not None and old_zone in old_player.zones and oid in old_player.zones[old_zone]:
            old_player.zones[old_zone].remove(oid)
        card.zone = "library"
        card.controller = card.owner
        # Bottom of library is index 0.
        library.insert(0, oid)
    return ordered


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CaparoctiTapCostIntent:
    actor: str
    source_ref: str
    tap_refs: tuple[str, ...]
    turn_sequence: int = 0


@dataclass(frozen=True)
class CaparoctiDiscoverIntent:
    actor: str
    source_ref: str
    hit_ref: str | None
    missed_refs: tuple[str, ...]
    action: str  # "cast", "hand", or "none"
    discover_value: int = CAPAROCTI_DISCOVER_VALUE
    turn_sequence: int = 0


@dataclass(frozen=True)
class CaseCrimsonPulseEtbIntent:
    actor: str
    source_ref: str
    discard_ref: str | None
    draw_count: int = 2
    turn_sequence: int = 0


@dataclass(frozen=True)
class CaseCrimsonPulseSolveIntent:
    actor: str
    source_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True)
class CaseCrimsonPulseUpkeepIntent:
    actor: str
    source_ref: str
    draw_count: int = 2
    turn_sequence: int = 0


P2_B6_15_INTENT_TYPES: tuple[type[Any], ...] = (
    CaparoctiTapCostIntent,
    CaparoctiDiscoverIntent,
    CaseCrimsonPulseEtbIntent,
    CaseCrimsonPulseSolveIntent,
    CaseCrimsonPulseUpkeepIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_caparocti_tap_cost(sink: Any, intent: CaparoctiTapCostIntent) -> tuple[str, dict[str, Any]]:
    if len(intent.tap_refs) != 2 or len(set(intent.tap_refs)) != 2:
        raise SemanticNodeError("Caparocti Sunborn requires exactly two distinct untapped artifacts and/or creatures")
    tapped_oids: list[str] = []
    for ref in intent.tap_refs:
        card = _card_by_object_id_or_ref(sink, ref)
        if (
            card is None
            or card.zone != "battlefield"
            or card.controller != intent.actor
            or bool(getattr(card, "tapped", False))
            or not _is_artifact_or_creature(sink, card)
        ):
            raise SemanticNodeError(f"Illegal Caparocti Sunborn tap target: {ref}")
        tapped_oids.append(card.object_id)
    for oid in tapped_oids:
        sink.state.cards[oid].tapped = True
    details = {
        "source_ref": intent.source_ref,
        "tapped_refs": list(intent.tap_refs),
        "tapped_object_ids": tapped_oids,
        "discover_value": CAPAROCTI_DISCOVER_VALUE,
    }
    _emit_log(
        sink,
        intent.actor,
        CAPAROCTI_TAP_EVENT,
        f"{CAPAROCTI_NAME}: tapped two permanents to discover {CAPAROCTI_DISCOVER_VALUE}.",
        details,
    )
    return intent.actor, details


def _execute_caparocti_discover(sink: Any, intent: CaparoctiDiscoverIntent) -> tuple[str, dict[str, Any]]:
    exiled_oids: list[str] = []
    missed_oids: list[str] = []
    for ref in intent.missed_refs:
        card = _card_by_object_id_or_ref(sink, ref)
        if card is not None and card.zone == "library":
            _move_card(sink, card.object_id, "exile")
            exiled_oids.append(card.object_id)
            missed_oids.append(card.object_id)

    hit_oid: str | None = None
    resolution_action = "none"
    if intent.hit_ref:
        hit_card = _card_by_object_id_or_ref(sink, intent.hit_ref)
        if hit_card is not None and hit_card.zone in ("library", "exile"):
            if hit_card.zone == "library":
                _move_card(sink, hit_card.object_id, "exile")
                exiled_oids.append(hit_card.object_id)
            hit_oid = hit_card.object_id
            if intent.action == CAPAROCTI_OPTION_CAST:
                # Cast without paying mana cost: move to stack zone and log the free cast.
                _move_card(sink, hit_oid, "stack", controller=intent.actor)
                hit_card.annotations["cast_without_paying_mana_cost"] = True
                hit_card.annotations["discovered_from"] = intent.source_ref
                resolution_action = CAPAROCTI_OPTION_CAST
            else:
                _move_card(sink, hit_oid, "hand")
                resolution_action = CAPAROCTI_OPTION_HAND

    bottomed_oids = _put_cards_on_bottom_random(
        sink,
        intent.actor,
        missed_oids,
        salt=f"caparocti_discover:{intent.source_ref}",
    )
    details = {
        "source_ref": intent.source_ref,
        "discover_value": intent.discover_value,
        "hit_ref": intent.hit_ref,
        "hit_object_id": hit_oid,
        "action": resolution_action,
        "exiled_object_ids": exiled_oids,
        "bottomed_object_ids": bottomed_oids,
    }
    _emit_log(
        sink,
        intent.actor,
        CAPAROCTI_DISCOVER_EVENT,
        f"{CAPAROCTI_NAME}: discover {intent.discover_value} resolved ({resolution_action}).",
        details,
    )
    return intent.actor, details


def _execute_case_crimson_pulse_etb(sink: Any, intent: CaseCrimsonPulseEtbIntent) -> tuple[str, dict[str, Any]]:
    discarded_oid: str | None = None
    if intent.discard_ref:
        card = _card_by_object_id_or_ref(sink, intent.discard_ref)
        if card is not None and card.zone == "hand" and card.owner == intent.actor:
            _move_card(sink, card.object_id, "graveyard")
            discarded_oid = card.object_id
    drawn_oids = _draw_cards(sink, intent.actor, intent.draw_count)
    details = {
        "source_ref": intent.source_ref,
        "discarded_object_id": discarded_oid,
        "drawn_object_ids": drawn_oids,
        "draw_count": len(drawn_oids),
    }
    _emit_log(
        sink,
        intent.actor,
        CASE_CRIMSON_PULSE_ETB_EVENT,
        f"{CASE_CRIMSON_PULSE_NAME}: discarded {1 if discarded_oid else 0}, drew {len(drawn_oids)}.",
        details,
    )
    return intent.actor, details


def _execute_case_crimson_pulse_solve(sink: Any, intent: CaseCrimsonPulseSolveIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    case_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    if case_card is None or case_card.zone != "battlefield" or case_card.controller != intent.actor:
        return intent.actor, {"source_ref": intent.source_ref, "solved": False, "reason": "not_on_battlefield"}
    if is_case_solved(sink, case_card):
        return intent.actor, {"source_ref": intent.source_ref, "solved": True, "already_solved": True}
    player = state.players.get(intent.actor)
    hand = list(player.zones.get("hand", ())) if player is not None else []
    if hand:
        return intent.actor, {"source_ref": intent.source_ref, "solved": False, "reason": "hand_not_empty"}

    case_card.annotations[CASE_CRIMSON_PULSE_SOLVED_ANNOTATION] = True
    if player is not None:
        if not isinstance(player.stats, dict):
            player.stats = dict(player.stats) if isinstance(player.stats, Mapping) else {}
        solved_map = dict(player.stats.get(CASE_CRIMSON_PULSE_SOLVED_STATS_KEY) or {})
        solved_map[case_card.object_id] = True
        player.stats[CASE_CRIMSON_PULSE_SOLVED_STATS_KEY] = solved_map
    details = {
        "source_ref": intent.source_ref,
        "source_object_id": case_card.object_id,
        "solved": True,
        "already_solved": False,
    }
    _emit_log(
        sink,
        intent.actor,
        CASE_CRIMSON_PULSE_SOLVED_EVENT,
        f"{CASE_CRIMSON_PULSE_NAME} is now solved.",
        details,
    )
    return intent.actor, details


def _execute_case_crimson_pulse_upkeep(sink: Any, intent: CaseCrimsonPulseUpkeepIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    case_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    if case_card is None or case_card.zone != "battlefield" or not is_case_solved(sink, case_card):
        return intent.actor, {"source_ref": intent.source_ref, "resolved": False, "reason": "not_solved"}
    player = state.players.get(intent.actor)
    discarded_oids: list[str] = []
    if player is not None:
        for oid in list(player.zones.get("hand", ())):
            _move_card(sink, oid, "graveyard")
            discarded_oids.append(oid)
    drawn_oids = _draw_cards(sink, intent.actor, intent.draw_count)
    details = {
        "source_ref": intent.source_ref,
        "discarded_object_ids": discarded_oids,
        "drawn_object_ids": drawn_oids,
        "draw_count": len(drawn_oids),
        "resolved": True,
    }
    _emit_log(
        sink,
        intent.actor,
        CASE_CRIMSON_PULSE_UPKEEP_EVENT,
        f"{CASE_CRIMSON_PULSE_NAME} (Solved): discarded {len(discarded_oids)}, drew {len(drawn_oids)}.",
        details,
    )
    return intent.actor, details


def execute_p2_b6_15_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CaparoctiTapCostIntent):
        return _execute_caparocti_tap_cost(sink, intent)
    if isinstance(intent, CaparoctiDiscoverIntent):
        return _execute_caparocti_discover(sink, intent)
    if isinstance(intent, CaseCrimsonPulseEtbIntent):
        return _execute_case_crimson_pulse_etb(sink, intent)
    if isinstance(intent, CaseCrimsonPulseSolveIntent):
        return _execute_case_crimson_pulse_solve(sink, intent)
    if isinstance(intent, CaseCrimsonPulseUpkeepIntent):
        return _execute_case_crimson_pulse_upkeep(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b6_15 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b6_15_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_15_OPS:
        return None
    controller = str(raw_effect.get("controller") or raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", "")
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    bound["turn_sequence"] = _current_turn_sequence(host)
    return bound
