"""Semantic runtime handlers for Avalanche Tusker (attack trigger forcing
target creature defending player controls to block it this combat if able)
and Bring Low (deals 3 damage to target creature, or 5 damage instead if that
creature has a +1/+1 counter on it as it resolves).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

AVALANCHE_TUSKER_NAME = "Avalanche Tusker"
AVALANCHE_TUSKER_ORACLE_ID = "ccad8b03-5ff1-4895-94e0-0c96883cb875"
AVALANCHE_TUSKER_TEMPLATE_ID = "avalanche-tusker-force-block-self-v1"
AVALANCHE_TUSKER_OP = "avalanche_tusker_force_block_self"
AVALANCHE_TUSKER_HANDLER_ID = "choice.forced_block_lure.avalanche_tusker.v1"
AVALANCHE_TUSKER_CAPABILITY = (
    "trigger.attack_target_defending_creature_must_block_self"
)
AVALANCHE_TUSKER_EVENT = "forced_block_lure.avalanche_tusker.resolved"
AVALANCHE_TUSKER_STATS_KEY = "avalanche_tusker_records"
AVALANCHE_TUSKER_REQUIREMENTS_KEY = "forced_block_requirements"

BRING_LOW_NAME = "Bring Low"
BRING_LOW_ORACLE_ID = "cfe4d707-41b3-4897-b13a-dcae8f1f3350"
BRING_LOW_TEMPLATE_ID = "bring-low-counter-scaled-damage-v1"
BRING_LOW_OP = "bring_low_counter_scaled_damage"
BRING_LOW_HANDLER_ID = "choice.counter_scaled_burn.bring_low.v1"
BRING_LOW_CAPABILITY = "spell.damage_three_or_five_if_plus_one_counter"
BRING_LOW_EVENT = "counter_scaled_burn.bring_low.resolved"
BRING_LOW_STATS_KEY = "bring_low_records"
BRING_LOW_BASE_DAMAGE = 3
BRING_LOW_COUNTER_DAMAGE = 5
PLUS_ONE_COUNTER_KEY = "+1/+1"

FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_OPS: frozenset[str] = frozenset(
    {
        AVALANCHE_TUSKER_OP,
        BRING_LOW_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AvalancheTuskerIntent:
    """Intent for Avalanche Tusker's attack trigger: target creature defending
    player controls blocks it this combat if able (CR 509.1b-d, Rulings
    2014-09-20).
    """

    controller: str
    source_ref: str
    defending_player: str = ""
    target_creature_ref: str = ""
    had_target: bool = True
    target_illegal: bool = False
    turn_sequence: int | None = None
    combat_id: str = ""


@dataclass(frozen=True)
class BringLowIntent:
    """Intent for Bring Low: deals 3 damage to target creature, or 5 damage
    instead if that creature has at least one +1/+1 counter on it as Bring Low
    resolves (CR 120.3, CR 122.1a, CR 608.2b, CR 608.2h).
    """

    controller: str
    source_ref: str
    target_creature_ref: str = ""
    had_target: bool = True
    target_illegal: bool = False


FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_INTENT_TYPES: tuple[type[Any], ...] = (
    AvalancheTuskerIntent,
    BringLowIntent,
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    if isinstance(cards, (list, tuple)):
        return list(cards)
    return []


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    if card is None:
        return frozenset(), frozenset(), frozenset()
    type_line = _card_type_line(host_or_query, card)
    if not type_line:
        rec = _card_record_for(host_or_query, card)
        type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(t).casefold() for t in types),
            frozenset(str(s).casefold() for s in subtypes),
            frozenset(str(s).casefold() for s in supertypes),
        )
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        types = frozenset(str(t).casefold() for t in (ann.get("types") or ()) if t)
        subtypes = frozenset(str(s).casefold() for s in (ann.get("subtypes") or ()) if s)
        supertypes = frozenset(str(s).casefold() for s in (ann.get("supertypes") or ()) if s)
        return types, subtypes, supertypes
    return frozenset(), frozenset(), frozenset()


def _card_keywords(host_or_query: Any, card: Any) -> frozenset[str]:
    found: set[str] = set()
    if card is None:
        return frozenset()
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        for kw in getattr(rec, "keywords", ()) or ():
            if kw:
                found.add(str(kw).strip().casefold())
    for kw in getattr(card, "temporary_keywords", ()) or ():
        if kw:
            found.add(str(kw).strip().casefold())
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for kw in ann.get("keywords") or ():
            if kw:
                found.add(str(kw).strip().casefold())
    return frozenset(found)


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    if card is None:
        return frozenset()
    found: set[str] = set()
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        for col in getattr(rec, "colors", ()) or ():
            if col:
                found.add(str(col).strip().casefold())
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for col in ann.get("colors") or ():
            if col:
                found.add(str(col).strip().casefold())
    return frozenset(found)


def _card_annotations(card: Any) -> Mapping[str, Any]:
    ann = getattr(card, "annotations", None)
    return ann if isinstance(ann, Mapping) else {}


def _current_turn_sequence(host_or_query: Any, fallback: int | None = None) -> int:
    if isinstance(fallback, int) and not isinstance(fallback, bool):
        return fallback
    state = _resolve_state(host_or_query)
    if state is None:
        return 0
    for attr in ("turn_sequence", "turn_number"):
        value = getattr(state, attr, None)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return 0


def _current_combat_id(host_or_query: Any, fallback: str = "") -> str:
    if fallback:
        return str(fallback)
    state = _resolve_state(host_or_query)
    if state is None:
        return "combat-0"
    turn_seq = _current_turn_sequence(host_or_query)
    phase = str(getattr(state, "phase", "") or "combat")
    combat_index = getattr(state, "combat_index", None)
    if isinstance(combat_index, int) and not isinstance(combat_index, bool):
        return f"t{turn_seq}-c{combat_index}"
    return f"t{turn_seq}-{phase}"


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    if str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types


def _active_seat_order(host_or_query: Any) -> tuple[str, ...]:
    active = getattr(host_or_query, "active_seats", None)
    if active:
        return tuple(str(seat) for seat in active if seat)
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    players = getattr(state, "players", {}) or {}
    order = getattr(state, "turn_order", ()) or tuple(players.keys())
    seats: list[str] = []
    for seat in order:
        player = players.get(seat)
        if player is None:
            continue
        if bool(getattr(player, "eliminated", False)) or bool(
            getattr(player, "has_lost", False)
        ):
            continue
        seats.append(str(seat))
    return tuple(seats)


def legal_opponent_seats(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return active seats other than ``controller`` in turn order."""
    return tuple(
        seat for seat in _active_seat_order(host_or_query) if seat and seat != controller
    )


