"""Semantic runtime handlers for Slavering Nulls (combat-damage-to-player
trigger with intervening-if Swamp check and optional damaged-player discard)
and Arbalest Elite ({2}{W}, {T}: deal 3 damage to target attacking or blocking
creature; doesn't untap during your next untap step).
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
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SLAVERING_NULLS_NAME = "Slavering Nulls"
SLAVERING_NULLS_ORACLE_ID = "c6d39445-dfc2-42c3-afd2-016fdf008f0e"
SLAVERING_NULLS_TEMPLATE_ID = "slavering-nulls-swamp-combat-discard-v1"
SLAVERING_NULLS_OP = "swamp_combat_discard_trigger"
SLAVERING_NULLS_HANDLER_ID = "choice.swamp_combat_discard.slavering_nulls.v1"
SLAVERING_NULLS_CAPABILITY = (
    "trigger.combat_damage_player.if_swamp_optional_discard"
)
SLAVERING_NULLS_EVENT = "swamp_combat_discard.slavering_nulls.resolved"
SLAVERING_NULLS_STATS_KEY = "swamp_combat_discard_records"

ARBALEST_ELITE_NAME = "Arbalest Elite"
ARBALEST_ELITE_ORACLE_ID = "1d79b7a8-2b4c-4893-afdb-879c74957288"
ARBALEST_ELITE_TEMPLATE_ID = "arbalest-elite-attacker-blocker-burn-freeze-v1"
ARBALEST_ELITE_OP = "attacker_blocker_burn_freeze_activate"
ARBALEST_ELITE_HANDLER_ID = "choice.attacker_blocker_burn_freeze.arbalest_elite.v1"
ARBALEST_ELITE_CAPABILITY = (
    "activated.tap_mana.deal_damage_combat_creature_skip_next_untap"
)
ARBALEST_ELITE_EVENT = "attacker_blocker_burn_freeze.arbalest_elite.resolved"
ARBALEST_ELITE_UNTAP_EVENT = "attacker_blocker_burn_freeze.arbalest_elite.untap_step"
ARBALEST_ELITE_STATS_KEY = "attacker_blocker_burn_freeze_records"
ARBALEST_ELITE_FREEZE_KEY = "skip_next_untap_effects"
ARBALEST_ELITE_DAMAGE = 3

SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_OPS: frozenset[str] = frozenset(
    {
        SLAVERING_NULLS_OP,
        ARBALEST_ELITE_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SlaveringNullsCombatDiscardIntent:
    """Intent for Slavering Nulls's triggered ability: whenever it deals combat
    damage to a player, if its controller controls a Swamp, the controller may
    have that player discard a card.
    """

    controller: str
    source_ref: str
    damaged_player: str = ""
    may_discard: bool = False
    discard_ref: str = ""
    is_combat_damage: bool = True
    target_kind: str = "player"
    swamp_controlled_at_trigger: bool = True


@dataclass(frozen=True)
class ArbalestEliteBurnFreezeIntent:
    """Intent for Arbalest Elite's activated ability: deal 3 damage to target
    attacking or blocking creature, and prevent Arbalest Elite from untapping
    during the activating controller's next untap step (if still controlled by
    that player).
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    damage_amount: int = ARBALEST_ELITE_DAMAGE
    had_target: bool = True
    target_illegal: bool = False


SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_INTENT_TYPES: tuple[
    type[Any], ...
] = (
    SlaveringNullsCombatDiscardIntent,
    ArbalestEliteBurnFreezeIntent,
)


# ---------------------------------------------------------------------------
# Shared state / characteristic helpers
# ---------------------------------------------------------------------------


def _effective_type_line(host_or_query: Any, card: Any) -> str:
    """Resolve effective type line, consulting `_effective_card_data` first."""
    candidates: list[Any] = [host_or_query]
    nested_host = getattr(host_or_query, "host", None)
    if nested_host is not None:
        candidates.append(nested_host)
    for owner in candidates:
        eff = getattr(owner, "_effective_card_data", None)
        if callable(eff):
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    for owner in candidates:
        rec = _card_record_for(owner, card)
        if rec is not None:
            tl = getattr(rec, "type_line", None)
            if isinstance(tl, str) and tl.strip():
                return tl
    return ""


