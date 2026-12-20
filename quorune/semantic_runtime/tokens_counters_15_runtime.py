"""Consolidated P2 Stage B runtime module: tokens_counters_15_runtime.

Bundles: p2_b7_04_runtime, p2_b7_33_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_01 import shared_card_record_for_1d70c5ca as _card_record_for
from .semantic_runtime_helpers_02 import shared_card_type_line_e0a3a392 as _card_type_line
from .semantic_runtime_helpers_03 import shared_card_types_f2200280 as _card_types
from .semantic_runtime_helpers_03 import shared_is_battlefield_creature_b2445c55 as _is_battlefield_creature
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list
from .semantic_runtime_helpers_03 import shared_log_event_1bf4bccd as _log_event
from .semantic_runtime_helpers_03 import shared_card_types_and_subtypes_4639e64a as _card_types_and_subtypes
from .semantic_runtime_helpers_01 import shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones


# === p2_b7_04_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

LIGHT_UP_THE_NIGHT_NAME = "Light Up the Night"
LIGHT_UP_THE_NIGHT_DAMAGE_TEMPLATE_ID = "p2-b7-04-light-up-the-night-damage-v1"
LIGHT_UP_THE_NIGHT_DAMAGE_OP = "p2_b7_04_light_up_the_night_damage"
LIGHT_UP_THE_NIGHT_DAMAGE_HANDLER_ID = "choice.p2_b7_04.light_up_the_night_damage.v1"
LIGHT_UP_THE_NIGHT_DAMAGE_CAPABILITY = (
    "spell.light_up_the_night.x_damage_plus_one_creature_or_planeswalker"
)
LIGHT_UP_THE_NIGHT_DAMAGE_EVENT = "p2.b7_04.light_up_the_night.damage_resolved"
LIGHT_UP_THE_NIGHT_DAMAGE_STATS_KEY = "p2_b7_04_light_up_the_night_damage_records"

LIGHT_UP_THE_NIGHT_FLASHBACK_TEMPLATE_ID = "p2-b7-04-light-up-the-night-flashback-v1"
LIGHT_UP_THE_NIGHT_FLASHBACK_OP = "p2_b7_04_light_up_the_night_flashback"
LIGHT_UP_THE_NIGHT_FLASHBACK_HANDLER_ID = (
    "choice.p2_b7_04.light_up_the_night_flashback.v1"
)
LIGHT_UP_THE_NIGHT_FLASHBACK_CAPABILITY = (
    "keyword.light_up_the_night.flashback_remove_loyalty_counters"
)
LIGHT_UP_THE_NIGHT_FLASHBACK_EVENT = "p2.b7_04.light_up_the_night.flashback_cast"
LIGHT_UP_THE_NIGHT_FLASHBACK_STATS_KEY = "p2_b7_04_light_up_the_night_flashback_records"
FLASHBACK_EXILE_ANNOTATION = "flashback_exile_on_leave_stack"
PLAYER_TARGET_PREFIX = "player:"

SEARING_BLOOD_NAME = "Searing Blood"
SEARING_BLOOD_TEMPLATE_ID = "p2-b7-04-searing-blood-v1"
SEARING_BLOOD_OP = "p2_b7_04_searing_blood"
SEARING_BLOOD_HANDLER_ID = "choice.p2_b7_04.searing_blood.v1"
SEARING_BLOOD_CAPABILITY = "spell.searing_blood.damage_and_delayed_die_trigger"
SEARING_BLOOD_EVENT = "p2.b7_04.searing_blood.resolved"
SEARING_BLOOD_DELAYED_EVENT = "p2.b7_04.searing_blood.delayed_trigger_resolved"
SEARING_BLOOD_STATS_KEY = "p2_b7_04_searing_blood_records"
SEARING_BLOOD_DELAYED_STATS_KEY = "p2_b7_04_searing_blood_delayed_triggers"

P2_B7_04_OPS: frozenset[str] = frozenset(
    {
        LIGHT_UP_THE_NIGHT_DAMAGE_OP,
        LIGHT_UP_THE_NIGHT_FLASHBACK_OP,
        SEARING_BLOOD_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------















def _is_battlefield_planeswalker(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and "planeswalker" in _card_types(host_or_query, card)
    )


def _is_battlefield_creature_or_planeswalker(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    types = _card_types(host_or_query, card)
    return "creature" in types or "planeswalker" in types


def _loyalty_counters(card: Any) -> int:
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        val = counters.get("loyalty", 0)
        if isinstance(val, int) and not isinstance(val, bool):
            return max(0, val)
    return 0






def _extract_x_value(item: Any, effect: Mapping[str, Any], default: int = 0) -> int:
    for source in (effect, getattr(item, "context", None) or {}):
        if isinstance(source, Mapping):
            for key in ("x_value", "x", "X"):
                if key in source and source[key] is not None:
                    val = source[key]
                    if isinstance(val, int) and not isinstance(val, bool):
                        return val
    return default


def _pay_flashback_mana(pstate: Any, red_req: int = 1, generic_req: int = 3) -> bool:
    """Attempt to pay {3}{R} from ``pstate.mana_pool`` if present.

    Colorless key in Quorune mana pools is ``"C"``.
    """
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict):
        return False
    available_r = int(pool.get("R", 0) or 0)
    if available_r < red_req:
        return False
    total_available = sum(int(v or 0) for v in pool.values())
    if total_available < red_req + generic_req:
        return False
    pool["R"] = available_r - red_req
    remaining = generic_req
    for color_key in ("C", "W", "U", "B", "G", "R"):
        if remaining <= 0:
            break
        have = int(pool.get(color_key, 0) or 0)
        if have <= 0:
            continue
        spend = min(have, remaining)
        pool[color_key] = have - spend
        remaining -= spend
    for color_key in list(pool.keys()):
        if remaining <= 0:
            break
        have = int(pool.get(color_key, 0) or 0)
        if have <= 0:
            continue
        spend = min(have, remaining)
        pool[color_key] = have - spend
        remaining -= spend
    return remaining == 0


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_light_up_the_night_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return legal targets for Light Up the Night ('any target'):
    in-game players (encoded as ``player:<seat>``) plus battlefield creatures
    and planeswalkers (by ``card.ref``).
    """
    state = _resolve_state(host_or_query)
    targets: list[str] = []
    players = getattr(state, "players", None) or {}
    for seat, pstate in sorted(players.items()):
        if getattr(pstate, "in_game", False):
            targets.append(f"{PLAYER_TARGET_PREFIX}{seat}")
    cards = getattr(state, "cards", None) or {}
    perm_refs = sorted(
        {
            str(card.ref)
            for card in cards.values()
            if getattr(card, "ref", None)
            and _is_battlefield_creature_or_planeswalker(host_or_query, card)
        }
    )
    targets.extend(perm_refs)
    return tuple(targets)


