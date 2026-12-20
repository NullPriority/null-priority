"""Consolidated P2 Stage B runtime module: static_control_04_runtime.

Bundles: p2_b4_60_runtime, p2_b5_22_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record
from .semantic_runtime_helpers_03 import shared_card_type_line_e3629961 as _card_type_line
from .semantic_runtime_helpers_03 import shared_is_creature_72afb50a as _is_creature
from .semantic_runtime_helpers_03 import shared_card_keywords_d2a2fa31 as _card_keywords
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_f4d5c2a5 as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_4cc3399d as _ensure_annotations_list
from .semantic_runtime_helpers_01 import shared_ensure_card_annotations_dict_904696f3 as _ensure_card_annotations_dict
from .semantic_runtime_helpers_03 import shared_log_event_6423e7b1 as _log_event
from .semantic_runtime_helpers_02 import shared_ensure_counters_dict_7ffcf549 as _ensure_counters_dict


# === p2_b4_60_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

RAY_OF_COMMAND_ORACLE_ID = "adf41d29-403d-4936-9689-3148d103e700"
RAY_OF_COMMAND_NAME = "Ray of Command"
RAY_OF_COMMAND_CAPABILITY = "spell.ray_of_command.untap_steal_haste_delayed_tap"
RAY_OF_COMMAND_TEMPLATE_ID = "p2-b4-60-ray-of-command-v1"
RAY_OF_COMMAND_OP = "p2_b4_60_ray_of_command"
RAY_OF_COMMAND_HANDLER_ID = "choice.p2_b4_60.ray_of_command.v1"
RAY_OF_COMMAND_EVENT = "p2.b4_60.ray_of_command.resolved"
RAY_OF_COMMAND_TAP_EVENT = "p2.b4_60.ray_of_command.lost_control_tap"
RAY_OF_COMMAND_STATS_KEY = "p2_b4_60_ray_of_command_riders"
RAY_OF_COMMAND_ANNOTATION = "p2_b4_60_ray_of_command"

RUHAN_ORACLE_ID = "82d109ea-3421-46eb-9bbf-f7f28b548ea6"
RUHAN_NAME = "Ruhan of the Fomori"
RUHAN_CAPABILITY = "trigger.begin_combat.ruhan_random_opponent_must_attack"
RUHAN_TEMPLATE_ID = "p2-b4-60-ruhan-begin-combat-v1"
RUHAN_OP = "p2_b4_60_ruhan_of_the_fomori"
RUHAN_HANDLER_ID = "choice.p2_b4_60.ruhan_of_the_fomori.v1"
RUHAN_EVENT = "p2.b4_60.ruhan_of_the_fomori.resolved"
RUHAN_STATS_KEY = "p2_b4_60_ruhan_attack_requirements"
RUHAN_ANNOTATION = "p2_b4_60_ruhan_of_the_fomori"

P2_B4_60_ORACLE_IDS: dict[str, str] = {
    RAY_OF_COMMAND_NAME: RAY_OF_COMMAND_ORACLE_ID,
    RUHAN_NAME: RUHAN_ORACLE_ID,
}

P2_B4_60_OPS: frozenset[str] = frozenset(
    {
        RAY_OF_COMMAND_OP,
        RUHAN_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------























def _is_targetable_by_ray_of_command(
    host_or_query: Any,
    card: Any,
    actor: str,
) -> bool:
    """Respect shroud, hexproof (for opponents), and protection from blue."""
    kws = _card_keywords(host_or_query, card)
    if "shroud" in kws:
        return False
    controller = _card_controller(card)
    if controller != actor and "hexproof" in kws:
        return False
    if "protection from blue" in kws or "protection from instants" in kws:
        return False
    if "protection from everything" in kws:
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("shroud") is True:
            return False
        if controller != actor and ann.get("hexproof") is True:
            return False
        prot = ann.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"blue", "u", "instant", "instants", "everything"}:
                return False
    return True


def _active_opponents(host_or_query: Any, actor: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or players.keys())
    if not turn_order:
        return ()
    ordered = apnap_order(turn_order, actor if actor in turn_order else turn_order[0])
    result: list[str] = []
    for seat in ordered:
        if seat == actor:
            continue
        pstate = players.get(seat)
        if pstate is None:
            continue
        if not bool(getattr(pstate, "in_game", True)):
            continue
        result.append(seat)
    return tuple(result)










def _grant_temp_keyword(card: Any, keyword: str, tag: str) -> None:
    anns = _ensure_card_annotations_dict(card)
    temp_kws = anns.get("temporary_keywords")
    if not isinstance(temp_kws, list):
        temp_kws = list(temp_kws) if isinstance(temp_kws, (tuple, set, frozenset)) else []
    kw = keyword.strip().lower()
    if kw not in temp_kws:
        temp_kws.append(kw)
    anns["temporary_keywords"] = temp_kws

    granted = anns.get("granted_keyword_sources")
    if not isinstance(granted, list):
        granted = []
    entry = {"keyword": kw, "source_tag": tag, "duration": "until_end_of_turn"}
    if entry not in granted:
        granted.append(entry)
    anns["granted_keyword_sources"] = granted


def _revoke_temp_keyword(card: Any, keyword: str, tag: str) -> None:
    anns = _ensure_card_annotations_dict(card)
    kw = keyword.strip().lower()
    granted = anns.get("granted_keyword_sources")
    if isinstance(granted, list):
        remaining = [
            e
            for e in granted
            if not (
                isinstance(e, Mapping)
                and e.get("keyword") == kw
                and e.get("source_tag") == tag
            )
        ]
        anns["granted_keyword_sources"] = remaining
        still_granted = any(
            isinstance(e, Mapping) and e.get("keyword") == kw for e in remaining
        )
    else:
        still_granted = False
    if not still_granted:
        temp_kws = anns.get("temporary_keywords")
        if isinstance(temp_kws, list) and kw in temp_kws:
            anns["temporary_keywords"] = [k for k in temp_kws if k != kw]


# ---------------------------------------------------------------------------
# Legal query helpers
# ---------------------------------------------------------------------------

def legal_ray_of_command_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of creatures controlled by active opponents that are legal
    targets for Ray of Command (tapped or untapped)."""
    state = _resolve_state(host_or_query)
    opponents = set(_active_opponents(host_or_query, actor))
    if not opponents:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) not in opponents:
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by_ray_of_command(host_or_query, card, actor):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def legal_ruhan_opponents(host_or_query: Any, actor: str) -> tuple[str, ...]:
    """Return active opponents of ``actor`` in APNAP order."""
    return _active_opponents(host_or_query, actor)


