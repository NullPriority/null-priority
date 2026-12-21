"""Semantic runtime handler for Roar of Resistance (ONC):

    Creature tokens you control have haste.
    Whenever one or more creatures attack, you may pay {1}{R}. If you do,
    creatures attacking your opponents and/or planeswalkers they control
    get +2/+0 until end of turn.

Official rules references:
- CR 508.1 / 508.3d: Triggers once per declare-attackers event when one or
  more creatures attack (any player's creatures, not only the controller's).
- CR 603.5 / 608.2g: The optional {1}{R} payment is decided on resolution.
- CR 611.2a / 611.2c / 613.4c: Creatures attacking opponents and/or
  planeswalkers those opponents control as the ability resolves get +2/+0
  until end of turn (layer 7c). Creatures attacking the ability's controller
  or planeswalkers the controller controls do not receive the bonus.
- CR 514.2: Temporary +2/+0 modification expires at end of turn.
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

ROAR_OF_RESISTANCE_NAME = "Roar of Resistance"
ROAR_OF_RESISTANCE_ORACLE_ID = "a0753b28-e693-4f5b-a4e4-846e933058d3"
ROAR_OF_RESISTANCE_TEMPLATE_ID = (
    "roar-of-resistance-attack-pay-pump-opponents-v1"
)
ROAR_OF_RESISTANCE_OP = "roar_of_resistance_attack_pay_pump"
ROAR_OF_RESISTANCE_HANDLER_ID = (
    "choice.attack_pay_pump.roar_of_resistance.v1"
)
ROAR_OF_RESISTANCE_CAPABILITY = (
    "trigger.any_attack_optional_mana_pump_attacking_opponents"
)
ROAR_OF_RESISTANCE_EVENT = "attack_pay_pump.roar_of_resistance.resolved"
ROAR_OF_RESISTANCE_STATS_KEY = "roar_of_resistance_records"
ROAR_OF_RESISTANCE_BONUS_KEY = "roar_of_resistance_power_bonus_eot"
ROAR_OF_RESISTANCE_MANA_COST = "{1}{R}"
ROAR_OF_RESISTANCE_POWER_BONUS = 2
ROAR_OF_RESISTANCE_TOUGHNESS_BONUS = 0

ROAR_OF_RESISTANCE_OPS: frozenset[str] = frozenset({ROAR_OF_RESISTANCE_OP})

_GENERIC_SPEND_ORDER: tuple[str, ...] = ("C", "W", "U", "B", "G", "R")


# ---------------------------------------------------------------------------
# Intent
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RoarOfResistanceIntent:
    """Intent for Roar of Resistance's attack trigger resolution."""

    controller: str
    source_ref: str
    pay: bool = False
    turn_sequence: int | None = None
    phase: str = ""
    step: str = ""


ROAR_OF_RESISTANCE_INTENT_TYPES: tuple[type[Any], ...] = (
    RoarOfResistanceIntent,
)


# ---------------------------------------------------------------------------
# Classification, mana, and defender helpers
# ---------------------------------------------------------------------------


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    return []


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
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
        supertypes = frozenset(
            str(s).casefold() for s in (ann.get("supertypes") or ()) if s
        )
        return types, subtypes, supertypes
    return frozenset(), frozenset(), frozenset()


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


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types


def is_planeswalker_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "planeswalker" in types


def is_attacking_creature(host_or_query: Any, card: Any) -> bool:
    if not is_creature_on_battlefield(host_or_query, card):
        return False
    if bool(getattr(card, "attacking", False)):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and bool(ann.get("attacking")):
        return True
    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None) if state is not None else None
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, Mapping):
            ref = str(getattr(card, "ref", "") or "")
            oid = str(getattr(card, "object_id", "") or "")
            if (ref and ref in attackers) or (oid and oid in attackers):
                return True
        elif isinstance(attackers, (set, frozenset, list, tuple)):
            ref = str(getattr(card, "ref", "") or "")
            oid = str(getattr(card, "object_id", "") or "")
            if (ref and ref in attackers) or (oid and oid in attackers):
                return True
    return False


