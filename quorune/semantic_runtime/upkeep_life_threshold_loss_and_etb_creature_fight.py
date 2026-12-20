"""Semantic runtime handlers for Vampire Lacerator (unconditional upkeep
trigger that loses 1 life at resolution unless an opponent has 10 or less life)
and Gruul Ragebeast (non-optional ETB trigger where the entering creature
fights target creature an opponent controls).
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

VAMPIRE_LACERATOR_NAME = "Vampire Lacerator"
VAMPIRE_LACERATOR_ORACLE_ID = "dc261758-0982-4b7d-9986-042c03cc8366"
VAMPIRE_LACERATOR_TEMPLATE_ID = "vampire-lacerator-upkeep-life-loss-v1"
VAMPIRE_LACERATOR_OP = "vampire_lacerator_upkeep_life_loss"
VAMPIRE_LACERATOR_HANDLER_ID = "choice.upkeep_life_gate.vampire_lacerator.v1"
VAMPIRE_LACERATOR_CAPABILITY = "trigger.upkeep.lose_life_unless_opponent_ten_or_less"
VAMPIRE_LACERATOR_EVENT = "upkeep_life_gate.vampire_lacerator.resolved"
VAMPIRE_LACERATOR_STATS_KEY = "vampire_lacerator_records"
VAMPIRE_LACERATOR_LIFE_LOSS = 1
VAMPIRE_LACERATOR_LIFE_THRESHOLD = 10

GRUUL_RAGEBEAST_NAME = "Gruul Ragebeast"
GRUUL_RAGEBEAST_ORACLE_ID = "e5fa93a3-0b2b-4477-ad3f-4fc1b325ca19"
GRUUL_RAGEBEAST_TEMPLATE_ID = "gruul-ragebeast-etb-fight-v1"
GRUUL_RAGEBEAST_OP = "gruul_ragebeast_etb_fight"
GRUUL_RAGEBEAST_HANDLER_ID = "choice.etb_creature_fight.gruul_ragebeast.v1"
GRUUL_RAGEBEAST_CAPABILITY = "trigger.etb_creature_fight_target_opponent_creature"
GRUUL_RAGEBEAST_EVENT = "etb_creature_fight.gruul_ragebeast.resolved"
GRUUL_RAGEBEAST_STATS_KEY = "gruul_ragebeast_records"
GRUUL_RAGEBEAST_DAMAGE_EVENTS_KEY = "gruul_ragebeast_damage_events"

UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_OPS: frozenset[str] = frozenset(
    {
        VAMPIRE_LACERATOR_OP,
        GRUUL_RAGEBEAST_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VampireLaceratorUpkeepIntent:
    """Intent for Vampire Lacerator: at the beginning of your upkeep, you lose
    1 life unless an opponent has 10 or less life. The threshold is checked
    only as the ability resolves (CR 608.2h).
    """

    controller: str
    source_ref: str
    turn_sequence: int | None = None


@dataclass(frozen=True)
class GruulRagebeastFightIntent:
    """Intent for Gruul Ragebeast: non-optional trigger when it or another
    creature you control enters; that creature fights target creature an
    opponent controls (CR 701.14a/b).
    """

    controller: str
    source_ref: str
    entering_creature_ref: str
    target_ref: str = ""
    had_target: bool = True
    removed_from_stack: bool = False
    turn_sequence: int | None = None


UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_INTENT_TYPES: tuple[type[Any], ...] = (
    VampireLaceratorUpkeepIntent,
    GruulRagebeastFightIntent,
)


# ---------------------------------------------------------------------------
# Shared state & card helpers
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


def _player_state(host_or_query: Any, seat: str) -> Any | None:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return None
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _is_active_player(pstate: Any) -> bool:
    if pstate is None:
        return False
    for flag in ("lost", "eliminated", "conceded", "has_lost"):
        if bool(getattr(pstate, flag, False)):
            return False
    return True


def _opponent_seats(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    if state is None or not controller:
        return ()
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        return ()
    seats: list[str] = []
    for seat, pstate in players.items():
        seat_str = str(seat)
        if seat_str == controller:
            continue
        if not _is_active_player(pstate):
            continue
        seats.append(seat_str)
    return tuple(sorted(seats))


def _card_ref_of(card: Any, fallback_idx: int = 0) -> str:
    for attr in ("ref", "object_id", "id", "logical_object_id"):
        val = getattr(card, attr, None)
        if val:
            return str(val)
    return f"card-{fallback_idx}"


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
    return frozenset(), frozenset(), frozenset()


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    """Return True iff ``card`` is currently on the battlefield, not phased
    out, and has the creature card type.
    """
    if card is None:
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    zone = str(getattr(card, "zone", "") or "").casefold()
    if zone != "battlefield":
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    if "creature" in types:
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        extra = ann.get("added_types")
        if isinstance(extra, (list, tuple, set, frozenset)):
            if any(str(t).casefold() == "creature" for t in extra):
                return True
    return False


def _card_has_keyword(card: Any, keyword: str) -> bool:
    needle = keyword.casefold()
    kws = getattr(card, "keywords", None)
    if isinstance(kws, (list, tuple, set, frozenset)):
        if any(str(k).casefold() == needle for k in kws):
            return True
    if bool(getattr(card, needle, False)):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get(needle, False)):
            return True
        ann_kws = ann.get("keywords")
        if isinstance(ann_kws, (list, tuple, set, frozenset)):
            if any(str(k).casefold() == needle for k in ann_kws):
                return True
    return False


def _card_power(host_or_query: Any, card: Any) -> int:
    if card is None:
        return 0
    raw_power = getattr(card, "power", None)
    if raw_power is None:
        rec = _card_record_for(host_or_query, card)
        raw_power = getattr(rec, "power", 0) if rec is not None else 0
    try:
        base = int(raw_power)
    except (TypeError, ValueError):
        base = 0
    bonus = getattr(card, "power_bonus_eot", 0)
    if isinstance(bonus, int) and not isinstance(bonus, bool):
        base += bonus
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        plus = counters.get("+1/+1", 0)
        minus = counters.get("-1/-1", 0)
        if isinstance(plus, int) and not isinstance(plus, bool):
            base += plus
        if isinstance(minus, int) and not isinstance(minus, bool):
            base -= minus
    return base


# ---------------------------------------------------------------------------
# Vampire Lacerator helpers & executor
# ---------------------------------------------------------------------------


def any_opponent_at_or_below_life(
    host_or_query: Any,
    controller: str,
    threshold: int = VAMPIRE_LACERATOR_LIFE_THRESHOLD,
) -> tuple[bool, tuple[str, ...]]:
    """Return ``(matched, qualifying_opponent_seats)`` for active opponents
    whose life total is less than or equal to ``threshold``.
    """
    qualifying: list[str] = []
    for seat in _opponent_seats(host_or_query, controller):
        pstate = _player_state(host_or_query, seat)
        if pstate is None:
            continue
        life = getattr(pstate, "life", None)
        if isinstance(life, int) and not isinstance(life, bool) and life <= threshold:
            qualifying.append(seat)
    return bool(qualifying), tuple(qualifying)


def execute_vampire_lacerator_upkeep_life_loss(
    sink: Any,
    intent: VampireLaceratorUpkeepIntent,
) -> dict[str, Any]:
    """Execute Vampire Lacerator's upkeep trigger at resolution (CR 608.2h).

    Checks whether any active opponent has 10 or less life ONLY at resolution.
    If none do, the controller loses 1 life (CR 119.3).
    """
    if not isinstance(intent, VampireLaceratorUpkeepIntent):
        raise SemanticNodeError(
            f"{VAMPIRE_LACERATOR_NAME}: expected VampireLaceratorUpkeepIntent"
        )
    if not intent.controller:
        raise SemanticNodeError(f"{VAMPIRE_LACERATOR_NAME}: missing controller")

    cur_turn = _current_turn_sequence(sink, intent.turn_sequence)
    opponent_low, qualifying_opponents = any_opponent_at_or_below_life(
        sink,
        intent.controller,
        threshold=VAMPIRE_LACERATOR_LIFE_THRESHOLD,
    )

    pstate = _player_state(sink, intent.controller)
    life_before = int(getattr(pstate, "life", 0)) if pstate is not None else 0
    life_lost = 0
    if not opponent_low and pstate is not None:
        life_lost = VAMPIRE_LACERATOR_LIFE_LOSS
        pstate.life = life_before - life_lost
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            stats = {}
            try:
                setattr(pstate, "stats", stats)
            except Exception:
                stats = None
        if isinstance(stats, dict):
            by_turn = stats.get("life_lost_by_turn")
            if not isinstance(by_turn, dict):
                by_turn = {}
                stats["life_lost_by_turn"] = by_turn
            key = str(cur_turn)
            by_turn[key] = int(by_turn.get(key, 0) or 0) + life_lost
    elif not opponent_low:
        life_lost = VAMPIRE_LACERATOR_LIFE_LOSS

    life_after = int(getattr(pstate, "life", life_before - life_lost)) if pstate is not None else 0

    record: dict[str, Any] = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "turn_sequence": cur_turn,
        "opponent_at_or_below_ten": opponent_low,
        "qualifying_opponents": qualifying_opponents,
        "life_before": life_before,
        "life_lost": life_lost,
        "life_after": life_after,
    }

    if pstate is not None:
        records = _ensure_stats_list(pstate, VAMPIRE_LACERATOR_STATS_KEY)
        records.append(record)

    summary = (
        f"{VAMPIRE_LACERATOR_NAME}: no life lost ({', '.join(qualifying_opponents)} at 10 or less life)."
        if opponent_low
        else f"{VAMPIRE_LACERATOR_NAME}: {intent.controller} lost {life_lost} life."
    )
    _log_event(sink, intent.controller, VAMPIRE_LACERATOR_EVENT, summary, record)
    return record


# ---------------------------------------------------------------------------
# Gruul Ragebeast helpers & executor
# ---------------------------------------------------------------------------


def is_legal_opponent_creature_target(
    host_or_query: Any,
    controller: str,
    card: Any,
) -> bool:
    """Return True iff ``card`` is a legal target for Gruul Ragebeast's trigger:
    a creature on the battlefield (not phased out), controlled by an opponent
    of ``controller``, without shroud or hexproof.
    """
    if not is_creature_on_battlefield(host_or_query, card):
        return False
    card_ctrl = _card_controller(card)
    if not card_ctrl or card_ctrl == controller:
        return False
    if _card_has_keyword(card, "shroud") or _card_has_keyword(card, "hexproof"):
        return False
    return True


def legal_opponent_creature_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of all creatures opponents control that can legally
    be targeted by Gruul Ragebeast's trigger.
    """
    refs: list[str] = []
    for idx, card in enumerate(_iter_state_cards(host_or_query)):
        if is_legal_opponent_creature_target(host_or_query, controller, card):
            refs.append(_card_ref_of(card, idx))
    return tuple(sorted(refs))