def choose_ruhan_opponent_at_random(
    host_or_query: Any,
    actor: str,
    *,
    source_object_id: str = "",
    turn_sequence: int = 0,
    combat_index: int = 0,
) -> str | None:
    """Deterministically pick an active opponent at random using game seed."""
    opponents = legal_ruhan_opponents(host_or_query, actor)
    if not opponents:
        return None
    if len(opponents) == 1:
        return opponents[0]
    state = _resolve_state(host_or_query)
    config = getattr(state, "config", None)
    base_seed = getattr(config, "seed", None)
    if base_seed is None:
        base_seed = getattr(host_or_query, "seed", 0)
    digest_input = f"ruhan:{base_seed}:{actor}:{source_object_id}:{turn_sequence}:{combat_index}"
    seed_int = int(hashlib.sha256(digest_input.encode("utf-8")).hexdigest()[:16], 16)
    rng = random.Random(seed_int)
    return opponents[rng.randrange(len(opponents))]


def _next_ruhan_combat_index(
    host_or_query: Any,
    actor: str,
    source_object_id: str,
    turn_sequence: int,
) -> int:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return 1
    riders = getattr(pstate, "stats", None) or {}
    existing = riders.get(RUHAN_STATS_KEY) or []
    count = sum(
        1
        for r in existing
        if isinstance(r, Mapping)
        and r.get("source_object_id") == source_object_id
        and r.get("turn_sequence") == turn_sequence
    )
    return count + 1


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RayOfCommandIntent:
    actor: str
    source_ref: str = ""
    target_ref: str = ""
    turn_sequence: int = 0


@dataclass(frozen=True)
class RuhanOfTheFomoriIntent:
    actor: str
    source_ref: str = ""
    chosen_opponent: str | None = None
    combat_index: int = 0
    turn_sequence: int = 0


