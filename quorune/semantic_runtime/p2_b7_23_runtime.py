"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-323`` (``p2-b7-23``).

Cards covered:
1. Draconic Roar (Instant, {1}{R})
   - ``As an additional cost to cast this spell, you may reveal a Dragon card
     from your hand.``
   - ``Draconic Roar deals 3 damage to target creature. If you revealed a Dragon
     card or controlled a Dragon as you cast this spell, Draconic Roar deals 3
     damage to that creature's controller.``

2. Riddle of Lightning (Instant, {3}{R}{R})
   - ``Choose any target. Scry 3, then reveal the top card of your library.
     Riddle of Lightning deals damage equal to that card's mana value to that
     permanent or player.``
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DRACONIC_ROAR_NAME = "Draconic Roar"
DRACONIC_ROAR_REVEAL_TEMPLATE_ID = "p2-b7-23-draconic-roar-reveal-cost-v1"
DRACONIC_ROAR_REVEAL_OP = "p2_b7_23_draconic_roar_reveal_cost"
DRACONIC_ROAR_REVEAL_HANDLER_ID = "choice.p2_b7_23.draconic_roar_reveal_cost.v1"
DRACONIC_ROAR_REVEAL_CAPABILITY = "casting.additional_cost.draconic_roar_reveal_dragon"
DRACONIC_ROAR_REVEAL_EVENT = "p2.b7_23.draconic_roar_reveal_cost.resolved"

DRACONIC_ROAR_TEMPLATE_ID = "p2-b7-23-draconic-roar-v1"
DRACONIC_ROAR_OP = "p2_b7_23_draconic_roar"
DRACONIC_ROAR_HANDLER_ID = "choice.p2_b7_23.draconic_roar.v1"
DRACONIC_ROAR_CAPABILITY = "spell.draconic_roar.damage_creature_conditional_controller"
DRACONIC_ROAR_EVENT = "p2.b7_23.draconic_roar.resolved"
DRACONIC_ROAR_RIDER_KEY = "p2_b7_23_draconic_roar_cast_riders"
DRACONIC_ROAR_STATS_KEY = "p2_b7_23_draconic_roar_records"
DRACONIC_ROAR_DAMAGE = 3
DRACONIC_ROAR_BONUS_DAMAGE = 3

RIDDLE_OF_LIGHTNING_NAME = "Riddle of Lightning"
RIDDLE_OF_LIGHTNING_TEMPLATE_ID = "p2-b7-23-riddle-of-lightning-v1"
RIDDLE_OF_LIGHTNING_OP = "p2_b7_23_riddle_of_lightning"
RIDDLE_OF_LIGHTNING_HANDLER_ID = "choice.p2_b7_23.riddle_of_lightning.v1"
RIDDLE_OF_LIGHTNING_CAPABILITY = "spell.riddle_of_lightning.scry_reveal_damage"
RIDDLE_OF_LIGHTNING_EVENT = "p2.b7_23.riddle_of_lightning.resolved"
RIDDLE_OF_LIGHTNING_STATS_KEY = "p2_b7_23_riddle_of_lightning_records"
RIDDLE_OF_LIGHTNING_SCRY_AMOUNT = 3

P2_B7_23_OPS: frozenset[str] = frozenset(
    {
        DRACONIC_ROAR_REVEAL_OP,
        DRACONIC_ROAR_OP,
        RIDDLE_OF_LIGHTNING_OP,
    }
)

_ANY_TARGET_PERMANENT_TYPES: frozenset[str] = frozenset({"creature", "planeswalker", "battle"})
_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _player_state(host_or_query: Any, seat: str) -> Any | None:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    return players.get(seat)


def _ensure_stats_list(pstate: Any, key: str) -> list[Any]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_oid_by_ref(host_or_query: Any, ref: str) -> str | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for oid, card in cards.items():
        if getattr(card, "ref", None) == ref:
            return str(oid)
    return None


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id and hasattr(card_db, "by_oracle_id"):
        try:
            rec = card_db.by_oracle_id(oracle_id)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl.strip():
            return rec_tl
    return ""


def _card_types_and_subtypes(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str]]:
    type_line = _card_type_line(host_or_query, card)
    if type_line:
        types, subtypes, _supertypes = type_parts(type_line)
        return frozenset(types), frozenset(subtypes)
    annotations = getattr(card, "annotations", None)
    types_set: set[str] = set()
    subtypes_set: set[str] = set()
    if isinstance(annotations, Mapping):
        for t in annotations.get("types") or ():
            types_set.add(str(t).strip().lower())
        for st in annotations.get("subtypes") or ():
            subtypes_set.add(str(st).strip().lower())
    return frozenset(types_set), frozenset(subtypes_set)