def _record_noncombat_damage_to_creature(
    card: Any,
    *,
    source_ref: str,
    amount: int,
    turn_sequence: int,
) -> int:
    """Apply ``amount`` noncombat fight damage to ``card`` (CR 120.3, CR 701.14a).
    Returns the actual damage dealt (0 if amount <= 0).
    """
    dealt = max(0, int(amount))
    if dealt > 0:
        for attr in ("damage", "marked_damage", "damage_marked"):
            current = getattr(card, attr, None)
            if isinstance(current, int) and not isinstance(current, bool):
                setattr(card, attr, current + dealt)
                break
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = {}
        try:
            setattr(card, "annotations", ann)
        except Exception:
            ann = None
    if ann is not None and dealt > 0:
        events = ann.get(GRUUL_RAGEBEAST_DAMAGE_EVENTS_KEY)
        if not isinstance(events, list):
            events = []
            ann[GRUUL_RAGEBEAST_DAMAGE_EVENTS_KEY] = events
        events.append(
            {
                "source_ref": source_ref,
                "amount": dealt,
                "is_combat_damage": False,
                "turn_sequence": turn_sequence,
            }
        )
    return dealt


def execute_gruul_ragebeast_etb_fight(
    sink: Any,
    intent: GruulRagebeastFightIntent,
) -> dict[str, Any]:
    """Execute Gruul Ragebeast's ETB fight trigger.

    Enforces all three Scryfall rulings:
    - Non-optional; if no opponent controls a legal creature at trigger time,
      the ability is removed from the stack (no fight, no damage).
    - If the target creature is illegal or gone at resolution, the ability
      fizzles and neither creature deals or takes damage (CR 608.2b).
    - If the entering creature is no longer on the battlefield (or no longer a
      creature) at resolution, the fight does not happen and neither creature
      deals or takes damage (CR 701.14b).
    """
    if not isinstance(intent, GruulRagebeastFightIntent):
        raise SemanticNodeError(
            f"{GRUUL_RAGEBEAST_NAME}: expected GruulRagebeastFightIntent"
        )
    if not intent.controller:
        raise SemanticNodeError(f"{GRUUL_RAGEBEAST_NAME}: missing controller")

    cur_turn = _current_turn_sequence(sink, intent.turn_sequence)
    entering_ref = intent.entering_creature_ref or intent.source_ref
    target_ref = intent.target_ref

    fought = False
    fizzled = False
    outcome = ""
    entering_dealt = 0
    target_dealt = 0

    if intent.removed_from_stack or not intent.had_target or not target_ref:
        outcome = "removed_from_stack_no_legal_target"
    else:
        target_card = _card_by_ref(sink, target_ref)
        if not is_legal_opponent_creature_target(sink, intent.controller, target_card):
            fizzled = True
            outcome = "target_illegal_at_resolution"
        else:
            entering_card = _card_by_ref(sink, entering_ref)
            if not is_creature_on_battlefield(sink, entering_card):
                outcome = "entering_creature_missing_at_resolution"
            else:
                entering_power = _card_power(sink, entering_card)
                target_power = _card_power(sink, target_card)
                # Simultaneous damage per CR 701.14a.
                entering_dealt = _record_noncombat_damage_to_creature(
                    target_card,
                    source_ref=entering_ref,
                    amount=entering_power,
                    turn_sequence=cur_turn,
                )
                target_dealt = _record_noncombat_damage_to_creature(
                    entering_card,
                    source_ref=target_ref,
                    amount=target_power,
                    turn_sequence=cur_turn,
                )
                fought = True
                outcome = "fought"

    record: dict[str, Any] = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "entering_creature_ref": entering_ref,
        "target_ref": target_ref,
        "turn_sequence": cur_turn,
        "fought": fought,
        "fizzled": fizzled,
        "removed_from_stack": bool(intent.removed_from_stack or not intent.had_target),
        "outcome": outcome,
        "entering_dealt_damage": entering_dealt,
        "target_dealt_damage": target_dealt,
        "is_combat_damage": False,
    }

    pstate = _player_state(sink, intent.controller)
    if pstate is not None:
        records = _ensure_stats_list(pstate, GRUUL_RAGEBEAST_STATS_KEY)
        records.append(record)

    summary = (
        f"{GRUUL_RAGEBEAST_NAME}: {entering_ref} fought {target_ref} "
        f"({entering_dealt} / {target_dealt} damage)."
        if fought
        else f"{GRUUL_RAGEBEAST_NAME}: fight did not happen ({outcome})."
    )
    _log_event(sink, intent.controller, GRUUL_RAGEBEAST_EVENT, summary, record)
    return record


