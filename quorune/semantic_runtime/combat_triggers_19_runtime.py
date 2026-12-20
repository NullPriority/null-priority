"""Consolidated P2 Stage B runtime module: combat_triggers_19_runtime.

Bundles: p2_b6_47_runtime, p2_b7_22_runtime, p2_b7_24_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_record_for_1d70c5ca as _card_record_for
from .semantic_runtime_helpers_02 import shared_card_type_line_e0a3a392 as _card_type_line
from .semantic_runtime_helpers_03 import shared_card_types_f5a10b6c as _card_types
from .semantic_runtime_helpers_03 import shared_is_battlefield_creature_f433ba60 as _is_battlefield_creature
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list
from .semantic_runtime_helpers_03 import shared_log_event_1bf4bccd as _log_event
from ..rules.p2_common import apnap_order
from .semantic_runtime_helpers_03 import shared_card_types_and_subtypes_4639e64a as _card_types_and_subtypes
from .semantic_runtime_helpers_01 import shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones
from .semantic_runtime_helpers_01 import shared_extract_target_ref_8673c423 as _extract_target_ref


# === p2_b6_47_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SOKENZAN_SMELTER_NAME = "Sokenzan Smelter"
SOKENZAN_SMELTER_TEMPLATE_ID = "p2-b6-47-sokenzan-smelter-v1"
SOKENZAN_SMELTER_OP = "p2_b6_47_sokenzan_smelter"
SOKENZAN_SMELTER_HANDLER_ID = "choice.p2_b6_47.sokenzan_smelter.v1"
SOKENZAN_SMELTER_CAPABILITY = "trigger.sokenzan_smelter.begin_combat_pay_sac_artifact_construct"
SOKENZAN_SMELTER_EVENT = "p2.b6_47.sokenzan_smelter.resolved"

BLESSED_DEFIANCE_NAME = "Blessed Defiance"
BLESSED_DEFIANCE_TEMPLATE_ID = "p2-b6-47-blessed-defiance-v1"
BLESSED_DEFIANCE_OP = "p2_b6_47_blessed_defiance"
BLESSED_DEFIANCE_HANDLER_ID = "choice.p2_b6_47.blessed_defiance.v1"
BLESSED_DEFIANCE_CAPABILITY = "spell.blessed_defiance.pump_lifelink_delayed_dies_spirit"
BLESSED_DEFIANCE_EVENT = "p2.b6_47.blessed_defiance.resolved"
BLESSED_DEFIANCE_DIES_EVENT = "p2.b6_47.blessed_defiance.spirit_created"
BLESSED_DEFIANCE_STATS_KEY = "p2_b6_47_blessed_defiance_riders"
BLESSED_DEFIANCE_RIDER_KIND = "p2_b6_47_blessed_defiance_rider"

MANA_PAYMENT_ORDER: tuple[str, ...] = ("C", "W", "U", "B", "R", "G")

P2_B6_47_OPS: frozenset[str] = frozenset(
    {
        SOKENZAN_SMELTER_OP,
        BLESSED_DEFIANCE_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------















def _is_battlefield_artifact(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and "artifact" in _card_types(host_or_query, card)
    )








def _next_token_object_id(state: Any, prefix: str) -> str:
    cards = getattr(state, "cards", None) or {}
    idx = len(cards) + 1
    while f"tok-{prefix}-{idx}" in cards:
        idx += 1
    return f"tok-{prefix}-{idx}"


def _create_token(
    sink: Any,
    *,
    controller: str,
    prefix: str,
    printed_name: str,
    type_line: str,
    colors: tuple[str, ...],
    power: str,
    toughness: str,
    keywords: tuple[str, ...],
) -> Any:
    from ..entity_models import CardInstance

    state = _resolve_state(sink)
    oid = _next_token_object_id(state, prefix)
    turn_seq = _current_turn_sequence(state)
    token = CardInstance(
        object_id=oid,
        ref=f"obj:{oid}",
        oracle_id="",
        printed_name=printed_name,
        marked_damage=0,
        annotations={
            "type_line": type_line,
            "colors": list(colors),
            "power": power,
            "toughness": toughness,
            "keywords": list(keywords),
            "is_token": True,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
        is_token=True,
        entered_battlefield_turn_sequence=turn_seq,
    )
    state.cards[oid] = token
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is not None:
        bf = pstate.zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
    return token


def _move_card_to_graveyard(sink: Any, card: Any, actor: str) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "graveyard", controller=owner)
        return

    players = getattr(state, "players", None) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for pstate in players.values():
            src_zone = pstate.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    card.zone = "graveyard"
    card.controller = owner
    card.tapped = False
    dest_player = players.get(owner)
    if dest_player is not None:
        gy = dest_player.zones.setdefault("graveyard", [])
        if oid not in gy:
            gy.append(oid)


def _mana_pool_total(pstate: Any) -> int:
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return 0
    total = 0
    for amount in pool.values():
        if isinstance(amount, int) and not isinstance(amount, bool) and amount > 0:
            total += amount
    return total


def _spend_generic_mana(pstate: Any, amount: int) -> str | None:
    """Spend ``amount`` generic mana from ``pstate.mana_pool``, preferring ``"C"``."""
    if amount <= 0:
        return ""
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict):
        return None
    if _mana_pool_total(pstate) < amount:
        return None
    remaining = amount
    spent_keys: list[str] = []
    ordered_keys = list(MANA_PAYMENT_ORDER) + [
        str(k) for k in sorted(pool.keys()) if k not in MANA_PAYMENT_ORDER
    ]
    for key in ordered_keys:
        if remaining <= 0:
            break
        avail = pool.get(key, 0)
        if not isinstance(avail, int) or isinstance(avail, bool) or avail <= 0:
            continue
        take = min(avail, remaining)
        pool[key] = avail - take
        remaining -= take
        spent_keys.append(key)
    return ",".join(spent_keys) if remaining == 0 else None


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def can_pay_generic_mana(host_or_query: Any, controller: str, amount: int = 1) -> bool:
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    return _mana_pool_total(pstate) >= amount


def legal_controlled_artifacts(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_battlefield_artifact(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_controlled_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def pending_blessed_defiance_riders(
    host_or_query: Any,
    *,
    object_id: str = "",
    card_ref: str = "",
    turn_sequence: int | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    matches: list[tuple[str, dict[str, Any]]] = []
    players = getattr(state, "players", None) or {}
    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(BLESSED_DEFIANCE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict):
                continue
            if rider.get("triggered"):
                continue
            if rider.get("turn_sequence") != cur_turn:
                continue
            oid_match = bool(object_id) and rider.get("target_object_id") == object_id
            ref_match = bool(card_ref) and rider.get("target_ref") == card_ref
            if oid_match or ref_match:
                matches.append((str(seat), rider))
    return matches


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SokenzanSmelterIntent:
    controller: str
    source_ref: str
    artifact_ref: str = ""  # empty = decline
    capability: str = SOKENZAN_SMELTER_CAPABILITY


@dataclass(frozen=True)
class BlessedDefianceIntent:
    controller: str
    source_ref: str
    target_ref: str
    turn_sequence: int
    capability: str = BLESSED_DEFIANCE_CAPABILITY


@dataclass(frozen=True)
class BlessedDefianceDiesTriggerIntent:
    controller: str
    source_ref: str
    died_object_id: str
    died_ref: str
    turn_sequence: int
    capability: str = BLESSED_DEFIANCE_CAPABILITY


P2_B6_47_INTENT_TYPES = (
    SokenzanSmelterIntent,
    BlessedDefianceIntent,
    BlessedDefianceDiesTriggerIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_sokenzan_smelter(
    sink: Any,
    intent: SokenzanSmelterIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller

    if not intent.artifact_ref:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "artifact_ref": "",
            "declined": True,
            "paid_mana": None,
            "sacrificed": False,
            "token_ref": None,
        }
        _log_event(
            sink,
            actor,
            SOKENZAN_SMELTER_EVENT,
            f"{SOKENZAN_SMELTER_NAME}: declined to pay {{1}} and sacrifice an artifact",
            details,
        )
        return actor, details

    pstate = (getattr(state, "players", None) or {}).get(actor)
    target = _card_by_object_id_or_ref(sink, intent.artifact_ref)
    if (
        pstate is None
        or target is None
        or getattr(target, "controller", None) != actor
        or not _is_battlefield_artifact(sink, target)
        or _mana_pool_total(pstate) < 1
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "artifact_ref": intent.artifact_ref,
            "declined": False,
            "paid_mana": None,
            "sacrificed": False,
            "token_ref": None,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            SOKENZAN_SMELTER_EVENT,
            f"{SOKENZAN_SMELTER_NAME}: could not pay {{1}} and sacrifice {intent.artifact_ref}",
            details,
        )
        return actor, details

    paid_key = _spend_generic_mana(pstate, 1)
    if paid_key is None:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "artifact_ref": intent.artifact_ref,
            "declined": False,
            "paid_mana": None,
            "sacrificed": False,
            "token_ref": None,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            SOKENZAN_SMELTER_EVENT,
            f"{SOKENZAN_SMELTER_NAME}: insufficient mana to pay {{1}}",
            details,
        )
        return actor, details

    _move_card_to_graveyard(sink, target, actor)
    token = _create_token(
        sink,
        controller=actor,
        prefix="construct",
        printed_name="Construct",
        type_line="Token Artifact Creature — Construct",
        colors=("R",),
        power="3",
        toughness="1",
        keywords=("haste",),
    )
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "artifact_ref": str(target.ref),
        "declined": False,
        "paid_mana": paid_key,
        "sacrificed": True,
        "token_ref": str(token.ref),
        "token_object_id": str(token.object_id),
    }
    _log_event(
        sink,
        actor,
        SOKENZAN_SMELTER_EVENT,
        f"{SOKENZAN_SMELTER_NAME}: paid {{1}} ({paid_key}), sacrificed {target.ref}, created 3/1 Construct token {token.ref}",
        details,
    )
    return actor, details


def _execute_blessed_defiance(
    sink: Any,
    intent: BlessedDefianceIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)

    if (
        target is None
        or getattr(target, "controller", None) != actor
        or not _is_battlefield_creature(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "applied": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            BLESSED_DEFIANCE_EVENT,
            f"{BLESSED_DEFIANCE_NAME}: fizzled ({intent.target_ref} is not a legal creature you control)",
            details,
        )
        return actor, details

    ann = getattr(target, "annotations", None)
    if not isinstance(ann, dict):
        ann = {}
        setattr(target, "annotations", ann)
    ann["power_delta"] = int(ann.get("power_delta", 0) or 0) + 2
    kws = ann.get("keywords")
    if isinstance(kws, list):
        if "lifelink" not in kws:
            kws.append("lifelink")
    else:
        ann["keywords"] = ["lifelink"]
    ann["blessed_defiance_turn"] = intent.turn_sequence

    rider = {
        "kind": BLESSED_DEFIANCE_RIDER_KIND,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "power_delta": 2,
        "toughness_delta": 0,
        "granted_keywords": ["lifelink"],
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
        "triggered": False,
    }
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, BLESSED_DEFIANCE_STATS_KEY).append(rider)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "power_delta": 2,
        "granted_keyword": "lifelink",
        "turn_sequence": intent.turn_sequence,
        "applied": True,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        BLESSED_DEFIANCE_EVENT,
        f"{BLESSED_DEFIANCE_NAME}: {target.ref} gets +2/+0 and lifelink until end of turn",
        details,
    )
    return actor, details


def _execute_blessed_defiance_dies_trigger(
    sink: Any,
    intent: BlessedDefianceDiesTriggerIntent,
) -> tuple[str, dict[str, Any]]:
    matches = pending_blessed_defiance_riders(
        sink,
        object_id=intent.died_object_id,
        card_ref=intent.died_ref,
        turn_sequence=intent.turn_sequence,
    )
    created_refs: list[str] = []
    for owner_seat, rider in matches:
        rider["triggered"] = True
        token = _create_token(
            sink,
            controller=owner_seat,
            prefix="spirit",
            printed_name="Spirit",
            type_line="Token Creature — Spirit",
            colors=("W",),
            power="1",
            toughness="1",
            keywords=("flying",),
        )
        created_refs.append(str(token.ref))
        _log_event(
            sink,
            owner_seat,
            BLESSED_DEFIANCE_DIES_EVENT,
            f"{BLESSED_DEFIANCE_NAME}: created 1/1 white Spirit token with flying ({token.ref})",
            {
                "source_ref": intent.source_ref,
                "controller": owner_seat,
                "died_object_id": intent.died_object_id,
                "died_ref": intent.died_ref,
                "turn_sequence": intent.turn_sequence,
                "token_ref": str(token.ref),
                "token_object_id": str(token.object_id),
            },
        )
    return intent.controller, {
        "source_ref": intent.source_ref,
        "died_object_id": intent.died_object_id,
        "died_ref": intent.died_ref,
        "turn_sequence": intent.turn_sequence,
        "created_token_refs": created_refs,
    }


def execute_p2_b6_47_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SokenzanSmelterIntent):
        return _execute_sokenzan_smelter(sink, intent)
    if isinstance(intent, BlessedDefianceIntent):
        return _execute_blessed_defiance(sink, intent)
    if isinstance(intent, BlessedDefianceDiesTriggerIntent):
        return _execute_blessed_defiance_dies_trigger(sink, intent)
    raise TypeError(f"Unsupported p2_b6_47 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_47_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_47_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id
    return bound


# === p2_b7_22_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

WILDWOOD_TRACKER_NAME = "Wildwood Tracker"
WILDWOOD_TRACKER_TEMPLATE_ID = "p2-b7-22-wildwood-tracker-v1"
WILDWOOD_TRACKER_OP = "p2_b7_22_wildwood_tracker"
WILDWOOD_TRACKER_HANDLER_ID = "choice.p2_b7_22.wildwood_tracker.v1"
WILDWOOD_TRACKER_CAPABILITY = (
    "trigger.wildwood_tracker.attacks_or_blocks_non_human_pump"
)
WILDWOOD_TRACKER_EVENT = "p2.b7_22.wildwood_tracker.resolved"
WILDWOOD_TRACKER_STATS_KEY = "p2_b7_22_wildwood_tracker_records"

EXHUME_NAME = "Exhume"
EXHUME_TEMPLATE_ID = "p2-b7-22-exhume-v1"
EXHUME_OP = "p2_b7_22_exhume"
EXHUME_HANDLER_ID = "choice.p2_b7_22.exhume.v1"
EXHUME_CAPABILITY = "spell.exhume.each_player_reanimate_creature"
EXHUME_EVENT = "p2.b7_22.exhume.resolved"
EXHUME_STATS_KEY = "p2_b7_22_exhume_records"

P2_B7_22_OPS: frozenset[str] = frozenset(
    {
        WILDWOOD_TRACKER_OP,
        EXHUME_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

















# ---------------------------------------------------------------------------
# Wildwood Tracker helpers
# ---------------------------------------------------------------------------

def controls_another_non_human_creature(
    host_or_query: Any,
    controller: str,
    source_ref: str,
) -> bool:
    """Return True iff ``controller`` controls another non-Human creature on the battlefield."""
    if not controller:
        return False
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    source_card = _card_by_ref(host_or_query, source_ref) if source_ref else None
    source_oid = str(getattr(source_card, "object_id", "") or "")

    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "") or "") != controller:
            continue
        card_ref = str(getattr(card, "ref", "") or "")
        card_oid = str(getattr(card, "object_id", "") or "")
        if source_ref and card_ref == source_ref:
            continue
        if source_oid and card_oid == source_oid:
            continue
        types, subtypes = _card_types_and_subtypes(host_or_query, card)
        if "creature" in types and "human" not in subtypes:
            return True
    return False


def wildwood_tracker_should_trigger(
    host_or_query: Any,
    controller: str,
    source_ref: str,
) -> bool:
    """Evaluate Wildwood Tracker's intervening-if condition (CR 603.4)."""
    return controls_another_non_human_creature(host_or_query, controller, source_ref)