def _is_creature(host_or_query: Any, card: Any) -> bool:
    types, _subtypes = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def _is_dragon(host_or_query: Any, card: Any) -> bool:
    _types, subtypes = _card_types_and_subtypes(host_or_query, card)
    return "dragon" in subtypes


def _is_any_target_permanent(host_or_query: Any, card: Any) -> bool:
    types, _subtypes = _card_types_and_subtypes(host_or_query, card)
    return bool(types & _ANY_TARGET_PERMANENT_TYPES)


def _parse_mana_cost_value(mana_cost: str) -> int:
    total = 0
    for sym in _MANA_SYMBOL_RE.findall(mana_cost or ""):
        token = sym.strip().upper()
        if not token or token in {"X", "Y", "Z"}:
            continue
        if token.isdigit():
            total += int(token)
        elif "/" in token:
            parts = [p for p in token.split("/") if p]
            if any(p == "2" for p in parts):
                total += 2
            else:
                total += 1
        else:
            total += 1
    return total


def card_mana_value(host_or_query: Any, card: Any) -> int:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and "mana_value" in annotations:
        raw = annotations["mana_value"]
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            return max(0, int(raw))
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            raw = getattr(rec, attr, None)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                return max(0, int(raw))
        mana_cost = getattr(rec, "mana_cost", None)
        if isinstance(mana_cost, str) and mana_cost.strip():
            return _parse_mana_cost_value(mana_cost)
    if isinstance(annotations, Mapping):
        mana_cost = annotations.get("mana_cost")
        if isinstance(mana_cost, str) and mana_cost.strip():
            return _parse_mana_cost_value(mana_cost)
    return 0


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))


def _deal_damage_to_permanent(
    host_or_query: Any,
    card: Any,
    amount: int,
) -> tuple[bool, str]:
    if amount <= 0:
        return True, "zero_damage"
    types, _subtypes = _card_types_and_subtypes(host_or_query, card)
    if "creature" in types:
        current = int(getattr(card, "marked_damage", 0) or 0)
        card.marked_damage = current + amount
        return True, "creature_damaged"
    if "planeswalker" in types:
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict) and "loyalty" in counters:
            counters["loyalty"] = max(0, int(counters["loyalty"]) - amount)
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, dict) and "loyalty" in annotations:
            annotations["loyalty"] = max(0, int(annotations["loyalty"]) - amount)
        card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + amount
        return True, "planeswalker_damaged"
    if "battle" in types:
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict) and "defense" in counters:
            counters["defense"] = max(0, int(counters["defense"]) - amount)
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, dict) and "defense" in annotations:
            annotations["defense"] = max(0, int(annotations["defense"]) - amount)
        card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + amount
        return True, "battle_damaged"
    return False, "illegal_permanent_type"


# ---------------------------------------------------------------------------
# Query helpers for choices
# ---------------------------------------------------------------------------