P2_B4_60_INTENT_TYPES = (
    RayOfCommandIntent,
    RuhanOfTheFomoriIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_60_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_60_OPS:
        return None
    if raw_effect.get("p2_b4_60_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_60_version for {op}")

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
        if op == RAY_OF_COMMAND_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref") is not None:
                bound["target_ref"] = str(item_ctx["target_ref"] or "")
        if op == RUHAN_OP:
            if "chosen_opponent" not in bound and item_ctx.get("chosen_opponent") is not None:
                val = item_ctx.get("chosen_opponent")
                bound["chosen_opponent"] = str(val) if val else None
            if "combat_index" not in bound and item_ctx.get("combat_index") is not None:
                bound["combat_index"] = int(item_ctx["combat_index"])

    return bound


# ---------------------------------------------------------------------------
# Executors & lifecycle helpers
# ---------------------------------------------------------------------------

def _execute_ray_of_command(
    sink: Any,
    intent: RayOfCommandIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    target_ref = intent.target_ref
    if not target_ref:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "resolved": False,
            "reason": "no_target",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, RAY_OF_COMMAND_EVENT, f"{RAY_OF_COMMAND_NAME} had no target", details)
        return RAY_OF_COMMAND_EVENT, details

    card = _card_by_ref(sink, target_ref)
    if card is None or not _on_battlefield(card):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "not_on_battlefield",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, RAY_OF_COMMAND_EVENT, f"{RAY_OF_COMMAND_NAME} fizzled (not on battlefield)", details)
        return RAY_OF_COMMAND_EVENT, details

    opponents = set(_active_opponents(sink, actor))
    prev_controller = _card_controller(card)
    if prev_controller not in opponents:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "previous_controller": prev_controller,
            "resolved": False,
            "reason": "not_controlled_by_opponent",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, RAY_OF_COMMAND_EVENT, f"{RAY_OF_COMMAND_NAME} fizzled (illegal controller)", details)
        return RAY_OF_COMMAND_EVENT, details

    if not _is_creature(sink, card):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "not_a_creature",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, RAY_OF_COMMAND_EVENT, f"{RAY_OF_COMMAND_NAME} fizzled (not a creature)", details)
        return RAY_OF_COMMAND_EVENT, details

    if not _is_targetable_by_ray_of_command(sink, card, actor):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "no_longer_targetable",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, RAY_OF_COMMAND_EVENT, f"{RAY_OF_COMMAND_NAME} fizzled (not targetable)", details)
        return RAY_OF_COMMAND_EVENT, details

    was_tapped = bool(getattr(card, "tapped", False))
    card.tapped = False
    card.controller = actor
    target_oid = str(getattr(card, "object_id", "") or "")
    source_tag = f"{RAY_OF_COMMAND_ANNOTATION}:{source_oid or intent.source_ref}:{target_oid}:{turn_seq}"
    _grant_temp_keyword(card, "haste", source_tag)

    rider = {
        "source_object_id": source_oid,
        "source_ref": intent.source_ref,
        "target_object_id": target_oid,
        "target_ref": str(card.ref),
        "previous_controller": prev_controller,
        "gaining_controller": actor,
        "granted_keyword": "haste",
        "source_tag": source_tag,
        "layer": 2,
        "duration": "until_end_of_turn",
        "was_tapped": was_tapped,
        "turn_sequence": turn_seq,
        "active": True,
        "delayed_trigger_fired": False,
        "ended_reason": None,
    }
    if actor_pstate is not None:
        _ensure_stats_list(actor_pstate, RAY_OF_COMMAND_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(
        {
            "kind": RAY_OF_COMMAND_ANNOTATION,
            **rider,
        }
    )
    card_anns = _ensure_card_annotations_dict(card)
    card_anns["control_changed_by"] = RAY_OF_COMMAND_ANNOTATION
    card_anns["previous_controller"] = prev_controller

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "target_ref": str(card.ref),
        "target_object_id": target_oid,
        "previous_controller": prev_controller,
        "was_tapped": was_tapped,
        "untapped": True,
        "granted_haste": True,
        "delayed_tap_installed": True,
        "resolved": True,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        RAY_OF_COMMAND_EVENT,
        f"{RAY_OF_COMMAND_NAME} untapped and gained control of {card.ref} with haste until end of turn",
        details,
    )
    return RAY_OF_COMMAND_EVENT, details


