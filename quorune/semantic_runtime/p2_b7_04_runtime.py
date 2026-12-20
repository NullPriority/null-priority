"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-304`` (``p2-b7-04``).

Cards covered:
1. Light Up the Night (Sorcery, {X}{R})
   - ``Light Up the Night deals X damage to any target. It deals X plus 1
     damage instead if that target is a creature or planeswalker.``
   - ``Flashback—{3}{R}, Remove X loyalty counters from among planeswalkers
     you control. If you cast this spell this way, X can't be 0.``

2. Searing Blood (Instant, {R}{R})
   - ``Searing Blood deals 2 damage to target creature. When that creature dies
     this turn, Searing Blood deals 3 damage to the creature's controller.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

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
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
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


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        found.update(t.lower() for t in types)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added = ann.get("added_types")
        if isinstance(added, (list, tuple, set, frozenset)):
            found.update(str(t).strip().lower() for t in added if str(t).strip())
    return frozenset(found)


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and "creature" in _card_types(host_or_query, card)
    )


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


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, list):
        entry = []
        stats[key] = entry
    return entry


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if not isinstance(events, list):
        return
    from ..model import Event

    next_id = len(events) + 1
    events.append(
        Event(
            event_id=next_id,
            revision=int(getattr(state, "revision", 0) or 0),
            turn_sequence=_current_turn_sequence(state),
            active_player=str(getattr(state, "active_player", actor) or actor),
            phase=str(getattr(state, "phase", "main1") or "main1"),
            step=str(getattr(state, "step", "main1") or "main1"),
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
    )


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