def legal_controlled_planeswalkers_with_loyalty(
    host_or_query: Any,
    controller: str,
) -> tuple[tuple[str, int], ...]:
    """Return ``(ref, loyalty_count)`` pairs for battlefield planeswalkers
    controlled by ``controller`` that have at least 1 loyalty counter.
    """
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    pairs: list[tuple[str, int]] = []
    for card in cards.values():
        ref = getattr(card, "ref", None)
        if not ref:
            continue
        if str(getattr(card, "controller", "") or "") != controller:
            continue
        if not _is_battlefield_planeswalker(host_or_query, card):
            continue
        loyalty = _loyalty_counters(card)
        if loyalty > 0:
            pairs.append((str(ref), loyalty))
    pairs.sort(key=lambda pair: pair[0])
    return tuple(pairs)


def total_available_loyalty_counters(
    host_or_query: Any,
    controller: str,
) -> int:
    return sum(
        count
        for _, count in legal_controlled_planeswalkers_with_loyalty(
            host_or_query, controller
        )
    )


def legal_searing_blood_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return legal targets for Searing Blood: battlefield creatures."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = {
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_battlefield_creature(host_or_query, card)
    }
    return tuple(sorted(refs))


def _normalize_target_player(state: Any, target_ref: str) -> str | None:
    players = getattr(state, "players", None) or {}
    if target_ref.startswith(PLAYER_TARGET_PREFIX):
        seat = target_ref[len(PLAYER_TARGET_PREFIX):]
        if seat in players:
            return seat
        return None
    if target_ref in players:
        return target_ref
    return None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LightUpTheNightDamageIntent:
    controller: str
    source_ref: str
    target_ref: str
    x_value: int
    capability: str = LIGHT_UP_THE_NIGHT_DAMAGE_CAPABILITY


@dataclass(frozen=True)
class LightUpTheNightFlashbackIntent:
    controller: str
    source_ref: str
    x_value: int
    removals: tuple[tuple[str, int], ...]
    enforce_mana: bool = False
    move_to_stack: bool = False
    capability: str = LIGHT_UP_THE_NIGHT_FLASHBACK_CAPABILITY


@dataclass(frozen=True)
class SearingBloodIntent:
    controller: str
    source_ref: str
    target_ref: str
    capability: str = SEARING_BLOOD_CAPABILITY


@dataclass(frozen=True)
class SearingBloodDelayedTriggerIntent:
    caster: str
    source_ref: str
    target_ref: str
    died_controller: str | None = None
    turn_sequence: int | None = None
    capability: str = SEARING_BLOOD_CAPABILITY