def expire_ray_of_command_at_cleanup(
    sink: Any,
    *,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    """Expire active Ray of Command control-change / haste effects during cleanup
    (CR 514.2) and fire the delayed trigger to tap the creature on control loss."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    results: list[dict[str, Any]] = []

    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(RAY_OF_COMMAND_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict):
                continue
            if not rider.get("active", False):
                continue
            if turn_sequence is not None and rider.get("turn_sequence") != turn_sequence:
                continue

            target_oid = str(rider.get("target_object_id") or "")
            target_ref = str(rider.get("target_ref") or "")
            card = _card_by_object_id_or_ref(sink, target_oid) or _card_by_ref(sink, target_ref)
            source_tag = str(rider.get("source_tag") or "")
            gaining_ctrl = str(rider.get("gaining_controller") or seat)
            prev_ctrl = str(rider.get("previous_controller") or "")

            if card is None or not _on_battlefield(card) or str(getattr(card, "object_id", "") or "") != target_oid:
                rider["active"] = False
                rider["ended_reason"] = "left_battlefield"
                results.append({"target_ref": target_ref, "ended_reason": "left_battlefield", "tapped": False})
                continue

            _revoke_temp_keyword(card, "haste", source_tag)

            current_ctrl = _card_controller(card)
            if current_ctrl == gaining_ctrl and prev_ctrl:
                card.controller = prev_ctrl
                was_tapped = bool(getattr(card, "tapped", False))
                card.tapped = True
                rider["active"] = False
                rider["delayed_trigger_fired"] = True
                rider["ended_reason"] = "cleanup"
                tap_details = {
                    "target_ref": str(card.ref),
                    "target_object_id": target_oid,
                    "losing_controller": gaining_ctrl,
                    "returned_to": prev_ctrl,
                    "was_already_tapped": was_tapped,
                    "tapped": True,
                    "ended_reason": "cleanup",
                    "turn_sequence": rider.get("turn_sequence", 0),
                }
                _log_event(
                    sink,
                    gaining_ctrl,
                    RAY_OF_COMMAND_TAP_EVENT,
                    f"{RAY_OF_COMMAND_NAME} ended at cleanup; returned {card.ref} to {prev_ctrl} and tapped it",
                    tap_details,
                )
                results.append(tap_details)
            else:
                rider["active"] = False
                rider["ended_reason"] = "control_already_changed"
                results.append(
                    {
                        "target_ref": str(card.ref),
                        "ended_reason": "control_already_changed",
                        "tapped": False,
                    }
                )

    return results


def handle_ray_of_command_control_loss(
    sink: Any,
    target_ref_or_oid: str,
    new_controller: str,
) -> list[dict[str, Any]]:
    """Fire the delayed trigger when the Ray of Command controller loses control
    of the creature for any reason prior to cleanup."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    card = _card_by_object_id_or_ref(sink, target_ref_or_oid)
    if card is None or not _on_battlefield(card):
        return []
    target_oid = str(getattr(card, "object_id", "") or "")
    target_ref = str(getattr(card, "ref", "") or "")
    results: list[dict[str, Any]] = []

    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(RAY_OF_COMMAND_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict):
                continue
            if not rider.get("active", False):
                continue
            if str(rider.get("target_object_id") or "") != target_oid:
                continue
            gaining_ctrl = str(rider.get("gaining_controller") or seat)
            if new_controller == gaining_ctrl:
                continue

            card.controller = new_controller
            was_tapped = bool(getattr(card, "tapped", False))
            card.tapped = True
            rider["active"] = False
            rider["delayed_trigger_fired"] = True
            rider["ended_reason"] = "control_changed"
            rider["lost_to"] = new_controller
            tap_details = {
                "target_ref": target_ref,
                "target_object_id": target_oid,
                "losing_controller": gaining_ctrl,
                "lost_to": new_controller,
                "was_already_tapped": was_tapped,
                "tapped": True,
                "ended_reason": "control_changed",
                "turn_sequence": rider.get("turn_sequence", 0),
            }
            _log_event(
                sink,
                gaining_ctrl,
                RAY_OF_COMMAND_TAP_EVENT,
                f"{RAY_OF_COMMAND_NAME} controller lost control of {target_ref} to {new_controller}; tapped it",
                tap_details,
            )
            results.append(tap_details)

    return results


def _execute_ruhan_of_the_fomori(
    sink: Any,
    intent: RuhanOfTheFomoriIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    opponents = legal_ruhan_opponents(sink, actor)
    combat_index = intent.combat_index or _next_ruhan_combat_index(
        sink, actor, source_oid, turn_seq
    )

    if not opponents:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "chosen_opponent": None,
            "combat_index": combat_index,
            "must_attack_player_only": False,
            "reason": "no_opponents",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, RUHAN_EVENT, f"{RUHAN_NAME} had no opponent to choose", details)
        return RUHAN_EVENT, details

    chosen = intent.chosen_opponent
    if chosen is not None and chosen not in opponents:
        raise SemanticNodeError(
            f"Illegal opponent {chosen!r} for {RUHAN_NAME}; active opponents: {opponents}"
        )
    if chosen is None:
        chosen = choose_ruhan_opponent_at_random(
            sink,
            actor,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
            combat_index=combat_index,
        )

    # Multiple combat phases: supersede any prior combat's active requirement.
    if actor_pstate is not None:
        riders = _ensure_stats_list(actor_pstate, RUHAN_STATS_KEY)
        for existing in riders:
            if (
                isinstance(existing, dict)
                and existing.get("active", False)
                and existing.get("source_object_id") == source_oid
            ):
                existing["active"] = False
                existing["ended_reason"] = "superseded_by_new_combat"

        rider = {
            "source_object_id": source_oid,
            "source_ref": intent.source_ref,
            "controller": actor,
            "chosen_opponent": chosen,
            "must_attack_player_only": True,
            "turn_sequence": turn_seq,
            "combat_index": combat_index,
            "active": True,
            "ended_reason": None,
        }
        riders.append(rider)
    else:
        rider = {
            "source_object_id": source_oid,
            "source_ref": intent.source_ref,
            "controller": actor,
            "chosen_opponent": chosen,
            "must_attack_player_only": True,
            "turn_sequence": turn_seq,
            "combat_index": combat_index,
            "active": True,
            "ended_reason": None,
        }

    _ensure_annotations_list(state).append(
        {
            "kind": RUHAN_ANNOTATION,
            **rider,
        }
    )
    if source is not None:
        src_anns = _ensure_card_annotations_dict(source)
        src_anns["ruhan_forced_opponent"] = chosen
        src_anns["ruhan_combat_index"] = combat_index

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "chosen_opponent": chosen,
        "combat_index": combat_index,
        "must_attack_player_only": True,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        RUHAN_EVENT,
        f"{RUHAN_NAME} chose {chosen} at random (combat #{combat_index}); must attack that player if able",
        details,
    )
    return RUHAN_EVENT, details