def _known_seats(host_or_query: Any) -> frozenset[str]:
    state = _resolve_state(host_or_query)
    if state is None:
        return frozenset()
    turn_order = getattr(state, "turn_order", None) or ()
    players = getattr(state, "players", None) or {}
    seats = {str(s) for s in turn_order if s}
    if isinstance(players, Mapping):
        seats.update(str(s) for s in players.keys() if s)
    return frozenset(seats)


def _attack_defender_info(host_or_query: Any, card: Any) -> tuple[str | None, str | None]:
    """Return ``(defender_player_seat, defender_planeswalker_ref)`` for ``card``.

    Reads standard combat/annotation fields without inventing missing data.
    If neither defender player nor planeswalker is specified, returns ``(None, None)``
    so callers fail closed.
    """
    ann = getattr(card, "annotations", None)
    ann_map = ann if isinstance(ann, Mapping) else {}

    pw_ref = (
        getattr(card, "attacking_planeswalker", None)
        or ann_map.get("attacking_planeswalker")
        or ann_map.get("defending_planeswalker")
    )
    if isinstance(pw_ref, str) and pw_ref.strip():
        return None, pw_ref.strip()

    player_seat = (
        getattr(card, "attacking_player", None)
        or getattr(card, "defending_player", None)
        or ann_map.get("attacking_player")
        or ann_map.get("defending_player")
    )
    if isinstance(player_seat, str) and player_seat.strip():
        return player_seat.strip(), None

    target = getattr(card, "attacking_target", None) or ann_map.get("attacking_target")
    if isinstance(target, str) and target.strip():
        cleaned = target.strip()
        if cleaned in _known_seats(host_or_query):
            return cleaned, None
        pw_card = _card_by_ref(host_or_query, cleaned)
        if pw_card is not None:
            return None, str(getattr(pw_card, "ref", cleaned))

    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None) if state is not None else None
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, Mapping):
            ref = str(getattr(card, "ref", "") or "")
            oid = str(getattr(card, "object_id", "") or "")
            entry = attackers.get(ref) if ref in attackers else attackers.get(oid)
            if isinstance(entry, Mapping):
                pw = entry.get("planeswalker_ref") or entry.get("attacking_planeswalker")
                if isinstance(pw, str) and pw.strip():
                    return None, pw.strip()
                pl = entry.get("player") or entry.get("defending_player")
                if isinstance(pl, str) and pl.strip():
                    return pl.strip(), None
                tgt = entry.get("defender") or entry.get("target")
                if isinstance(tgt, str) and tgt.strip():
                    cleaned = tgt.strip()
                    if cleaned in _known_seats(host_or_query):
                        return cleaned, None
                    return None, cleaned
            elif isinstance(entry, str) and entry.strip():
                cleaned = entry.strip()
                if cleaned in _known_seats(host_or_query):
                    return cleaned, None
                pw_card = _card_by_ref(host_or_query, cleaned)
                if pw_card is not None:
                    return None, str(getattr(pw_card, "ref", cleaned))
    return None, None


def roar_of_resistance_should_trigger(
    host_or_query: Any,
    source_card: Any,
    attacker_refs: Sequence[str],
) -> bool:
    """Return True iff Roar of Resistance should trigger on this declare-attackers event.

    Per official ruling: triggers whenever one or more creatures controlled by
    ANY player are declared attacking (once per declare-attackers step).
    """
    if source_card is None:
        return False
    if str(getattr(source_card, "zone", "") or "") != "battlefield":
        return False
    if bool(getattr(source_card, "phased_out", False)):
        return False
    return any(isinstance(ref, str) and bool(ref.strip()) for ref in attacker_refs)


def qualifies_for_roar_of_resistance_pump(
    host_or_query: Any,
    controller: str,
    card: Any,
) -> bool:
    """Return True iff ``card`` is a creature attacking an opponent of
    ``controller`` or a planeswalker controlled by an opponent of ``controller``.
    """
    if not controller or not is_attacking_creature(host_or_query, card):
        return False
    defender_player, defender_pw_ref = _attack_defender_info(host_or_query, card)
    if defender_pw_ref is not None:
        pw_card = _card_by_ref(host_or_query, defender_pw_ref)
        if pw_card is None or not is_planeswalker_on_battlefield(host_or_query, pw_card):
            return False
        pw_controller = _card_controller(pw_card)
        return bool(pw_controller) and pw_controller != controller
    if defender_player is not None:
        seats = _known_seats(host_or_query)
        if defender_player == controller:
            return False
        if seats and defender_player not in seats:
            return False
        return True
    return False


