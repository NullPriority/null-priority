"""Semantic runtime handlers for Incinerate (3 damage to any target; creatures
dealt damage this way can't be regenerated this turn) and Ophidian (whenever
this creature attacks and isn't blocked, you may draw a card; if you do, it
assigns no combat damage this turn).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
    shared_current_turn_sequence_fc903167 as _current_turn_sequence,
    shared_draw_one_card_dcb33937 as _draw_one_card,
    shared_is_creature_on_battlefield_4c77e470 as _is_creature_on_battlefield,
    shared_logical_incarnation_613ac2d5 as _logical_incarnation,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

INCINERATE_NAME = "Incinerate"
INCINERATE_ORACLE_ID = "d8fd7a34-8418-4e98-b79b-119c4348c667"
INCINERATE_TEMPLATE_ID = "incinerate-burn-no-regeneration-v1"
INCINERATE_OP = "incinerate_burn_no_regeneration"
INCINERATE_HANDLER_ID = "choice.no_regen_burn.incinerate.v1"
INCINERATE_CAPABILITY = "spell.any_target_damage_no_regeneration_this_turn"
INCINERATE_EVENT = "no_regen_burn.incinerate.resolved"
INCINERATE_STATS_KEY = "incinerate_records"
INCINERATE_NO_REGEN_KEY = "incinerate_regeneration_prohibited_turn"
INCINERATE_DAMAGE_AMOUNT = 3

OPHIDIAN_NAME = "Ophidian"
OPHIDIAN_ORACLE_ID = "953bdefa-4639-4524-af5c-5055d1289f40"
OPHIDIAN_TEMPLATE_ID = "ophidian-unblocked-optional-draw-no-combat-damage-v1"
OPHIDIAN_OP = "ophidian_unblocked_optional_draw_no_combat_damage"
OPHIDIAN_HANDLER_ID = "choice.unblocked_draw.ophidian.v1"
OPHIDIAN_CAPABILITY = "trigger.unblocked_optional_draw_suppress_combat_damage"
OPHIDIAN_EVENT = "unblocked_draw.ophidian.resolved"
OPHIDIAN_STATS_KEY = "ophidian_records"
OPHIDIAN_NO_COMBAT_DAMAGE_KEY = "ophidian_no_combat_damage_turn"

NO_REGEN_BURN_AND_UNBLOCKED_DRAW_OPS: frozenset[str] = frozenset(
    {
        INCINERATE_OP,
        OPHIDIAN_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class IncinerateIntent:
    """Intent for Incinerate: deals 3 damage to any target. A creature dealt
    damage this way can't be regenerated this turn (even if other effects deal
    lethal damage or otherwise destroy it; regeneration abilities can still be
    activated but do nothing).
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    target_kind: str = ""
    had_target: bool = True
    target_illegal: bool = False
    prevented_damage: int = 0
    turn_sequence: int | None = None


@dataclass(frozen=True)
class OphidianIntent:
    """Intent for Ophidian: whenever this creature attacks and isn't blocked
    (including if put onto the battlefield attacking), you may draw a card. If
    you do, this creature assigns no combat damage this turn.
    """

    controller: str
    source_ref: str
    draw_card: bool = False
    turn_sequence: int | None = None
    phase: str = ""
    step: str = ""


NO_REGEN_BURN_AND_UNBLOCKED_DRAW_INTENT_TYPES: tuple[type[Any], ...] = (
    IncinerateIntent,
    OphidianIntent,
)


# ---------------------------------------------------------------------------
# Shared state & classification helpers
# ---------------------------------------------------------------------------


def _ensure_annotations_dict(state: Any, key: str) -> dict[str, Any]:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, dict):
        annotations = {}
        try:
            setattr(state, "annotations", annotations)
        except Exception:
            pass
    bucket = annotations.get(key)
    if not isinstance(bucket, dict):
        bucket = {}
        annotations[key] = bucket
    return bucket


