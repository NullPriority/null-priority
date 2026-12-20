"""Semantic runtime handlers for Diplomacy of the Wastes (target opponent
reveals hand, choose a nonland card to discard, Warrior-controlled life loss)
and Dragonrage (add {R} per attacking creature you control, grant firebreathing
until end of turn).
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
    shared_log_event_94dfe0c7 as _log_event,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DIPLOMACY_OF_THE_WASTES_NAME = "Diplomacy of the Wastes"
DIPLOMACY_OF_THE_WASTES_ORACLE_ID = "8b4670b9-6701-4ca6-afd7-256742267e86"
DIPLOMACY_OF_THE_WASTES_TEMPLATE_ID = (
    "diplomacy-of-the-wastes-hand-discard-warrior-life-loss-v1"
)
DIPLOMACY_OF_THE_WASTES_OP = (
    "diplomacy_of_the_wastes_hand_discard_warrior_life_loss"
)
DIPLOMACY_OF_THE_WASTES_HANDLER_ID = (
    "choice.warrior_hand_discard.diplomacy_of_the_wastes.v1"
)
DIPLOMACY_OF_THE_WASTES_CAPABILITY = (
    "spell.targeted_opponent_reveal_discard_nonland_warrior_life_loss"
)
DIPLOMACY_OF_THE_WASTES_EVENT = (
    "warrior_hand_discard.diplomacy_of_the_wastes.resolved"
)
DIPLOMACY_OF_THE_WASTES_STATS_KEY = "diplomacy_of_the_wastes_records"
DIPLOMACY_OF_THE_WASTES_LIFE_LOSS = 2

DRAGONRAGE_NAME = "Dragonrage"
DRAGONRAGE_ORACLE_ID = "fb16c4b0-9ac4-4664-9b57-97bfc22e5de9"
DRAGONRAGE_TEMPLATE_ID = "dragonrage-attacking-mana-and-firebreathing-v1"
DRAGONRAGE_OP = "dragonrage_attacking_mana_and_firebreathing"
DRAGONRAGE_HANDLER_ID = "choice.attack_firebreathing.dragonrage.v1"
DRAGONRAGE_CAPABILITY = "spell.add_red_per_attacker_grant_firebreathing"
DRAGONRAGE_EVENT = "attack_firebreathing.dragonrage.resolved"
DRAGONRAGE_ACTIVATE_EVENT = "attack_firebreathing.dragonrage.activated"
DRAGONRAGE_STATS_KEY = "dragonrage_records"
DRAGONRAGE_GRANTED_KEY = "dragonrage_firebreathing_grants"
DRAGONRAGE_BONUS_KEY = "dragonrage_power_bonus_eot"
DRAGONRAGE_ABILITY_TEXT = "{R}: This creature gets +1/+0 until end of turn."

WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_OPS: frozenset[str] = frozenset(
    {
        DIPLOMACY_OF_THE_WASTES_OP,
        DRAGONRAGE_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DiplomacyOfTheWastesIntent:
    """Intent for Diplomacy of the Wastes: target opponent reveals their hand,
    controller chooses a nonland card from it, that player discards it, and if
    controller controls a Warrior as it resolves, that player loses 2 life even
    if no card was discarded.
    """

    controller: str
    source_ref: str
    target_player: str = ""
    chosen_card_ref: str = ""
    had_target: bool = True
    target_illegal: bool = False


@dataclass(frozen=True)
class DragonrageIntent:
    """Intent for Dragonrage: non-mana-ability instant that adds {R} for each
    attacking creature the controller controls as it resolves and grants those
    exact creatures '{R}: This creature gets +1/+0 until end of turn.' until
    end of turn.
    """

    controller: str
    source_ref: str
    turn_sequence: int | None = None
    phase: str = ""
    step: str = ""


WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_INTENT_TYPES: tuple[type[Any], ...] = (
    DiplomacyOfTheWastesIntent,
    DragonrageIntent,
)


# ---------------------------------------------------------------------------
# Shared classification, zone, and turn helpers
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


def is_land_card(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "land" in types


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types


def controls_warrior(host_or_query: Any, seat: str) -> bool:
    """Return True iff ``seat`` currently controls a permanent on the
    battlefield with subtype Warrior (or all creature types / changeling).
    """
    if not seat:
        return False
    for card in _iter_state_cards(host_or_query):
        if str(getattr(card, "zone", "") or "") != "battlefield":
            continue
        if _card_controller(card) != seat:
            continue
        _types, subtypes, _supertypes = _card_type_parts(host_or_query, card)
        if "warrior" in subtypes:
            return True
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            if bool(ann.get("all_creature_types")) or bool(ann.get("changeling")):
                return True
            extra_subtypes = ann.get("subtypes") or ()
            if any(str(s).casefold() == "warrior" for s in extra_subtypes):
                return True
    return False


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


def _player_in_game(host_or_query: Any, seat: str) -> bool:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return False
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    if not bool(getattr(pstate, "in_game", True)):
        return False
    if bool(getattr(pstate, "eliminated", False)):
        return False
    active_seats = getattr(host_or_query, "active_seats", None)
    if active_seats is not None and seat not in {str(s) for s in active_seats}:
        return False
    return True


def _player_is_targetable_by(host_or_query: Any, controller: str, seat: str) -> bool:
    state = _resolve_state(host_or_query)
    if state is None:
        return False
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None) or {}
    if bool(stats.get("shroud")) or bool(getattr(pstate, "shroud", False)):
        return False
    if seat != controller and (
        bool(stats.get("hexproof")) or bool(getattr(pstate, "hexproof", False))
    ):
        return False
    return True


def legal_opponent_seats(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return in-game, targetable opponent seats in turn order."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    raw_order = tuple(str(s) for s in (getattr(state, "turn_order", None) or ()) if str(s))
    if not raw_order:
        players = getattr(state, "players", None) or {}
        raw_order = tuple(str(s) for s in players.keys() if str(s))
    if controller and controller in raw_order:
        idx = raw_order.index(controller)
        ordered = raw_order[idx:] + raw_order[:idx]
    else:
        ordered = raw_order
    out: list[str] = []
    for seat in ordered:
        if seat == controller:
            continue
        if not _player_in_game(host_or_query, seat):
            continue
        if not _player_is_targetable_by(host_or_query, controller, seat):
            continue
        out.append(seat)
    return tuple(out)


def is_legal_target_opponent(
    host_or_query: Any,
    controller: str,
    target_player: str,
) -> bool:
    if not target_player or target_player == controller:
        return False
    return _player_in_game(host_or_query, target_player) and _player_is_targetable_by(
        host_or_query, controller, target_player
    )


def all_hand_refs_for(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of all cards currently in ``seat``'s hand."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if str(getattr(card, "zone", "") or "") == "hand" and _card_owner(card) == seat:
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def nonland_hand_refs_for(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of nonland cards currently in ``seat``'s hand."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if str(getattr(card, "zone", "") or "") != "hand":
            continue
        if _card_owner(card) != seat:
            continue
        if is_land_card(host_or_query, card):
            continue
        seen.add(ref)
        refs.append(ref)
    refs.sort()
    return tuple(refs)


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


def _combat_attacker_ids(state: Any) -> set[str]:
    """Extract attacker object_ids/refs from common state.combat shapes."""
    out: set[str] = set()
    if state is None:
        return out
    combat = getattr(state, "combat", None)
    raw_attackers = None
    if combat is not None:
        raw_attackers = getattr(combat, "attackers", None)
        if raw_attackers is None and isinstance(combat, Mapping):
            raw_attackers = combat.get("attackers")
    if raw_attackers is None:
        raw_attackers = getattr(state, "attackers", None)
    if isinstance(raw_attackers, Mapping):
        for key in raw_attackers.keys():
            if key:
                out.add(str(key))
    elif isinstance(raw_attackers, (list, tuple, set, frozenset)):
        for entry in raw_attackers:
            if isinstance(entry, str):
                if entry:
                    out.add(entry)
            elif entry is not None:
                for attr in ("object_id", "ref", "attacker_id", "attacker_ref"):
                    val = getattr(entry, attr, None)
                    if val:
                        out.add(str(val))
    return out


def is_attacking_creature(
    host_or_query: Any,
    card: Any,
    controller: str | None = None,
) -> bool:
    if not is_creature_on_battlefield(host_or_query, card):
        return False
    if controller and _card_controller(card) != controller:
        return False
    if bool(getattr(card, "attacking", False)):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and bool(ann.get("attacking")):
        return True
    state = _resolve_state(host_or_query)
    combat_ids = _combat_attacker_ids(state)
    if combat_ids:
        oid = str(getattr(card, "object_id", "") or "")
        ref = str(getattr(card, "ref", "") or "")
        if (oid and oid in combat_ids) or (ref and ref in combat_ids):
            return True
    return False


def attacking_creature_refs_for(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of attacking creatures currently controlled by
    ``controller``.
    """
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if is_attacking_creature(host_or_query, card, controller):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def dragonrage_granted_refs_for_turn(
    host_or_query: Any,
    seat: str,
    turn_sequence: int | None = None,
) -> frozenset[str]:
    """Return creature refs granted Dragonrage's firebreathing ability by
    ``seat`` for the given turn.
    """
    state = _resolve_state(host_or_query)
    if state is None:
        return frozenset()
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return frozenset()
    stats = getattr(pstate, "stats", None) or {}
    by_turn = stats.get(DRAGONRAGE_GRANTED_KEY)
    if not isinstance(by_turn, Mapping):
        return frozenset()
    turn_key = str(_current_turn_sequence(host_or_query, turn_sequence))
    refs = by_turn.get(turn_key)
    if not refs:
        return frozenset()
    return frozenset(str(r) for r in refs if str(r))