def _has_protection_from(
    host_or_query: Any,
    target_card: Any,
    *,
    source_colors: frozenset[str] = frozenset(),
    source_types: frozenset[str] = frozenset(),
) -> bool:
    ann = _card_annotations(target_card)
    prot_raw = ann.get("protection_from") or ()
    prot_values = {str(v).strip().casefold() for v in prot_raw if v}
    if not prot_values:
        return False
    if "everything" in prot_values:
        return True
    color_aliases = {
        "w": "white",
        "u": "blue",
        "b": "black",
        "r": "red",
        "g": "green",
    }
    normalized_colors = {color_aliases.get(c, c) for c in source_colors}
    if normalized_colors & prot_values:
        return True
    if source_types & prot_values:
        return True
    for pt in source_types:
        if f"{pt}s" in prot_values:
            return True
    return False


def _is_targetable_by(
    host_or_query: Any,
    card: Any,
    *,
    actor: str,
    source_colors: frozenset[str] = frozenset(),
    source_types: frozenset[str] = frozenset(),
) -> bool:
    if not is_creature_on_battlefield(host_or_query, card):
        return False
    keywords = _card_keywords(host_or_query, card)
    if "shroud" in keywords:
        return False
    controller = _card_controller(card)
    if "hexproof" in keywords and controller != actor:
        return False
    if _has_protection_from(
        host_or_query,
        card,
        source_colors=source_colors,
        source_types=source_types,
    ):
        return False
    return True


# ---------------------------------------------------------------------------
# Avalanche Tusker helpers
# ---------------------------------------------------------------------------


def is_legal_avalanche_tusker_target(
    host_or_query: Any,
    *,
    controller: str,
    defending_player: str,
    target_ref: str,
    source_ref: str = "",
) -> bool:
    """Return True iff ``target_ref`` is a legal target creature controlled by
    ``defending_player`` for Avalanche Tusker's attack trigger (CR 115.1d).
    """
    if not defending_player or not target_ref or defending_player == controller:
        return False
    card = _card_by_ref(host_or_query, target_ref)
    if card is None:
        return False
    if _card_controller(card) != defending_player:
        return False
    source_card = _card_by_ref(host_or_query, source_ref) if source_ref else None
    source_colors = (
        _card_colors(host_or_query, source_card)
        if source_card is not None
        else frozenset({"green", "blue", "red"})
    )
    source_types = (
        _card_type_parts(host_or_query, source_card)[0]
        if source_card is not None
        else frozenset({"creature"})
    )
    return _is_targetable_by(
        host_or_query,
        card,
        actor=controller,
        source_colors=source_colors,
        source_types=source_types,
    )


