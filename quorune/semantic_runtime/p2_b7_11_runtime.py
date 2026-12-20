"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-311`` (``p2-b7-11``).

Cards covered:
1. Farideh's Fireball (Instant, ``{3}{R}{R}``)
   - ``Farideh's Fireball deals 5 damage to target creature or planeswalker.
     Roll a d20.
     1—9 | Farideh's Fireball deals 2 damage to each player.
     10—20 | Farideh's Fireball deals 2 damage to each opponent.``

2. Flunk (Instant, ``{1}{B}``)
   - ``Target creature gets -X/-X until end of turn, where X is 7 minus the
     number of cards in that creature's controller's hand.``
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

FARIDEHS_FIREBALL_NAME = "Farideh's Fireball"
FARIDEHS_FIREBALL_TEMPLATE_ID = "p2-b7-11-faridehs-fireball-v1"
FARIDEHS_FIREBALL_OP = "p2_b7_11_faridehs_fireball"
FARIDEHS_FIREBALL_HANDLER_ID = "choice.p2_b7_11.faridehs_fireball.v1"
FARIDEHS_FIREBALL_CAPABILITY = "spell.faridehs_fireball.damage_5_d20_table"
FARIDEHS_FIREBALL_EVENT = "p2.b7_11.faridehs_fireball.resolved"
FARIDEHS_FIREBALL_STATS_KEY = "p2_b7_11_faridehs_fireball_records"

FLUNK_NAME = "Flunk"
FLUNK_TEMPLATE_ID = "p2-b7-11-flunk-v1"
FLUNK_OP = "p2_b7_11_flunk"
FLUNK_HANDLER_ID = "choice.p2_b7_11.flunk.v1"
FLUNK_CAPABILITY = "spell.flunk.minus_x_7_minus_hand_size"
FLUNK_EVENT = "p2.b7_11.flunk.resolved"
FLUNK_STATS_KEY = "p2_b7_11_flunk_records"