def has_dragonrage_firebreathing(
    host_or_query: Any,
    card: Any,
    turn_sequence: int | None = None,
) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    ref = str(getattr(card, "ref", "") or "")
    if not ref:
        return False
    turn_seq = _current_turn_sequence(host_or_query, turn_sequence)
    state = _resolve_state(host_or_query)
    if state is not None:
        for seat in (getattr(state, "players", None) or {}).keys():
            if ref in dragonrage_granted_refs_for_turn(
                host_or_query, seat, turn_sequence=turn_seq
            ):
                return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        return ann.get("dragonrage_firebreathing_until_eot_turn") == turn_seq
    return False


def _add_red_mana(pstate: Any, amount: int) -> int:
    if pstate is None or amount <= 0:
        return 0
    pool = getattr(pstate, "mana_pool", None)
    if isinstance(pool, dict):
        pool["R"] = int(pool.get("R", 0) or 0) + amount
        return amount
    if pool is None:
        pool = {"R": amount}
        try:
            setattr(pstate, "mana_pool", pool)
            return amount
        except Exception:
            return 0
    if hasattr(pool, "add") and callable(pool.add):
        pool.add("R", amount)
        return amount
    return 0


def _spend_red_mana(pstate: Any, amount: int = 1) -> bool:
    if pstate is None or amount <= 0:
        return False
    pool = getattr(pstate, "mana_pool", None)
    if isinstance(pool, dict):
        current = int(pool.get("R", 0) or 0)
        if current < amount:
            return False
        pool["R"] = current - amount
        return True
    return False