def legal_avalanche_tusker_targets(
    host_or_query: Any,
    *,
    controller: str,
    defending_player: str,
    source_ref: str = "",
) -> tuple[str, ...]:
    """Return sorted refs of legal creatures ``defending_player`` controls."""
    if not defending_player or defending_player == controller:
        return ()
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if is_legal_avalanche_tusker_target(
            host_or_query,
            controller=controller,
            defending_player=defending_player,
            target_ref=ref,
            source_ref=source_ref,
        ):
            refs.append(ref)
    return tuple(sorted(refs))


def _ensure_requirements_list(host_or_query: Any) -> list[dict[str, Any]]:
    return _ensure_stats_list(host_or_query, AVALANCHE_TUSKER_REQUIREMENTS_KEY)


def forced_block_requirements_for_combat(
    host_or_query: Any,
    *,
    turn_sequence: int | None = None,
    combat_id: str = "",
) -> tuple[dict[str, Any], ...]:
    """Return recorded Avalanche Tusker forced-block requirements matching the
    specified turn sequence / combat id (or all if unspecified).
    """
    reqs = _ensure_requirements_list(host_or_query)
    matched: list[dict[str, Any]] = []
    for entry in reqs:
        if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
            continue
        if combat_id and str(entry.get("combat_id") or "") != combat_id:
            continue
        matched.append(dict(entry))
    return tuple(matched)


def _blocker_can_block_attacker(
    host_or_query: Any,
    attacker: Any,
    blocker: Any,
) -> tuple[bool, str]:
    """Check CR 509.1b / 509.1d and Avalanche Tusker rulings (2014-09-20).

    Returns ``(can_block, reason)``.
    """
    if blocker is None or not is_creature_on_battlefield(host_or_query, blocker):
        return False, "blocker_not_on_battlefield"
    if attacker is None or not is_creature_on_battlefield(host_or_query, attacker):
        return False, "attacker_not_on_battlefield"

    # Ruling 2014-09-20 (1): tapped creature cannot block.
    if bool(getattr(blocker, "tapped", False)):
        return False, "blocker_tapped"

    b_ann = _card_annotations(blocker)
    a_ann = _card_annotations(attacker)
    b_kw = _card_keywords(host_or_query, blocker)
    a_kw = _card_keywords(host_or_query, attacker)
    attacker_ref = str(getattr(attacker, "ref", "") or "")

    # Ruling 2014-09-20 (1): "can't block" restriction.
    if bool(b_ann.get("cant_block", False)) or "can't block" in b_kw:
        return False, "blocker_cant_block"

    # Ruling 2014-09-20 (1): optional cost associated with blocking.
    if b_ann.get("block_cost") and not bool(b_ann.get("block_cost_paid", False)):
        return False, "block_cost_unpaid"

    # Ruling 2014-09-20 (2): attacker-specific evasion / can't block this attacker.
    cant_block_attackers = {
        str(r) for r in (b_ann.get("cant_block_attacker_refs") or ()) if r
    }
    if attacker_ref and attacker_ref in cant_block_attackers:
        return False, "cannot_block_this_attacker"

    blocker_ref = str(getattr(blocker, "ref", "") or "")
    cant_be_blocked_by = {
        str(r) for r in (a_ann.get("cant_be_blocked_by_refs") or ()) if r
    }
    if blocker_ref and blocker_ref in cant_be_blocked_by:
        return False, "attacker_evades_blocker"

    if bool(a_ann.get("unblockable", False)):
        return False, "attacker_unblockable"

    if "flying" in a_kw and not ("flying" in b_kw or "reach" in b_kw):
        return False, "attacker_has_flying"

    if "shadow" in a_kw and "shadow" not in b_kw:
        return False, "attacker_has_shadow"

    if "horsemanship" in a_kw and "horsemanship" not in b_kw:
        return False, "attacker_has_horsemanship"

    if "fear" in a_kw:
        b_colors = _card_colors(host_or_query, blocker)
        b_types, _, _ = _card_type_parts(host_or_query, blocker)
        if "black" not in b_colors and "artifact" not in b_types:
            return False, "attacker_has_fear"

    return True, "able_to_block"