def _resolve_card_in_state(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    if state is None:
        return None
    cards = getattr(state, "cards", None)
    if not isinstance(cards, Mapping):
        return None
    if ref in cards:
        return cards[ref]
    for card in cards.values():
        if getattr(card, "ref", None) == ref or getattr(card, "object_id", None) == ref:
            return card
    return _card_by_ref(host_or_query, ref) if hasattr(host_or_query, "state") else None


def _player_state_for(host_or_query: Any, seat: str) -> Any | None:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return None
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _zone_id_list(pstate: Any, zone_name: str) -> list[str]:
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, Mapping):
        return []
    bucket = zones.get(zone_name)
    if isinstance(bucket, list):
        return list(bucket)
    if isinstance(bucket, Sequence) and not isinstance(bucket, (str, bytes)):
        return list(bucket)
    return []


def _append_to_owner_zone(state: Any, card: Any, zone_name: str) -> None:
    owner = _card_owner(card)
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        return
    pstate = players.get(owner)
    if pstate is None:
        return
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return
    bucket = zones.get(zone_name)
    if not isinstance(bucket, list):
        bucket = []
        zones[zone_name] = bucket
    cid = str(getattr(card, "object_id", "") or getattr(card, "ref", "") or "")
    if cid and cid not in bucket:
        bucket.append(cid)
    card.zone = zone_name


def _move_card_to_owner_graveyard(sink: Any, card: Any) -> None:
    state = _resolve_state(sink)
    if state is None or card is None:
        return
    card_id = str(getattr(card, "object_id", "") or getattr(card, "ref", "") or "")
    if card_id:
        _remove_from_all_zones(state, card_id)
    alt_ref = str(getattr(card, "ref", "") or "")
    if alt_ref and alt_ref != card_id:
        _remove_from_all_zones(state, alt_ref)
    _append_to_owner_zone(state, card, "graveyard")


def _is_on_battlefield(card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def is_swamp_permanent(host_or_query: Any, card: Any) -> bool:
    """Return True if `card` is a phased-in permanent on the battlefield with
    the Swamp land subtype (basic or nonbasic, including type-changing effects).
    """
    if not _is_on_battlefield(card):
        return False
    tl = _effective_type_line(host_or_query, card)
    if not tl:
        return False
    _types, subtypes, _supertypes = type_parts(tl)
    return "swamp" in subtypes


def controller_controls_swamp(host_or_query: Any, controller: str) -> bool:
    """Return True iff `controller` currently controls a phased-in Swamp."""
    if not controller:
        return False
    state = _resolve_state(host_or_query)
    if state is None:
        return False
    cards = getattr(state, "cards", None)
    if not isinstance(cards, Mapping):
        return False
    for card in cards.values():
        if _card_controller(card) != controller:
            continue
        if is_swamp_permanent(host_or_query, card):
            return True
    return False


def should_trigger_slavering_nulls(
    host_or_query: Any,
    controller: str,
    *,
    is_combat_damage: bool,
    target_kind: str,
    damaged_player: str,
) -> bool:
    """Intervening-if trigger check (CR 603.4) for Slavering Nulls."""
    if not is_combat_damage:
        return False
    if str(target_kind or "").lower() != "player":
        return False
    if not damaged_player:
        return False
    return controller_controls_swamp(host_or_query, controller)


def hand_refs_for(host_or_query: Any, player: str) -> tuple[str, ...]:
    """Return ordered card refs currently in `player`'s hand."""
    state = _resolve_state(host_or_query)
    pstate = _player_state_for(host_or_query, player)
    if state is None or pstate is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    out: list[str] = []
    seen: set[str] = set()
    for cid in _zone_id_list(pstate, "hand"):
        card = cards.get(cid)
        if card is None:
            card = _resolve_card_in_state(host_or_query, str(cid))
        if card is None:
            continue
        ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")
        if ref and ref not in seen:
            seen.add(ref)
            out.append(ref)
    if not out and isinstance(cards, Mapping):
        for card in cards.values():
            if (
                str(getattr(card, "zone", "") or "").lower() == "hand"
                and _card_owner(card) == player
            ):
                ref = str(
                    getattr(card, "ref", "") or getattr(card, "object_id", "") or ""
                )
                if ref and ref not in seen:
                    seen.add(ref)
                    out.append(ref)
    return tuple(out)


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if not _is_on_battlefield(card):
        return False
    tl = _effective_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _combat_member_ids(combat: Any, *attr_names: str) -> set[str]:
    result: set[str] = set()
    if combat is None:
        return result
    for attr in attr_names:
        val = (
            combat.get(attr)
            if isinstance(combat, Mapping)
            else getattr(combat, attr, None)
        )
        if isinstance(val, Mapping):
            for k, v in val.items():
                if k:
                    result.add(str(k))
                if isinstance(v, (list, tuple, set, frozenset)):
                    for item in v:
                        if isinstance(item, str):
                            result.add(item)
        elif isinstance(val, (list, tuple, set, frozenset)):
            for item in val:
                if isinstance(item, str):
                    result.add(item)
                elif item is not None:
                    ref = getattr(item, "ref", None) or getattr(
                        item, "object_id", None
                    )
                    if ref:
                        result.add(str(ref))
    return result


def is_attacking_or_blocking(host_or_query: Any, card: Any) -> bool:
    """Return True if `card` is currently attacking or blocking in combat."""
    if card is None:
        return False
    if bool(getattr(card, "attacking", False)) or bool(
        getattr(card, "blocking", False)
    ):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("attacking")) or bool(ann.get("blocking")):
            return True
    state = _resolve_state(host_or_query)
    if state is None:
        return False
    card_ids = {
        str(getattr(card, "object_id", "") or ""),
        str(getattr(card, "ref", "") or ""),
    }
    card_ids.discard("")
    combat = getattr(state, "combat", None)
    if combat is not None:
        combat_ids = _combat_member_ids(
            combat, "attackers", "blockers", "blocks", "attacking", "blocking"
        )
        if card_ids & combat_ids:
            return True
    return False