P2_B7_04_INTENT_TYPES = (
    LightUpTheNightDamageIntent,
    LightUpTheNightFlashbackIntent,
    SearingBloodIntent,
    SearingBloodDelayedTriggerIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_light_up_the_night_damage(
    sink: Any,
    intent: LightUpTheNightDamageIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    x_val = max(0, int(intent.x_value))
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "x_value": x_val,
        "damage_dealt": 0,
        "bonus_damage_applied": False,
        "target_kind": "",
        "resolved": False,
        "reason": "",
    }
    players = getattr(state, "players", None) or {}
    target_seat = _normalize_target_player(state, intent.target_ref)
    if target_seat is not None:
        target_player = players.get(target_seat)
        if target_player is None or not getattr(target_player, "in_game", False):
            details["reason"] = "target_player_no_longer_in_game"
        else:
            damage = x_val
            target_player.life = int(getattr(target_player, "life", 0)) - damage
            details["damage_dealt"] = damage
            details["target_kind"] = "player"
            details["resolved"] = True
            details["reason"] = "damaged_player"
    else:
        card = _card_by_ref(sink, intent.target_ref)
        if not _is_battlefield_creature_or_planeswalker(sink, card):
            details["reason"] = "target_no_longer_legal"
        else:
            types = _card_types(sink, card)
            damage = x_val + 1
            details["bonus_damage_applied"] = True
            details["damage_dealt"] = damage
            if "creature" in types:
                card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + damage
                details["target_kind"] = "creature"
                details["reason"] = "damaged_creature_with_bonus"
            else:
                counters = getattr(card, "counters", None)
                if not isinstance(counters, dict):
                    counters = dict(counters) if isinstance(counters, Mapping) else {}
                    card.counters = counters
                current_loyalty = max(0, int(counters.get("loyalty", 0) or 0))
                counters["loyalty"] = max(0, current_loyalty - damage)
                details["target_kind"] = "planeswalker"
                details["reason"] = "damaged_planeswalker_with_bonus"
            details["resolved"] = True

    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, LIGHT_UP_THE_NIGHT_DAMAGE_STATS_KEY).append(
            dict(details)
        )
    _log_event(
        sink,
        intent.controller,
        LIGHT_UP_THE_NIGHT_DAMAGE_EVENT,
        (
            f"{LIGHT_UP_THE_NIGHT_NAME}: {details['reason']} "
            f"({details['damage_dealt']} to {intent.target_ref})"
        ),
        details,
    )
    return intent.controller, details


def _execute_light_up_the_night_flashback(
    sink: Any,
    intent: LightUpTheNightFlashbackIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    x_val = int(intent.x_value)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "x_value": x_val,
        "removals": [],
        "mana_paid": False,
        "exile_on_leave_stack": False,
        "resolved": False,
        "reason": "",
    }
    if x_val <= 0:
        details["reason"] = "x_cannot_be_zero_on_flashback"
    elif sum(int(count) for _, count in intent.removals) != x_val:
        details["reason"] = "loyalty_removal_sum_mismatch"
    elif any(int(count) <= 0 for _, count in intent.removals):
        details["reason"] = "invalid_loyalty_removal_count"
    else:
        source_card = _card_by_ref(sink, intent.source_ref)
        if source_card is None or getattr(source_card, "zone", None) != "graveyard":
            details["reason"] = "source_not_in_graveyard"
        elif str(getattr(source_card, "owner", "") or "") != intent.controller:
            details["reason"] = "source_not_owned_by_controller"
        else:
            # Validate all planeswalker loyalty removals before mutating state.
            aggregated: dict[str, int] = {}
            for pw_ref, count in intent.removals:
                aggregated[pw_ref] = aggregated.get(pw_ref, 0) + int(count)
            valid_removals = True
            pw_cards: list[tuple[Any, str, int]] = []
            for pw_ref, needed in aggregated.items():
                pw = _card_by_ref(sink, pw_ref)
                if (
                    pw is None
                    or str(getattr(pw, "controller", "") or "") != intent.controller
                    or not _is_battlefield_planeswalker(sink, pw)
                    or _loyalty_counters(pw) < needed
                ):
                    valid_removals = False
                    break
                pw_cards.append((pw, pw_ref, needed))
            if not valid_removals:
                details["reason"] = "invalid_planeswalker_loyalty_removal"
            elif intent.enforce_mana and (
                pstate is None or not _pay_flashback_mana(pstate, red_req=1, generic_req=3)
            ):
                details["reason"] = "insufficient_mana_for_flashback"
            else:
                if not intent.enforce_mana and pstate is not None:
                    details["mana_paid"] = _pay_flashback_mana(
                        pstate, red_req=1, generic_req=3
                    )
                else:
                    details["mana_paid"] = bool(intent.enforce_mana)
                for pw, pw_ref, needed in pw_cards:
                    counters = getattr(pw, "counters", None)
                    if not isinstance(counters, dict):
                        counters = dict(counters) if isinstance(counters, Mapping) else {}
                        pw.counters = counters
                    counters["loyalty"] = max(0, int(counters.get("loyalty", 0) or 0) - needed)
                    details["removals"].append({"ref": pw_ref, "removed": needed})
                ann = getattr(source_card, "annotations", None)
                if not isinstance(ann, dict):
                    ann = dict(ann) if isinstance(ann, Mapping) else {}
                    source_card.annotations = ann
                ann[FLASHBACK_EXILE_ANNOTATION] = True
                ann["flashback_x_value"] = x_val
                details["exile_on_leave_stack"] = True
                if intent.move_to_stack and callable(getattr(sink, "active_seats", None)):
                    from ..zone_transitions import ZoneTransitionOwner

                    ZoneTransitionOwner(sink).move_card(
                        source_card.object_id,
                        "stack",
                        controller=intent.controller,
                    )
                details["resolved"] = True
                details["reason"] = "flashback_cost_paid"

    if pstate is not None:
        _ensure_stats_list(pstate, LIGHT_UP_THE_NIGHT_FLASHBACK_STATS_KEY).append(
            dict(details)
        )
    _log_event(
        sink,
        intent.controller,
        LIGHT_UP_THE_NIGHT_FLASHBACK_EVENT,
        f"{LIGHT_UP_THE_NIGHT_NAME} flashback: {details['reason']} (X={x_val})",
        details,
    )
    return intent.controller, details