def draconic_roar_dragon_hand_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    pstate = _player_state(host_or_query, controller)
    if pstate is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    hand = list((getattr(pstate, "zones", None) or {}).get("hand") or ())
    refs: list[str] = []
    for oid in hand:
        card = cards.get(str(oid)) or cards.get(oid)
        if card is None:
            continue
        if _is_dragon(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(refs)


def draconic_roar_controls_dragon(
    host_or_query: Any,
    controller: str,
) -> bool:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if _is_dragon(host_or_query, card):
            return True
    return False


def draconic_roar_legal_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys(), key=str):
        card = cards[oid]
        if getattr(card, "zone", None) != "battlefield":
            continue
        if _is_creature(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(refs)


def draconic_roar_cast_rider(
    host_or_query: Any,
    controller: str,
    source_ref: str,
) -> Mapping[str, Any] | None:
    pstate = _player_state(host_or_query, controller)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return None
    riders = stats.get(DRACONIC_ROAR_RIDER_KEY)
    if not isinstance(riders, Mapping):
        return None
    rider = riders.get(source_ref)
    return rider if isinstance(rider, Mapping) else None


def riddle_legal_target_tokens(host_or_query: Any) -> tuple[str, ...]:
    """Return encoded any-target tokens: ``player:<seat>`` and ``card:<ref>``."""
    state = _resolve_state(host_or_query)
    tokens: list[str] = []
    turn_order = getattr(state, "turn_order", None) or ()
    players = getattr(state, "players", None) or {}
    seats = list(turn_order) if turn_order else sorted(players.keys(), key=str)
    for seat in seats:
        pstate = players.get(seat)
        if pstate is not None and getattr(pstate, "in_game", True):
            tokens.append(f"player:{seat}")
    cards = getattr(state, "cards", None) or {}
    for oid in sorted(cards.keys(), key=str):
        card = cards[oid]
        if getattr(card, "zone", None) != "battlefield":
            continue
        if _is_any_target_permanent(host_or_query, card):
            tokens.append(f"card:{card.ref}")
    return tuple(tokens)


def riddle_top_library_refs(
    host_or_query: Any,
    controller: str,
    count: int = RIDDLE_OF_LIGHTNING_SCRY_AMOUNT,
) -> tuple[str, ...]:
    """Return up to ``count`` top library card refs in top-first order."""
    state = _resolve_state(host_or_query)
    pstate = _player_state(host_or_query, controller)
    if pstate is None or count <= 0:
        return ()
    cards = getattr(state, "cards", None) or {}
    library = list((getattr(pstate, "zones", None) or {}).get("library") or ())
    if not library:
        return ()
    slice_oids = list(reversed(library[-count:]))
    refs: list[str] = []
    for oid in slice_oids:
        card = cards.get(str(oid)) or cards.get(oid)
        if card is not None:
            refs.append(str(card.ref))
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DraconicRoarRevealCostIntent:
    controller: str
    source_ref: str
    revealed_dragon_ref: str | None = None
    controlled_dragon_on_cast: bool = False


@dataclass(frozen=True)
class DraconicRoarIntent:
    controller: str
    source_ref: str
    target_ref: str | None = None
    revealed_dragon: bool = False
    revealed_dragon_ref: str | None = None
    controlled_dragon_on_cast: bool = False
    damage: int = DRACONIC_ROAR_DAMAGE
    bonus_damage: int = DRACONIC_ROAR_BONUS_DAMAGE


@dataclass(frozen=True)
class RiddleOfLightningIntent:
    controller: str
    source_ref: str
    target_kind: str = ""
    target_ref: str | None = None
    target_seat: str | None = None
    scry_amount: int = RIDDLE_OF_LIGHTNING_SCRY_AMOUNT
    top_order: tuple[str, ...] = ()
    bottom_order: tuple[str, ...] = ()


P2_B7_23_INTENT_TYPES: tuple[type[Any], ...] = (
    DraconicRoarRevealCostIntent,
    DraconicRoarIntent,
    RiddleOfLightningIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_draconic_roar_reveal_cost(
    sink: Any,
    intent: DraconicRoarRevealCostIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    cards = getattr(state, "cards", None) or {}
    pstate = _player_state(sink, intent.controller)

    revealed_valid = False
    revealed_name: str | None = None
    if intent.revealed_dragon_ref:
        card = _card_by_ref(sink, intent.revealed_dragon_ref)
        if (
            card is not None
            and getattr(card, "zone", None) == "hand"
            and getattr(card, "controller", None) == intent.controller
            and _is_dragon(sink, card)
        ):
            revealed_valid = True
            revealed_name = str(getattr(card, "printed_name", None) or "")
        elif card is not None and str(card.ref) == intent.revealed_dragon_ref and _is_dragon(sink, card):
            revealed_valid = True
            revealed_name = str(getattr(card, "printed_name", None) or "")

    controlled_on_cast = bool(
        intent.controlled_dragon_on_cast
        or draconic_roar_controls_dragon(sink, intent.controller)
    )

    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            stats = {}
            setattr(pstate, "stats", stats)
        riders = stats.get(DRACONIC_ROAR_RIDER_KEY)
        if not isinstance(riders, dict):
            riders = {}
            stats[DRACONIC_ROAR_RIDER_KEY] = riders
        riders[intent.source_ref] = {
            "revealed_dragon": revealed_valid,
            "revealed_dragon_ref": intent.revealed_dragon_ref if revealed_valid else None,
            "revealed_dragon_name": revealed_name if revealed_valid else None,
            "controlled_dragon_on_cast": controlled_on_cast,
        }

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "revealed_dragon": revealed_valid,
        "controlled_dragon_on_cast": controlled_on_cast,
    }
    if revealed_valid and revealed_name:
        details["revealed_dragon_name"] = revealed_name
    _log_event(
        sink,
        intent.controller,
        DRACONIC_ROAR_REVEAL_EVENT,
        f"{DRACONIC_ROAR_NAME}: additional cost resolved (revealed={revealed_valid}, controlled={controlled_on_cast})",
        details,
    )
    return intent.controller, details


def _execute_draconic_roar(
    sink: Any,
    intent: DraconicRoarIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)

    rider = draconic_roar_cast_rider(sink, intent.controller, intent.source_ref)
    revealed_dragon = bool(
        intent.revealed_dragon
        or (rider.get("revealed_dragon") if rider else False)
    )
    controlled_on_cast = bool(
        intent.controlled_dragon_on_cast
        or (rider.get("controlled_dragon_on_cast") if rider else False)
    )

    creature_damage_dealt = 0
    controller_damage_dealt = 0
    damaged_controller_seat: str | None = None
    reason = "resolved"

    target_card = _card_by_ref(sink, intent.target_ref or "") if intent.target_ref else None
    if (
        target_card is None
        or getattr(target_card, "zone", None) != "battlefield"
        or not _is_creature(sink, target_card)
    ):
        reason = "target_illegal_or_missing"
    else:
        target_controller = str(getattr(target_card, "controller", "") or "")
        if intent.damage > 0:
            _deal_damage_to_permanent(sink, target_card, intent.damage)
            creature_damage_dealt = intent.damage
        if revealed_dragon or controlled_on_cast:
            target_pstate = players.get(target_controller)
            if target_pstate is not None and intent.bonus_damage > 0:
                target_pstate.life = int(target_pstate.life) - intent.bonus_damage
                controller_damage_dealt = intent.bonus_damage
                damaged_controller_seat = target_controller
                reason = "dealt_damage_and_bonus"
            else:
                reason = "dealt_damage_only"
        else:
            reason = "dealt_damage_only"

    # Consume cast rider if stored (CR 400.7).
    if pstate is not None and isinstance(getattr(pstate, "stats", None), dict):
        riders = pstate.stats.get(DRACONIC_ROAR_RIDER_KEY)
        if isinstance(riders, dict):
            riders.pop(intent.source_ref, None)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "revealed_dragon": revealed_dragon,
        "controlled_dragon_on_cast": controlled_on_cast,
        "creature_damage_dealt": creature_damage_dealt,
        "controller_damage_dealt": controller_damage_dealt,
        "damaged_controller_seat": damaged_controller_seat,
        "reason": reason,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, DRACONIC_ROAR_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        DRACONIC_ROAR_EVENT,
        f"{DRACONIC_ROAR_NAME}: {creature_damage_dealt} damage to creature, {controller_damage_dealt} to controller",
        details,
    )
    return intent.controller, details


def _execute_riddle_of_lightning(
    sink: Any,
    intent: RiddleOfLightningIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    cards = getattr(state, "cards", None) or {}
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)

    scried_count = 0
    kept_top_count = 0
    bottomed_count = 0
    revealed_ref: str | None = None
    revealed_name: str | None = None
    revealed_mana_value = 0
    damage_dealt = 0
    reason = "resolved"

    if pstate is not None:
        library = (getattr(pstate, "zones", None) or {}).get("library")
        if isinstance(library, list) and library:
            scry_n = min(max(0, intent.scry_amount), len(library))
            if scry_n > 0:
                original_top_oids = list(reversed(library[-scry_n:]))
                del library[-scry_n:]
                scried_count = len(original_top_oids)

                ref_to_oid: dict[str, str] = {}
                for oid in original_top_oids:
                    card = cards.get(str(oid)) or cards.get(oid)
                    if card is not None:
                        ref_to_oid[str(card.ref)] = oid

                bottom_oids: list[str] = []
                seen: set[str] = set()
                for ref in intent.bottom_order:
                    oid = ref_to_oid.get(ref)
                    if oid is not None and oid not in seen:
                        bottom_oids.append(oid)
                        seen.add(oid)

                top_oids: list[str] = []
                for ref in intent.top_order:
                    oid = ref_to_oid.get(ref)
                    if oid is not None and oid not in seen:
                        top_oids.append(oid)
                        seen.add(oid)

                for oid in original_top_oids:
                    if oid not in seen:
                        top_oids.append(oid)
                        seen.add(oid)

                # Bottom group: bottom_oids[0] on top of bottom group, bottom_oids[-1] at index 0.
                if bottom_oids:
                    library[0:0] = list(reversed(bottom_oids))
                # Top group: top_oids[0] at library[-1] (very top of library).
                if top_oids:
                    library.extend(reversed(top_oids))

                kept_top_count = len(top_oids)
                bottomed_count = len(bottom_oids)

            if library:
                top_oid = library[-1]
                top_card = cards.get(str(top_oid)) or cards.get(top_oid)
                if top_card is not None:
                    revealed_ref = str(top_card.ref)
                    revealed_name = str(getattr(top_card, "printed_name", None) or "")
                    revealed_mana_value = card_mana_value(sink, top_card)
        else:
            reason = "library_empty"

    # Apply damage equal to revealed card's mana value to target permanent or player.
    target_kind = intent.target_kind
    if target_kind == "player" and intent.target_seat:
        target_pstate = players.get(intent.target_seat)
        if target_pstate is not None and getattr(target_pstate, "in_game", True):
            if revealed_mana_value > 0:
                target_pstate.life = int(target_pstate.life) - revealed_mana_value
                damage_dealt = revealed_mana_value
            if reason == "resolved":
                reason = "damaged_player"
        else:
            reason = "target_illegal_or_missing"
    elif target_kind == "card" and intent.target_ref:
        target_card = _card_by_ref(sink, intent.target_ref)
        if (
            target_card is not None
            and getattr(target_card, "zone", None) == "battlefield"
            and _is_any_target_permanent(sink, target_card)
        ):
            ok, dmg_reason = _deal_damage_to_permanent(sink, target_card, revealed_mana_value)
            if ok:
                damage_dealt = revealed_mana_value
                if reason == "resolved":
                    reason = dmg_reason
            else:
                reason = dmg_reason
        else:
            reason = "target_illegal_or_missing"
    else:
        reason = "no_target"

    # Public event log omits hidden unrevealed scried card identities (CR 401.4);
    # the single revealed top card IS public information.
    public_details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_kind": target_kind,
        "target_ref": intent.target_ref,
        "target_seat": intent.target_seat,
        "scried_count": scried_count,
        "kept_top_count": kept_top_count,
        "bottomed_count": bottomed_count,
        "revealed_ref": revealed_ref,
        "revealed_name": revealed_name,
        "revealed_mana_value": revealed_mana_value,
        "damage_dealt": damage_dealt,
        "reason": reason,
    }
    controller_record = dict(public_details)
    controller_record["top_order"] = list(intent.top_order)
    controller_record["bottom_order"] = list(intent.bottom_order)
    if pstate is not None:
        _ensure_stats_list(pstate, RIDDLE_OF_LIGHTNING_STATS_KEY).append(controller_record)
    _log_event(
        sink,
        intent.controller,
        RIDDLE_OF_LIGHTNING_EVENT,
        f"{RIDDLE_OF_LIGHTNING_NAME}: scry {scried_count}, revealed MV {revealed_mana_value}, dealt {damage_dealt} damage",
        public_details,
    )
    return intent.controller, public_details


