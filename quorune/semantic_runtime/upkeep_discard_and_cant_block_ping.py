"""Semantic runtime handlers for simultaneous upkeep discard with shared-card-type
life loss (Creeping Dread) and up-to-two-target damage plus cant-block (Sparkmage's
Gambit).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)
from .semantic_runtime_helpers_03 import (
    shared_log_event_1bf4bccd as _log_event,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CREEPING_DREAD_NAME = "Creeping Dread"
CREEPING_DREAD_ORACLE_ID = "3bb16720-18dc-44b7-adb0-c9b7adda9ebe"
CREEPING_DREAD_TEMPLATE_ID = "creeping-dread-upkeep-discard-match-life-loss-v1"
CREEPING_DREAD_OP = "creeping_dread_upkeep_discard_match_life_loss"
CREEPING_DREAD_HANDLER_ID = "choice.upkeep_discard.creeping_dread.v1"
CREEPING_DREAD_CAPABILITY = (
    "trigger.upkeep.each_player_discards_shared_type_life_loss"
)
CREEPING_DREAD_EVENT = "upkeep_discard.creeping_dread.resolved"
CREEPING_DREAD_STATS_KEY = "creeping_dread_records"
CREEPING_DREAD_LIFE_LOSS = 3

SPARKMAGES_GAMBIT_NAME = "Sparkmage's Gambit"
SPARKMAGES_GAMBIT_ORACLE_ID = "c8df3d1f-130e-4391-9bec-3f2d345a13fb"
SPARKMAGES_GAMBIT_TEMPLATE_ID = "sparkmages-gambit-damage-cant-block-v1"
SPARKMAGES_GAMBIT_OP = "sparkmages_gambit_damage_cant_block"
SPARKMAGES_GAMBIT_HANDLER_ID = "choice.cant_block_ping.sparkmages_gambit.v1"
SPARKMAGES_GAMBIT_CAPABILITY = (
    "spell.damage_and_cant_block.up_to_two_target_creatures"
)
SPARKMAGES_GAMBIT_EVENT = "cant_block_ping.sparkmages_gambit.resolved"
SPARKMAGES_GAMBIT_STATS_KEY = "sparkmages_gambit_records"
SPARKMAGES_GAMBIT_CANT_BLOCK_KEY = "sparkmages_gambit_cant_block_this_turn"
SPARKMAGES_GAMBIT_DAMAGE = 1
SPARKMAGES_GAMBIT_MAX_TARGETS = 2

UPKEEP_DISCARD_AND_CANT_BLOCK_PING_OPS: frozenset[str] = frozenset(
    {
        CREEPING_DREAD_OP,
        SPARKMAGES_GAMBIT_OP,
    }
)

_MTG_CARD_TYPES: frozenset[str] = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "kindred",
        "tribal",
        "land",
        "planeswalker",
        "sorcery",
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CreepingDreadDiscardIntent:
    """Intent for Creeping Dread's upkeep trigger: each player discards a card
    simultaneously, then each opponent who discarded a card sharing at least one
    card type with the controller's discarded card loses 3 life.
    """

    controller: str
    source_ref: str
    discard_by_player: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class SparkmagesGambitIntent:
    """Intent for Sparkmage's Gambit: deal 1 damage to each of up to two distinct
    target creatures; those legal target creatures can't block this turn even if
    the damage is prevented or redirected.
    """

    controller: str
    source_ref: str
    target_refs: tuple[str, ...] = ()
    had_targets: bool = False
    damage_prevented_refs: tuple[str, ...] = ()
    turn_sequence: int | None = None


UPKEEP_DISCARD_AND_CANT_BLOCK_PING_INTENT_TYPES: tuple[type[Any], ...] = (
    CreepingDreadDiscardIntent,
    SparkmagesGambitIntent,
)


# ---------------------------------------------------------------------------
# Shared classification & turn helpers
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


def _card_types_normalized(host_or_query: Any, card: Any) -> frozenset[str]:
    """Return casefolded MTG card types for ``card`` (excluding supertypes and
    subtypes). Uses ``type_parts(type_line)`` -> 3-tuple ``(types, subtypes, supertypes)``.
    """
    if card is None:
        return frozenset()
    type_line = _card_type_line(host_or_query, card)
    if not type_line:
        rec = _card_record_for(host_or_query, card)
        type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            type_line = str(ann.get("type_line") or "")
    raw_types: list[str] = []
    if type_line:
        types, _subtypes, _supertypes = type_parts(type_line)
        raw_types.extend(str(t).casefold() for t in types)
    else:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            for t in ann.get("types") or ():
                raw_types.append(str(t).casefold())
    out: set[str] = set()
    for t in raw_types:
        if t not in _MTG_CARD_TYPES:
            continue
        out.add("kindred" if t == "tribal" else t)
    return frozenset(out)


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    return "creature" in _card_types_normalized(host_or_query, card)


def legal_creature_refs_on_battlefield(host_or_query: Any) -> tuple[str, ...]:
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if is_creature_on_battlefield(host_or_query, card):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def hand_refs_for(host_or_query: Any, player: str) -> tuple[str, ...]:
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if str(getattr(card, "zone", "") or "") == "hand" and _card_owner(card) == player:
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def ordered_players_from_controller(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return active seats in APNAP turn order starting with ``controller``."""
    state = _resolve_state(host_or_query)
    if state is None:
        return (controller,) if controller else ()
    raw_order = tuple(str(s) for s in (getattr(state, "turn_order", None) or ()) if str(s))
    players = getattr(state, "players", None) or {}
    if not raw_order:
        raw_order = tuple(str(s) for s in players.keys() if str(s))
    if controller and controller in raw_order:
        idx = raw_order.index(controller)
        ordered = raw_order[idx:] + raw_order[:idx]
    elif controller:
        ordered = (controller,) + raw_order
    else:
        ordered = raw_order
    active_seats = getattr(host_or_query, "active_seats", None)
    if active_seats is not None:
        active_set = {str(s) for s in active_seats}
        ordered = tuple(s for s in ordered if s in active_set)
    else:
        filtered: list[str] = []
        for seat in ordered:
            pstate = players.get(seat)
            if pstate is not None and bool(getattr(pstate, "eliminated", False)):
                continue
            filtered.append(seat)
        ordered = tuple(filtered)
    return ordered