def _execute_searing_blood(
    sink: Any,
    intent: SearingBloodIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    card = _card_by_ref(sink, intent.target_ref)
    turn_seq = _current_turn_sequence(sink)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "damage_dealt": 0,
        "delayed_trigger_registered": False,
        "target_controller": "",
        "turn_sequence": turn_seq,
        "resolved": False,
        "reason": "",
    }
    if not _is_battlefield_creature(sink, card):
        details["reason"] = "target_no_longer_legal"
    else:
        target_controller = str(getattr(card, "controller", "") or "")
        card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + 2
        details["damage_dealt"] = 2
        details["target_controller"] = target_controller
        details["delayed_trigger_registered"] = True
        details["resolved"] = True
        details["reason"] = "damaged_creature_and_registered_delayed_trigger"

        pstate = players.get(intent.controller)
        if pstate is not None:
            _ensure_stats_list(pstate, SEARING_BLOOD_DELAYED_STATS_KEY).append(
                {
                    "source_ref": intent.source_ref,
                    "caster": intent.controller,
                    "target_ref": intent.target_ref,
                    "target_object_id": str(getattr(card, "object_id", "") or ""),
                    "target_controller": target_controller,
                    "turn_sequence": turn_seq,
                    "damage_on_death": 3,
                    "triggered": False,
                }
            )

    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, SEARING_BLOOD_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        SEARING_BLOOD_EVENT,
        f"{SEARING_BLOOD_NAME}: {details['reason']} ({intent.target_ref})",
        details,
    )
    return intent.controller, details