def execute_p2_b7_23_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DraconicRoarRevealCostIntent):
        return _execute_draconic_roar_reveal_cost(sink, intent)
    if isinstance(intent, DraconicRoarIntent):
        return _execute_draconic_roar(sink, intent)
    if isinstance(intent, RiddleOfLightningIntent):
        return _execute_riddle_of_lightning(sink, intent)
    raise TypeError(f"Unsupported p2_b7_23 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_23_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_23_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == DRACONIC_ROAR_REVEAL_OP:
            for key in ("revealed_dragon_ref", "controlled_dragon_on_cast"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == DRACONIC_ROAR_OP:
            for key in (
                "target_ref",
                "revealed_dragon",
                "revealed_dragon_ref",
                "controlled_dragon_on_cast",
                "damage",
                "bonus_damage",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == RIDDLE_OF_LIGHTNING_OP:
            for key in (
                "target_kind",
                "target_ref",
                "target_seat",
                "target_token",
                "scry_amount",
                "top_order",
                "bottom_order",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    if op in (DRACONIC_ROAR_REVEAL_OP, DRACONIC_ROAR_OP):
        if "controlled_dragon_on_cast" not in bound:
            bound["controlled_dragon_on_cast"] = draconic_roar_controls_dragon(host, controller)

    return bound