# ---------------------------------------------------------------------------
# Exhume helpers
# ---------------------------------------------------------------------------

def exhume_seat_order(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return in-game seats in APNAP order starting with the active player."""
    state = _resolve_state(host_or_query)
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    players = getattr(state, "players", None) or {}
    if not turn_order:
        return (controller,) if controller else ()
    active_seat = str(getattr(state, "active_player", "") or "")
    if active_seat not in turn_order:
        active_seat = controller if controller in turn_order else turn_order[0]
    ordered = apnap_order(turn_order, active_seat)
    return tuple(
        seat
        for seat in ordered
        if seat in players and bool(getattr(players[seat], "in_game", True))
    )


def exhume_graveyard_creature_refs(
    host_or_query: Any,
    seat: str,
) -> tuple[str, ...]:
    """Return refs of all creature cards currently in ``seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    graveyard = pstate.zones.get("graveyard") or ()
    refs: list[str] = []
    for oid in graveyard:
        card = cards.get(oid)
        if card is None:
            continue
        types, _ = _card_types_and_subtypes(host_or_query, card)
        if "creature" in types:
            ref = getattr(card, "ref", None)
            if ref:
                refs.append(str(ref))
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class WildwoodTrackerPumpIntent:
    controller: str
    source_ref: str
    condition_met: bool = True
    capability: str = WILDWOOD_TRACKER_CAPABILITY


@dataclass(frozen=True)
class ExhumeIntent:
    controller: str
    source_ref: str
    selections: tuple[tuple[str, str], ...] = ()
    capability: str = EXHUME_CAPABILITY


P2_B7_22_INTENT_TYPES = (
    WildwoodTrackerPumpIntent,
    ExhumeIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_wildwood_tracker(
    sink: Any,
    intent: WildwoodTrackerPumpIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(state)
    source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    pumped = False
    reason = ""

    if not intent.condition_met:
        reason = "intervening_if_not_met"
    elif source_card is None or getattr(source_card, "zone", None) != "battlefield":
        reason = "source_not_on_battlefield"
    else:
        # Re-check intervening-if at resolution time (CR 603.4).
        if not controls_another_non_human_creature(
            sink, intent.controller, intent.source_ref
        ):
            reason = "intervening_if_not_met_on_resolution"
        else:
            ann = getattr(source_card, "annotations", None)
            if not isinstance(ann, dict):
                ann = {}
                setattr(source_card, "annotations", ann)
            mods = ann.get("temp_pt_mods")
            if not isinstance(mods, list):
                mods = []
                ann["temp_pt_mods"] = mods
            mods.append(
                {
                    "power": 1,
                    "toughness": 1,
                    "expires": "end_of_turn",
                    "source_ref": intent.source_ref,
                    "turn_sequence": turn_seq,
                }
            )
            pumped = True
            reason = "pumped_plus_1_plus_1_until_eot"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "condition_met": bool(intent.condition_met),
        "pumped": pumped,
        "power_delta": 1 if pumped else 0,
        "toughness_delta": 1 if pumped else 0,
        "expires": "end_of_turn" if pumped else None,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, WILDWOOD_TRACKER_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        WILDWOOD_TRACKER_EVENT,
        f"{WILDWOOD_TRACKER_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_exhume(
    sink: Any,
    intent: ExhumeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}

    moves: list[tuple[str, str]] = []
    dest_controllers: dict[str, str] = {}
    putting_players: dict[str, str] = {}
    moved_entries: list[dict[str, str]] = []
    seen_oids: set[str] = set()

    for seat, card_ref in intent.selections:
        pstate = players.get(seat)
        if pstate is None:
            continue
        graveyard = pstate.zones.get("graveyard") or ()
        card = _card_by_ref(sink, card_ref)
        if card is None:
            continue
        oid = str(getattr(card, "object_id", "") or "")
        if not oid or oid in seen_oids or oid not in graveyard:
            continue
        types, _ = _card_types_and_subtypes(sink, card)
        if "creature" not in types:
            continue
        seen_oids.add(oid)
        moves.append((oid, "battlefield"))
        dest_controllers[oid] = seat
        putting_players[oid] = seat
        moved_entries.append(
            {
                "seat": seat,
                "object_id": oid,
                "card_ref": str(getattr(card, "ref", card_ref)),
            }
        )

    if moves:
        if callable(getattr(sink, "active_seats", None)):
            from ..zone_transitions import ZoneTransitionOwner

            ZoneTransitionOwner(sink).move_cards_simultaneously(
                moves,
                reason="exhume_put_onto_battlefield",
                destination_controllers=dest_controllers,
                putting_players=putting_players,
            )
        else:
            for entry in moved_entries:
                seat = entry["seat"]
                oid = entry["object_id"]
                pstate = players[seat]
                gy = pstate.zones.get("graveyard")
                if isinstance(gy, list) and oid in gy:
                    gy.remove(oid)
                bf = pstate.zones.setdefault("battlefield", [])
                if oid not in bf:
                    bf.append(oid)
                card = cards.get(oid)
                if card is not None:
                    card.zone = "battlefield"
                    card.controller = seat

    reason = (
        "reanimated_simultaneously"
        if moved_entries
        else "no_creature_cards_in_graveyards"
    )
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "moved_count": len(moved_entries),
        "moved": moved_entries,
        "reason": reason,
    }
    ctrl_state = players.get(intent.controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, EXHUME_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        EXHUME_EVENT,
        f"{EXHUME_NAME}: {reason} ({len(moved_entries)} moved)",
        details,
    )
    return intent.controller, details


def execute_p2_b7_22_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, WildwoodTrackerPumpIntent):
        return _execute_wildwood_tracker(sink, intent)
    if isinstance(intent, ExhumeIntent):
        return _execute_exhume(sink, intent)
    raise TypeError(f"Unsupported p2_b7_22 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_22_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_22_OPS:
        return None
    controller = str(
        raw_effect.get("controller") or getattr(item, "controller", "") or ""
    )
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
    if isinstance(item_ctx, Mapping):
        if op == WILDWOOD_TRACKER_OP:
            if "condition_met" not in bound and "condition_met" in item_ctx:
                bound["condition_met"] = bool(item_ctx["condition_met"])
        elif op == EXHUME_OP:
            for key in ("_seat_order", "_remaining_seats", "_selections"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# === p2_b7_24_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SWEEP_AWAY_NAME = "Sweep Away"
SWEEP_AWAY_TEMPLATE_ID = "p2-b7-24-sweep-away-v1"
SWEEP_AWAY_OP = "p2_b7_24_sweep_away"
SWEEP_AWAY_HANDLER_ID = "choice.p2_b7_24.sweep_away.v1"
SWEEP_AWAY_CAPABILITY = "spell.sweep_away.bounce_or_top_if_attacking"
SWEEP_AWAY_EVENT = "p2.b7_24.sweep_away.resolved"
SWEEP_AWAY_STATS_KEY = "p2_b7_24_sweep_away_records"
SWEEP_AWAY_DEST_HAND = "hand"
SWEEP_AWAY_DEST_LIBRARY_TOP = "library_top"
SWEEP_AWAY_DESTINATIONS: tuple[str, ...] = (
    SWEEP_AWAY_DEST_HAND,
    SWEEP_AWAY_DEST_LIBRARY_TOP,
)

ELEMENTAL_UPRISING_NAME = "Elemental Uprising"
ELEMENTAL_UPRISING_TEMPLATE_ID = "p2-b7-24-elemental-uprising-v1"
ELEMENTAL_UPRISING_OP = "p2_b7_24_elemental_uprising"
ELEMENTAL_UPRISING_HANDLER_ID = "choice.p2_b7_24.elemental_uprising.v1"
ELEMENTAL_UPRISING_CAPABILITY = "spell.elemental_uprising.animate_land_4_4_haste_must_block"
ELEMENTAL_UPRISING_EVENT = "p2.b7_24.elemental_uprising.resolved"
ELEMENTAL_UPRISING_STATS_KEY = "p2_b7_24_elemental_uprising_records"
ELEMENTAL_UPRISING_ANIMATION_KEY = "p2_b7_24_elemental_uprising"

P2_B7_24_OPS: frozenset[str] = frozenset(
    {
        SWEEP_AWAY_OP,
        ELEMENTAL_UPRISING_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------





















# ---------------------------------------------------------------------------
# Sweep Away helpers
# ---------------------------------------------------------------------------

def is_target_creature(host_or_query: Any, card: Any | None) -> bool:
    """Return True iff ``card`` is currently a creature on the battlefield."""
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def is_creature_attacking(
    host_or_query: Any,
    card: Any | None,
    *,
    explicit_attacking: bool | None = None,
) -> bool:
    """Return True iff ``card`` is currently attacking (CR 508.1)."""
    if explicit_attacking is not None:
        return bool(explicit_attacking)
    if card is None:
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("attacking"):
        return True
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    identifiers = {v for v in (oid, ref) if v}
    if not identifiers:
        return False
    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, Mapping) and (set(str(k) for k in attackers.keys()) & identifiers):
            return True
        if isinstance(attackers, (list, tuple, set, frozenset)):
            for entry in attackers:
                if str(entry) in identifiers:
                    return True
                entry_ref = getattr(entry, "attacker_ref", None) or getattr(entry, "ref", None)
                entry_oid = getattr(entry, "attacker_object_id", None) or getattr(entry, "object_id", None)
                if (entry_ref and str(entry_ref) in identifiers) or (entry_oid and str(entry_oid) in identifiers):
                    return True
    state_attackers = getattr(state, "attackers", None)
    if isinstance(state_attackers, Mapping) and (set(str(k) for k in state_attackers.keys()) & identifiers):
        return True
    if isinstance(state_attackers, (list, tuple, set, frozenset)):
        if any(str(entry) in identifiers for entry in state_attackers):
            return True
    return False


# ---------------------------------------------------------------------------
# Elemental Uprising helpers
# ---------------------------------------------------------------------------

def is_land_controlled_by(
    host_or_query: Any,
    card: Any | None,
    controller: str,
) -> bool:
    """Return True iff ``card`` is a land on the battlefield controlled by ``controller``."""
    if card is None or not controller:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if str(getattr(card, "controller", "") or "") != controller:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "land" in types


def elemental_uprising_active(
    host_or_query: Any,
    target_ref: str,
    *,
    turn_sequence: int | None = None,
) -> dict[str, Any] | None:
    """Return the active Elemental Uprising rider dict for ``target_ref`` this turn, or None."""
    card = _card_by_ref(host_or_query, target_ref)
    if card is None or getattr(card, "zone", None) != "battlefield":
        return None
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return None
    rider = ann.get(ELEMENTAL_UPRISING_ANIMATION_KEY)
    if not isinstance(rider, Mapping):
        return None
    tseq = _current_turn_sequence(host_or_query) if turn_sequence is None else int(turn_sequence)
    if int(rider.get("turn_sequence", -1)) != tseq:
        return None
    return dict(rider)


def elemental_uprising_must_be_blocked(
    host_or_query: Any,
    target_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff ``target_ref`` must be blocked this turn due to Elemental Uprising."""
    rider = elemental_uprising_active(host_or_query, target_ref, turn_sequence=turn_sequence)
    return bool(rider and rider.get("must_be_blocked_this_turn"))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SweepAwayIntent:
    controller: str
    source_ref: str
    target_ref: str
    destination: str = SWEEP_AWAY_DEST_HAND
    was_attacking: bool = False
    capability: str = SWEEP_AWAY_CAPABILITY

    def __post_init__(self) -> None:
        if self.destination not in SWEEP_AWAY_DESTINATIONS:
            raise SemanticNodeError(
                f"{SWEEP_AWAY_NAME} destination must be one of {SWEEP_AWAY_DESTINATIONS}, "
                f"got {self.destination!r}"
            )


@dataclass(frozen=True)
class ElementalUprisingIntent:
    controller: str
    source_ref: str
    target_ref: str
    capability: str = ELEMENTAL_UPRISING_CAPABILITY


P2_B7_24_INTENT_TYPES = (
    SweepAwayIntent,
    ElementalUprisingIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_sweep_away(
    sink: Any,
    intent: SweepAwayIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    target_card = _card_by_ref(sink, intent.target_ref)
    moved = False
    owner = ""
    actual_destination = intent.destination
    reason = ""

    if target_card is None or not is_target_creature(sink, target_card):
        reason = "illegal_or_missing_target"
    else:
        oid = str(target_card.object_id)
        owner = str(getattr(target_card, "owner", "") or "")
        owner_state = (getattr(state, "players", None) or {}).get(owner)
        if owner_state is None:
            reason = "missing_owner_state"
        else:
            # Non-attacking creatures can only go to owner's hand.
            if not intent.was_attacking and actual_destination == SWEEP_AWAY_DEST_LIBRARY_TOP:
                actual_destination = SWEEP_AWAY_DEST_HAND

            if actual_destination == SWEEP_AWAY_DEST_LIBRARY_TOP:
                if callable(getattr(sink, "active_seats", None)):
                    from ..zone_transitions import ZoneTransitionOwner

                    ZoneTransitionOwner(sink).move_card(oid, "library", position="top")
                else:
                    _remove_from_all_zones(state, oid)
                    owner_state.zones.setdefault("library", []).append(oid)
                    target_card.zone = "library"
                    target_card.controller = owner
                    if isinstance(getattr(target_card, "annotations", None), dict):
                        target_card.annotations.pop("attacking", None)
                moved = True
                reason = "returned_to_owner_library_top"
            else:
                if callable(getattr(sink, "active_seats", None)):
                    from ..zone_transitions import ZoneTransitionOwner

                    ZoneTransitionOwner(sink).move_card(oid, "hand")
                else:
                    _remove_from_all_zones(state, oid)
                    owner_state.zones.setdefault("hand", []).append(oid)
                    target_card.zone = "hand"
                    target_card.controller = owner
                    if isinstance(getattr(target_card, "annotations", None), dict):
                        target_card.annotations.pop("attacking", None)
                moved = True
                reason = "returned_to_owner_hand"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "owner": owner,
        "was_attacking": bool(intent.was_attacking),
        "destination": actual_destination,
        "moved": moved,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, SWEEP_AWAY_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        SWEEP_AWAY_EVENT,
        f"{SWEEP_AWAY_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_elemental_uprising(
    sink: Any,
    intent: ElementalUprisingIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tseq = _current_turn_sequence(state)
    target_card = _card_by_ref(sink, intent.target_ref)
    applied = False
    reason = ""

    if target_card is None or not is_land_controlled_by(sink, target_card, intent.controller):
        reason = "illegal_or_missing_target"
    else:
        ann = getattr(target_card, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            setattr(target_card, "annotations", ann)

        # Preserve existing types (still a land, CR 205.1b / 305.7), add creature & Elemental.
        added_types = list(ann.get("added_types") or [])
        for t in ("land", "creature"):
            if t not in [x.lower() for x in added_types]:
                added_types.append(t)
        ann["added_types"] = added_types

        added_subtypes = list(ann.get("added_subtypes") or [])
        if "elemental" not in [x.lower() for x in added_subtypes]:
            added_subtypes.append("elemental")
        ann["added_subtypes"] = added_subtypes

        granted_keywords = list(ann.get("granted_keywords") or [])
        if "haste" not in [x.lower() for x in granted_keywords]:
            granted_keywords.append("haste")
        ann["granted_keywords"] = granted_keywords

        ann["base_power"] = 4
        ann["base_toughness"] = 4
        ann["must_be_blocked_this_turn"] = True
        ann["must_be_blocked_turn_sequence"] = tseq

        rider = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "turn_sequence": tseq,
            "until_end_of_turn": True,
            "still_a_land": True,
            "added_types": ("creature",),
            "added_subtypes": ("elemental",),
            "base_power": 4,
            "base_toughness": 4,
            "granted_keywords": ("haste",),
            "must_be_blocked_this_turn": True,
        }
        ann[ELEMENTAL_UPRISING_ANIMATION_KEY] = rider
        applied = True
        reason = "animated_4_4_elemental_haste_must_block"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "turn_sequence": tseq,
        "applied": applied,
        "still_a_land": applied,
        "base_power": 4 if applied else None,
        "base_toughness": 4 if applied else None,
        "granted_keywords": ["haste"] if applied else [],
        "must_be_blocked_this_turn": applied,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, ELEMENTAL_UPRISING_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        ELEMENTAL_UPRISING_EVENT,
        f"{ELEMENTAL_UPRISING_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_24_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SweepAwayIntent):
        return _execute_sweep_away(sink, intent)
    if isinstance(intent, ElementalUprisingIntent):
        return _execute_elemental_uprising(sink, intent)
    raise TypeError(f"Unsupported p2_b7_24 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_24_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_24_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    target_ref = _extract_target_ref(item, bound)
    if target_ref:
        bound["target_ref"] = target_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping) and op == SWEEP_AWAY_OP:
        for key in ("is_attacking", "destination"):
            if key not in bound and key in item_ctx:
                bound[key] = item_ctx[key]

    return bound