def evaluate_ruhan_attack_requirement(
    host_or_query: Any,
    ruhan_ref_or_oid: str,
    *,
    has_attack_cost: bool = False,
    cant_attack: bool = False,
) -> dict[str, Any]:
    """Evaluate Ruhan's attack requirement at declare attackers step (per rulings)."""
    state = _resolve_state(host_or_query)
    card = _card_by_object_id_or_ref(host_or_query, ruhan_ref_or_oid)
    if card is None or not _on_battlefield(card):
        return {
            "forced_opponent": None,
            "must_attack_chosen_player": False,
            "can_choose_other_or_skip": True,
            "reason": "not_on_battlefield",
        }
    controller = _card_controller(card)
    target_oid = str(getattr(card, "object_id", "") or "")
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    active_rider: dict[str, Any] | None = None
    if pstate is not None:
        stats = getattr(pstate, "stats", None) or {}
        for r in reversed(stats.get(RUHAN_STATS_KEY) or []):
            if (
                isinstance(r, dict)
                and r.get("active", False)
                and r.get("source_object_id") == target_oid
            ):
                active_rider = r
                break
    if active_rider is None:
        return {
            "forced_opponent": None,
            "must_attack_chosen_player": False,
            "can_choose_other_or_skip": True,
            "reason": "no_active_requirement",
        }

    chosen = str(active_rider.get("chosen_opponent") or "")
    if not chosen or chosen not in _active_opponents(host_or_query, controller):
        return {
            "forced_opponent": None,
            "must_attack_chosen_player": False,
            "can_choose_other_or_skip": True,
            "reason": "chosen_opponent_left_game",
        }
    if bool(getattr(card, "tapped", False)):
        return {
            "forced_opponent": chosen,
            "must_attack_chosen_player": False,
            "can_choose_other_or_skip": True,
            "reason": "tapped",
        }
    if cant_attack:
        return {
            "forced_opponent": chosen,
            "must_attack_chosen_player": False,
            "can_choose_other_or_skip": True,
            "reason": "cant_attack",
        }
    kws = _card_keywords(host_or_query, card)
    summoning_sick = bool(getattr(card, "summoning_sick", False)) or bool(
        (getattr(card, "annotations", None) or {}).get("summoning_sick", False)
    )
    if summoning_sick and "haste" not in kws:
        return {
            "forced_opponent": chosen,
            "must_attack_chosen_player": False,
            "can_choose_other_or_skip": True,
            "reason": "summoning_sick",
        }
    if has_attack_cost:
        return {
            "forced_opponent": chosen,
            "must_attack_chosen_player": False,
            "can_choose_other_or_skip": True,
            "reason": "attack_cost_not_forced",
        }

    return {
        "forced_opponent": chosen,
        "must_attack_chosen_player": True,
        "must_attack_player_only": True,
        "can_choose_other_or_skip": False,
        "reason": "forced_to_attack_player",
    }