def is_legal_attacking_or_blocking_creature(host_or_query: Any, ref: str) -> bool:
    card = _resolve_card_in_state(host_or_query, ref)
    if card is None:
        return False
    if not is_creature_on_battlefield(host_or_query, card):
        return False
    return is_attacking_or_blocking(host_or_query, card)


def legal_attacking_or_blocking_creature_refs(
    host_or_query: Any,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    cards = getattr(state, "cards", None)
    if not isinstance(cards, Mapping):
        return ()
    out: list[str] = []
    seen: set[str] = set()
    for card in cards.values():
        if not is_creature_on_battlefield(host_or_query, card):
            continue
        if not is_attacking_or_blocking(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")
        if ref and ref not in seen:
            seen.add(ref)
            out.append(ref)
    return tuple(out)


def _source_instance_tag(card: Any) -> int | None:
    if card is None:
        return None
    tag = getattr(card, "entered_battlefield_turn_sequence", None)
    if isinstance(tag, int):
        return tag
    return None


def _matches_source_instance(card: Any, entry: Mapping[str, Any]) -> bool:
    recorded_ref = str(entry.get("source_ref") or "")
    recorded_oid = str(entry.get("source_object_id") or "")
    card_ref = str(getattr(card, "ref", "") or "")
    card_oid = str(getattr(card, "object_id", "") or "")
    id_match = (recorded_ref and recorded_ref == card_ref) or (
        recorded_oid and recorded_oid == card_oid
    )
    if not id_match:
        return False
    recorded_etb = entry.get("entered_battlefield_turn_sequence")
    current_etb = _source_instance_tag(card)
    if recorded_etb is not None and current_etb is not None:
        return recorded_etb == current_etb
    return True


def is_frozen_for_untap(
    host_or_query: Any, untapping_player: str, ref: str
) -> bool:
    """Non-mutating check: would `ref` be prevented from untapping during
    `untapping_player`'s next untap step due to an unconsumed Arbalest Elite
    freeze effect created by `untapping_player`?
    """
    pstate = _player_state_for(host_or_query, untapping_player)
    card = _resolve_card_in_state(host_or_query, ref)
    if pstate is None or card is None or not _is_on_battlefield(card):
        return False
    if _card_controller(card) != untapping_player:
        return False
    entries = _ensure_stats_list(pstate, ARBALEST_ELITE_FREEZE_KEY)
    for entry in entries:
        if entry.get("consumed"):
            continue
        if str(entry.get("expected_controller") or "") != untapping_player:
            continue
        if _matches_source_instance(card, entry):
            return True
    return False


def resolve_arbalest_skip_untap_step(
    sink: Any, untapping_player: str
) -> dict[str, Any]:
    """Apply and consume all one-shot skip-next-untap effects owned by
    `untapping_player` during their untap step.

    Enforces WotC ruling 2011-09-22 (9434): if another player controls Arbalest
    Elite during the activating player's next untap step, the effect is
    consumed and does nothing — it will NOT apply on a future untap step.
    """
    pstate = _player_state_for(sink, untapping_player)
    if pstate is None:
        return {"player": untapping_player, "prevented_refs": [], "expired_refs": []}
    entries = _ensure_stats_list(pstate, ARBALEST_ELITE_FREEZE_KEY)
    prevented_refs: list[str] = []
    expired_refs: list[str] = []
    for entry in entries:
        if entry.get("consumed"):
            continue
        if str(entry.get("expected_controller") or "") != untapping_player:
            continue
        entry["consumed"] = True
        source_ref = str(entry.get("source_ref") or "")
        card = _resolve_card_in_state(sink, source_ref)
        if (
            card is not None
            and _is_on_battlefield(card)
            and _matches_source_instance(card, entry)
            and _card_controller(card) == untapping_player
        ):
            prevented_refs.append(source_ref)
            entry["outcome"] = "prevented_untap"
        else:
            expired_refs.append(source_ref)
            entry["outcome"] = "expired_no_effect"

    summary_record = {
        "player": untapping_player,
        "prevented_refs": prevented_refs,
        "expired_refs": expired_refs,
    }
    if prevented_refs or expired_refs:
        _log_event(
            sink,
            untapping_player,
            ARBALEST_ELITE_UNTAP_EVENT,
            (
                f"{ARBALEST_ELITE_NAME}: untap step processed for {untapping_player} "
                f"(prevented={len(prevented_refs)}, expired={len(expired_refs)})."
            ),
            summary_record,
        )
    return summary_record


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------


def _execute_slavering_nulls(
    sink: Any, intent: SlaveringNullsCombatDiscardIntent
) -> dict[str, Any]:
    controller_state = _player_state_for(sink, intent.controller)

    # Intervening-if at trigger time (CR 603.4).
    if (
        not intent.is_combat_damage
        or str(intent.target_kind or "").lower() != "player"
        or not intent.damaged_player
        or not intent.swamp_controlled_at_trigger
    ):
        record = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "damaged_player": intent.damaged_player,
            "triggered": False,
            "swamp_on_resolution": False,
            "may_discard": False,
            "discarded_ref": "",
            "reason": "trigger_condition_not_met",
        }
        if controller_state is not None:
            _ensure_stats_list(controller_state, SLAVERING_NULLS_STATS_KEY).append(
                dict(record)
            )
        _log_event(
            sink,
            intent.controller,
            SLAVERING_NULLS_EVENT,
            f"{SLAVERING_NULLS_NAME}: trigger condition not met; no discard.",
            record,
        )
        return record

    # Intervening-if rechecked on resolution (CR 603.4).
    swamp_now = controller_controls_swamp(sink, intent.controller)
    if not swamp_now:
        record = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "damaged_player": intent.damaged_player,
            "triggered": True,
            "swamp_on_resolution": False,
            "may_discard": False,
            "discarded_ref": "",
            "reason": "no_swamp_on_resolution",
        }
        if controller_state is not None:
            _ensure_stats_list(controller_state, SLAVERING_NULLS_STATS_KEY).append(
                dict(record)
            )
        _log_event(
            sink,
            intent.controller,
            SLAVERING_NULLS_EVENT,
            f"{SLAVERING_NULLS_NAME}: no Swamp controlled on resolution; ability removed.",
            record,
        )
        return record

    if not intent.may_discard:
        record = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "damaged_player": intent.damaged_player,
            "triggered": True,
            "swamp_on_resolution": True,
            "may_discard": False,
            "discarded_ref": "",
            "reason": "controller_declined",
        }
        if controller_state is not None:
            _ensure_stats_list(controller_state, SLAVERING_NULLS_STATS_KEY).append(
                dict(record)
            )
        _log_event(
            sink,
            intent.controller,
            SLAVERING_NULLS_EVENT,
            f"{SLAVERING_NULLS_NAME}: controller declined optional discard.",
            record,
        )
        return record

    legal_hand = hand_refs_for(sink, intent.damaged_player)
    if not legal_hand:
        record = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "damaged_player": intent.damaged_player,
            "triggered": True,
            "swamp_on_resolution": True,
            "may_discard": True,
            "discarded_ref": "",
            "reason": "empty_hand",
        }
        if controller_state is not None:
            _ensure_stats_list(controller_state, SLAVERING_NULLS_STATS_KEY).append(
                dict(record)
            )
        _log_event(
            sink,
            intent.controller,
            SLAVERING_NULLS_EVENT,
            f"{SLAVERING_NULLS_NAME}: {intent.damaged_player} has no cards to discard.",
            record,
        )
        return record

    chosen_ref = intent.discard_ref
    if chosen_ref not in legal_hand:
        raise SemanticNodeError(
            f"{SLAVERING_NULLS_NAME}: discard ref {chosen_ref!r} is not in "
            f"{intent.damaged_player}'s hand"
        )
    card = _resolve_card_in_state(sink, chosen_ref)
    if card is None:
        raise SemanticNodeError(
            f"{SLAVERING_NULLS_NAME}: unable to resolve card ref {chosen_ref!r}"
        )
    _move_card_to_owner_graveyard(sink, card)

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "damaged_player": intent.damaged_player,
        "triggered": True,
        "swamp_on_resolution": True,
        "may_discard": True,
        "discarded_ref": chosen_ref,
        "reason": "discarded",
    }
    if controller_state is not None:
        _ensure_stats_list(controller_state, SLAVERING_NULLS_STATS_KEY).append(
            dict(record)
        )
    _log_event(
        sink,
        intent.controller,
        SLAVERING_NULLS_EVENT,
        f"{SLAVERING_NULLS_NAME}: {intent.damaged_player} discarded {chosen_ref}.",
        record,
    )
    return record