# ---------------------------------------------------------------------------
# Unified runtime dispatch & binding exports
# ---------------------------------------------------------------------------


def execute_upkeep_life_threshold_loss_and_etb_creature_fight_intent(
    sink: Any,
    intent: Any,
) -> dict[str, Any]:
    if isinstance(intent, VampireLaceratorUpkeepIntent):
        return execute_vampire_lacerator_upkeep_life_loss(sink, intent)
    if isinstance(intent, GruulRagebeastFightIntent):
        return execute_gruul_ragebeast_etb_fight(sink, intent)
    raise SemanticNodeError(
        f"Unsupported upkeep_life_threshold_loss_and_etb_creature_fight intent: {type(intent).__name__}"
    )


def bind_upkeep_life_threshold_loss_and_etb_creature_fight_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == VAMPIRE_LACERATOR_OP:
        if isinstance(item_ctx, Mapping) and "turn_sequence" not in bound and "turn_sequence" in item_ctx:
            bound["turn_sequence"] = item_ctx["turn_sequence"]
    elif op == GRUUL_RAGEBEAST_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "entering_creature_ref",
                "target_ref",
                "had_target",
                "removed_from_stack",
                "turn_sequence",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "entering_creature_ref" not in bound or not bound["entering_creature_ref"]:
            bound["entering_creature_ref"] = source_ref
        if "target_ref" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_ref"] = str(item_targets[0])
    return bound