def activate_dragonrage_firebreathing(
    sink: Any,
    controller: str,
    creature_ref: str,
    *,
    turn_sequence: int | None = None,
) -> dict[str, Any]:
    """Activate the firebreathing ability granted by Dragonrage on
    ``creature_ref`` by paying {R} to give it +1/+0 until end of turn.
    """
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink, turn_sequence)
    card = _card_by_ref(sink, creature_ref)
    if card is None or not is_creature_on_battlefield(sink, card):
        raise SemanticNodeError(
            f"{DRAGONRAGE_NAME}: {creature_ref!r} is not a creature on the battlefield"
        )
    if _card_controller(card) != controller:
        raise SemanticNodeError(
            f"{DRAGONRAGE_NAME}: {controller!r} does not control {creature_ref!r}"
        )
    if not has_dragonrage_firebreathing(sink, card, turn_sequence=turn_seq):
        raise SemanticNodeError(
            f"{DRAGONRAGE_NAME}: {creature_ref!r} does not have granted firebreathing on turn {turn_seq}"
        )
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if not _spend_red_mana(pstate, 1):
        raise SemanticNodeError(
            f"{DRAGONRAGE_NAME}: {controller!r} lacks {{R}} to activate firebreathing"
        )
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = dict(ann) if isinstance(ann, Mapping) else {}
        card.annotations = ann
    bonus_map = dict(ann.get(DRAGONRAGE_BONUS_KEY) or {})
    turn_key = str(turn_seq)
    bonus_map[turn_key] = int(bonus_map.get(turn_key, 0) or 0) + 1
    ann[DRAGONRAGE_BONUS_KEY] = bonus_map
    details = {
        "controller": controller,
        "creature_ref": creature_ref,
        "power_bonus_eot": bonus_map[turn_key],
        "turn_sequence": turn_seq,
        "ability": DRAGONRAGE_ABILITY_TEXT,
    }
    _log_event(
        sink,
        controller,
        DRAGONRAGE_ACTIVATE_EVENT,
        f"{DRAGONRAGE_NAME}: {creature_ref} gets +1/+0 until end of turn",
        details,
    )
    return details