def _current_turn_sequence(host_or_query: Any, explicit: int | None = None) -> int:
    if explicit is not None:
        return int(explicit)
    state = _resolve_state(host_or_query)
    if state is None:
        return 1
    for attr in ("turn_sequence", "turn_number", "turn"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            return val
    return 1


def _move_card_to_graveyard(state: Any, card: Any) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if oid:
        _remove_from_all_zones(state, oid)
    card.zone = "graveyard"
    owner = _card_owner(card)
    pstate = (getattr(state, "players", None) or {}).get(owner)
    gy_list = getattr(pstate, "graveyard", None) if pstate is not None else None
    if isinstance(gy_list, list) and oid and oid not in gy_list:
        gy_list.append(oid)
    global_gy = getattr(state, "graveyard", None)
    if isinstance(global_gy, list) and oid and oid not in global_gy:
        global_gy.append(oid)


def cant_block_refs_for_turn(
    host_or_query: Any,
    seat: str,
    turn_sequence: int | None = None,
) -> frozenset[str]:
    state = _resolve_state(host_or_query)
    if state is None:
        return frozenset()
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return frozenset()
    stats = getattr(player, "stats", None) or {}
    by_turn = stats.get(SPARKMAGES_GAMBIT_CANT_BLOCK_KEY)
    if not isinstance(by_turn, Mapping):
        return frozenset()
    turn_key = str(_current_turn_sequence(host_or_query, turn_sequence))
    refs = by_turn.get(turn_key)
    if not refs:
        return frozenset()
    return frozenset(str(r) for r in refs if str(r))


def can_block_with_gambit(
    host_or_query: Any,
    card: Any,
    turn_sequence: int | None = None,
) -> bool:
    if card is None:
        return False
    seat = _card_controller(card)
    if not seat:
        return True
    ref = str(getattr(card, "ref", "") or "")
    return ref not in cant_block_refs_for_turn(
        host_or_query, seat, turn_sequence=turn_sequence
    )


def _record_cant_block(state: Any, seat: str, turn_sequence: int, card_ref: str) -> None:
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return
    stats = getattr(player, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        player.stats = stats
    by_turn = dict(stats.get(SPARKMAGES_GAMBIT_CANT_BLOCK_KEY) or {})
    turn_key = str(turn_sequence)
    existing = list(by_turn.get(turn_key) or ())
    if card_ref not in existing:
        existing.append(card_ref)
    by_turn[turn_key] = existing
    stats[SPARKMAGES_GAMBIT_CANT_BLOCK_KEY] = by_turn


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_creeping_dread(
    sink: Any,
    intent: CreepingDreadDiscardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    discard_map: dict[str, str] = {}
    for seat, ref in intent.discard_by_player:
        seat_s = str(seat or "")
        ref_s = str(ref or "")
        if seat_s:
            discard_map[seat_s] = ref_s

    # Stage 1: resolve all cards to discard simultaneously before mutating zones
    # so type inspection and reveal happen cleanly together.
    staged: list[tuple[str, Any, frozenset[str]]] = []
    for seat, ref in discard_map.items():
        if not ref:
            continue
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if (
            str(getattr(card, "zone", "") or "") != "hand"
            or _card_owner(card) != seat
        ):
            continue
        types = _card_types_normalized(sink, card)
        staged.append((seat, card, types))

    # Stage 2: move all chosen cards from hand to graveyard simultaneously.
    discarded_refs: dict[str, str] = {}
    discarded_types: dict[str, list[str]] = {}
    controller_types: frozenset[str] = frozenset()
    for seat, card, types in staged:
        _move_card_to_graveyard(state, card)
        ref_s = str(getattr(card, "ref", "") or "")
        discarded_refs[seat] = ref_s
        discarded_types[seat] = sorted(types)
        if seat == intent.controller:
            controller_types = types

    # Stage 3: each opponent who discarded a card sharing at least one card type
    # with the controller's discarded card loses 3 life (at most once per opponent).
    life_loss_players: list[str] = []
    shared_types_by_opponent: dict[str, list[str]] = {}
    if controller_types:
        for seat, _card, types in staged:
            if seat == intent.controller:
                continue
            overlap = types & controller_types
            if not overlap:
                continue
            pstate = players.get(seat)
            if pstate is not None and hasattr(pstate, "life"):
                pstate.life = int(pstate.life) - CREEPING_DREAD_LIFE_LOSS
            life_loss_players.append(seat)
            shared_types_by_opponent[seat] = sorted(overlap)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "discarded_refs": discarded_refs,
        "discarded_types": discarded_types,
        "controller_types": sorted(controller_types),
        "life_loss_players": life_loss_players,
        "life_loss_amount": CREEPING_DREAD_LIFE_LOSS if life_loss_players else 0,
        "shared_types_by_opponent": shared_types_by_opponent,
    }
    ctrl_state = players.get(intent.controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, CREEPING_DREAD_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        CREEPING_DREAD_EVENT,
        (
            f"{CREEPING_DREAD_NAME}: {len(discarded_refs)} player(s) discarded; "
            f"{len(life_loss_players)} opponent(s) lost {CREEPING_DREAD_LIFE_LOSS} life"
        ),
        details,
    )
    return intent.controller, details


def _execute_sparkmages_gambit(
    sink: Any,
    intent: SparkmagesGambitIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)
    declared: list[str] = []
    seen_declared: set[str] = set()
    for ref in intent.target_refs:
        ref_s = str(ref or "")
        if ref_s and ref_s not in seen_declared:
            seen_declared.add(ref_s)
            declared.append(ref_s)
    declared = declared[:SPARKMAGES_GAMBIT_MAX_TARGETS]

    had_targets = bool(intent.had_targets or declared)
    prevented_set = {str(r) for r in intent.damage_prevented_refs if str(r)}

    legal_cards: list[Any] = []
    illegal_refs: list[str] = []
    for ref_s in declared:
        card = _card_by_ref(sink, ref_s)
        if is_creature_on_battlefield(sink, card):
            legal_cards.append(card)
        else:
            illegal_refs.append(ref_s)

    fizzled = bool(had_targets and not legal_cards)
    damaged_refs: list[str] = []
    prevented_refs: list[str] = []
    cant_block_refs: list[str] = []

    if not fizzled:
        for card in legal_cards:
            ref_s = str(getattr(card, "ref", "") or "")
            if ref_s in prevented_set:
                prevented_refs.append(ref_s)
            else:
                card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + SPARKMAGES_GAMBIT_DAMAGE
                damaged_refs.append(ref_s)
            # Ruling: even if the 1 damage is prevented or redirected, the legal
            # target creature still cannot block this turn.
            ctrl = _card_controller(card)
            if ctrl:
                _record_cant_block(state, ctrl, turn_seq, ref_s)
            cant_block_refs.append(ref_s)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "declared_target_refs": declared,
        "illegal_target_refs": illegal_refs,
        "had_targets": had_targets,
        "fizzled": fizzled,
        "damaged_refs": damaged_refs,
        "damage_prevented_refs": prevented_refs,
        "damage_per_target": SPARKMAGES_GAMBIT_DAMAGE,
        "cant_block_refs": cant_block_refs,
        "turn_sequence": turn_seq,
    }
    players = getattr(state, "players", None) or {}
    ctrl_state = players.get(intent.controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, SPARKMAGES_GAMBIT_STATS_KEY).append(dict(details))
    reason = "fizzled_all_targets_illegal" if fizzled else "resolved"
    _log_event(
        sink,
        intent.controller,
        SPARKMAGES_GAMBIT_EVENT,
        f"{SPARKMAGES_GAMBIT_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_upkeep_discard_and_cant_block_ping_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CreepingDreadDiscardIntent):
        return _execute_creeping_dread(sink, intent)
    if isinstance(intent, SparkmagesGambitIntent):
        return _execute_sparkmages_gambit(sink, intent)
    raise TypeError(
        f"Unsupported upkeep_discard_and_cant_block_ping intent: {type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_upkeep_discard_and_cant_block_ping_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in UPKEEP_DISCARD_AND_CANT_BLOCK_PING_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == CREEPING_DREAD_OP:
        if (
            isinstance(item_ctx, Mapping)
            and "discard_choices" not in bound
            and "discard_choices" in item_ctx
        ):
            bound["discard_choices"] = dict(item_ctx["discard_choices"])
    elif op == SPARKMAGES_GAMBIT_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "target_refs",
                "targets_explicit",
                "had_targets",
                "damage_prevented_refs",
                "turn_sequence",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_refs" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_refs"] = [str(t) for t in item_targets if str(t)]
    return bound


__all__: Sequence[str] = (
    "CREEPING_DREAD_CAPABILITY",
    "CREEPING_DREAD_EVENT",
    "CREEPING_DREAD_HANDLER_ID",
    "CREEPING_DREAD_LIFE_LOSS",
    "CREEPING_DREAD_NAME",
    "CREEPING_DREAD_OP",
    "CREEPING_DREAD_ORACLE_ID",
    "CREEPING_DREAD_STATS_KEY",
    "CREEPING_DREAD_TEMPLATE_ID",
    "CreepingDreadDiscardIntent",
    "SPARKMAGES_GAMBIT_CANT_BLOCK_KEY",
    "SPARKMAGES_GAMBIT_CAPABILITY",
    "SPARKMAGES_GAMBIT_DAMAGE",
    "SPARKMAGES_GAMBIT_EVENT",
    "SPARKMAGES_GAMBIT_HANDLER_ID",
    "SPARKMAGES_GAMBIT_MAX_TARGETS",
    "SPARKMAGES_GAMBIT_NAME",
    "SPARKMAGES_GAMBIT_OP",
    "SPARKMAGES_GAMBIT_ORACLE_ID",
    "SPARKMAGES_GAMBIT_STATS_KEY",
    "SPARKMAGES_GAMBIT_TEMPLATE_ID",
    "SparkmagesGambitIntent",
    "UPKEEP_DISCARD_AND_CANT_BLOCK_PING_INTENT_TYPES",
    "UPKEEP_DISCARD_AND_CANT_BLOCK_PING_OPS",
    "bind_upkeep_discard_and_cant_block_ping_effect",
    "can_block_with_gambit",
    "cant_block_refs_for_turn",
    "execute_upkeep_discard_and_cant_block_ping_intent",
    "hand_refs_for",
    "is_creature_on_battlefield",
    "legal_creature_refs_on_battlefield",
    "ordered_players_from_controller",
)