def evaluate_forced_block_declaration(
    host_or_query: Any,
    *,
    attacker_ref: str,
    blocker_ref: str,
    defending_player: str,
    declared_blockers_map: Mapping[str, Sequence[str]] | None = None,
    turn_sequence: int | None = None,
    combat_id: str = "",
) -> dict[str, Any]:
    """Evaluate a forced-block requirement during declare blockers (CR 509.1c).

    Implements both Scryfall rulings (2014-09-20):
    1. If the target creature is tapped, affected by a "can't block" effect, or
       has an unpaid optional blocking cost, it is not forced to block.
    2. If the target creature can't block Avalanche Tusker (e.g. evasion or
       attacker-specific restriction), it is free to block another attacker or
       block no creatures at all.
    """
    attacker = _card_by_ref(host_or_query, attacker_ref)
    blocker = _card_by_ref(host_or_query, blocker_ref)

    if blocker is None or _card_controller(blocker) != defending_player:
        return {
            "attacker_ref": attacker_ref,
            "blocker_ref": blocker_ref,
            "defending_player": defending_player,
            "requirement_active": False,
            "able_to_block": False,
            "must_block": False,
            "satisfied": True,
            "reason": "blocker_not_controlled_by_defending_player",
        }

    reqs = forced_block_requirements_for_combat(
        host_or_query,
        turn_sequence=turn_sequence,
        combat_id=combat_id,
    )
    requirement_active = any(
        entry.get("attacker_ref") == attacker_ref
        and entry.get("blocker_ref") == blocker_ref
        and entry.get("defending_player") == defending_player
        for entry in reqs
    )
    if not requirement_active:
        return {
            "attacker_ref": attacker_ref,
            "blocker_ref": blocker_ref,
            "defending_player": defending_player,
            "requirement_active": False,
            "able_to_block": False,
            "must_block": False,
            "satisfied": True,
            "reason": "no_active_requirement",
        }

    able, reason = _blocker_can_block_attacker(host_or_query, attacker, blocker)
    must_block = able
    satisfied = True
    if declared_blockers_map is not None and must_block:
        assigned = tuple(str(r) for r in (declared_blockers_map.get(blocker_ref) or ()))
        satisfied = attacker_ref in assigned
        if not satisfied:
            reason = "forced_block_violated"
    return {
        "attacker_ref": attacker_ref,
        "blocker_ref": blocker_ref,
        "defending_player": defending_player,
        "requirement_active": True,
        "able_to_block": able,
        "must_block": must_block,
        "satisfied": satisfied,
        "reason": reason,
    }


def _execute_avalanche_tusker(
    host: Any,
    intent: AvalancheTuskerIntent,
) -> dict[str, Any]:
    turn_seq = _current_turn_sequence(host, intent.turn_sequence)
    combat_id = _current_combat_id(host, intent.combat_id)
    records = _ensure_stats_list(host, AVALANCHE_TUSKER_STATS_KEY)

    if not intent.had_target or intent.target_illegal or not intent.target_creature_ref:
        record = {
            "op": AVALANCHE_TUSKER_OP,
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "defending_player": intent.defending_player,
            "target_creature_ref": intent.target_creature_ref,
            "resolved": False,
            "requirement_applied": False,
            "reason": "target_illegal",
            "turn_sequence": turn_seq,
            "combat_id": combat_id,
        }
        records.append(record)
        _log_event(
            host,
            intent.controller,
            AVALANCHE_TUSKER_EVENT,
            f"{AVALANCHE_TUSKER_NAME} trigger fizzled (illegal target).",
            record,
        )
        return record

    if not is_legal_avalanche_tusker_target(
        host,
        controller=intent.controller,
        defending_player=intent.defending_player,
        target_ref=intent.target_creature_ref,
        source_ref=intent.source_ref,
    ):
        record = {
            "op": AVALANCHE_TUSKER_OP,
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "defending_player": intent.defending_player,
            "target_creature_ref": intent.target_creature_ref,
            "resolved": False,
            "requirement_applied": False,
            "reason": "target_no_longer_legal",
            "turn_sequence": turn_seq,
            "combat_id": combat_id,
        }
        records.append(record)
        _log_event(
            host,
            intent.controller,
            AVALANCHE_TUSKER_EVENT,
            f"{AVALANCHE_TUSKER_NAME} trigger fizzled (target no longer legal).",
            record,
        )
        return record

    attacker = _card_by_ref(host, intent.source_ref)
    if attacker is None or not is_creature_on_battlefield(host, attacker):
        record = {
            "op": AVALANCHE_TUSKER_OP,
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "defending_player": intent.defending_player,
            "target_creature_ref": intent.target_creature_ref,
            "resolved": True,
            "requirement_applied": False,
            "reason": "attacker_not_in_combat",
            "turn_sequence": turn_seq,
            "combat_id": combat_id,
        }
        records.append(record)
        _log_event(
            host,
            intent.controller,
            AVALANCHE_TUSKER_EVENT,
            f"{AVALANCHE_TUSKER_NAME} resolved but attacker is no longer on the battlefield.",
            record,
        )
        return record

    requirement = {
        "source_ref": intent.source_ref,
        "attacker_ref": intent.source_ref,
        "blocker_ref": intent.target_creature_ref,
        "controller": intent.controller,
        "defending_player": intent.defending_player,
        "turn_sequence": turn_seq,
        "combat_id": combat_id,
    }
    _ensure_requirements_list(host).append(requirement)

    record = {
        "op": AVALANCHE_TUSKER_OP,
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "defending_player": intent.defending_player,
        "target_creature_ref": intent.target_creature_ref,
        "resolved": True,
        "requirement_applied": True,
        "reason": "forced_block_requirement_created",
        "turn_sequence": turn_seq,
        "combat_id": combat_id,
    }
    records.append(record)
    _log_event(
        host,
        intent.controller,
        AVALANCHE_TUSKER_EVENT,
        (
            f"{AVALANCHE_TUSKER_NAME} requires {intent.target_creature_ref} "
            f"to block {intent.source_ref} this combat if able."
        ),
        record,
    )
    return record