def _execute_arbalest_elite(
    sink: Any, intent: ArbalestEliteBurnFreezeIntent
) -> dict[str, Any]:
    controller_state = _player_state_for(sink, intent.controller)
    target_illegal = bool(intent.target_illegal) or not intent.had_target or not intent.target_ref
    if not target_illegal:
        target_illegal = not is_legal_attacking_or_blocking_creature(
            sink, intent.target_ref
        )

    # CR 608.2b / WotC ruling 2011-09-22 (9435): if the target is illegal on
    # resolution, the ability does not resolve — NO damage and NO freeze!
    if target_illegal:
        record = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "fizzled": True,
            "damage_dealt": 0,
            "freeze_applied": False,
        }
        if controller_state is not None:
            _ensure_stats_list(controller_state, ARBALEST_ELITE_STATS_KEY).append(
                dict(record)
            )
        _log_event(
            sink,
            intent.controller,
            ARBALEST_ELITE_EVENT,
            f"{ARBALEST_ELITE_NAME}: target illegal on resolution; fizzled with no damage or untap restriction.",
            record,
        )
        return record

    target_card = _resolve_card_in_state(sink, intent.target_ref)
    if target_card is None:
        raise SemanticNodeError(
            f"{ARBALEST_ELITE_NAME}: unable to resolve target ref {intent.target_ref!r}"
        )

    amount = int(intent.damage_amount)
    if amount < 0:
        raise SemanticNodeError(
            f"{ARBALEST_ELITE_NAME}: damage amount must be non-negative, got {amount}"
        )
    current_damage = int(getattr(target_card, "marked_damage", 0) or 0)
    target_card.marked_damage = current_damage + amount

    source_card = _resolve_card_in_state(sink, intent.source_ref)
    freeze_entry = {
        "source_ref": intent.source_ref,
        "source_object_id": str(getattr(source_card, "object_id", "") or intent.source_ref),
        "entered_battlefield_turn_sequence": _source_instance_tag(source_card),
        "expected_controller": intent.controller,
        "consumed": False,
        "outcome": "pending",
    }
    if controller_state is not None:
        _ensure_stats_list(controller_state, ARBALEST_ELITE_FREEZE_KEY).append(
            freeze_entry
        )

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "fizzled": False,
        "damage_dealt": amount,
        "target_marked_damage": target_card.marked_damage,
        "freeze_applied": True,
    }
    if controller_state is not None:
        _ensure_stats_list(controller_state, ARBALEST_ELITE_STATS_KEY).append(
            dict(record)
        )
    _log_event(
        sink,
        intent.controller,
        ARBALEST_ELITE_EVENT,
        (
            f"{ARBALEST_ELITE_NAME}: dealt {amount} damage to {intent.target_ref} "
            f"and will not untap during {intent.controller}'s next untap step."
        ),
        record,
    )
    return record


