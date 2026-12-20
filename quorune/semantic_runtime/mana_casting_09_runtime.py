"""Consolidated P2 Stage B runtime module: mana_casting_09_runtime.

Bundles: p2_b5_57_runtime, p2_b6_12_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..tap_state import STUN_COUNTER_NAME
from .context import card_has_semantic_capability, SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_record_for_371592cf as _card_record_for
from .semantic_runtime_helpers_02 import shared_card_type_line_4b00b89e as _card_type_line
from .semantic_runtime_helpers_03 import shared_card_types_2a1d806a as _card_types
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_09d7b894 as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event
from .semantic_runtime_helpers_01 import shared_is_battlefield_permanent_dba5647e as _is_battlefield_permanent
from .semantic_runtime_helpers_03 import shared_is_legal_battlefield_creature_d5c06a33 as _is_legal_battlefield_creature
from .semantic_runtime_helpers_02 import shared_move_card_to_graveyard_aed72672 as _move_card_to_graveyard
from .semantic_runtime_helpers_02 import shared_ensure_stats_dict_ccdd921b as _ensure_stats_dict
from .semantic_runtime_helpers_01 import shared_is_in_game_player_22edccac as _is_in_game_player


# === p2_b5_57_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

VENGEFUL_VILLAGERS_ORACLE_ID = "ad6442c2-7aa2-4c24-8133-f679a3499bde"
VENGEFUL_VILLAGERS_NAME = "Vengeful Villagers"
VENGEFUL_VILLAGERS_TEMPLATE_ID = "p2-b5-57-vengeful-villagers-v1"
VENGEFUL_VILLAGERS_OP = "p2_b5_57_vengeful_villagers"
VENGEFUL_VILLAGERS_SAC_OP = "p2_b5_57_vengeful_villagers_sac"
VENGEFUL_VILLAGERS_HANDLER_ID = "choice.p2_b5_57.vengeful_villagers.v1"
VENGEFUL_VILLAGERS_SAC_HANDLER_ID = "choice.p2_b5_57.vengeful_villagers_sac.v1"
VENGEFUL_VILLAGERS_CAPABILITY = "trigger.attacks.vengeful_villagers_tap_may_sac_stun"
VENGEFUL_VILLAGERS_TAP_EVENT = "p2.b5_57.vengeful_villagers.tapped"
VENGEFUL_VILLAGERS_SAC_EVENT = "p2.b5_57.vengeful_villagers.sacrifice_resolved"
VILLAGERS_OPTION_DECLINE = "decline"

WATERBENDERS_RESTORATION_ORACLE_ID = "285046f6-b3c4-4eb7-8712-9dffebabc762"
WATERBENDERS_RESTORATION_NAME = "Waterbender's Restoration"
WATERBENDERS_RESTORATION_TEMPLATE_ID = "p2-b5-57-waterbenders-restoration-v1"
WATERBENDERS_RESTORATION_COST_OP = "p2_b5_57_waterbenders_restoration_cost"
WATERBENDERS_RESTORATION_OP = "p2_b5_57_waterbenders_restoration"
WATERBENDERS_RESTORATION_RETURN_OP = "p2_b5_57_waterbenders_restoration_return"
WATERBENDERS_RESTORATION_HANDLER_ID = "choice.p2_b5_57.waterbenders_restoration.v1"
WATERBENDERS_RESTORATION_COST_CAPABILITY = "cost.waterbenders_restoration.waterbend_x"
WATERBENDERS_RESTORATION_CAPABILITY = "spell.waterbenders_restoration.waterbend_x_blink_creatures"
WATERBENDERS_RESTORATION_EXILE_EVENT = "p2.b5_57.waterbenders_restoration.exiled"
WATERBENDERS_RESTORATION_RETURN_EVENT = "p2.b5_57.waterbenders_restoration.returned"
WATERBENDERS_RESTORATION_STATS_KEY = "p2_b5_57_waterbenders_restoration_riders"

P2_B5_57_ORACLE_IDS: dict[str, str] = {
    VENGEFUL_VILLAGERS_NAME: VENGEFUL_VILLAGERS_ORACLE_ID,
    WATERBENDERS_RESTORATION_NAME: WATERBENDERS_RESTORATION_ORACLE_ID,
}

P2_B5_57_OPS: frozenset[str] = frozenset(
    {
        VENGEFUL_VILLAGERS_OP,
        VENGEFUL_VILLAGERS_SAC_OP,
        WATERBENDERS_RESTORATION_COST_OP,
        WATERBENDERS_RESTORATION_OP,
        WATERBENDERS_RESTORATION_RETURN_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------























def _is_legal_artifact_or_creature(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    types = _card_types(host_or_query, card)
    return "artifact" in types or "creature" in types




def _exile_cards_simultaneously(
    sink: Any,
    cards: list[Any],
    exiling_controller: str,
) -> None:
    """Exile ``cards`` simultaneously using ZoneTransitionOwner when available."""
    if not cards:
        return
    state = _resolve_state(sink)
    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        owner_helper = ZoneTransitionOwner(sink)
        oids = tuple(str(getattr(c, "object_id", "")) for c in cards)
        if len(oids) == 1:
            owner_helper.move_card(
                oids[0],
                "exile",
                exiling_controller=exiling_controller,
            )
            return
        try:
            owner_helper.move_cards_simultaneously(
                oids,
                "exile",
                destination_controllers={
                    oid: str(getattr(state.cards[oid], "owner", None) or exiling_controller)
                    for oid in oids
                    if oid in getattr(state, "cards", {})
                },
            )
            return
        except Exception:
            for oid in oids:
                owner_helper.move_card(
                    oid,
                    "exile",
                    exiling_controller=exiling_controller,
                )
            return

    players = getattr(state, "players", {}) or {}
    for card in cards:
        oid = str(getattr(card, "object_id", ""))
        owner = str(getattr(card, "owner", None) or exiling_controller)
        old_zone = str(getattr(card, "zone", "") or "")
        old_controller = str(getattr(card, "controller", None) or owner)
        if old_zone and old_controller in players:
            src_zone = players[old_controller].zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
        dest_player = players.get(owner)
        if dest_player is not None:
            dest_zone = dest_player.zones.setdefault("exile", [])
            if oid not in dest_zone:
                dest_zone.append(oid)
        card.zone = "exile"
        card.controller = owner
        card.tapped = False


def _return_card_to_battlefield_under_owner(sink: Any, card: Any, actor: str) -> None:
    """Return an exiled ``card`` to the battlefield under its owner's control."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "battlefield", controller=owner, tapped=False)
        return

    players = getattr(state, "players", {}) or {}
    for p in players.values():
        src_zone = p.zones.get("exile", [])
        if oid in src_zone:
            src_zone.remove(oid)
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("battlefield", [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = "battlefield"
    card.controller = owner
    card.tapped = False
    card.marked_damage = 0


# ---------------------------------------------------------------------------
# Public legality & waterbend helpers
# ---------------------------------------------------------------------------

def legal_opponent_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) != controller
        and getattr(card, "ref", None)
        and _is_legal_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_own_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_legal_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_sac_artifacts_or_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_legal_artifact_or_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_waterbend_tap_candidates(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return untapped artifacts or creatures controlled by ``controller``.

    Per ruling 12911 for waterbend, creatures with summoning sickness may be
    tapped to help pay a waterbend cost.
    """
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and not bool(getattr(card, "tapped", False))
        and _is_legal_artifact_or_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def compute_waterbend_payment(
    host_or_query: Any,
    controller: str,
    x_value: int,
    tapped_refs: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Validate a waterbend ``{X}`` payment plan and compute remaining generic mana.

    Each distinct legal untapped artifact or creature in ``tapped_refs`` pays
    for ``{1}`` of the generic mana in waterbend ``{X}``, up to ``x_value``
    (rulings 12907 / 12909 / 12910 / 12911).
    """
    if x_value < 0:
        raise ValueError(f"Waterbend X must be non-negative, got {x_value}")
    unique_tapped = tuple(dict.fromkeys(tapped_refs))
    if len(unique_tapped) > x_value:
        raise ValueError(
            f"Cannot tap {len(unique_tapped)} permanents to pay waterbend {{{x_value}}}"
        )
    legal = set(legal_waterbend_tap_candidates(host_or_query, controller))
    illegal = [r for r in unique_tapped if r not in legal]
    if illegal:
        raise ValueError(f"Illegal waterbend tap candidate(s): {', '.join(illegal)}")
    return {
        "x_value": x_value,
        "tapped_refs": unique_tapped,
        "tap_reduction": len(unique_tapped),
        "remaining_generic_mana": x_value - len(unique_tapped),
        "colored_mana": "{U}{U}",
    }


def apply_waterbend_tap_cost(
    sink: Any,
    controller: str,
    x_value: int,
    tapped_refs: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Validate and tap the chosen artifacts/creatures to pay waterbend ``{X}``."""
    plan = compute_waterbend_payment(sink, controller, x_value, tapped_refs)
    for ref in plan["tapped_refs"]:
        card = _card_by_object_id_or_ref(sink, ref)
        if card is not None:
            card.tapped = True
    return plan


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class VengefulVillagersTapIntent:
    controller: str
    source_ref: str
    target_ref: str
    capability: str = VENGEFUL_VILLAGERS_CAPABILITY


@dataclass(frozen=True)
class VengefulVillagersSacStunIntent:
    controller: str
    source_ref: str
    target_ref: str
    sacrifice_ref: str
    capability: str = VENGEFUL_VILLAGERS_CAPABILITY


@dataclass(frozen=True)
class WaterbendersRestorationExileIntent:
    controller: str
    source_ref: str
    target_refs: tuple[str, ...]
    x_value: int
    turn_sequence: int
    capability: str = WATERBENDERS_RESTORATION_CAPABILITY


@dataclass(frozen=True)
class WaterbendersRestorationReturnIntent:
    controller: str
    source_ref: str
    exiled_refs: tuple[str, ...]
    rider_id: str = ""
    capability: str = WATERBENDERS_RESTORATION_CAPABILITY


P2_B5_57_INTENT_TYPES = (
    VengefulVillagersTapIntent,
    VengefulVillagersSacStunIntent,
    WaterbendersRestorationExileIntent,
    WaterbendersRestorationReturnIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_vengeful_villagers_tap(
    sink: Any,
    intent: VengefulVillagersTapIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    legal = (
        target is not None
        and getattr(target, "controller", None) != actor
        and _is_legal_battlefield_creature(sink, target)
    )
    if not legal:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "tapped": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            VENGEFUL_VILLAGERS_TAP_EVENT,
            f"{VENGEFUL_VILLAGERS_NAME}: tap fizzled ({intent.target_ref} not a legal opponent creature)",
            details,
        )
        return actor, details

    already_tapped = bool(getattr(target, "tapped", False))
    target.tapped = True
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "tapped": True,
        "already_tapped": already_tapped,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        VENGEFUL_VILLAGERS_TAP_EVENT,
        f"{VENGEFUL_VILLAGERS_NAME}: tapped {target.ref}",
        details,
    )
    return actor, details


def _execute_vengeful_villagers_sac_stun(
    sink: Any,
    intent: VengefulVillagersSacStunIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    if not intent.sacrifice_ref:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "sacrifice_ref": "",
            "sacrificed": False,
            "stun_added": False,
            "declined": True,
        }
        _log_event(
            sink,
            actor,
            VENGEFUL_VILLAGERS_SAC_EVENT,
            f"{VENGEFUL_VILLAGERS_NAME}: declined to sacrifice an artifact or creature",
            details,
        )
        return actor, details

    sac = _card_by_object_id_or_ref(sink, intent.sacrifice_ref)
    sac_legal = (
        sac is not None
        and getattr(sac, "controller", None) == actor
        and _is_legal_artifact_or_creature(sink, sac)
    )
    if not sac_legal:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "sacrifice_ref": intent.sacrifice_ref,
            "sacrificed": False,
            "stun_added": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            VENGEFUL_VILLAGERS_SAC_EVENT,
            f"{VENGEFUL_VILLAGERS_NAME}: sacrifice skipped ({intent.sacrifice_ref} not a legal artifact or creature)",
            details,
        )
        return actor, details

    sac_ref = str(sac.ref)
    _move_card_to_graveyard(sink, sac, actor)

    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    stun_added = False
    stun_total = 0
    if _is_battlefield_permanent(target):
        counters = getattr(target, "counters", None)
        if counters is None:
            counters = {}
            setattr(target, "counters", counters)
        stun_total = int(counters.get(STUN_COUNTER_NAME, 0) or 0) + 1
        counters[STUN_COUNTER_NAME] = stun_total
        stun_added = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "sacrifice_ref": sac_ref,
        "sacrificed": True,
        "stun_added": stun_added,
        "stun_counters": stun_total,
        "declined": False,
    }
    _log_event(
        sink,
        actor,
        VENGEFUL_VILLAGERS_SAC_EVENT,
        f"{VENGEFUL_VILLAGERS_NAME}: sacrificed {sac_ref}, stun_added={stun_added}",
        details,
    )
    return actor, details


def _execute_waterbenders_restoration_exile(
    sink: Any,
    intent: WaterbendersRestorationExileIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    to_exile: list[Any] = []
    seen: set[str] = set()
    for raw_ref in intent.target_refs:
        card = _card_by_object_id_or_ref(sink, raw_ref)
        if card is None:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if getattr(card, "controller", None) != actor:
            continue
        if not _is_legal_battlefield_creature(sink, card):
            continue
        seen.add(ref)
        to_exile.append(card)

    if not to_exile:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "x_value": intent.x_value,
            "exiled_refs": [],
            "rider_id": "",
            "fizzled": intent.x_value > 0,
        }
        _log_event(
            sink,
            actor,
            WATERBENDERS_RESTORATION_EXILE_EVENT,
            f"{WATERBENDERS_RESTORATION_NAME}: no creatures exiled (x={intent.x_value})",
            details,
        )
        return actor, details

    exiled_entries = [
        {
            "object_id": str(getattr(c, "object_id", "")),
            "ref": str(getattr(c, "ref", "")),
            "owner": str(getattr(c, "owner", None) or actor),
            "is_token": bool(getattr(c, "is_token", False)),
        }
        for c in to_exile
    ]
    _exile_cards_simultaneously(sink, to_exile, actor)

    rider_id = f"wr:{intent.source_ref}:{intent.turn_sequence}:{len(exiled_entries)}"
    rider = {
        "rider_id": rider_id,
        "source_ref": intent.source_ref,
        "controller": actor,
        "turn_sequence": intent.turn_sequence,
        "entries": exiled_entries,
        "trigger_on": "next_end_step",
        "consumed": False,
    }
    players = getattr(state, "players", {}) or {}
    pstate = players.get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, WATERBENDERS_RESTORATION_STATS_KEY).append(rider)

    exiled_refs = [e["ref"] for e in exiled_entries]
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "x_value": intent.x_value,
        "exiled_refs": exiled_refs,
        "rider_id": rider_id,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        WATERBENDERS_RESTORATION_EXILE_EVENT,
        f"{WATERBENDERS_RESTORATION_NAME}: exiled {len(exiled_refs)} creature(s)",
        details,
    )
    return actor, details


def _execute_waterbenders_restoration_return(
    sink: Any,
    intent: WaterbendersRestorationReturnIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    returned: list[dict[str, str]] = []
    skipped: list[str] = []

    for ref in intent.exiled_refs:
        card = _card_by_object_id_or_ref(sink, ref)
        if card is None or getattr(card, "zone", None) != "exile":
            skipped.append(ref)
            continue
        if bool(getattr(card, "is_token", False)):
            skipped.append(ref)
            continue
        owner = str(getattr(card, "owner", None) or actor)
        _return_card_to_battlefield_under_owner(sink, card, actor)
        returned.append({"ref": str(getattr(card, "ref", ref)), "owner": owner})

    if intent.rider_id:
        players = getattr(state, "players", {}) or {}
        pstate = players.get(actor)
        if pstate is not None:
            for rider in (getattr(pstate, "stats", {}) or {}).get(
                WATERBENDERS_RESTORATION_STATS_KEY, ()
            ):
                if isinstance(rider, dict) and rider.get("rider_id") == intent.rider_id:
                    rider["consumed"] = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "rider_id": intent.rider_id,
        "returned": returned,
        "skipped": skipped,
    }
    _log_event(
        sink,
        actor,
        WATERBENDERS_RESTORATION_RETURN_EVENT,
        f"{WATERBENDERS_RESTORATION_NAME}: returned {len(returned)} card(s) under owner's control",
        details,
    )
    return actor, details


def execute_p2_b5_57_end_step_returns(
    sink: Any,
    actor: str | None = None,
) -> list[dict[str, Any]]:
    """Resolve all unconsumed Waterbender's Restoration delayed end-step riders."""
    state = _resolve_state(sink)
    players = getattr(state, "players", {}) or {}
    seats = [actor] if actor is not None else list(players.keys())
    results: list[dict[str, Any]] = []
    for seat in seats:
        pstate = players.get(seat)
        if pstate is None:
            continue
        riders = (getattr(pstate, "stats", {}) or {}).get(
            WATERBENDERS_RESTORATION_STATS_KEY, ()
        )
        for rider in list(riders):
            if not isinstance(rider, dict) or rider.get("consumed"):
                continue
            entries = rider.get("entries") or ()
            exiled_refs = tuple(
                str(e["ref"])
                for e in entries
                if isinstance(e, Mapping) and e.get("ref") and not e.get("is_token")
            )
            intent = WaterbendersRestorationReturnIntent(
                controller=str(rider.get("controller") or seat),
                source_ref=str(rider.get("source_ref") or ""),
                exiled_refs=exiled_refs,
                rider_id=str(rider.get("rider_id") or ""),
            )
            _, details = _execute_waterbenders_restoration_return(sink, intent)
            results.append(details)
    return results


def execute_p2_b5_57_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, VengefulVillagersTapIntent):
        return _execute_vengeful_villagers_tap(sink, intent)
    if isinstance(intent, VengefulVillagersSacStunIntent):
        return _execute_vengeful_villagers_sac_stun(sink, intent)
    if isinstance(intent, WaterbendersRestorationExileIntent):
        return _execute_waterbenders_restoration_exile(sink, intent)
    if isinstance(intent, WaterbendersRestorationReturnIntent):
        return _execute_waterbenders_restoration_return(sink, intent)
    raise TypeError(f"Unsupported p2_b5_57 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_57_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_57_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound


# === p2_b6_12_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ALANIA_ORACLE_ID = "63d50d5e-56de-44c4-b906-b2a21a56e3f3"
ALANIA_NAME = "Alania, Divergent Storm"
ALANIA_TEMPLATE_ID = "p2-b6-12-alania-divergent-storm-v1"
ALANIA_OP = "p2_b6_12_alania_divergent_storm"
ALANIA_NEW_TARGETS_OP = "p2_b6_12_alania_new_targets"
ALANIA_HANDLER_ID = "choice.p2_b6_12.alania_divergent_storm.v1"
ALANIA_NEW_TARGETS_HANDLER_ID = "choice.p2_b6_12.alania_new_targets.v1"
ALANIA_CAPABILITY = (
    "triggered.alania_divergent_storm.first_instant_sorcery_or_otter_gift_draw_copy"
)
ALANIA_EVENT = "p2.b6_12.alania_divergent_storm.resolved"
ALANIA_CAST_STATS_KEY = "p2_b6_12_alania_cast_history"
ALANIA_OPTION_DECLINE = "decline"
ALANIA_OPTION_KEEP = "keep"

BLACK_SUNS_TWILIGHT_ORACLE_ID = "af105cda-1f7c-4868-9407-a97c46bd762d"
BLACK_SUNS_TWILIGHT_NAME = "Black Sun's Twilight"
BLACK_SUNS_TWILIGHT_TEMPLATE_ID = "p2-b6-12-black-suns-twilight-v1"
BLACK_SUNS_TWILIGHT_OP = "p2_b6_12_black_suns_twilight"
BLACK_SUNS_TWILIGHT_REANIMATE_OP = "p2_b6_12_black_suns_twilight_reanimate"
BLACK_SUNS_TWILIGHT_HANDLER_ID = "choice.p2_b6_12.black_suns_twilight.v1"
BLACK_SUNS_TWILIGHT_REANIMATE_HANDLER_ID = (
    "choice.p2_b6_12.black_suns_twilight_reanimate.v1"
)
BLACK_SUNS_TWILIGHT_CAPABILITY = (
    "spell.black_suns_twilight.minus_x_and_reanimate_tapped"
)
BLACK_SUNS_TWILIGHT_EVENT = "p2.b6_12.black_suns_twilight.resolved"
BLACK_SUNS_TWILIGHT_MOD_ANNOTATION = "p2_b6_12_black_suns_twilight_mod"
BLACK_SUNS_TWILIGHT_REANIMATE_MIN_X = 5

P2_B6_12_ORACLE_IDS: dict[str, str] = {
    ALANIA_NAME: ALANIA_ORACLE_ID,
    BLACK_SUNS_TWILIGHT_NAME: BLACK_SUNS_TWILIGHT_ORACLE_ID,
}

P2_B6_12_OPS: frozenset[str] = frozenset(
    {
        ALANIA_OP,
        ALANIA_NEW_TARGETS_OP,
        BLACK_SUNS_TWILIGHT_OP,
        BLACK_SUNS_TWILIGHT_REANIMATE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------













def _card_type_parts_lower(
    host_or_query: Any, card: Any
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return (frozenset(), frozenset(), frozenset())
    types, subtypes, supertypes = type_parts(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
        frozenset(p.lower() for p in supertypes),
    )


def _card_mana_value(host_or_query: Any, card: Any) -> int:
    raw = getattr(card, "mana_value", None)
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return int(raw)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_mv = ann.get("mana_value")
        if isinstance(ann_mv, (int, float)) and not isinstance(ann_mv, bool):
            return int(ann_mv)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_mv = getattr(rec, "mana_value", None)
        if isinstance(rec_mv, (int, float)) and not isinstance(rec_mv, bool):
            return int(rec_mv)
    return 0








def resolve_x_value(
    item: Any = None, effect: Mapping[str, Any] | None = None
) -> int:
    """Extract non-negative X value from effect or stack item context."""
    sources: list[Mapping[str, Any]] = []
    if isinstance(effect, Mapping):
        sources.append(effect)
    ctx = getattr(item, "context", None) if item is not None else None
    if isinstance(ctx, Mapping):
        sources.append(ctx)
    for src in sources:
        for key in ("x_value", "chosen_x", "x", "X"):
            raw = src.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                return max(0, raw)
            if isinstance(raw, str) and raw.lstrip("-").isdigit():
                return max(0, int(raw))
    return 0


# ---------------------------------------------------------------------------
# Query helpers
# ---------------------------------------------------------------------------

def legal_opponents(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted seats of in-game opponents of ``controller``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    result: list[str] = []
    for seat, pstate in players.items():
        if seat == controller:
            continue
        if bool(getattr(pstate, "in_game", True)):
            result.append(str(seat))
    return tuple(sorted(result))


def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of battlefield creature permanents."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        types, _, _ = _card_type_parts_lower(host_or_query, card)
        if "creature" in types:
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    refs.sort()
    return tuple(refs)


def legal_graveyard_reanimate_candidates(
    host_or_query: Any,
    controller: str,
    max_mana_value: int,
) -> tuple[str, ...]:
    """Return sorted refs of creature cards in ``controller``'s graveyard with MV <= ``max_mana_value``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "graveyard":
            continue
        if getattr(card, "owner", None) != controller:
            continue
        types, _, _ = _card_type_parts_lower(host_or_query, card)
        if "creature" not in types:
            continue
        if _card_mana_value(host_or_query, card) <= max_mana_value:
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    refs.sort()
    return tuple(refs)


def classify_alania_spell_categories(
    host_or_query: Any,
    spell_card_or_name: Any,
    *,
    source_ref: str = "",
    type_line: str = "",
    printed_name: str = "",
) -> tuple[str, ...]:
    """Return the Alania-tracked categories matching a cast spell.

    Categories: ``"instant"``, ``"sorcery"``, ``"otter_other"``.
    A spell named ``Alania, Divergent Storm`` (or matching ``source_ref``) is
    excluded from ``"otter_other"`` per CR 201.5 ("other than Alania").
    """
    if isinstance(spell_card_or_name, str):
        name = printed_name or spell_card_or_name
        tl = type_line
        ref = ""
    elif spell_card_or_name is not None:
        name = printed_name or str(
            getattr(spell_card_or_name, "printed_name", None)
            or getattr(spell_card_or_name, "name", None)
            or ""
        )
        tl = type_line or _card_type_line(host_or_query, spell_card_or_name)
        ref = str(getattr(spell_card_or_name, "ref", "") or "")
    else:
        name = printed_name
        tl = type_line
        ref = ""

    if not tl:
        return ()
    types, subtypes, _ = type_parts(tl)
    types_l = {t.lower() for t in types}
    subtypes_l = {s.lower() for s in subtypes}

    cats: list[str] = []
    if "instant" in types_l:
        cats.append("instant")
    if "sorcery" in types_l:
        cats.append("sorcery")
    is_alania_self = (
        (bool(source_ref) and bool(ref) and ref == source_ref)
        or (
            not isinstance(spell_card_or_name, str)
            and spell_card_or_name is not None
            and card_has_semantic_capability(spell_card_or_name, ALANIA_CAPABILITY, host=host_or_query)
        )
        or (isinstance(spell_card_or_name, str) and spell_card_or_name == ALANIA_NAME)
    )
    if "otter" in subtypes_l and not is_alania_self:
        cats.append("otter_other")
    return tuple(cats)


def record_spell_cast_for_alania(
    host_or_query: Any,
    controller: str,
    spell_card_or_name: Any,
    *,
    source_ref: str = "",
    type_line: str = "",
    printed_name: str = "",
    spell_ref: str = "",
    turn_sequence: int | None = None,
) -> tuple[bool, tuple[str, ...]]:
    """Record a cast spell for ``controller`` and return whether Alania triggers.

    Returns ``(triggers, newly_first_categories)``.
    """
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return (False, ())
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    cats = classify_alania_spell_categories(
        host_or_query,
        spell_card_or_name,
        source_ref=source_ref,
        type_line=type_line,
        printed_name=printed_name,
    )
    if not cats:
        return (False, ())

    history = _ensure_stats_dict(pstate, ALANIA_CAST_STATS_KEY)
    turn_key = str(cur_turn)
    seen = history.get(turn_key)
    if not isinstance(seen, dict):
        seen = {}
        history[turn_key] = seen

    token = spell_ref or (
        str(getattr(spell_card_or_name, "ref", "") or "")
        if not isinstance(spell_card_or_name, str)
        else spell_card_or_name
    )
    first_cats: list[str] = []
    for cat in cats:
        bucket = seen.get(cat)
        if not isinstance(bucket, list):
            bucket = []
            seen[cat] = bucket
        if len(bucket) == 0:
            first_cats.append(cat)
        bucket.append(token or f"cast_{len(bucket) + 1}")
    return (bool(first_cats), tuple(first_cats))


def effective_black_suns_twilight_delta(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return total active ``-X/-X`` modifier delta from Black Sun's Twilight."""
    if card is None:
        return 0
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return 0
    mods = ann.get(BLACK_SUNS_TWILIGHT_MOD_ANNOTATION)
    if not isinstance(mods, list):
        return 0
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    total = 0
    for entry in mods:
        if not isinstance(entry, Mapping):
            continue
        if int(entry.get("turn_sequence", -1)) == cur_turn:
            total += int(entry.get("power_delta", 0) or 0)
    return total


def _draw_one_card_for_player(sink: Any, seat: str) -> str | None:
    """Draw one card for ``seat`` using engine APIs or direct zone move."""
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        try:
            state = _resolve_state(sink)
            before = len(list(getattr(state.players[seat].zones, "hand", []) or [])) if hasattr(state.players[seat].zones, "hand") else len(list(state.players[seat].zones.get("hand", [])))
            draw_fn(seat, 1)
            after_zone = getattr(state.players[seat].zones, "hand", None)
            if after_zone is None and isinstance(state.players[seat].zones, Mapping):
                after_zone = state.players[seat].zones.get("hand", [])
            after_list = list(after_zone or [])
            if len(after_list) > before:
                return str(after_list[-1])
            return None
        except Exception:
            pass

    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, Mapping):
        lib = zones.get("library")
        if not lib:
            return None
        oid = str(lib[0])
    else:
        return None

    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(oid, "hand", controller=seat)
        return oid

    # Direct fallback for lightweight mock sinks in unit tests.
    lib.pop(0)
    hand = zones.setdefault("hand", [])
    hand.append(oid)
    card = (getattr(state, "cards", None) or {}).get(oid)
    if card is not None:
        card.zone = "hand"
        card.controller = seat
    return oid


def _copy_spell_on_stack(
    sink: Any,
    *,
    controller: str,
    source_ref: str,
    original_spell_ref: str,
    original_spell_label: str,
    new_target_ref: str = "",
) -> dict[str, Any]:
    """Push a copy of the targeted spell onto ``state.stack``."""
    from ..entity_models import StackItem

    state = _resolve_state(sink)
    stack = getattr(state, "stack", None)
    if not isinstance(stack, list):
        stack = []
        setattr(state, "stack", stack)

    orig_item = next(
        (
            si
            for si in stack
            if str(getattr(si, "ref", "") or "") == original_spell_ref
        ),
        None,
    )
    copy_index = sum(
        1
        for si in stack
        if str(getattr(si, "stack_id", "") or "").startswith("alania_copy_")
    ) + 1
    copy_stack_id = f"alania_copy_{copy_index}"
    copy_ref = f"stack:{copy_stack_id}"
    label = (
        str(getattr(orig_item, "label", "") or original_spell_label)
        if orig_item is not None
        else (original_spell_label or "Spell Copy")
    )
    orig_ctx = (
        dict(getattr(orig_item, "context", None) or {})
        if orig_item is not None
        else {}
    )
    copy_ctx: dict[str, Any] = dict(orig_ctx)
    copy_ctx["is_copy"] = True
    copy_ctx["copied_from_ref"] = original_spell_ref
    copy_ctx["copied_by_source_ref"] = source_ref
    if new_target_ref:
        copy_ctx["target_ref"] = new_target_ref
        copy_ctx["target_refs"] = [new_target_ref]
        copy_ctx["retargeted"] = True

    copy_item = StackItem(
        ref=copy_ref,
        stack_id=copy_stack_id,
        label=f"{label} (Copy)",
        kind="spell_copy",
        controller=controller,
        source_object_id=(
            getattr(orig_item, "source_object_id", None)
            if orig_item is not None
            else None
        ),
        card_object_id=None,
        context=copy_ctx,
    )
    stack.append(copy_item)
    return {
        "copy_ref": copy_ref,
        "copy_stack_id": copy_stack_id,
        "label": copy_item.label,
        "retargeted": bool(new_target_ref),
        "new_target_ref": new_target_ref,
    }


def _move_card_to_battlefield_tapped(sink: Any, card: Any, controller: str) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return
    try:
        from ..zone_transitions import ZoneTransitionOwner

        if isinstance(sink, ZoneTransitionOwner):
            sink.move_card(oid, "battlefield", controller=controller, tapped=True)
            return
    except Exception:
        pass
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(oid, "battlefield", controller=controller, tapped=True)
        return
    # Lightweight fallback for state-only mocks.
    state = _resolve_state(sink)
    old_zone = getattr(card, "zone", None)
    owner = getattr(card, "owner", None) or controller
    players = getattr(state, "players", None) or {}
    if old_zone and owner in players:
        zlist = players[owner].zones.get(old_zone)
        if isinstance(zlist, list) and oid in zlist:
            zlist.remove(oid)
    if controller in players:
        bf = players[controller].zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
    card.zone = "battlefield"
    card.controller = controller
    card.tapped = True


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AlaniaDivergentStormIntent:
    controller: str
    source_ref: str
    opponent_seat: str
    original_spell_ref: str
    original_spell_label: str = ""
    new_target_ref: str = ""
    capability: str = ALANIA_CAPABILITY
    event_code: str = ALANIA_EVENT


@dataclass(frozen=True)
class BlackSunsTwilightIntent:
    controller: str
    source_ref: str
    x_value: int
    target_creature_ref: str = ""
    reanimate_card_ref: str = ""
    turn_sequence: int = 0
    capability: str = BLACK_SUNS_TWILIGHT_CAPABILITY
    event_code: str = BLACK_SUNS_TWILIGHT_EVENT


P2_B6_12_INTENT_TYPES = (
    AlaniaDivergentStormIntent,
    BlackSunsTwilightIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_alania_divergent_storm(
    sink: Any,
    intent: AlaniaDivergentStormIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    opp = intent.opponent_seat
    if not opp or opp == ALANIA_OPTION_DECLINE or not _is_in_game_player(state, opp):
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "opponent_seat": opp,
            "declined": True,
            "drew_card": False,
            "copied": False,
        }
        _log_event(
            sink,
            actor,
            ALANIA_EVENT,
            f"{ALANIA_NAME}: declined gift draw (no copy)",
            details,
        )
        return actor, details

    drawn_oid = _draw_one_card_for_player(sink, opp)
    copy_info = _copy_spell_on_stack(
        sink,
        controller=actor,
        source_ref=intent.source_ref,
        original_spell_ref=intent.original_spell_ref,
        original_spell_label=intent.original_spell_label,
        new_target_ref=intent.new_target_ref,
    )
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "opponent_seat": opp,
        "declined": False,
        "drew_card": drawn_oid is not None,
        "drawn_object_id": drawn_oid,
        "copied": True,
        "original_spell_ref": intent.original_spell_ref,
        **copy_info,
    }
    _log_event(
        sink,
        actor,
        ALANIA_EVENT,
        f"{ALANIA_NAME}: {opp} drew card, copied {intent.original_spell_ref}",
        details,
    )
    return actor, details


def _execute_black_suns_twilight(
    sink: Any,
    intent: BlackSunsTwilightIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    x_val = max(0, int(intent.x_value))
    cur_turn = intent.turn_sequence or _current_turn_sequence(sink)

    debuffed_ref = ""
    if intent.target_creature_ref and x_val >= 0:
        target = _card_by_object_id_or_ref(sink, intent.target_creature_ref)
        if target is not None and getattr(target, "zone", None) == "battlefield":
            types, _, _ = _card_type_parts_lower(sink, target)
            if "creature" in types:
                ann = getattr(target, "annotations", None)
                if not isinstance(ann, dict):
                    ann = {}
                    setattr(target, "annotations", ann)
                mods = ann.get(BLACK_SUNS_TWILIGHT_MOD_ANNOTATION)
                if not isinstance(mods, list):
                    mods = []
                    ann[BLACK_SUNS_TWILIGHT_MOD_ANNOTATION] = mods
                mods.append(
                    {
                        "source_ref": intent.source_ref,
                        "power_delta": -x_val,
                        "toughness_delta": -x_val,
                        "turn_sequence": cur_turn,
                        "expires": "end_of_turn",
                    }
                )
                debuffed_ref = str(getattr(target, "ref", "") or "")

    reanimated_ref = ""
    if x_val >= BLACK_SUNS_TWILIGHT_REANIMATE_MIN_X and intent.reanimate_card_ref:
        gy_card = _card_by_object_id_or_ref(sink, intent.reanimate_card_ref)
        if (
            gy_card is not None
            and getattr(gy_card, "zone", None) == "graveyard"
            and getattr(gy_card, "owner", None) == actor
        ):
            types, _, _ = _card_type_parts_lower(sink, gy_card)
            if "creature" in types and _card_mana_value(sink, gy_card) <= x_val:
                _move_card_to_battlefield_tapped(sink, gy_card, actor)
                reanimated_ref = str(getattr(gy_card, "ref", "") or "")

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "x_value": x_val,
        "target_creature_ref": debuffed_ref,
        "power_delta": -x_val if debuffed_ref else 0,
        "toughness_delta": -x_val if debuffed_ref else 0,
        "reanimated_card_ref": reanimated_ref,
        "reanimated_tapped": bool(reanimated_ref),
        "turn_sequence": cur_turn,
    }
    _log_event(
        sink,
        actor,
        BLACK_SUNS_TWILIGHT_EVENT,
        f"{BLACK_SUNS_TWILIGHT_NAME}: X={x_val}, debuffed={debuffed_ref or 'none'}, reanimated={reanimated_ref or 'none'}",
        details,
    )
    return actor, details


def execute_p2_b6_12_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, AlaniaDivergentStormIntent):
        return _execute_alania_divergent_storm(sink, intent)
    if isinstance(intent, BlackSunsTwilightIntent):
        return _execute_black_suns_twilight(sink, intent)
    raise TypeError(f"Unsupported p2_b6_12 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_12_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_12_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op in (BLACK_SUNS_TWILIGHT_OP, BLACK_SUNS_TWILIGHT_REANIMATE_OP):
        bound["x_value"] = resolve_x_value(item, raw_effect)
    return bound