def clear_ruhan_attack_requirement(
    sink: Any,
    ruhan_ref_or_oid: str | None = None,
) -> int:
    """Clear active Ruhan attack requirements at end of combat."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    target_oid = ""
    if ruhan_ref_or_oid:
        card = _card_by_object_id_or_ref(sink, ruhan_ref_or_oid)
        target_oid = str(getattr(card, "object_id", "") or "") if card is not None else ruhan_ref_or_oid
    cleared = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(RUHAN_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict) or not rider.get("active", False):
                continue
            if target_oid and rider.get("source_object_id") != target_oid:
                continue
            rider["active"] = False
            rider["ended_reason"] = "end_of_combat"
            cleared += 1
    return cleared


def execute_p2_b4_60_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RayOfCommandIntent):
        return _execute_ray_of_command(sink, intent)
    if isinstance(intent, RuhanOfTheFomoriIntent):
        return _execute_ruhan_of_the_fomori(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_60 intent: {type(intent).__name__}")


# === p2_b5_22_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MARVEL_BOY_ORACLE_ID = "7a315db3-e66c-4648-b7a0-5aef2ce9b580"
MARVEL_BOY_NAME = "Marvel Boy, Noh-Varr"
MARVEL_BOY_CAPABILITY = (
    "trigger.marvel_boy_noh_varr.creature_enters_or_power_up_counter"
)
MARVEL_BOY_TEMPLATE_ID = "p2-b5-22-marvel-boy-counter-v1"
MARVEL_BOY_OP = "p2_b5_22_marvel_boy_counter"
MARVEL_BOY_HANDLER_ID = "choice.p2_b5_22.marvel_boy_counter.v1"
MARVEL_BOY_EVENT = "p2.b5_22.marvel_boy.counter_placed"

PANTHER_POUNCE_ORACLE_ID = "ead0820e-fc6b-4ab2-9110-048d6d53985d"
PANTHER_POUNCE_NAME = "Panther Pounce"
PANTHER_POUNCE_CAPABILITY = (
    "spell.panther_pounce.investigate_pump_flying_untap"
)
PANTHER_POUNCE_TEMPLATE_ID = "p2-b5-22-panther-pounce-v1"
PANTHER_POUNCE_OP = "p2_b5_22_panther_pounce"
PANTHER_POUNCE_HANDLER_ID = "choice.p2_b5_22.panther_pounce.v1"
PANTHER_POUNCE_EVENT = "p2.b5_22.panther_pounce.resolved"
PANTHER_POUNCE_EFFECT_PREFIX = "p2_b5_22:panther_pounce:"

PLUS_ONE_COUNTER_KEY = "+1/+1"

P2_B5_22_ORACLE_IDS: dict[str, str] = {
    MARVEL_BOY_NAME: MARVEL_BOY_ORACLE_ID,
    PANTHER_POUNCE_NAME: PANTHER_POUNCE_ORACLE_ID,
}

P2_B5_22_OPS: frozenset[str] = frozenset(
    {
        MARVEL_BOY_OP,
        PANTHER_POUNCE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------









def _card_types(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    type_line = ""
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is not None:
        name = getattr(card, "printed_name", None) or ""
        if name:
            try:
                data = card_db.lookup(name)
                if isinstance(data, Mapping):
                    type_line = str(data.get("type_line") or "")
                elif data is not None:
                    type_line = str(getattr(data, "type_line", "") or "")
            except Exception:
                type_line = ""
    if not type_line:
        type_line = str(
            getattr(card, "type_line", None)
            or (getattr(card, "token_characteristics", None) or {}).get("type_line")
            or ""
        )
    types, subtypes, supertypes = type_parts(type_line)
    return frozenset(types), frozenset(subtypes), frozenset(supertypes)


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    types, _, _ = _card_types(host_or_query, card)
    return "creature" in types




def _append_event(
    state: Any,
    *,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    from ..entity_models import Event

    events = getattr(state, "events", None)
    if not isinstance(events, list):
        return
    event_id = len(events) + 1
    revision = int(getattr(state, "revision", 0) or 0)
    turn_sequence = _current_turn_sequence(state)
    active_player = str(getattr(state, "active_player", None) or actor or "")
    phase = str(getattr(state, "phase", None) or "main")
    step = str(getattr(state, "step", None) or "")
    events.append(
        Event(
            event_id=event_id,
            revision=revision,
            turn_sequence=turn_sequence,
            active_player=active_player,
            phase=phase,
            step=step,
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
    )


def _next_timestamp(sink: Any) -> int:
    fn = getattr(sink, "_next_zone_timestamp", None)
    if callable(fn):
        return int(fn())
    state = _resolve_state(sink)
    existing = getattr(state, "continuous_effects", None) or ()
    return len(existing) + 1


# ---------------------------------------------------------------------------
# Legal target queries & trigger matcher
# ---------------------------------------------------------------------------

def legal_players_for_panther_pounce(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted seats of all in-game players."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    seats = [
        str(seat)
        for seat, player in players.items()
        if getattr(player, "in_game", True)
    ]
    return tuple(sorted(seats))


def legal_creatures_for_panther_pounce(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all non-phased-out creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if _is_battlefield_creature(host_or_query, card) and getattr(card, "ref", None)
    ]
    return tuple(sorted(refs))


def marvel_boy_trigger_matches(
    host_or_query: Any,
    source_card: Any,
    *,
    entering_card: Any | None = None,
    power_up_actor: str | None = None,
    is_power_up: bool = False,
) -> bool:
    """Return True if Marvel Boy's trigger fires for the given event.

    Triggers when:
    1. Another creature you control enters the battlefield (not self-entry), OR
    2. You activate a power-up ability (CR 702.193).
    """
    if source_card is None or getattr(source_card, "zone", None) != "battlefield":
        return False
    if getattr(source_card, "phased_out", False):
        return False
    controller = str(getattr(source_card, "controller", "") or "")
    if not controller:
        return False

    if is_power_up:
        return str(power_up_actor or "") == controller

    if entering_card is None:
        return False
    if getattr(entering_card, "object_id", None) == getattr(source_card, "object_id", None):
        return False
    if str(getattr(entering_card, "controller", "") or "") != controller:
        return False
    return _is_battlefield_creature(host_or_query, entering_card)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MarvelBoyCounterIntent:
    actor: str
    source_ref: str
    expected_logical_object_id: str | None = None
    trigger_kind: str = "creature_enters"
    trigger_ref: str | None = None
    turn_sequence: int = 0
    reason: str = "Marvel Boy, Noh-Varr: put a +1/+1 counter on Marvel Boy"


@dataclass(frozen=True, slots=True)
class PantherPounceIntent:
    actor: str
    source_ref: str
    target_player: str | None = None
    target_creature_ref: str | None = None
    expected_creature_logical_object_id: str | None = None
    turn_sequence: int = 0
    reason: str = "Panther Pounce"


P2_B5_22_INTENT_TYPES: tuple[type[Any], ...] = (
    MarvelBoyCounterIntent,
    PantherPounceIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def execute_marvel_boy_counter_intent(
    sink: Any,
    intent: MarvelBoyCounterIntent,
) -> dict[str, Any]:
    """Put a +1/+1 counter on Marvel Boy if it is still the same battlefield object."""
    state = _resolve_state(sink)
    source = _card_by_object_id_or_ref(sink, intent.source_ref)
    if (
        source is None
        or getattr(source, "zone", None) != "battlefield"
        or getattr(source, "phased_out", False)
    ):
        return {"counter_placed": False, "reason": "source_left_battlefield"}

    if intent.expected_logical_object_id is not None:
        current_logical = getattr(source, "logical_object_id", None)
        if current_logical != intent.expected_logical_object_id:
            return {"counter_placed": False, "reason": "logical_object_mismatch"}

    counters = _ensure_counters_dict(source)
    before = int(counters.get(PLUS_ONE_COUNTER_KEY, 0) or 0)
    counters[PLUS_ONE_COUNTER_KEY] = before + 1
    after = counters[PLUS_ONE_COUNTER_KEY]

    _append_event(
        state,
        actor=intent.actor,
        code=MARVEL_BOY_EVENT,
        summary=f"{MARVEL_BOY_NAME} gains a +1/+1 counter ({before} -> {after})",
        details={
            "source_ref": getattr(source, "ref", intent.source_ref),
            "source_object_id": getattr(source, "object_id", None),
            "trigger_kind": intent.trigger_kind,
            "trigger_ref": intent.trigger_ref,
            "counters_before": before,
            "counters_after": after,
            "turn_sequence": intent.turn_sequence,
        },
    )
    return {
        "counter_placed": True,
        "source_ref": getattr(source, "ref", intent.source_ref),
        "trigger_kind": intent.trigger_kind,
        "counters_before": before,
        "counters_after": after,
    }


def execute_panther_pounce_intent(
    sink: Any,
    intent: PantherPounceIntent,
) -> dict[str, Any]:
    """Resolve Panther Pounce:

    1. Target player investigates (via ``FixedInvestigateSpec(1)``).
    2. Target creature gets +1/+0 (Layer 7c) and gains flying (Layer 6)
       until end of turn.
    3. Untap that creature.
    """
    from ..continuous_effect_state import commit_continuous_effect
    from ..continuous_effects import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..effect_runtime.objects_stack_and_tokens import _record_and_dispatch_investigate
    from ..fixed_token_production import FixedInvestigateSpec
    from ..object_predicate import ObjectQuerySpec
    from ..token_creation import create_tokens

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}

    player_obj = players.get(intent.target_player) if intent.target_player else None
    player_legal = player_obj is not None and getattr(player_obj, "in_game", True)

    target_creature = (
        _card_by_object_id_or_ref(sink, intent.target_creature_ref)
        if intent.target_creature_ref
        else None
    )
    creature_legal = _is_battlefield_creature(sink, target_creature)
    if creature_legal and intent.expected_creature_logical_object_id is not None:
        if getattr(target_creature, "logical_object_id", None) != intent.expected_creature_logical_object_id:
            creature_legal = False

    if not player_legal and not creature_legal:
        _append_event(
            state,
            actor=intent.actor,
            code=PANTHER_POUNCE_EVENT,
            summary=f"{PANTHER_POUNCE_NAME} fizzled (no legal targets)",
            details={
                "source_ref": intent.source_ref,
                "fizzled": True,
                "clues_created": [],
                "target_creature_ref": intent.target_creature_ref,
            },
        )
        return {
            "fizzled": True,
            "investigated": False,
            "clues_created": (),
            "target_player": intent.target_player,
            "target_creature_ref": intent.target_creature_ref,
            "pumped": False,
            "granted_flying": False,
            "untapped": False,
        }

    clues_created: tuple[str, ...] = ()
    investigated = False
    if player_legal and intent.target_player is not None:
        clue_spec = FixedInvestigateSpec(1).effect()
        clues_created = tuple(
            create_tokens(
                sink,
                intent.target_player,
                name=str(clue_spec["name"]),
                quantity=1,
                tapped=False,
                characteristics=dict(clue_spec["characteristics"]),
                reason=f"{intent.reason} (investigate)",
            )
        )
        _record_and_dispatch_investigate(
            sink,
            controller=intent.target_player,
            count=1,
            reason=f"{intent.reason} (investigate)",
        )
        investigated = True

    pumped = False
    granted_flying = False
    untapped = False
    if creature_legal and target_creature is not None:
        identity = ContinuousObjectIdentity(
            target_creature.object_id,
            getattr(target_creature, "logical_object_id", target_creature.object_id),
        )
        ts = _next_timestamp(sink)
        pt_effect = ContinuousEffect(
            effect_id=f"{PANTHER_POUNCE_EFFECT_PREFIX}pt:{target_creature.object_id}:{ts}",
            source_id=intent.source_ref or target_creature.object_id,
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            timestamp=ts,
            operations=(ContinuousOperation("modify_power_toughness", (1, 0)),),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(identity,),
        )
        flying_effect = ContinuousEffect(
            effect_id=f"{PANTHER_POUNCE_EFFECT_PREFIX}flying:{target_creature.object_id}:{ts + 1}",
            source_id=intent.source_ref or target_creature.object_id,
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=ts + 1,
            operations=(ContinuousOperation("add_ability", "Flying"),),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(identity,),
        )
        commit_continuous_effect(state, pt_effect)
        commit_continuous_effect(state, flying_effect)
        pumped = True
        granted_flying = True

        was_tapped = bool(getattr(target_creature, "tapped", False))
        if was_tapped:
            target_creature.tapped = False
            untapped = True

    _append_event(
        state,
        actor=intent.actor,
        code=PANTHER_POUNCE_EVENT,
        summary=f"{PANTHER_POUNCE_NAME} resolved",
        details={
            "source_ref": intent.source_ref,
            "fizzled": False,
            "investigated": investigated,
            "target_player": intent.target_player if player_legal else None,
            "clues_created": list(clues_created),
            "target_creature_ref": (
                getattr(target_creature, "ref", intent.target_creature_ref)
                if creature_legal
                else None
            ),
            "pumped": pumped,
            "granted_flying": granted_flying,
            "untapped": untapped,
            "turn_sequence": intent.turn_sequence,
        },
    )
    return {
        "fizzled": False,
        "investigated": investigated,
        "target_player": intent.target_player if player_legal else None,
        "clues_created": clues_created,
        "target_creature_ref": (
            getattr(target_creature, "ref", intent.target_creature_ref)
            if creature_legal
            else None
        ),
        "pumped": pumped,
        "granted_flying": granted_flying,
        "untapped": untapped,
    }


def execute_p2_b5_22_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, MarvelBoyCounterIntent):
        return execute_marvel_boy_counter_intent(sink, intent)
    if isinstance(intent, PantherPounceIntent):
        return execute_panther_pounce_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_22 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_22_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_22_OPS:
        return None
    if raw_effect.get("p2_b5_22_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_22_version for {op}")

    actor = str(raw_effect.get("_actor") or getattr(item, "controller", "") or "")
    source_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None)
    state = _resolve_state(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid) if source_oid else None
    source_ref = str(
        raw_effect.get("_source_ref")
        or (getattr(source_card, "ref", None) if source_card is not None else None)
        or ""
    )

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    if op == MARVEL_BOY_OP and source_card is not None:
        bound.setdefault(
            "expected_logical_object_id",
            getattr(source_card, "logical_object_id", None),
        )
    return bound