def execute_swamp_combat_discard_and_attacker_blocker_burn_freeze_intent(
    sink: Any,
    intent: Any,
) -> dict[str, Any]:
    if isinstance(intent, SlaveringNullsCombatDiscardIntent):
        return _execute_slavering_nulls(sink, intent)
    if isinstance(intent, ArbalestEliteBurnFreezeIntent):
        return _execute_arbalest_elite(sink, intent)
    raise SemanticNodeError(
        "Unsupported intent type for "
        "swamp_combat_discard_and_attacker_blocker_burn_freeze: "
        f"{type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Effect binder
# ---------------------------------------------------------------------------


def bind_swamp_combat_discard_and_attacker_blocker_burn_freeze_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", "")
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == SLAVERING_NULLS_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "damaged_player",
                "is_combat_damage",
                "target_kind",
                "swamp_controlled_at_trigger",
                "may_discard",
                "discard_ref",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "damaged_player" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["damaged_player"] = str(item_targets[0])
    elif op == ARBALEST_ELITE_OP:
        bound.setdefault("damage_amount", ARBALEST_ELITE_DAMAGE)
        if isinstance(item_ctx, Mapping):
            for key in ("target_ref", "had_target", "target_illegal", "damage_amount"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_ref" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_ref"] = str(item_targets[0])
    return bound


__all__: Sequence[str] = (
    "ARBALEST_ELITE_CAPABILITY",
    "ARBALEST_ELITE_DAMAGE",
    "ARBALEST_ELITE_EVENT",
    "ARBALEST_ELITE_FREEZE_KEY",
    "ARBALEST_ELITE_HANDLER_ID",
    "ARBALEST_ELITE_NAME",
    "ARBALEST_ELITE_OP",
    "ARBALEST_ELITE_ORACLE_ID",
    "ARBALEST_ELITE_STATS_KEY",
    "ARBALEST_ELITE_TEMPLATE_ID",
    "ARBALEST_ELITE_UNTAP_EVENT",
    "ArbalestEliteBurnFreezeIntent",
    "SLAVERING_NULLS_CAPABILITY",
    "SLAVERING_NULLS_EVENT",
    "SLAVERING_NULLS_HANDLER_ID",
    "SLAVERING_NULLS_NAME",
    "SLAVERING_NULLS_OP",
    "SLAVERING_NULLS_ORACLE_ID",
    "SLAVERING_NULLS_STATS_KEY",
    "SLAVERING_NULLS_TEMPLATE_ID",
    "SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_INTENT_TYPES",
    "SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_OPS",
    "SlaveringNullsCombatDiscardIntent",
    "bind_swamp_combat_discard_and_attacker_blocker_burn_freeze_effect",
    "controller_controls_swamp",
    "execute_swamp_combat_discard_and_attacker_blocker_burn_freeze_intent",
    "hand_refs_for",
    "is_attacking_or_blocking",
    "is_creature_on_battlefield",
    "is_frozen_for_untap",
    "is_legal_attacking_or_blocking_creature",
    "is_swamp_permanent",
    "legal_attacking_or_blocking_creature_refs",
    "resolve_arbalest_skip_untap_step",
    "should_trigger_slavering_nulls",
)