def resolve_searing_blood_death_triggers(
    sink: Any,
    died_ref: str,
    died_controller: str | None = None,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    """Fire any active CR 603.7 Searing Blood delayed triggers for ``died_ref``
    if the creature died during the same ``turn_sequence``.
    """
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    current_turn = (
        turn_sequence
        if isinstance(turn_sequence, int) and not isinstance(turn_sequence, bool)
        else _current_turn_sequence(sink)
    )
    fired: list[dict[str, Any]] = []
    for caster_seat, caster_state in players.items():
        stats = getattr(caster_state, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        records = stats.get(SEARING_BLOOD_DELAYED_STATS_KEY)
        if not isinstance(records, list):
            continue
        for rec in records:
            if not isinstance(rec, dict):
                continue
            if rec.get("triggered"):
                continue
            if rec.get("target_ref") != died_ref:
                continue
            if int(rec.get("turn_sequence", -1)) != current_turn:
                continue
            target_ctrl = str(
                died_controller or rec.get("target_controller") or ""
            )
            damage = int(rec.get("damage_on_death", 3) or 3)
            victim = players.get(target_ctrl)
            applied = False
            if victim is not None and getattr(victim, "in_game", False):
                victim.life = int(getattr(victim, "life", 0)) - damage
                applied = True
            rec["triggered"] = True
            rec["fired_turn_sequence"] = current_turn
            rec["damage_applied"] = damage if applied else 0
            rec["damaged_player"] = target_ctrl
            event_details = {
                "source_ref": rec.get("source_ref", ""),
                "caster": caster_seat,
                "target_ref": died_ref,
                "damaged_player": target_ctrl,
                "damage_dealt": damage if applied else 0,
                "turn_sequence": current_turn,
                "applied": applied,
            }
            _log_event(
                sink,
                caster_seat,
                SEARING_BLOOD_DELAYED_EVENT,
                (
                    f"{SEARING_BLOOD_NAME} delayed trigger: "
                    f"{event_details['damage_dealt']} damage to {target_ctrl}"
                ),
                event_details,
            )
            fired.append(event_details)
    return fired


def _execute_searing_blood_delayed_trigger(
    sink: Any,
    intent: SearingBloodDelayedTriggerIntent,
) -> tuple[str, dict[str, Any]]:
    fired = resolve_searing_blood_death_triggers(
        sink,
        died_ref=intent.target_ref,
        died_controller=intent.died_controller,
        turn_sequence=intent.turn_sequence,
    )
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "fired_count": len(fired),
        "events": fired,
    }
    return intent.caster, details


def execute_p2_b7_04_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, LightUpTheNightDamageIntent):
        return _execute_light_up_the_night_damage(sink, intent)
    if isinstance(intent, LightUpTheNightFlashbackIntent):
        return _execute_light_up_the_night_flashback(sink, intent)
    if isinstance(intent, SearingBloodIntent):
        return _execute_searing_blood(sink, intent)
    if isinstance(intent, SearingBloodDelayedTriggerIntent):
        return _execute_searing_blood_delayed_trigger(sink, intent)
    raise TypeError(f"Unsupported p2_b7_04 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_04_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_04_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op == LIGHT_UP_THE_NIGHT_DAMAGE_OP and "x_value" not in bound:
        bound["x_value"] = _extract_x_value(item, raw_effect, default=0)
    return bound


# === p2_b7_33_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BLOOD_FOR_BONES_NAME = "Blood for Bones"
BLOOD_FOR_BONES_COST_TEMPLATE_ID = "p2-b7-33-blood-for-bones-cost-v1"
BLOOD_FOR_BONES_COST_OP = "p2_b7_33_blood_for_bones_cost"
BLOOD_FOR_BONES_COST_HANDLER_ID = "choice.p2_b7_33.blood_for_bones_cost.v1"
BLOOD_FOR_BONES_COST_CAPABILITY = "cost.blood_for_bones.sacrifice_creature"
BLOOD_FOR_BONES_COST_EVENT = "p2.b7_33.blood_for_bones.cost_paid"

BLOOD_FOR_BONES_TEMPLATE_ID = "p2-b7-33-blood-for-bones-v1"
BLOOD_FOR_BONES_OP = "p2_b7_33_blood_for_bones"
BLOOD_FOR_BONES_HANDLER_ID = "choice.p2_b7_33.blood_for_bones.v1"
BLOOD_FOR_BONES_CAPABILITY = "spell.blood_for_bones.reanimate_and_raise_dead"
BLOOD_FOR_BONES_REANIMATE_EVENT = "p2.b7_33.blood_for_bones.reanimated"
BLOOD_FOR_BONES_RAISE_DEAD_EVENT = "p2.b7_33.blood_for_bones.returned_to_hand"
BLOOD_FOR_BONES_STATS_KEY = "p2_b7_33_blood_for_bones_records"
BLOOD_FOR_BONES_PHASE_REANIMATE = "reanimate"
BLOOD_FOR_BONES_PHASE_RAISE_DEAD = "raise_dead"

COMBINE_GUILDMAGE_NAME = "Combine Guildmage"
COMBINE_GUILDMAGE_ETB_TEMPLATE_ID = "p2-b7-33-combine-guildmage-etb-counter-v1"
COMBINE_GUILDMAGE_ETB_OP = "p2_b7_33_combine_guildmage_etb_counter"
COMBINE_GUILDMAGE_ETB_HANDLER_ID = "choice.p2_b7_33.combine_guildmage_etb_counter.v1"
COMBINE_GUILDMAGE_ETB_CAPABILITY = (
    "activated.combine_guildmage.creatures_enter_with_plus_one_counter"
)
COMBINE_GUILDMAGE_ETB_EVENT = "p2.b7_33.combine_guildmage.etb_bonus_active"
COMBINE_GUILDMAGE_ETB_STATS_KEY = "p2_b7_33_combine_guildmage_etb_bonus"
COMBINE_GUILDMAGE_ETB_RECORDS_KEY = "p2_b7_33_combine_guildmage_etb_records"

COMBINE_GUILDMAGE_MOVE_TEMPLATE_ID = "p2-b7-33-combine-guildmage-move-counter-v1"
COMBINE_GUILDMAGE_MOVE_OP = "p2_b7_33_combine_guildmage_move_counter"
COMBINE_GUILDMAGE_MOVE_HANDLER_ID = "choice.p2_b7_33.combine_guildmage_move_counter.v1"
COMBINE_GUILDMAGE_MOVE_CAPABILITY = "activated.combine_guildmage.move_plus_one_counter"
COMBINE_GUILDMAGE_MOVE_EVENT = "p2.b7_33.combine_guildmage.counter_moved"
COMBINE_GUILDMAGE_MOVE_STATS_KEY = "p2_b7_33_combine_guildmage_move_records"

P2_B7_33_OPS: frozenset[str] = frozenset(
    {
        BLOOD_FOR_BONES_COST_OP,
        BLOOD_FOR_BONES_OP,
        COMBINE_GUILDMAGE_ETB_OP,
        COMBINE_GUILDMAGE_MOVE_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------













def _is_creature_card(host_or_query: Any, card: Any | None) -> bool:
    if card is None:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def _is_creature_controlled_by(
    host_or_query: Any,
    card: Any | None,
    controller: str,
) -> bool:
    if card is None or not controller:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if str(getattr(card, "controller", "") or "") != controller:
        return False
    return _is_creature_card(host_or_query, card)




def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters) if isinstance(counters, Mapping) else {}
        setattr(card, "counters", counters)
    return counters






def _move_card_compat(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
) -> None:
    state = _resolve_state(sink)
    oid = str(card.object_id)
    target_owner = controller if controller is not None else str(getattr(card, "owner", "") or "")
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        if destination == "battlefield":
            ZoneTransitionOwner(sink).move_card(oid, destination, controller=target_owner)
        else:
            ZoneTransitionOwner(sink).move_card(oid, destination)
        return
    _remove_from_all_zones(state, oid)
    dest_seat = target_owner if destination == "battlefield" else str(getattr(card, "owner", "") or "")
    dest_player = (getattr(state, "players", None) or {}).get(dest_seat)
    if dest_player is not None:
        dest_player.zones.setdefault(destination, []).append(oid)
    card.zone = destination
    card.controller = dest_seat


def _extract_target_ref(item: Any, effect: Mapping[str, Any], *keys: str) -> str:
    for key in keys:
        val = effect.get(key)
        if isinstance(val, str) and val:
            return val
    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        for key in keys:
            val = item_ctx.get(key)
            if isinstance(val, str) and val:
                return val
    return ""


# ---------------------------------------------------------------------------
# Blood for Bones helpers
# ---------------------------------------------------------------------------

def legal_sacrifice_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of creatures on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_creature_controlled_by(host_or_query, card, controller)
    ]
    return tuple(refs)


def legal_graveyard_creature_refs(
    host_or_query: Any,
    controller: str,
    *,
    excluded_refs: frozenset[str] = frozenset(),
) -> tuple[str, ...]:
    """Return refs of creature cards in ``controller``'s graveyard."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    gy_ids = list((getattr(pstate, "zones", None) or {}).get("graveyard") or ())
    seen: set[str] = set()
    result: list[str] = []
    for oid in gy_ids:
        card = cards.get(oid)
        if card is None or getattr(card, "zone", None) != "graveyard":
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen or ref in excluded_refs:
            continue
        if _is_creature_card(host_or_query, card):
            seen.add(ref)
            result.append(ref)
    if not result:
        # Fallback if test fixture populated card.zone/owner without zone list order.
        for card in cards.values():
            if getattr(card, "zone", None) != "graveyard":
                continue
            if str(getattr(card, "owner", "") or "") != controller:
                continue
            ref = str(getattr(card, "ref", "") or "")
            if not ref or ref in seen or ref in excluded_refs:
                continue
            if _is_creature_card(host_or_query, card):
                seen.add(ref)
                result.append(ref)
    return tuple(result)


# ---------------------------------------------------------------------------
# Combine Guildmage helpers
# ---------------------------------------------------------------------------

def combine_guildmage_etb_counter_bonus(
    host_or_query: Any,
    controller: str,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return how many additional +1/+1 counters creatures entering under
    ``controller``'s control receive this turn from Combine Guildmage.
    """
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return 0
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return 0
    rider = stats.get(COMBINE_GUILDMAGE_ETB_STATS_KEY)
    if not isinstance(rider, Mapping):
        return 0
    tseq = _current_turn_sequence(state) if turn_sequence is None else int(turn_sequence)
    if int(rider.get("turn_sequence", -1)) != tseq:
        return 0
    return max(0, int(rider.get("count", 0) or 0))


def apply_combine_guildmage_etb_counters(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Apply active Combine Guildmage ETB +1/+1 counter bonus to ``card``.

    Returns the number of +1/+1 counters added.
    """
    if card is None or not _is_creature_card(host_or_query, card):
        return 0
    controller = str(getattr(card, "controller", "") or "")
    bonus = combine_guildmage_etb_counter_bonus(
        host_or_query,
        controller,
        turn_sequence=turn_sequence,
    )
    if bonus <= 0:
        return 0
    counters = _ensure_counters_dict(card)
    counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + bonus
    return bonus


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BloodForBonesSacrificeCostIntent:
    controller: str
    source_ref: str
    sacrifice_ref: str
    capability: str = BLOOD_FOR_BONES_COST_CAPABILITY


@dataclass(frozen=True)
class BloodForBonesReanimateIntent:
    controller: str
    source_ref: str
    reanimate_ref: str
    capability: str = BLOOD_FOR_BONES_CAPABILITY


@dataclass(frozen=True)
class BloodForBonesRaiseDeadIntent:
    controller: str
    source_ref: str
    raise_ref: str
    excluded_ref: str = ""
    capability: str = BLOOD_FOR_BONES_CAPABILITY


@dataclass(frozen=True)
class CombineGuildmageEtbCounterIntent:
    controller: str
    source_ref: str
    bonus_counters: int = 1
    capability: str = COMBINE_GUILDMAGE_ETB_CAPABILITY


@dataclass(frozen=True)
class CombineGuildmageMoveCounterIntent:
    controller: str
    source_ref: str
    from_ref: str
    to_ref: str
    capability: str = COMBINE_GUILDMAGE_MOVE_CAPABILITY


P2_B7_33_INTENT_TYPES = (
    BloodForBonesSacrificeCostIntent,
    BloodForBonesReanimateIntent,
    BloodForBonesRaiseDeadIntent,
    CombineGuildmageEtbCounterIntent,
    CombineGuildmageMoveCounterIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_blood_for_bones_cost(
    sink: Any,
    intent: BloodForBonesSacrificeCostIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    sac_card = _card_by_ref(sink, intent.sacrifice_ref)
    sacrificed = False
    reason = ""
    if sac_card is None or not _is_creature_controlled_by(sink, sac_card, intent.controller):
        reason = "illegal_or_missing_sacrifice"
    else:
        _move_card_compat(sink, sac_card, "graveyard")
        sacrificed = True
        reason = "creature_sacrificed"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "sacrifice_ref": intent.sacrifice_ref,
        "sacrificed": sacrificed,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, BLOOD_FOR_BONES_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BLOOD_FOR_BONES_COST_EVENT,
        f"{BLOOD_FOR_BONES_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_blood_for_bones_reanimate(
    sink: Any,
    intent: BloodForBonesReanimateIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    card = _card_by_ref(sink, intent.reanimate_ref)
    moved = False
    etb_counters_added = 0
    reason = ""
    if (
        card is None
        or getattr(card, "zone", None) != "graveyard"
        or str(getattr(card, "owner", "") or "") != intent.controller
        or not _is_creature_card(sink, card)
    ):
        reason = "no_legal_creature_to_reanimate"
    else:
        _move_card_compat(sink, card, "battlefield", controller=intent.controller)
        etb_counters_added = apply_combine_guildmage_etb_counters(sink, card)
        moved = True
        reason = "returned_to_battlefield"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "reanimate_ref": intent.reanimate_ref,
        "moved": moved,
        "etb_plus_one_counters_added": etb_counters_added,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, BLOOD_FOR_BONES_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BLOOD_FOR_BONES_REANIMATE_EVENT,
        f"{BLOOD_FOR_BONES_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_blood_for_bones_raise_dead(
    sink: Any,
    intent: BloodForBonesRaiseDeadIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    card = _card_by_ref(sink, intent.raise_ref)
    moved = False
    reason = ""
    if intent.raise_ref and intent.raise_ref == intent.excluded_ref:
        reason = "must_be_another_creature_card"
    elif (
        card is None
        or getattr(card, "zone", None) != "graveyard"
        or str(getattr(card, "owner", "") or "") != intent.controller
        or not _is_creature_card(sink, card)
    ):
        reason = "no_legal_creature_to_return_to_hand"
    else:
        _move_card_compat(sink, card, "hand")
        moved = True
        reason = "returned_to_hand"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "raise_ref": intent.raise_ref,
        "excluded_ref": intent.excluded_ref,
        "moved": moved,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, BLOOD_FOR_BONES_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BLOOD_FOR_BONES_RAISE_DEAD_EVENT,
        f"{BLOOD_FOR_BONES_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_combine_guildmage_etb_counter(
    sink: Any,
    intent: CombineGuildmageEtbCounterIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tseq = _current_turn_sequence(state)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    bonus_total = 0
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            stats = {}
            setattr(pstate, "stats", stats)
        prev = combine_guildmage_etb_counter_bonus(sink, intent.controller, turn_sequence=tseq)
        bonus_total = prev + max(0, int(intent.bonus_counters))
        stats[COMBINE_GUILDMAGE_ETB_STATS_KEY] = {
            "turn_sequence": tseq,
            "count": bonus_total,
            "source_ref": intent.source_ref,
        }

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "turn_sequence": tseq,
        "bonus_added": int(intent.bonus_counters),
        "bonus_total_this_turn": bonus_total,
        "reason": "etb_plus_one_counter_bonus_active",
    }
    if pstate is not None:
        _ensure_stats_list(pstate, COMBINE_GUILDMAGE_ETB_RECORDS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        COMBINE_GUILDMAGE_ETB_EVENT,
        f"{COMBINE_GUILDMAGE_NAME}: creatures enter with +{bonus_total} additional +1/+1 counter(s) this turn",
        details,
    )
    return intent.controller, details


def _execute_combine_guildmage_move_counter(
    sink: Any,
    intent: CombineGuildmageMoveCounterIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    from_card = _card_by_ref(sink, intent.from_ref)
    to_card = _card_by_ref(sink, intent.to_ref)
    moved = False
    reason = ""
    from_after: int | None = None
    to_after: int | None = None

    if from_card is None or not _is_creature_controlled_by(sink, from_card, intent.controller):
        reason = "illegal_or_missing_source_creature"
    elif to_card is None or not _is_creature_controlled_by(sink, to_card, intent.controller):
        reason = "illegal_or_missing_destination_creature"
    elif str(from_card.object_id) == str(to_card.object_id):
        reason = "destination_must_be_another_creature"
    else:
        from_counters = _ensure_counters_dict(from_card)
        current_from = int(from_counters.get("+1/+1", 0) or 0)
        if current_from <= 0:
            reason = "source_has_no_plus_one_counter"
            from_after = 0
            to_after = int(_ensure_counters_dict(to_card).get("+1/+1", 0) or 0)
        else:
            new_from = current_from - 1
            if new_from > 0:
                from_counters["+1/+1"] = new_from
            else:
                from_counters.pop("+1/+1", None)
            to_counters = _ensure_counters_dict(to_card)
            to_after = int(to_counters.get("+1/+1", 0) or 0) + 1
            to_counters["+1/+1"] = to_after
            from_after = new_from
            moved = True
            reason = "plus_one_counter_moved"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "from_ref": intent.from_ref,
        "to_ref": intent.to_ref,
        "moved": moved,
        "from_plus_one_after": from_after,
        "to_plus_one_after": to_after,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, COMBINE_GUILDMAGE_MOVE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        COMBINE_GUILDMAGE_MOVE_EVENT,
        f"{COMBINE_GUILDMAGE_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_33_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BloodForBonesSacrificeCostIntent):
        return _execute_blood_for_bones_cost(sink, intent)
    if isinstance(intent, BloodForBonesReanimateIntent):
        return _execute_blood_for_bones_reanimate(sink, intent)
    if isinstance(intent, BloodForBonesRaiseDeadIntent):
        return _execute_blood_for_bones_raise_dead(sink, intent)
    if isinstance(intent, CombineGuildmageEtbCounterIntent):
        return _execute_combine_guildmage_etb_counter(sink, intent)
    if isinstance(intent, CombineGuildmageMoveCounterIntent):
        return _execute_combine_guildmage_move_counter(sink, intent)
    raise TypeError(f"Unsupported p2_b7_33 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_33_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_33_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    if op == BLOOD_FOR_BONES_COST_OP:
        sac_ref = _extract_target_ref(item, bound, "sacrifice_ref")
        if sac_ref:
            bound["sacrifice_ref"] = sac_ref
    elif op == BLOOD_FOR_BONES_OP:
        item_ctx = getattr(item, "context", None)
        if isinstance(item_ctx, Mapping):
            for key in ("phase", "excluded_ref", "reanimate_ref", "raise_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    elif op == COMBINE_GUILDMAGE_MOVE_OP:
        from_ref = _extract_target_ref(item, bound, "from_ref", "source_creature_ref")
        to_ref = _extract_target_ref(item, bound, "to_ref", "destination_creature_ref")
        if not (from_ref and to_ref):
            item_ctx = getattr(item, "context", None)
            if isinstance(item_ctx, Mapping):
                targets = item_ctx.get("targets")
                if isinstance(targets, (list, tuple)) and len(targets) >= 2:
                    t0, t1 = targets[0], targets[1]
                    if not from_ref:
                        from_ref = (
                            t0 if isinstance(t0, str)
                            else str(t0.get("ref") or t0.get("target_ref") or "")
                            if isinstance(t0, Mapping)
                            else ""
                        )
                    if not to_ref:
                        to_ref = (
                            t1 if isinstance(t1, str)
                            else str(t1.get("ref") or t1.get("target_ref") or "")
                            if isinstance(t1, Mapping)
                            else ""
                        )
        if from_ref:
            bound["from_ref"] = from_ref
        if to_ref:
            bound["to_ref"] = to_ref

    return bound