# ---------------------------------------------------------------------------
# Bring Low helpers
# ---------------------------------------------------------------------------


def plus_one_counter_count(card: Any) -> int:
    """Return the number of +1/+1 counters on ``card`` (0 if none)."""
    if card is None:
        return 0
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return 0
    raw = counters.get(PLUS_ONE_COUNTER_KEY, 0)
    if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
        return raw
    return 0


def bring_low_damage_for(card: Any) -> int:
    """Return 5 if ``card`` has at least one +1/+1 counter on it, else 3."""
    if plus_one_counter_count(card) >= 1:
        return BRING_LOW_COUNTER_DAMAGE
    return BRING_LOW_BASE_DAMAGE


def is_legal_bring_low_target(
    host_or_query: Any,
    *,
    controller: str,
    target_ref: str,
) -> bool:
    """Return True iff ``target_ref`` is a legal target creature for Bring Low
    (a red instant spell; CR 115.1a).
    """
    if not target_ref:
        return False
    card = _card_by_ref(host_or_query, target_ref)
    if card is None:
        return False
    return _is_targetable_by(
        host_or_query,
        card,
        actor=controller,
        source_colors=frozenset({"red"}),
        source_types=frozenset({"instant"}),
    )


def legal_bring_low_targets(
    host_or_query: Any,
    *,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of all legal target creatures for Bring Low."""
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if is_legal_bring_low_target(
            host_or_query,
            controller=controller,
            target_ref=ref,
        ):
            refs.append(ref)
    return tuple(sorted(refs))


def _execute_bring_low(
    host: Any,
    intent: BringLowIntent,
) -> dict[str, Any]:
    records = _ensure_stats_list(host, BRING_LOW_STATS_KEY)

    if not intent.had_target or intent.target_illegal or not intent.target_creature_ref:
        record = {
            "op": BRING_LOW_OP,
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_creature_ref": intent.target_creature_ref,
            "resolved": False,
            "damage_dealt": 0,
            "plus_one_counters": 0,
            "had_plus_one_counter": False,
            "reason": "target_illegal",
        }
        records.append(record)
        _log_event(
            host,
            intent.controller,
            BRING_LOW_EVENT,
            f"{BRING_LOW_NAME} fizzled (illegal target).",
            record,
        )
        return record

    if not is_legal_bring_low_target(
        host,
        controller=intent.controller,
        target_ref=intent.target_creature_ref,
    ):
        record = {
            "op": BRING_LOW_OP,
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_creature_ref": intent.target_creature_ref,
            "resolved": False,
            "damage_dealt": 0,
            "plus_one_counters": 0,
            "had_plus_one_counter": False,
            "reason": "target_no_longer_legal",
        }
        records.append(record)
        _log_event(
            host,
            intent.controller,
            BRING_LOW_EVENT,
            f"{BRING_LOW_NAME} fizzled (target no longer legal).",
            record,
        )
        return record

    target = _card_by_ref(host, intent.target_creature_ref)
    counters = plus_one_counter_count(target)
    damage = bring_low_damage_for(target)
    previous_damage = int(getattr(target, "marked_damage", 0) or 0)
    target.marked_damage = previous_damage + damage

    record = {
        "op": BRING_LOW_OP,
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_creature_ref": intent.target_creature_ref,
        "resolved": True,
        "damage_dealt": damage,
        "marked_damage_after": target.marked_damage,
        "plus_one_counters": counters,
        "had_plus_one_counter": counters >= 1,
        "reason": "counter_scaled_damage" if counters >= 1 else "base_damage",
    }
    records.append(record)
    _log_event(
        host,
        intent.controller,
        BRING_LOW_EVENT,
        f"{BRING_LOW_NAME} dealt {damage} damage to {intent.target_creature_ref}.",
        record,
    )
    return record


# ---------------------------------------------------------------------------
# Dispatcher & effect binding
# ---------------------------------------------------------------------------


def execute_forced_block_lure_and_counter_scaled_burn_intent(
    host: Any,
    intent: Any,
) -> dict[str, Any]:
    if isinstance(intent, AvalancheTuskerIntent):
        return _execute_avalanche_tusker(host, intent)
    if isinstance(intent, BringLowIntent):
        return _execute_bring_low(host, intent)
    raise SemanticNodeError(
        f"Unsupported forced_block_lure_and_counter_scaled_burn intent: {type(intent).__name__}"
    )


def bind_forced_block_lure_and_counter_scaled_burn_effect(
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    op = str(raw_effect.get("op") or "")
    if op not in FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_OPS:
        raise SemanticNodeError(
            f"Unsupported forced_block_lure_and_counter_scaled_burn op: {op!r}"
        )
    controller = str(
        raw_effect.get("controller") or getattr(item, "controller", "") or ""
    )
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")

    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    item_targets = getattr(item, "targets", None) or ()

    if op == AVALANCHE_TUSKER_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "defending_player",
                "target_creature_ref",
                "had_target",
                "target_illegal",
                "turn_sequence",
                "combat_id",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_creature_ref" not in bound and item_targets:
            bound["target_creature_ref"] = str(item_targets[0])
    elif op == BRING_LOW_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "target_creature_ref",
                "had_target",
                "target_illegal",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_creature_ref" not in bound and item_targets:
            bound["target_creature_ref"] = str(item_targets[0])

    return bound


__all__: Sequence[str] = (
    "AVALANCHE_TUSKER_CAPABILITY",
    "AVALANCHE_TUSKER_EVENT",
    "AVALANCHE_TUSKER_HANDLER_ID",
    "AVALANCHE_TUSKER_NAME",
    "AVALANCHE_TUSKER_OP",
    "AVALANCHE_TUSKER_ORACLE_ID",
    "AVALANCHE_TUSKER_REQUIREMENTS_KEY",
    "AVALANCHE_TUSKER_STATS_KEY",
    "AVALANCHE_TUSKER_TEMPLATE_ID",
    "BRING_LOW_BASE_DAMAGE",
    "BRING_LOW_CAPABILITY",
    "BRING_LOW_COUNTER_DAMAGE",
    "BRING_LOW_EVENT",
    "BRING_LOW_HANDLER_ID",
    "BRING_LOW_NAME",
    "BRING_LOW_OP",
    "BRING_LOW_ORACLE_ID",
    "BRING_LOW_STATS_KEY",
    "BRING_LOW_TEMPLATE_ID",
    "AvalancheTuskerIntent",
    "BringLowIntent",
    "FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_INTENT_TYPES",
    "FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_OPS",
    "PLUS_ONE_COUNTER_KEY",
    "bind_forced_block_lure_and_counter_scaled_burn_effect",
    "bring_low_damage_for",
    "evaluate_forced_block_declaration",
    "execute_forced_block_lure_and_counter_scaled_burn_intent",
    "forced_block_requirements_for_combat",
    "is_creature_on_battlefield",
    "is_legal_avalanche_tusker_target",
    "is_legal_bring_low_target",
    "legal_avalanche_tusker_targets",
    "legal_bring_low_targets",
    "legal_opponent_seats",
    "plus_one_counter_count",
)