def _turn_key(host_or_query: Any, turn_sequence: int | None = None) -> int:
    if isinstance(turn_sequence, int) and not isinstance(turn_sequence, bool):
        return turn_sequence
    try:
        seq = _current_turn_sequence(host_or_query)
    except Exception:
        seq = None
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    state = _resolve_state(host_or_query)
    for attr in ("turn_sequence", "turn_number", "turn"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    return 0


def _player_seats(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return tuple(str(k) for k in players.keys())
    if isinstance(players, (list, tuple)):
        out: list[str] = []
        for p in players:
            pid = getattr(p, "seat", None) or getattr(p, "player_id", None) or str(p)
            if pid:
                out.append(str(pid))
        return tuple(out)
    life = getattr(state, "life", None)
    if isinstance(life, Mapping):
        return tuple(str(k) for k in life.keys())
    return ()


def _iter_battlefield_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return [
            c
            for c in cards.values()
            if str(getattr(c, "zone", "") or "").lower() == "battlefield"
        ]
    if isinstance(cards, (list, tuple)):
        return [
            c
            for c in cards
            if str(getattr(c, "zone", "") or "").lower() == "battlefield"
        ]
    return []


def _card_ref_of(card: Any) -> str:
    return str(
        getattr(card, "ref", None)
        or getattr(card, "object_id", None)
        or getattr(card, "card_id", None)
        or ""
    )


def _card_identity_key(card: Any, fallback_ref: str = "") -> str:
    lid = _logical_incarnation(card)
    if lid:
        return str(lid)
    ref = _card_ref_of(card)
    return ref or fallback_ref


def classify_any_target(host_or_query: Any, target_ref: str) -> str:
    """Return 'player', 'creature', 'planeswalker', 'battle', or ''."""
    if not target_ref:
        return ""
    if target_ref in _player_seats(host_or_query):
        return "player"
    card = _card_by_ref(host_or_query, target_ref)
    if card is None:
        return ""
    if str(getattr(card, "zone", "") or "").lower() != "battlefield":
        return ""
    tl = _card_type_line(host_or_query, card)
    types, _subtypes, _supertypes = type_parts(tl)
    if "creature" in types:
        return "creature"
    if "planeswalker" in types:
        return "planeswalker"
    if "battle" in types:
        return "battle"
    return ""


def legal_any_target_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return all legal 'any target' refs (players, battlefield creatures,
    planeswalkers, and battles) in deterministic order.
    """
    out: list[str] = list(_player_seats(host_or_query))
    for card in _iter_battlefield_cards(host_or_query):
        ref = _card_ref_of(card)
        if not ref:
            continue
        if classify_any_target(host_or_query, ref) in {
            "creature",
            "planeswalker",
            "battle",
        }:
            out.append(ref)
    return tuple(dict.fromkeys(out))


# ---------------------------------------------------------------------------
# Incinerate query helpers
# ---------------------------------------------------------------------------


def is_regeneration_prohibited_this_turn(
    host_or_query: Any,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """True if the current incarnation of ``card_ref`` was dealt damage by
    Incinerate during the given turn (and thus can't be regenerated for any
    reason this turn, per the 2007-07-15 WotC ruling).
    """
    state = _resolve_state(host_or_query)
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, Mapping):
        return False
    bucket = annotations.get(INCINERATE_NO_REGEN_KEY)
    if not isinstance(bucket, Mapping):
        return False
    tk = str(_turn_key(host_or_query, turn_sequence))
    entries = bucket.get(tk)
    if not entries:
        return False
    card = _card_by_ref(host_or_query, card_ref)
    if card is None:
        return False
    key = _card_identity_key(card, card_ref)
    return key in entries


def can_regenerate_creature(
    host_or_query: Any,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """False if regeneration is prohibited this turn by Incinerate; otherwise
    True. Note that regeneration abilities may still be activated when this
    returns False — they simply do nothing.
    """
    return not is_regeneration_prohibited_this_turn(
        host_or_query, card_ref, turn_sequence=turn_sequence
    )


# ---------------------------------------------------------------------------
# Ophidian query helpers
# ---------------------------------------------------------------------------


def should_trigger_unblocked(
    host_or_query: Any,
    source_ref: str,
    *,
    is_attacking: bool | None = None,
    blockers: Sequence[str] | None = None,
) -> bool:
    """True iff the creature is attacking and no creatures are declared to
    block it in the declare blockers step — including creatures put onto the
    battlefield attacking (2013-04-15 WotC ruling).
    """
    card = _card_by_ref(host_or_query, source_ref)
    if card is None or not _is_creature_on_battlefield(host_or_query, card):
        return False
    if is_attacking is None:
        is_attacking = bool(getattr(card, "attacking", False))
        if not is_attacking:
            state = _resolve_state(host_or_query)
            combat = getattr(state, "combat", None)
            attackers = getattr(combat, "attackers", None) if combat is not None else None
            if isinstance(attackers, Mapping):
                is_attacking = source_ref in attackers or _card_identity_key(card, source_ref) in attackers
            elif isinstance(attackers, (list, tuple, set, frozenset)):
                is_attacking = source_ref in attackers or _card_identity_key(card, source_ref) in attackers
    if not is_attacking:
        return False
    if blockers is None:
        state = _resolve_state(host_or_query)
        combat = getattr(state, "combat", None)
        blocker_map = getattr(combat, "blockers", None) if combat is not None else None
        if isinstance(blocker_map, Mapping):
            assigned = blocker_map.get(source_ref) or blocker_map.get(
                _card_identity_key(card, source_ref)
            )
            blockers = tuple(assigned) if assigned else ()
        else:
            blockers = tuple(getattr(card, "blocked_by", ()) or ())
    return len(blockers) == 0


def assigns_no_combat_damage_this_turn(
    host_or_query: Any,
    source_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """True if the current incarnation of ``source_ref`` drew a card via
    Ophidian's trigger this turn and therefore assigns no combat damage.
    """
    state = _resolve_state(host_or_query)
    card = _card_by_ref(host_or_query, source_ref)
    if card is None:
        return False
    key = _card_identity_key(card, source_ref)
    annotations = getattr(state, "annotations", None)
    if isinstance(annotations, Mapping):
        bucket = annotations.get(OPHIDIAN_NO_COMBAT_DAMAGE_KEY)
        if isinstance(bucket, Mapping):
            tk = str(_turn_key(host_or_query, turn_sequence))
            entries = bucket.get(tk)
            if entries and key in entries:
                return True
    combat = getattr(state, "combat", None)
    suppressed = getattr(combat, "no_combat_damage_attackers", None) if combat is not None else None
    if suppressed and key in suppressed and turn_sequence is None:
        return True
    return False


# ---------------------------------------------------------------------------
# Damage & draw application helpers
# ---------------------------------------------------------------------------


def _apply_player_damage(state: Any, target_player: str, amount: int) -> None:
    if amount <= 0:
        return
    players = getattr(state, "players", None)
    if isinstance(players, Mapping) and target_player in players:
        p = players[target_player]
        if hasattr(p, "life") and isinstance(p.life, int):
            p.life -= amount
            return
        if hasattr(p, "life_total") and isinstance(p.life_total, int):
            p.life_total -= amount
            return
        if isinstance(p, dict) and isinstance(p.get("life"), int):
            p["life"] -= amount
            return
    life = getattr(state, "life", None)
    if isinstance(life, dict) and target_player in life:
        life[target_player] -= amount


def _apply_creature_damage(card: Any, amount: int) -> None:
    if amount <= 0:
        return
    for attr in ("damage", "marked_damage", "damage_marked"):
        val = getattr(card, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            setattr(card, attr, val + amount)
            return
    try:
        setattr(card, "damage", amount)
    except Exception:
        pass


def _remove_counter(card: Any, counter_name: str, amount: int) -> None:
    if amount <= 0:
        return
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        try:
            setattr(card, "counters", counters)
        except Exception:
            return
    current = counters.get(counter_name, 0)
    if not isinstance(current, int):
        current = 0
    counters[counter_name] = max(0, current - amount)


def _perform_draw_one(host_or_query: Any, controller: str) -> bool:
    try:
        drawn = _draw_one_card(host_or_query, controller)
        if drawn is not None and drawn is not False:
            return True
    except Exception:
        pass
    state = _resolve_state(host_or_query)
    libraries = getattr(state, "libraries", None)
    hands = getattr(state, "hands", None)
    if isinstance(libraries, dict) and isinstance(hands, dict):
        lib = libraries.get(controller)
        hand = hands.get(controller)
        if isinstance(lib, list) and lib and isinstance(hand, list):
            ref = lib.pop(0)
            hand.append(ref)
            card = _card_by_ref(host_or_query, str(ref))
            if card is not None:
                try:
                    setattr(card, "zone", "hand")
                except Exception:
                    pass
            return True
    return False


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------


def _execute_incinerate(
    host_or_query: Any,
    intent: IncinerateIntent,
) -> dict[str, Any]:
    state = _resolve_state(host_or_query)
    tk = _turn_key(host_or_query, intent.turn_sequence)
    target_ref = str(intent.target_ref or "")
    target_kind = str(intent.target_kind or classify_any_target(host_or_query, target_ref))

    if intent.target_illegal or not intent.had_target or not target_ref or not target_kind:
        record = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "target_kind": target_kind,
            "fizzled": True,
            "damage_dealt": 0,
            "regeneration_prohibited": False,
            "turn_sequence": tk,
        }
        _ensure_stats_list(state, INCINERATE_STATS_KEY).append(record)
        _log_event(
            host_or_query,
            intent.controller,
            INCINERATE_EVENT,
            f"{INCINERATE_NAME} fizzled: target illegal or missing.",
            record,
        )
        return record

    prevented = max(0, min(INCINERATE_DAMAGE_AMOUNT, int(intent.prevented_damage or 0)))
    actual_damage = INCINERATE_DAMAGE_AMOUNT - prevented
    regen_prohibited = False

    if target_kind == "player":
        _apply_player_damage(state, target_ref, actual_damage)
    elif target_kind == "creature":
        card = _card_by_ref(host_or_query, target_ref)
        if card is not None and actual_damage > 0:
            _apply_creature_damage(card, actual_damage)
            key = _card_identity_key(card, target_ref)
            bucket = _ensure_annotations_dict(state, INCINERATE_NO_REGEN_KEY)
            entries = bucket.setdefault(str(tk), [])
            if key not in entries:
                entries.append(key)
            regen_prohibited = True
    elif target_kind == "planeswalker":
        card = _card_by_ref(host_or_query, target_ref)
        if card is not None and actual_damage > 0:
            _remove_counter(card, "loyalty", actual_damage)
    elif target_kind == "battle":
        card = _card_by_ref(host_or_query, target_ref)
        if card is not None and actual_damage > 0:
            _remove_counter(card, "defense", actual_damage)

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "target_kind": target_kind,
        "fizzled": False,
        "damage_dealt": actual_damage,
        "prevented_damage": prevented,
        "regeneration_prohibited": regen_prohibited,
        "turn_sequence": tk,
    }
    _ensure_stats_list(state, INCINERATE_STATS_KEY).append(record)
    _log_event(
        host_or_query,
        intent.controller,
        INCINERATE_EVENT,
        f"{INCINERATE_NAME} dealt {actual_damage} damage to {target_kind} {target_ref}.",
        record,
    )
    return record


def _execute_ophidian(
    host_or_query: Any,
    intent: OphidianIntent,
) -> dict[str, Any]:
    state = _resolve_state(host_or_query)
    tk = _turn_key(host_or_query, intent.turn_sequence)
    drew_card = False
    suppressed = False

    if intent.draw_card:
        drew_card = _perform_draw_one(host_or_query, intent.controller)
        if drew_card:
            card = _card_by_ref(host_or_query, intent.source_ref)
            if card is not None and str(getattr(card, "zone", "") or "").lower() == "battlefield":
                key = _card_identity_key(card, intent.source_ref)
                bucket = _ensure_annotations_dict(state, OPHIDIAN_NO_COMBAT_DAMAGE_KEY)
                entries = bucket.setdefault(str(tk), [])
                if key not in entries:
                    entries.append(key)
                combat = getattr(state, "combat", None)
                existing = getattr(combat, "no_combat_damage_attackers", None) if combat is not None else None
                if existing is not None and key not in existing:
                    try:
                        combat.no_combat_damage_attackers = sorted({*existing, key})
                    except Exception:
                        pass
                suppressed = True

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "chose_draw": bool(intent.draw_card),
        "drew_card": drew_card,
        "combat_damage_suppressed": suppressed,
        "turn_sequence": tk,
    }
    _ensure_stats_list(state, OPHIDIAN_STATS_KEY).append(record)
    _log_event(
        host_or_query,
        intent.controller,
        OPHIDIAN_EVENT,
        f"{OPHIDIAN_NAME} trigger resolved (drew={drew_card}, suppressed={suppressed}).",
        record,
    )
    return record


def execute_no_regen_burn_and_unblocked_draw_intent(
    host_or_query: Any,
    intent: Any,
) -> dict[str, Any]:
    if isinstance(intent, IncinerateIntent):
        return _execute_incinerate(host_or_query, intent)
    if isinstance(intent, OphidianIntent):
        return _execute_ophidian(host_or_query, intent)
    raise SemanticNodeError(
        f"Unsupported intent type for no_regen_burn_and_unblocked_draw: {type(intent).__name__}"
    )


def bind_no_regen_burn_and_unblocked_draw_effect(
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in NO_REGEN_BURN_AND_UNBLOCKED_DRAW_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == INCINERATE_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "target_ref",
                "target_kind",
                "had_target",
                "target_illegal",
                "prevented_damage",
                "turn_sequence",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_ref" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_ref"] = str(item_targets[0])
    elif op == OPHIDIAN_OP:
        if isinstance(item_ctx, Mapping):
            for key in ("draw_card", "turn_sequence", "phase", "step"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    return bound


__all__: Sequence[str] = (
    "INCINERATE_CAPABILITY",
    "INCINERATE_DAMAGE_AMOUNT",
    "INCINERATE_EVENT",
    "INCINERATE_HANDLER_ID",
    "INCINERATE_NAME",
    "INCINERATE_NO_REGEN_KEY",
    "INCINERATE_OP",
    "INCINERATE_ORACLE_ID",
    "INCINERATE_STATS_KEY",
    "INCINERATE_TEMPLATE_ID",
    "IncinerateIntent",
    "NO_REGEN_BURN_AND_UNBLOCKED_DRAW_INTENT_TYPES",
    "NO_REGEN_BURN_AND_UNBLOCKED_DRAW_OPS",
    "OPHIDIAN_CAPABILITY",
    "OPHIDIAN_EVENT",
    "OPHIDIAN_HANDLER_ID",
    "OPHIDIAN_NAME",
    "OPHIDIAN_NO_COMBAT_DAMAGE_KEY",
    "OPHIDIAN_OP",
    "OPHIDIAN_ORACLE_ID",
    "OPHIDIAN_STATS_KEY",
    "OPHIDIAN_TEMPLATE_ID",
    "OphidianIntent",
    "assigns_no_combat_damage_this_turn",
    "bind_no_regen_burn_and_unblocked_draw_effect",
    "can_regenerate_creature",
    "classify_any_target",
    "execute_no_regen_burn_and_unblocked_draw_intent",
    "is_regeneration_prohibited_this_turn",
    "legal_any_target_refs",
    "should_trigger_unblocked",
)