__all__: Sequence[str] = (
    "GRUUL_RAGEBEAST_CAPABILITY",
    "GRUUL_RAGEBEAST_DAMAGE_EVENTS_KEY",
    "GRUUL_RAGEBEAST_EVENT",
    "GRUUL_RAGEBEAST_HANDLER_ID",
    "GRUUL_RAGEBEAST_NAME",
    "GRUUL_RAGEBEAST_OP",
    "GRUUL_RAGEBEAST_ORACLE_ID",
    "GRUUL_RAGEBEAST_STATS_KEY",
    "GRUUL_RAGEBEAST_TEMPLATE_ID",
    "GruulRagebeastFightIntent",
    "UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_INTENT_TYPES",
    "UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_OPS",
    "VAMPIRE_LACERATOR_CAPABILITY",
    "VAMPIRE_LACERATOR_EVENT",
    "VAMPIRE_LACERATOR_HANDLER_ID",
    "VAMPIRE_LACERATOR_LIFE_LOSS",
    "VAMPIRE_LACERATOR_LIFE_THRESHOLD",
    "VAMPIRE_LACERATOR_NAME",
    "VAMPIRE_LACERATOR_OP",
    "VAMPIRE_LACERATOR_ORACLE_ID",
    "VAMPIRE_LACERATOR_STATS_KEY",
    "VAMPIRE_LACERATOR_TEMPLATE_ID",
    "VampireLaceratorUpkeepIntent",
    "any_opponent_at_or_below_life",
    "bind_upkeep_life_threshold_loss_and_etb_creature_fight_effect",
    "execute_gruul_ragebeast_etb_fight",
    "execute_upkeep_life_threshold_loss_and_etb_creature_fight_intent",
    "execute_vampire_lacerator_upkeep_life_loss",
    "is_creature_on_battlefield",
    "is_legal_opponent_creature_target",
    "legal_opponent_creature_refs",
)
