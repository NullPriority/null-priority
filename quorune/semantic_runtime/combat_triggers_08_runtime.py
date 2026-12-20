"""Consolidated P2 Stage B runtime module: combat_triggers_08_runtime.

Bundles: p2_b5_06_runtime, p2_b5_53_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record
from .semantic_runtime_helpers_03 import shared_card_type_line_53d94f30 as _card_type_line
from .semantic_runtime_helpers_03 import shared_is_creature_card_ae813483 as _is_creature_card
from .semantic_runtime_helpers_03 import shared_card_printed_power_a656e297 as _card_printed_power
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_bd992ab6 as _ensure_annotations_list
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_e1f1ea9e as _ensure_stats_list
from .semantic_runtime_helpers_03 import shared_log_event_69e6ee2a as _log_event
from .semantic_runtime_helpers_03 import shared_is_creature_a9791df8 as _is_creature


# === p2_b5_06_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

COMMON_GOAL_ORACLE_ID = "d4030d30-4c24-458c-87a9-c2f80bb68d27"
COMMON_GOAL_NAME = "Common Goal"
COMMON_GOAL_CAPABILITY = "spell.common_goal.one_or_two_creatures_bite_opponent_creature"
COMMON_GOAL_TEMPLATE_ID = "p2-b5-06-common-goal-v1"
COMMON_GOAL_OP = "p2_b5_06_common_goal"
COMMON_GOAL_HANDLER_ID = "choice.p2_b5_06.common_goal.v1"
COMMON_GOAL_TARGET_OP = "p2_b5_06_common_goal_target"
COMMON_GOAL_TARGET_HANDLER_ID = "choice.p2_b5_06.common_goal_target.v1"
COMMON_GOAL_EVENT = "p2.b5_06.common_goal.resolved"
COMMON_GOAL_ANNOTATION = "p2_b5_06_common_goal_damage"
COMMON_GOAL_STATS_KEY = "p2_b5_06_common_goal_damage"

DATHON_ORACLE_ID = "76b7e1ee-43f0-4b56-822a-71b064c9201b"
DATHON_NAME = "Dathon and Picard at El-Adrel"
DATHON_CAPABILITY = "spell.dathon_and_picard.modal_pump_trample_or_each_opp_sac"
DATHON_TEMPLATE_ID = "p2-b5-06-dathon-and-picard-v1"
DATHON_OP = "p2_b5_06_dathon_and_picard"
DATHON_HANDLER_ID = "choice.p2_b5_06.dathon_and_picard.v1"

DATHON_MODE_TEMBA = "temba_his_arms_wide"
DATHON_MODE_SHAKA = "shaka_when_the_walls_fell"
DATHON_MODES: tuple[str, ...] = (DATHON_MODE_TEMBA, DATHON_MODE_SHAKA)

DATHON_TEMBA_OP = "p2_b5_06_dathon_temba"
DATHON_TEMBA_HANDLER_ID = "choice.p2_b5_06.dathon_temba.v1"
DATHON_TEMBA_EVENT = "p2.b5_06.dathon.temba_applied"
DATHON_TEMBA_ANNOTATION = "p2_b5_06_dathon_temba_rider"
DATHON_TEMBA_STATS_KEY = "p2_b5_06_dathon_temba_riders"

DATHON_SHAKA_OP = "p2_b5_06_dathon_shaka"
DATHON_SHAKA_HANDLER_ID = "choice.p2_b5_06.dathon_shaka.v1"
DATHON_SHAKA_EVENT = "p2.b5_06.dathon.shaka_sacrificed"

P2_B5_06_ORACLE_IDS: dict[str, str] = {
    COMMON_GOAL_NAME: COMMON_GOAL_ORACLE_ID,
    DATHON_NAME: DATHON_ORACLE_ID,
}

P2_B5_06_OPS: frozenset[str] = frozenset(
    {
        COMMON_GOAL_OP,
        COMMON_GOAL_TARGET_OP,
        DATHON_OP,
        DATHON_TEMBA_OP,
        DATHON_SHAKA_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------























def _is_token_card(card: Any) -> bool:
    if getattr(card, "is_token", False) is True or getattr(card, "token", False) is True:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_token") is True or annotations.get("token") is True:
            return True
    return False


def _is_nontoken_artifact_or_enchantment(host_or_query: Any, card: Any) -> bool:
    if _is_token_card(card):
        return False
    tl = _card_type_line(host_or_query, card)
    if tl:
        types = type_parts(tl)[0]
        if "artifact" in types or "enchantment" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_artifact") is True or annotations.get("is_enchantment") is True:
            return True
    return False




def _effective_power(host_or_query: Any, card: Any) -> int:
    if _on_battlefield(card):
        query_fn = getattr(host_or_query, "_public_object_query_result", None)
        if callable(query_fn):
            try:
                row = query_fn(card, _maximum_layer=None)
                eff_p = getattr(row, "effective_power", None)
                if eff_p is not None:
                    return int(eff_p)
            except Exception:
                pass
    base = _card_printed_power(host_or_query, card)
    counters = getattr(card, "counters", None)
    plus = 0
    minus = 0
    if isinstance(counters, Mapping):
        plus = int(counters.get("+1/+1", 0) or 0)
        minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus








def _opponents_in_apnap_order(host_or_query: Any, caster: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    active_seat = str(
        getattr(state, "active_player", "")
        or getattr(state, "active_seat", "")
        or (turn_order[0] if turn_order else "")
    )
    ordered = apnap_order(turn_order, active_seat) if turn_order else tuple(players.keys())
    result: list[str] = []
    for seat in ordered:
        if seat == caster:
            continue
        pstate = players.get(seat)
        if pstate is None:
            continue
        if not getattr(pstate, "in_game", True):
            continue
        result.append(seat)
    return tuple(result)


def _sacrifice_permanent(sink: Any, card: Any) -> bool:
    """Move ``card`` from the battlefield to its owner's graveyard."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    owner_seat = _card_owner(card)
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "graveyard", controller=owner_seat)
        return True
    except Exception:
        pass
    old_zone = str(getattr(card, "zone", "") or "").lower()
    controller_seat = _card_controller(card)
    players = getattr(state, "players", None) or {}
    pstate_ctrl = players.get(controller_seat)
    if pstate_ctrl is not None:
        zones = getattr(pstate_ctrl, "zones", None)
        if isinstance(zones, dict):
            src_zone = zones.get(old_zone)
            if isinstance(src_zone, list):
                src_zone[:] = [
                    x for x in src_zone if x != object_id and x != getattr(card, "ref", None)
                ]
    pstate_owner = players.get(owner_seat) or pstate_ctrl
    if pstate_owner is not None:
        zones = getattr(pstate_owner, "zones", None)
        if isinstance(zones, dict):
            dst_zone = zones.get("graveyard")
            if isinstance(dst_zone, list) and object_id not in dst_zone:
                dst_zone.append(object_id)
    card.zone = "graveyard"
    card.controller = owner_seat
    card.tapped = False
    return True


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_controlled_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of creatures currently on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_opponent_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of creatures currently on the battlefield controlled by opponents."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        ctrl = _card_controller(card)
        if not ctrl or ctrl == controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_all_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_nontoken_artifacts_or_enchantments(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of nontoken artifacts or enchantments controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_nontoken_artifact_or_enchantment(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def dathon_temba_pt_bonus(
    host_or_query: Any,
    card_or_ref: Any,
    *,
    turn_sequence: int | None = None,
) -> tuple[int, int]:
    """Return total ``(power_delta, toughness_delta)`` from active Temba riders (CR 400.7)."""
    state = _resolve_state(host_or_query)
    card = (
        _card_by_object_id_or_ref(state, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None or not _on_battlefield(card):
        return (0, 0)
    card_oid = str(getattr(card, "object_id", "") or "")
    card_ref = str(getattr(card, "ref", "") or "")
    power_total = 0
    tough_total = 0
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(DATHON_TEMBA_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, Mapping):
                continue
            if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
                continue
            entry_oid = str(entry.get("target_object_id") or "")
            if entry_oid:
                if entry_oid != card_oid:
                    continue
            elif entry.get("target_ref") != card_ref:
                continue
            power_total += int(entry.get("power_delta", 0) or 0)
            tough_total += int(entry.get("toughness_delta", 0) or 0)
    return (power_total, tough_total)


def dathon_temba_has_trample(
    host_or_query: Any,
    card_or_ref: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if an active Temba rider grants trample to ``card_or_ref`` (CR 400.7)."""
    state = _resolve_state(host_or_query)
    card = (
        _card_by_object_id_or_ref(state, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None or not _on_battlefield(card):
        return False
    card_oid = str(getattr(card, "object_id", "") or "")
    card_ref = str(getattr(card, "ref", "") or "")
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(DATHON_TEMBA_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, Mapping):
                continue
            if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
                continue
            entry_oid = str(entry.get("target_object_id") or "")
            if entry_oid:
                if entry_oid != card_oid:
                    continue
            elif entry.get("target_ref") != card_ref:
                continue
            keywords = entry.get("granted_keywords") or ()
            if "trample" in keywords:
                return True
    return False


def cleanup_dathon_temba_eot_effects(
    host_or_query: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Remove expired Temba end-of-turn riders."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    removed = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(DATHON_TEMBA_STATS_KEY)
        if not isinstance(riders, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in riders:
            if not isinstance(entry, Mapping):
                removed += 1
                continue
            if turn_sequence is None or entry.get("turn_sequence") == turn_sequence:
                removed += 1
            else:
                kept.append(dict(entry))
        stats[DATHON_TEMBA_STATS_KEY] = kept
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        kept_anns = []
        for ann in anns:
            if (
                isinstance(ann, Mapping)
                and ann.get("kind") == DATHON_TEMBA_ANNOTATION
                and (turn_sequence is None or ann.get("turn_sequence") == turn_sequence)
            ):
                continue
            kept_anns.append(ann)
        state.annotations = kept_anns
    return removed


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CommonGoalIntent:
    actor: str
    source_ref: str
    source_refs: tuple[str, ...]
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class DathonTembaIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class DathonShakaIntent:
    actor: str
    controller: str
    source_ref: str
    card_ref: str | None
    turn_sequence: int


P2_B5_06_INTENT_TYPES = (
    CommonGoalIntent,
    DathonTembaIntent,
    DathonShakaIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_06_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_06_OPS:
        return None
    if raw_effect.get("p2_b5_06_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_06_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op in (COMMON_GOAL_OP, COMMON_GOAL_TARGET_OP):
            if "source_refs" not in bound and item_ctx.get("source_refs") is not None:
                bound["source_refs"] = tuple(str(x) for x in item_ctx["source_refs"])
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == DATHON_OP:
            if "mode" not in bound and item_ctx.get("mode"):
                bound["mode"] = str(item_ctx["mode"])
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == DATHON_TEMBA_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == DATHON_SHAKA_OP:
            if "_controller" not in bound and item_ctx.get("_controller"):
                bound["_controller"] = str(item_ctx["_controller"])
            if "card_ref" not in bound and item_ctx.get("card_ref"):
                bound["card_ref"] = str(item_ctx["card_ref"])

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_common_goal(
    sink: Any,
    intent: CommonGoalIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.target_ref or not intent.source_refs:
        details = {
            "source_ref": intent.source_ref,
            "source_refs": list(intent.source_refs),
            "target_ref": intent.target_ref,
            "dealt": False,
            "total_damage": 0,
            "damage_dealt": [],
            "reason": "no_legal_targets",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_ref(sink, intent.target_ref)
    if target is None or not _on_battlefield(target) or not _is_creature_card(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "source_refs": list(intent.source_refs),
            "target_ref": intent.target_ref,
            "dealt": False,
            "total_damage": 0,
            "damage_dealt": [],
            "reason": "target_left_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    seen: set[str] = set()
    damage_entries: list[dict[str, Any]] = []
    total_damage = 0
    for src_ref in intent.source_refs:
        if src_ref in seen:
            continue
        seen.add(src_ref)
        src_card = _card_by_ref(sink, src_ref)
        if src_card is None or not _on_battlefield(src_card) or not _is_creature_card(sink, src_card):
            continue
        if _card_controller(src_card) != actor:
            continue
        power = _effective_power(sink, src_card)
        if power <= 0:
            damage_entries.append(
                {
                    "source_ref": src_ref,
                    "source_object_id": str(getattr(src_card, "object_id", "") or ""),
                    "amount": 0,
                }
            )
            continue
        current = int(getattr(target, "marked_damage", 0) or 0)
        target.marked_damage = current + power
        total_damage += power
        damage_entries.append(
            {
                "source_ref": src_ref,
                "source_object_id": str(getattr(src_card, "object_id", "") or ""),
                "amount": power,
            }
        )

    record = {
        "kind": COMMON_GOAL_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "source_refs": list(intent.source_refs),
        "damage_dealt": damage_entries,
        "total_damage": total_damage,
        "dealt": total_damage > 0,
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, COMMON_GOAL_STATS_KEY).append(record)
    _ensure_annotations_list(state).append(dict(record))

    _log_event(
        sink,
        actor,
        COMMON_GOAL_EVENT,
        f"{COMMON_GOAL_NAME}: dealt {total_damage} total damage to {target.ref}",
        record,
    )
    return actor, record


def _execute_dathon_temba(
    sink: Any,
    intent: DathonTembaIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.target_ref:
        details = {
            "source_ref": intent.source_ref,
            "mode": DATHON_MODE_TEMBA,
            "target_ref": None,
            "applied": False,
            "reason": "no_legal_creature_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_ref(sink, intent.target_ref)
    if target is None or not _on_battlefield(target) or not _is_creature_card(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "mode": DATHON_MODE_TEMBA,
            "target_ref": intent.target_ref,
            "applied": False,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    rider = {
        "kind": DATHON_TEMBA_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "power_delta": 3,
        "toughness_delta": 3,
        "granted_keywords": ["trample"],
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, DATHON_TEMBA_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "mode": DATHON_MODE_TEMBA,
        "applied": True,
    }
    _log_event(
        sink,
        actor,
        DATHON_TEMBA_EVENT,
        f"{DATHON_NAME}: Temba granted +3/+3 and trample to {target.ref} until end of turn",
        details,
    )
    return actor, details


def _execute_dathon_shaka(
    sink: Any,
    intent: DathonShakaIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if not intent.card_ref:
        details = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "mode": DATHON_MODE_SHAKA,
            "card_ref": None,
            "sacrificed": False,
            "reason": "no_legal_nontoken_artifact_or_enchantment",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    card = _card_by_ref(sink, intent.card_ref)
    if (
        card is None
        or not _on_battlefield(card)
        or _card_controller(card) != actor
        or not _is_nontoken_artifact_or_enchantment(sink, card)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "mode": DATHON_MODE_SHAKA,
            "card_ref": intent.card_ref,
            "sacrificed": False,
            "reason": "illegal_or_missing_permanent",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    moved = _sacrifice_permanent(sink, card)
    details = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "mode": DATHON_MODE_SHAKA,
        "card_ref": str(card.ref),
        "new_object_id": str(getattr(card, "object_id", "") or ""),
        "sacrificed": moved,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        DATHON_SHAKA_EVENT,
        f"{DATHON_NAME}: {actor} sacrificed {card.ref} (Shaka, When the Walls Fell)",
        details,
    )
    return actor, details


def execute_p2_b5_06_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CommonGoalIntent):
        return _execute_common_goal(sink, intent)
    if isinstance(intent, DathonTembaIntent):
        return _execute_dathon_temba(sink, intent)
    if isinstance(intent, DathonShakaIntent):
        return _execute_dathon_shaka(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_06 intent: {type(intent).__name__}")


# === p2_b5_53_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BISON_WHISTLE_ORACLE_ID = "47e77918-13ec-47ce-9256-5a3b5bf8d315"
BISON_WHISTLE_NAME = "Bison Whistle"
BISON_WHISTLE_CAPABILITY = "activated.bison_whistle.look_top_bison_bf_creature_hand_else_gy"
BISON_WHISTLE_TEMPLATE_ID = "p2-b5-53-bison-whistle-v1"
BISON_WHISTLE_OP = "p2_b5_53_bison_whistle"
BISON_WHISTLE_HANDLER_ID = "choice.p2_b5_53.bison_whistle.v1"
BISON_WHISTLE_EVENT = "p2.b5_53.bison_whistle.resolved"

BISON_WHISTLE_DEST_BATTLEFIELD = "battlefield"
BISON_WHISTLE_DEST_HAND = "hand"
BISON_WHISTLE_DEST_GRAVEYARD = "graveyard"
BISON_WHISTLE_DEST_DECLINE = "decline"

CHONG_AND_LILY_ORACLE_ID = "faffc9fb-32b3-4015-8c3f-e6b45002c050"
CHONG_AND_LILY_NAME = "Chong and Lily, Nomads"
CHONG_AND_LILY_CAPABILITY = "trigger.attack.bards_modal_saga_lore_or_team_pump"
CHONG_AND_LILY_TEMPLATE_ID = "p2-b5-53-chong-and-lily-nomads-v1"
CHONG_AND_LILY_OP = "p2_b5_53_chong_and_lily_nomads"
CHONG_AND_LILY_SAGA_TARGETS_OP = "p2_b5_53_chong_and_lily_nomads_saga_targets"
CHONG_AND_LILY_HANDLER_ID = "choice.p2_b5_53.chong_and_lily_nomads.v1"
CHONG_AND_LILY_SAGA_TARGETS_HANDLER_ID = "choice.p2_b5_53.chong_and_lily_nomads_saga_targets.v1"
CHONG_AND_LILY_EVENT = "p2.b5_53.chong_and_lily_nomads.resolved"
CHONG_AND_LILY_LORE_EVENT = "p2.b5_53.chong_and_lily_nomads.lore_counter_added"

CHONG_AND_LILY_MODE_LORE = "put_lore_counters"
CHONG_AND_LILY_MODE_PUMP = "creatures_get_power_boost"
CHONG_AND_LILY_MODES: tuple[str, ...] = (
    CHONG_AND_LILY_MODE_LORE,
    CHONG_AND_LILY_MODE_PUMP,
)

P2_B5_53_ORACLE_IDS: dict[str, str] = {
    BISON_WHISTLE_NAME: BISON_WHISTLE_ORACLE_ID,
    CHONG_AND_LILY_NAME: CHONG_AND_LILY_ORACLE_ID,
}

P2_B5_53_OPS: frozenset[str] = frozenset(
    {
        BISON_WHISTLE_OP,
        CHONG_AND_LILY_OP,
        CHONG_AND_LILY_SAGA_TARGETS_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------























def _is_bison(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "bison" in type_parts(tl)[1]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        subtypes = annotations.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(st).lower() == "bison" for st in subtypes):
                return True
    return False


def _is_saga(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "saga" in type_parts(tl)[1]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        subtypes = annotations.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(st).lower() == "saga" for st in subtypes):
                return True
    return False


def _is_bard(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "bard" in type_parts(tl)[1]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        subtypes = annotations.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(st).lower() == "bard" for st in subtypes):
                return True
    return False




def _move_card(
    sink: Any,
    card: Any,
    destination_zone: str,
    *,
    controller: str,
) -> bool:
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id or not controller:
        return False

    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, destination_zone, controller=controller)
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = _card_controller(card)
    card_owner = _card_owner(card)
    players = getattr(state, "players", None) or {}
    for seat in dict.fromkeys((old_ctrl, card_owner)):
        pstate = players.get(seat)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_list = zones.get(old_zone)
            if isinstance(src_list, list):
                src_list[:] = [
                    x for x in src_list if x != object_id and x != getattr(card, "ref", None)
                ]

    dst_pstate = players.get(controller)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.setdefault(destination_zone, [])
            if isinstance(dst_list, list) and object_id not in dst_list:
                dst_list.append(object_id)

    card.zone = destination_zone
    card.controller = controller
    if destination_zone != "battlefield":
        card.tapped = False
    return True


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def bison_whistle_top_card(host_or_query: Any, seat: str) -> Any | None:
    """Return the top card of ``seat``'s library (index ``-1``), or ``None``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return None
    top_id = str(library[-1])
    return _card_by_object_id_or_ref(state, top_id)


def bison_whistle_legal_destinations(
    host_or_query: Any,
    card: Any | None,
) -> tuple[str, ...]:
    """Return the legal destinations for ``card`` looked at by Bison Whistle.

    - Bison creature: ``("battlefield", "hand", "decline")``
    - Bison non-creature: ``("battlefield", "graveyard", "decline")``
    - Non-Bison creature: ``("hand", "decline")``
    - Non-Bison non-creature: ``("graveyard", "decline")``
    - Empty library (``None``): ``()``
    """
    if card is None:
        return ()
    is_bison = _is_bison(host_or_query, card)
    is_creature = _is_creature(host_or_query, card)
    options: list[str] = []
    if is_bison:
        options.append(BISON_WHISTLE_DEST_BATTLEFIELD)
    if is_creature:
        options.append(BISON_WHISTLE_DEST_HAND)
    else:
        options.append(BISON_WHISTLE_DEST_GRAVEYARD)
    options.append(BISON_WHISTLE_DEST_DECLINE)
    return tuple(options)


def legal_chong_and_lily_sagas(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of Sagas on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if _is_saga(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def total_lore_counters_among_sagas(host_or_query: Any, seat: str) -> int:
    """Return the total number of lore counters on Sagas controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    total = 0
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if not _is_saga(host_or_query, card):
            continue
        counters = getattr(card, "counters", None)
        if isinstance(counters, Mapping):
            total += max(0, int(counters.get("lore", 0) or 0))
    return total


def bards_attacked_this_event(host_or_query: Any, seat: str, attacker_refs: Any = ()) -> bool:
    """Return True if at least one Bard controlled by ``seat`` is in ``attacker_refs``."""
    state = _resolve_state(host_or_query)
    for ref in attacker_refs or ():
        card = _card_by_object_id_or_ref(state, str(ref))
        if card is not None and _on_battlefield(card) and _card_controller(card) == seat:
            if _is_bard(host_or_query, card):
                return True
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BisonWhistleIntent:
    actor: str
    source_ref: str
    top_card_oid: str
    destination: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ChongAndLilyNomadsLoreIntent:
    actor: str
    source_ref: str
    saga_refs: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ChongAndLilyNomadsPumpIntent:
    actor: str
    source_ref: str
    turn_sequence: int


P2_B5_53_INTENT_TYPES = (
    BisonWhistleIntent,
    ChongAndLilyNomadsLoreIntent,
    ChongAndLilyNomadsPumpIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_53_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_53_OPS:
        return None
    if raw_effect.get("p2_b5_53_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_53_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == BISON_WHISTLE_OP:
            if "destination" not in bound and "destination" in item_ctx:
                bound["destination"] = str(item_ctx.get("destination") or "")
        elif op in {CHONG_AND_LILY_OP, CHONG_AND_LILY_SAGA_TARGETS_OP}:
            for key in ("mode", "saga_refs"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_bison_whistle(
    sink: Any,
    intent: BisonWhistleIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    dest = intent.destination
    top_card = bison_whistle_top_card(state, actor)

    moved = False
    revealed = False
    actual_dest = BISON_WHISTLE_DEST_DECLINE
    public_card_ref = ""

    if top_card is not None and (
        not intent.top_card_oid
        or str(getattr(top_card, "object_id", "")) == intent.top_card_oid
    ):
        legal = bison_whistle_legal_destinations(sink, top_card)
        if dest in legal:
            if dest == BISON_WHISTLE_DEST_BATTLEFIELD and _is_bison(sink, top_card):
                moved = _move_card(sink, top_card, "battlefield", controller=actor)
                if moved:
                    actual_dest = BISON_WHISTLE_DEST_BATTLEFIELD
                    public_card_ref = str(getattr(top_card, "ref", "") or "")
            elif dest == BISON_WHISTLE_DEST_HAND and _is_creature(sink, top_card):
                revealed = True
                moved = _move_card(sink, top_card, "hand", controller=actor)
                if moved:
                    actual_dest = BISON_WHISTLE_DEST_HAND
                    public_card_ref = str(getattr(top_card, "ref", "") or "")
            elif dest == BISON_WHISTLE_DEST_GRAVEYARD and not _is_creature(sink, top_card):
                moved = _move_card(
                    sink, top_card, "graveyard", controller=_card_owner(top_card)
                )
                if moved:
                    actual_dest = BISON_WHISTLE_DEST_GRAVEYARD
                    public_card_ref = str(getattr(top_card, "ref", "") or "")

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "destination": actual_dest,
        "moved": moved,
        "revealed": revealed,
        "turn_sequence": intent.turn_sequence,
    }
    if public_card_ref:
        details["card_ref"] = public_card_ref

    summary = (
        f"{BISON_WHISTLE_NAME}: moved top card to {actual_dest}"
        + (" (revealed)" if revealed else "")
        if moved
        else f"{BISON_WHISTLE_NAME}: left top card on library"
    )
    _log_event(sink, actor, BISON_WHISTLE_EVENT, summary, details)
    return actor, details


def _execute_chong_and_lily_lore(
    sink: Any,
    intent: ChongAndLilyNomadsLoreIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    updated: list[dict[str, Any]] = []

    for ref in intent.saga_refs:
        card = _card_by_object_id_or_ref(state, ref)
        if (
            card is None
            or not _on_battlefield(card)
            or _card_controller(card) != actor
            or not _is_saga(sink, card)
        ):
            continue
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict):
            new_count = int(counters.get("lore", 0) or 0) + 1
            counters["lore"] = new_count
        else:
            new_count = 1
            card.counters = {"lore": new_count}
        canonical_ref = str(getattr(card, "ref", ref))
        entry = {"saga_ref": canonical_ref, "lore_counters": new_count}
        updated.append(entry)
        _log_event(
            sink,
            actor,
            CHONG_AND_LILY_LORE_EVENT,
            f"{CHONG_AND_LILY_NAME}: put a lore counter on {canonical_ref} (now {new_count})",
            {
                "source_ref": intent.source_ref,
                "saga_ref": canonical_ref,
                "lore_counters": new_count,
                "turn_sequence": intent.turn_sequence,
            },
        )

    details = {
        "source_ref": intent.source_ref,
        "mode": CHONG_AND_LILY_MODE_LORE,
        "sagas_updated": updated,
        "lore_counters_added": len(updated),
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{CHONG_AND_LILY_NAME}: added a lore counter to {len(updated)} Saga(s)"
    )
    _log_event(sink, actor, CHONG_AND_LILY_EVENT, summary, details)
    return actor, details


def _execute_chong_and_lily_pump(
    sink: Any,
    intent: ChongAndLilyNomadsPumpIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    power_bonus = total_lore_counters_among_sagas(sink, actor)
    affected_refs: list[str] = []

    if power_bonus > 0:
        cards = getattr(state, "cards", None) or {}
        for card in cards.values():
            if not _on_battlefield(card):
                continue
            if _card_controller(card) != actor:
                continue
            if not _is_creature(sink, card):
                continue
            anns = getattr(card, "annotations", None)
            if not isinstance(anns, dict):
                anns = dict(anns) if isinstance(anns, Mapping) else {}
                card.annotations = anns
            anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + power_bonus
            temp_mods = anns.get("temporary_modifiers")
            if not isinstance(temp_mods, list):
                temp_mods = []
                anns["temporary_modifiers"] = temp_mods
            temp_mods.append(
                {
                    "source_ref": intent.source_ref,
                    "power_delta": power_bonus,
                    "toughness_delta": 0,
                    "duration": "until_end_of_turn",
                    "source_tag": CHONG_AND_LILY_TEMPLATE_ID,
                    "turn_sequence": intent.turn_sequence,
                }
            )
            affected_refs.append(str(getattr(card, "ref", "") or ""))

    affected_refs.sort()
    details = {
        "source_ref": intent.source_ref,
        "mode": CHONG_AND_LILY_MODE_PUMP,
        "power_bonus": power_bonus,
        "affected_refs": affected_refs,
        "duration": "until_end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{CHONG_AND_LILY_NAME}: {len(affected_refs)} creature(s) got +{power_bonus}/+0 until end of turn"
    )
    _log_event(sink, actor, CHONG_AND_LILY_EVENT, summary, details)
    return actor, details


def execute_p2_b5_53_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BisonWhistleIntent):
        return _execute_bison_whistle(sink, intent)
    if isinstance(intent, ChongAndLilyNomadsLoreIntent):
        return _execute_chong_and_lily_lore(sink, intent)
    if isinstance(intent, ChongAndLilyNomadsPumpIntent):
        return _execute_chong_and_lily_pump(sink, intent)
    raise TypeError(f"Unsupported p2_b5_53 intent type: {type(intent).__name__}")