def dragonrage_power_bonus_for_turn(
    host_or_query: Any,
    card: Any,
    turn_sequence: int | None = None,
) -> int:
    if card is None:
        return 0
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return 0
    bonus_map = ann.get(DRAGONRAGE_BONUS_KEY)
    if not isinstance(bonus_map, Mapping):
        return 0
    turn_key = str(_current_turn_sequence(host_or_query, turn_sequence))
    return int(bonus_map.get(turn_key, 0) or 0)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_diplomacy_of_the_wastes(
    sink: Any,
    intent: DiplomacyOfTheWastesIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    target_player = str(intent.target_player or "")

    legal = (
        not intent.target_illegal
        and bool(intent.had_target)
        and is_legal_target_opponent(sink, intent.controller, target_player)
    )
    fizzled = not legal
    revealed_refs: list[str] = []
    discarded_ref = ""
    controlled_warrior = False
    life_lost = 0

    if not fizzled:
        # Step 1: target opponent reveals their entire hand.
        revealed_refs = list(all_hand_refs_for(sink, target_player))

        # Step 2: discard the chosen nonland card if still present and nonland.
        chosen_ref = str(intent.chosen_card_ref or "")
        if chosen_ref:
            card = _card_by_ref(sink, chosen_ref)
            if (
                card is not None
                and str(getattr(card, "zone", "") or "") == "hand"
                and _card_owner(card) == target_player
                and not is_land_card(sink, card)
            ):
                _move_card_to_graveyard(state, card)
                discarded_ref = chosen_ref

        # Step 3 (Ruling 2014-11-24): check as it resolves whether controller
        # controls a Warrior; if so, target opponent loses 2 life even if no
        # card was discarded (e.g., empty hand or all lands).
        controlled_warrior = controls_warrior(sink, intent.controller)
        if controlled_warrior:
            target_state = players.get(target_player)
            if target_state is not None and hasattr(target_state, "life"):
                target_state.life = int(target_state.life) - DIPLOMACY_OF_THE_WASTES_LIFE_LOSS
            life_lost = DIPLOMACY_OF_THE_WASTES_LIFE_LOSS

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_player": target_player,
        "fizzled": fizzled,
        "revealed_hand_refs": revealed_refs,
        "discarded_ref": discarded_ref,
        "controlled_warrior": controlled_warrior,
        "life_lost": life_lost,
    }
    ctrl_state = players.get(intent.controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, DIPLOMACY_OF_THE_WASTES_STATS_KEY).append(
            dict(details)
        )
    summary = (
        f"{DIPLOMACY_OF_THE_WASTES_NAME}: fizzled (illegal target)"
        if fizzled
        else (
            f"{DIPLOMACY_OF_THE_WASTES_NAME}: {target_player} revealed {len(revealed_refs)} "
            f"card(s), discarded {discarded_ref or 'none'}, lost {life_lost} life"
        )
    )
    _log_event(sink, intent.controller, DIPLOMACY_OF_THE_WASTES_EVENT, summary, details)
    return intent.controller, details