def roar_of_resistance_pump_target_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of all creatures qualifying for the +2/+0 pump."""
    refs = [
        str(getattr(card, "ref", "") or "")
        for card in _iter_state_cards(host_or_query)
        if qualifies_for_roar_of_resistance_pump(host_or_query, controller, card)
    ]
    return tuple(sorted(r for r in refs if r))


def _mana_pool_for(host_or_query: Any, seat: str) -> dict[str, int]:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return {}
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return {}
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return {}
    return {str(k).upper(): int(v) for k, v in pool.items() if int(v or 0) > 0}


def can_pay_roar_of_resistance_cost(host_or_query: Any, controller: str) -> bool:
    """Return True iff ``controller`` has at least {1}{R} in their mana pool."""
    pool = _mana_pool_for(host_or_query, controller)
    if pool.get("R", 0) < 1:
        return False
    total = sum(pool.values())
    return total >= 2


def _spend_roar_of_resistance_cost(pstate: Any) -> dict[str, int] | None:
    """Deduct {1}{R} from ``pstate.mana_pool`` deterministically.

    Spends 1 {R} first, then 1 generic mana in deterministic C/W/U/B/G/R order.
    Returns the spent mapping, or ``None`` (leaving pool untouched) if insufficient.
    """
    if pstate is None:
        return None
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict):
        return None
    if int(pool.get("R", 0) or 0) < 1:
        return None
    total = sum(int(v or 0) for v in pool.values() if int(v or 0) > 0)
    if total < 2:
        return None

    spent: dict[str, int] = {"R": 1}
    pool["R"] = int(pool.get("R", 0)) - 1
    for symbol in _GENERIC_SPEND_ORDER:
        if int(pool.get(symbol, 0) or 0) > 0:
            pool[symbol] = int(pool[symbol]) - 1
            spent[symbol] = spent.get(symbol, 0) + 1
            return spent
    # Fallback for any other non-standard pool key with positive mana.
    for symbol in sorted(pool.keys()):
        if int(pool.get(symbol, 0) or 0) > 0:
            pool[symbol] = int(pool[symbol]) - 1
            spent[symbol] = spent.get(symbol, 0) + 1
            return spent
    # Should be unreachable because total >= 2 was verified above.
    pool["R"] = int(pool.get("R", 0)) + 1
    return None


def roar_of_resistance_power_bonus_for_turn(
    host_or_query: Any,
    card: Any,
    turn_sequence: int | None = None,
) -> int:
    """Return total power bonus granted to ``card`` by Roar of Resistance on the turn."""
    if card is None:
        return 0
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return 0
    bonus_map = ann.get(ROAR_OF_RESISTANCE_BONUS_KEY)
    if not isinstance(bonus_map, Mapping):
        return 0
    turn_key = str(_current_turn_sequence(host_or_query, turn_sequence))
    return int(bonus_map.get(turn_key, 0) or 0)


# ---------------------------------------------------------------------------
# Execution & binding
# ---------------------------------------------------------------------------


def _execute_roar_of_resistance(
    sink: Any,
    intent: RoarOfResistanceIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{ROAR_OF_RESISTANCE_NAME}: missing game state")
    if not intent.controller:
        raise SemanticNodeError(f"{ROAR_OF_RESISTANCE_NAME}: missing controller")
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"{ROAR_OF_RESISTANCE_NAME}: unknown controller {intent.controller!r}"
        )

    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)
    turn_key = str(turn_seq)
    paid = False
    spent_mana: dict[str, int] = {}
    pumped_refs: list[str] = []

    if intent.pay:
        spent = _spend_roar_of_resistance_cost(pstate)
        if spent is None:
            raise SemanticNodeError(
                f"{ROAR_OF_RESISTANCE_NAME}: {intent.controller!r} lacks {ROAR_OF_RESISTANCE_MANA_COST}"
            )
        paid = True
        spent_mana = spent
        for ref in roar_of_resistance_pump_target_refs(sink, intent.controller):
            card = _card_by_ref(sink, ref)
            if card is None:
                continue
            ann = getattr(card, "annotations", None)
            if not isinstance(ann, dict):
                ann = dict(ann) if isinstance(ann, Mapping) else {}
                card.annotations = ann
            bonus_map = dict(ann.get(ROAR_OF_RESISTANCE_BONUS_KEY) or {})
            bonus_map[turn_key] = (
                int(bonus_map.get(turn_key, 0) or 0)
                + ROAR_OF_RESISTANCE_POWER_BONUS
            )
            ann[ROAR_OF_RESISTANCE_BONUS_KEY] = bonus_map
            pumped_refs.append(ref)

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "paid": paid,
        "mana_spent": dict(sorted(spent_mana.items())),
        "pumped_refs": tuple(pumped_refs),
        "power_bonus": ROAR_OF_RESISTANCE_POWER_BONUS if paid else 0,
        "toughness_bonus": ROAR_OF_RESISTANCE_TOUGHNESS_BONUS,
        "turn_sequence": turn_seq,
        "phase": intent.phase,
        "step": intent.step,
    }
    _ensure_stats_list(pstate, ROAR_OF_RESISTANCE_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        ROAR_OF_RESISTANCE_EVENT,
        (
            f"{ROAR_OF_RESISTANCE_NAME}: paid {ROAR_OF_RESISTANCE_MANA_COST}, "
            f"pumped {len(pumped_refs)} attacking creature(s) +2/+0 until end of turn"
            if paid
            else f"{ROAR_OF_RESISTANCE_NAME}: declined to pay {ROAR_OF_RESISTANCE_MANA_COST}"
        ),
        record,
    )
    return intent.controller, record


def execute_roar_of_resistance_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RoarOfResistanceIntent):
        return _execute_roar_of_resistance(sink, intent)
    raise TypeError(
        f"Unsupported roar_of_resistance intent: {type(intent).__name__}"
    )


def bind_roar_of_resistance_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in ROAR_OF_RESISTANCE_OPS:
        return None
    controller = str(
        raw_effect.get("controller") or getattr(item, "controller", "") or ""
    )
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        for key in ("pay", "turn_sequence", "phase", "step"):
            if key not in bound and key in item_ctx:
                bound[key] = item_ctx[key]
    return bound


__all__: Sequence[str] = (
    "ROAR_OF_RESISTANCE_BONUS_KEY",
    "ROAR_OF_RESISTANCE_CAPABILITY",
    "ROAR_OF_RESISTANCE_EVENT",
    "ROAR_OF_RESISTANCE_HANDLER_ID",
    "ROAR_OF_RESISTANCE_INTENT_TYPES",
    "ROAR_OF_RESISTANCE_MANA_COST",
    "ROAR_OF_RESISTANCE_NAME",
    "ROAR_OF_RESISTANCE_OP",
    "ROAR_OF_RESISTANCE_OPS",
    "ROAR_OF_RESISTANCE_ORACLE_ID",
    "ROAR_OF_RESISTANCE_POWER_BONUS",
    "ROAR_OF_RESISTANCE_STATS_KEY",
    "ROAR_OF_RESISTANCE_TEMPLATE_ID",
    "ROAR_OF_RESISTANCE_TOUGHNESS_BONUS",
    "RoarOfResistanceIntent",
    "bind_roar_of_resistance_effect",
    "can_pay_roar_of_resistance_cost",
    "execute_roar_of_resistance_intent",
    "is_attacking_creature",
    "is_creature_on_battlefield",
    "is_planeswalker_on_battlefield",
    "qualifies_for_roar_of_resistance_pump",
    "roar_of_resistance_power_bonus_for_turn",
    "roar_of_resistance_pump_target_refs",
    "roar_of_resistance_should_trigger",
)