P2_B7_11_OPS: frozenset[str] = frozenset(
    {
        FARIDEHS_FIREBALL_OP,
        FLUNK_OP,
    }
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
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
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


def _card_db(host_or_query: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        engine = getattr(host_or_query, "engine", None)
        card_db = getattr(engine, "card_db", None)
    return card_db


def _card_record(host_or_query: Any, card: Any) -> Any | None:
    db = _card_db(host_or_query)
    if db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id:
        lookup_oid = getattr(db, "by_oracle_id", None)
        if callable(lookup_oid):
            try:
                rec = lookup_oid(oracle_id)
                if rec is not None:
                    return rec
            except Exception:
                pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if name:
        lookup_name = getattr(db, "lookup", None)
        if callable(lookup_name):
            try:
                return lookup_name(name)
            except Exception:
                pass
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    rec = _card_record(host_or_query, card)
    if rec is not None:
        tl = getattr(rec, "type_line", None)
        if isinstance(tl, str) and tl:
            return tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    return ""


def _card_types(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset(), frozenset(), frozenset()
    types, subtypes, supertypes = type_parts(tl)
    return frozenset(types), frozenset(subtypes), frozenset(supertypes)


def _is_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    types, _subtypes, _supertypes = _card_types(host_or_query, card)
    return "creature" in types


def _is_planeswalker(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    types, _subtypes, _supertypes = _card_types(host_or_query, card)
    return "planeswalker" in types


def _is_creature_or_planeswalker(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    types, _subtypes, _supertypes = _card_types(host_or_query, card)
    return "creature" in types or "planeswalker" in types


def _card_by_ref_or_object_id(host_or_query: Any, target_ref: str) -> Any | None:
    if not target_ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None)
    if not isinstance(cards, Mapping):
        return None
    if target_ref in cards:
        return cards[target_ref]
    for card in cards.values():
        if getattr(card, "ref", None) == target_ref or getattr(card, "object_id", None) == target_ref:
            return card
    return None


def _active_seats_in_apnap(state: Any, active_seat: str) -> tuple[str, ...]:
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    players = getattr(state, "players", {}) or {}
    if not turn_order:
        turn_order = tuple(players.keys())
    if active_seat not in turn_order and turn_order:
        ordered = turn_order
    elif not turn_order:
        return ()
    else:
        ordered = apnap_order(turn_order, active_seat)
    result: list[str] = []
    for seat in ordered:
        pstate = players.get(seat)
        if pstate is not None and bool(getattr(pstate, "in_game", True)):
            result.append(seat)
    return tuple(result)


def _apply_damage_to_planeswalker(target: Any, amount: int) -> int:
    """Remove ``amount`` loyalty counters from a planeswalker, returning removed count."""
    if amount <= 0:
        return 0
    counters = getattr(target, "counters", None)
    if isinstance(counters, dict) and "loyalty" in counters:
        current = int(counters.get("loyalty", 0) or 0)
        new_val = max(0, current - amount)
        counters["loyalty"] = new_val
        return current - new_val
    loyalty = getattr(target, "loyalty", None)
    if isinstance(loyalty, int) and not isinstance(loyalty, bool):
        new_val = max(0, loyalty - amount)
        target.loyalty = new_val
        return loyalty - new_val
    if counters is None:
        counters = {}
        setattr(target, "counters", counters)
    counters["loyalty"] = 0
    return amount


def _roll_d20(sink: Any, *, source_ref: str, controller: str) -> int:
    """Roll a deterministic d20 using the repository's die-roll pipeline.

    Uses ``plan_replaced_game_die`` / ``publish_replaced_game_die`` when a live
    matching stack item is on top of the stack and the host supports it; falls
    back cleanly to ``plan_fixed_die_roll`` seeded from ``state.config.seed``.
    """
    state = _resolve_state(sink)
    stack = getattr(state, "stack", None) or ()
    top = stack[-1] if stack else None
    if (
        top is not None
        and getattr(top, "ref", None) == source_ref
        and getattr(top, "controller", None) == controller
        and callable(getattr(sink, "_log", None))
        and hasattr(state, "config")
    ):
        try:
            from ..rules.retained_die_roll import (
                plan_replaced_game_die,
                publish_replaced_game_die,
            )

            occurrence = plan_replaced_game_die(
                sink,
                top,
                sides=20,
                instruction_pointer=0,
            )
            publish_replaced_game_die(
                sink,
                top,
                occurrence,
                instruction_pointer=0,
            )
            return int(occurrence.single_result)
        except Exception:
            pass

    from ..rules.die_roll_occurrence import plan_fixed_die_roll

    config = getattr(state, "config", None)
    seed = getattr(config, "seed", 0)
    if not isinstance(seed, int) or isinstance(seed, bool):
        seed = 0
    instruction_key = f"{source_ref}|0" if source_ref else "p2_b7_11_faridehs_fireball|0"
    occurrence = plan_fixed_die_roll(
        20,
        seed=seed,
        instruction_key=instruction_key,
        seat=controller or "unknown",
    )
    return int(occurrence.single_result)


# ---------------------------------------------------------------------------
# Legal target queries
# ---------------------------------------------------------------------------

def legal_faridehs_fireball_target_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures and planeswalkers on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if _is_creature_or_planeswalker(host_or_query, card):
            ref = getattr(card, "ref", None) or getattr(card, "object_id", None)
            if isinstance(ref, str) and ref:
                refs.append(ref)
    return tuple(sorted(set(refs)))


def legal_flunk_target_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if _is_creature(host_or_query, card):
            ref = getattr(card, "ref", None) or getattr(card, "object_id", None)
            if isinstance(ref, str) and ref:
                refs.append(ref)
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FaridehsFireballIntent:
    """Resolve Farideh's Fireball: 5 damage to target, roll d20, 2 damage table."""

    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str

    def __post_init__(self) -> None:
        if not self.controller or not self.target_ref:
            raise SemanticNodeError("Farideh's Fireball requires controller and target_ref")


@dataclass(frozen=True, slots=True)
class FlunkIntent:
    """Resolve Flunk: target creature gets -X/-X until EOT (X = max(0, 7 - hand))."""

    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str

    def __post_init__(self) -> None:
        if not self.controller or not self.target_ref:
            raise SemanticNodeError("Flunk requires controller and target_ref")


P2_B7_11_INTENT_TYPES = (
    FaridehsFireballIntent,
    FlunkIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_faridehs_fireball(
    sink: Any,
    intent: FaridehsFireballIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_ref_or_object_id(sink, intent.target_ref)
    if (
        target is None
        or getattr(target, "zone", None) != "battlefield"
        or not _is_creature_or_planeswalker(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "fizzled": True,
            "reason": "target_illegal_on_resolution",
            "damage_dealt_to_target": 0,
            "d20_result": None,
            "player_damage": {},
            "turn_sequence": _current_turn_sequence(sink),
        }
        pstate = (getattr(state, "players", {}) or {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, FARIDEHS_FIREBALL_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            actor,
            FARIDEHS_FIREBALL_EVENT,
            f"{FARIDEHS_FIREBALL_NAME} fizzled because its target is no longer legal.",
            details,
        )
        return details

    is_pw = _is_planeswalker(sink, target)
    is_cr = _is_creature(sink, target)
    loyalty_removed = 0
    marked_before = int(getattr(target, "marked_damage", 0) or 0)
    marked_after = marked_before
    if is_cr:
        target.marked_damage = marked_before + 5
        marked_after = target.marked_damage
    elif is_pw:
        loyalty_removed = _apply_damage_to_planeswalker(target, 5)

    roll = _roll_d20(sink, source_ref=intent.source_ref, controller=actor)
    players = getattr(state, "players", {}) or {}
    seats = _active_seats_in_apnap(state, actor)
    if 1 <= roll <= 9:
        damaged_seats = seats
        branch = "1-9_each_player"
    else:
        damaged_seats = tuple(seat for seat in seats if seat != actor)
        branch = "10-20_each_opponent"

    player_damage: dict[str, int] = {}
    for seat in damaged_seats:
        pstate = players.get(seat)
        if pstate is None:
            continue
        before_life = int(getattr(pstate, "life", 0) or 0)
        pstate.life = before_life - 2
        player_damage[seat] = 2

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_is_creature": is_cr,
        "target_is_planeswalker": is_pw,
        "fizzled": False,
        "damage_dealt_to_target": 5,
        "marked_damage_before": marked_before,
        "marked_damage_after": marked_after,
        "loyalty_removed": loyalty_removed,
        "d20_result": roll,
        "branch": branch,
        "player_damage": player_damage,
        "turn_sequence": _current_turn_sequence(sink),
    }
    actor_pstate = players.get(actor)
    if actor_pstate is not None:
        _ensure_stats_list(actor_pstate, FARIDEHS_FIREBALL_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        FARIDEHS_FIREBALL_EVENT,
        f"{FARIDEHS_FIREBALL_NAME} dealt 5 damage to {intent.target_ref}, rolled {roll}, and hit {len(player_damage)} player(s) for 2.",
        details,
    )
    return details


def _execute_flunk(
    sink: Any,
    intent: FlunkIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    actor = intent.controller
    players = getattr(state, "players", {}) or {}
    target = _card_by_ref_or_object_id(sink, intent.target_ref)
    if (
        target is None
        or getattr(target, "zone", None) != "battlefield"
        or not _is_creature(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "fizzled": True,
            "reason": "target_illegal_on_resolution",
            "hand_size": None,
            "x_value": 0,
            "power_delta": 0,
            "toughness_delta": 0,
            "turn_sequence": _current_turn_sequence(sink),
        }
        actor_pstate = players.get(actor)
        if actor_pstate is not None:
            _ensure_stats_list(actor_pstate, FLUNK_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            actor,
            FLUNK_EVENT,
            f"{FLUNK_NAME} fizzled because its target is no longer a legal creature.",
            details,
        )
        return details

    target_controller = str(getattr(target, "controller", "") or "")
    target_pstate = players.get(target_controller)
    zones = getattr(target_pstate, "zones", None) if target_pstate is not None else None
    hand = zones.get("hand", ()) if isinstance(zones, Mapping) else ()
    hand_size = len(hand)
    # CR 107.1b: negative calculated X is treated as 0 for -X/-X.
    x_value = max(0, 7 - hand_size)
    power_delta = -x_value
    toughness_delta = -x_value

    anns = getattr(target, "annotations", None)
    if not isinstance(anns, dict):
        anns = dict(anns) if isinstance(anns, Mapping) else {}
        target.annotations = anns

    anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + power_delta
    anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + toughness_delta

    temp_mods = anns.get("temporary_modifiers")
    if not isinstance(temp_mods, list):
        temp_mods = []
        anns["temporary_modifiers"] = temp_mods
    temp_mods.append(
        {
            "source_ref": intent.source_ref,
            "power_delta": power_delta,
            "toughness_delta": toughness_delta,
            "duration": "until_end_of_turn",
            "source_tag": FLUNK_TEMPLATE_ID,
            "turn_sequence": _current_turn_sequence(sink),
        }
    )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_controller": target_controller,
        "fizzled": False,
        "hand_size": hand_size,
        "x_value": x_value,
        "power_delta": power_delta,
        "toughness_delta": toughness_delta,
        "turn_sequence": _current_turn_sequence(sink),
    }
    actor_pstate = players.get(actor)
    if actor_pstate is not None:
        _ensure_stats_list(actor_pstate, FLUNK_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        FLUNK_EVENT,
        f"{FLUNK_NAME} gave {intent.target_ref} {power_delta}/{toughness_delta} until end of turn (hand size {hand_size}).",
        details,
    )
    return details


def execute_p2_b7_11_intent(sink: Any, intent: Any) -> Any:
    if isinstance(intent, FaridehsFireballIntent):
        return _execute_faridehs_fireball(sink, intent)
    if isinstance(intent, FlunkIntent):
        return _execute_flunk(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b7-11 intent type: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_11_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    """Bind ``p2_b7_11_*`` stack effects with controller and source metadata."""
    op = raw_effect.get("op")
    if op not in P2_B7_11_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    bound["source_object_id"] = source_object_id
    return bound