def _execute_dragonrage(
    sink: Any,
    intent: DragonrageIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)

    # Ruling 1 (2014-11-24): only creatures attacking as Dragonrage resolves
    # count toward mana generated and gain the firebreathing ability (CR 611.2c).
    attacking_refs = list(attacking_creature_refs_for(sink, intent.controller))
    mana_added = len(attacking_refs)

    ctrl_state = players.get(intent.controller)
    if ctrl_state is not None and mana_added > 0:
        _add_red_mana(ctrl_state, mana_added)

    granted_refs: list[str] = []
    if ctrl_state is not None and attacking_refs:
        stats = getattr(ctrl_state, "stats", None)
        if not isinstance(stats, dict):
            stats = {}
            ctrl_state.stats = stats
        by_turn = dict(stats.get(DRAGONRAGE_GRANTED_KEY) or {})
        turn_key = str(turn_seq)
        existing = list(by_turn.get(turn_key) or ())
        for ref_s in attacking_refs:
            if ref_s not in existing:
                existing.append(ref_s)
            card = _card_by_ref(sink, ref_s)
            if card is not None:
                ann = getattr(card, "annotations", None)
                if not isinstance(ann, dict):
                    ann = dict(ann) if isinstance(ann, Mapping) else {}
                    card.annotations = ann
                ann["dragonrage_firebreathing_until_eot_turn"] = turn_seq
            granted_refs.append(ref_s)
        by_turn[turn_key] = existing
        stats[DRAGONRAGE_GRANTED_KEY] = by_turn

    phase = str(intent.phase or getattr(state, "phase", "") or "")
    step = str(intent.step or getattr(state, "step", "") or "")
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "attacking_creature_refs": attacking_refs,
        "mana_added": {"R": mana_added} if mana_added > 0 else {},
        "red_mana_added": mana_added,
        "granted_firebreathing_refs": granted_refs,
        "granted_ability": DRAGONRAGE_ABILITY_TEXT,
        "turn_sequence": turn_seq,
        "phase": phase,
        "step": step,
        "is_mana_ability": False,
        "uses_stack": True,
    }
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, DRAGONRAGE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        DRAGONRAGE_EVENT,
        (
            f"{DRAGONRAGE_NAME}: added {mana_added} {{R}} and granted firebreathing "
            f"to {len(granted_refs)} attacking creature(s)"
        ),
        details,
    )
    return intent.controller, details


def execute_warrior_hand_discard_and_attack_firebreathing_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DiplomacyOfTheWastesIntent):
        return _execute_diplomacy_of_the_wastes(sink, intent)
    if isinstance(intent, DragonrageIntent):
        return _execute_dragonrage(sink, intent)
    raise TypeError(
        "Unsupported warrior_hand_discard_and_attack_firebreathing intent: "
        f"{type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_warrior_hand_discard_and_attack_firebreathing_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == DIPLOMACY_OF_THE_WASTES_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "target_player",
                "chosen_card_ref",
                "discard_explicit",
                "had_target",
                "target_illegal",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_player" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_player"] = str(item_targets[0])
    elif op == DRAGONRAGE_OP:
        if isinstance(item_ctx, Mapping):
            for key in ("turn_sequence", "phase", "step"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    return bound


__all__: Sequence[str] = (
    "DIPLOMACY_OF_THE_WASTES_CAPABILITY",
    "DIPLOMACY_OF_THE_WASTES_EVENT",
    "DIPLOMACY_OF_THE_WASTES_HANDLER_ID",
    "DIPLOMACY_OF_THE_WASTES_LIFE_LOSS",
    "DIPLOMACY_OF_THE_WASTES_NAME",
    "DIPLOMACY_OF_THE_WASTES_OP",
    "DIPLOMACY_OF_THE_WASTES_ORACLE_ID",
    "DIPLOMACY_OF_THE_WASTES_STATS_KEY",
    "DIPLOMACY_OF_THE_WASTES_TEMPLATE_ID",
    "DRAGONRAGE_ABILITY_TEXT",
    "DRAGONRAGE_ACTIVATE_EVENT",
    "DRAGONRAGE_BONUS_KEY",
    "DRAGONRAGE_CAPABILITY",
    "DRAGONRAGE_EVENT",
    "DRAGONRAGE_GRANTED_KEY",
    "DRAGONRAGE_HANDLER_ID",
    "DRAGONRAGE_NAME",
    "DRAGONRAGE_OP",
    "DRAGONRAGE_ORACLE_ID",
    "DRAGONRAGE_STATS_KEY",
    "DRAGONRAGE_TEMPLATE_ID",
    "DiplomacyOfTheWastesIntent",
    "DragonrageIntent",
    "WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_INTENT_TYPES",
    "WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_OPS",
    "activate_dragonrage_firebreathing",
    "all_hand_refs_for",
    "attacking_creature_refs_for",
    "bind_warrior_hand_discard_and_attack_firebreathing_effect",
    "controls_warrior",
    "dragonrage_granted_refs_for_turn",
    "dragonrage_power_bonus_for_turn",
    "execute_warrior_hand_discard_and_attack_firebreathing_intent",
    "has_dragonrage_firebreathing",
    "is_attacking_creature",
    "is_creature_on_battlefield",
    "is_land_card",
    "is_legal_target_opponent",
    "legal_opponent_seats",
    "nonland_hand_refs_for",
)
