"""Consolidated P2 Stage B runtime module: damage_removal_10_runtime.

Bundles: p2_b7_02_runtime, p2_b7_18_runtime, p2_b7_36_runtime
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
from .semantic_runtime_helpers_01 import shared_ensure_stats_dict_c290c436 as _ensure_stats_dict
from .semantic_runtime_helpers_01 import shared_ensure_annotations_1c056b46 as _ensure_annotations
from .semantic_runtime_helpers_03 import shared_log_event_1bf4bccd as _log_event
from ..rules.random_selection import flip_fixed_coin
from .semantic_runtime_helpers_02 import shared_game_seed_93ed2d1b as _game_seed
from .semantic_runtime_helpers_01 import shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones


# === p2_b7_02_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

VENOM_NAME = "Venom Connoisseur"
VENOM_TEMPLATE_ID = "p2-b7-02-venom-connoisseur-v1"
VENOM_OP = "p2_b7_02_venom_connoisseur"
VENOM_HANDLER_ID = "choice.p2_b7_02.venom_connoisseur.v1"
VENOM_CAPABILITY = "trigger.venom_connoisseur.alliance_deathtouch_and_team_second"
VENOM_EVENT = "p2.b7_02.venom_connoisseur.resolved"
VENOM_STATS_KEY = "p2_b7_02_venom_connoisseur_records"
VENOM_COUNT_STATS_KEY = "p2_b7_02_venom_connoisseur_counts"
VENOM_DEATHTOUCH_ANNOTATION = "p2_b7_02_deathtouch_until_eot"

BURN_NAME = "Burn the Accursed"
BURN_TEMPLATE_ID = "p2-b7-02-burn-the-accursed-v1"
BURN_OP = "p2_b7_02_burn_the_accursed"
BURN_HANDLER_ID = "choice.p2_b7_02.burn_the_accursed.v1"
BURN_CAPABILITY = "spell.burn_the_accursed.damage_creature_controller_exile_on_die"
BURN_EVENT = "p2.b7_02.burn_the_accursed.resolved"
BURN_STATS_KEY = "p2_b7_02_burn_the_accursed_records"
BURN_RIDER_STATS_KEY = "p2_b7_02_burn_the_accursed_exile_riders"
BURN_EXILE_ANNOTATION = "p2_b7_02_exile_if_dies_this_turn"
BURN_CREATURE_DAMAGE = 5
BURN_CONTROLLER_DAMAGE = 2

P2_B7_02_OPS: frozenset[str] = frozenset(
    {
        VENOM_OP,
        BURN_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------





















def _grant_deathtouch_eot(card: Any, source_ref: str, turn_seq: int) -> None:
    ann = _ensure_annotations(card)
    granted = ann.get("granted_keywords_eot")
    if not isinstance(granted, list):
        granted = (
            list(granted) if isinstance(granted, (tuple, set, frozenset)) else []
        )
        ann["granted_keywords_eot"] = granted
    if "deathtouch" not in [str(k).strip().lower() for k in granted]:
        granted.append("deathtouch")
    ann[VENOM_DEATHTOUCH_ANNOTATION] = {
        "keyword": "deathtouch",
        "source_ref": source_ref,
        "expires_turn_sequence": turn_seq,
    }




# ---------------------------------------------------------------------------
# Public legality & replacement helpers
# ---------------------------------------------------------------------------

def legal_burn_the_accursed_targets(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def maybe_exile_instead_of_die_p2_b7_02(
    sink: Any,
    card: Any,
    *,
    exiling_controller: str | None = None,
) -> bool:
    """Apply an active Burn the Accursed replacement rider if ``card`` would die
    this turn. Returns ``True`` if the card was moved to exile instead.
    """
    if card is None:
        return False
    ref = str(getattr(card, "ref", "") or "")
    oid = str(getattr(card, "object_id", "") or "")
    if not ref or not oid:
        return False
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(state)
    players = getattr(state, "players", None) or {}

    matched_rider: dict[str, Any] | None = None
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(BURN_RIDER_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if (
                isinstance(rider, dict)
                and rider.get("active", False)
                and rider.get("target_ref") == ref
                and rider.get("expires_turn_sequence") == turn_seq
            ):
                matched_rider = rider
                break
        if matched_rider is not None:
            break

    if matched_rider is None:
        return False

    matched_rider["active"] = False
    matched_rider["consumed"] = True
    exiler = exiling_controller or str(matched_rider.get("source_controller") or "")

    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "exile", exiling_controller=exiler)
    elif hasattr(sink, "move_card"):
        sink.move_card(oid, "exile")
    else:
        return False
    return True


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class VenomConnoisseurIntent:
    controller: str
    source_ref: str
    capability: str = VENOM_CAPABILITY


@dataclass(frozen=True)
class BurnTheAccursedIntent:
    controller: str
    source_ref: str
    target_ref: str
    creature_damage: int = BURN_CREATURE_DAMAGE
    controller_damage: int = BURN_CONTROLLER_DAMAGE
    capability: str = BURN_CAPABILITY


P2_B7_02_INTENT_TYPES = (
    VenomConnoisseurIntent,
    BurnTheAccursedIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_venom_connoisseur(
    sink: Any,
    intent: VenomConnoisseurIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(state)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)

    count_key = f"{intent.source_ref}::{turn_seq}"
    resolve_count = 1
    if pstate is not None:
        counts = _ensure_stats_dict(pstate, VENOM_COUNT_STATS_KEY)
        resolve_count = int(counts.get(count_key, 0) or 0) + 1
        counts[count_key] = resolve_count

    granted_refs: list[str] = []
    source_card = _card_by_ref(sink, intent.source_ref)
    if _is_battlefield_creature(sink, source_card):
        _grant_deathtouch_eot(source_card, intent.source_ref, turn_seq)
        granted_refs.append(str(source_card.ref))

    team_granted = resolve_count == 2
    if team_granted:
        cards = getattr(state, "cards", None) or {}
        for card in sorted(cards.values(), key=lambda c: str(getattr(c, "ref", "") or "")):
            if (
                _is_battlefield_creature(sink, card)
                and str(getattr(card, "controller", "") or "") == intent.controller
            ):
                _grant_deathtouch_eot(card, intent.source_ref, turn_seq)
                cref = str(getattr(card, "ref", "") or "")
                if cref and cref not in granted_refs:
                    granted_refs.append(cref)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "turn_sequence": turn_seq,
        "resolve_count": resolve_count,
        "team_deathtouch_granted": team_granted,
        "granted_refs": granted_refs,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, VENOM_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        VENOM_EVENT,
        (
            f"{VENOM_NAME}: resolution #{resolve_count} this turn, "
            f"team_granted={team_granted}, granted={granted_refs}"
        ),
        details,
    )
    return intent.controller, details


def _execute_burn_the_accursed(
    sink: Any,
    intent: BurnTheAccursedIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(state)
    players = getattr(state, "players", None) or {}
    target = _card_by_ref(sink, intent.target_ref)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "target_controller": "",
        "resolved": False,
        "creature_damage_dealt": 0,
        "controller_damage_dealt": 0,
        "exile_rider_installed": False,
        "expires_turn_sequence": turn_seq,
        "reason": "",
    }

    if not _is_battlefield_creature(sink, target):
        details["reason"] = "target_no_longer_legal"
    else:
        target_controller = str(getattr(target, "controller", "") or "")
        details["target_controller"] = target_controller

        target.marked_damage = int(getattr(target, "marked_damage", 0) or 0) + int(
            intent.creature_damage
        )
        details["creature_damage_dealt"] = int(intent.creature_damage)

        target_pstate = players.get(target_controller)
        if target_pstate is not None and getattr(target_pstate, "in_game", False):
            target_pstate.life = int(getattr(target_pstate, "life", 0)) - int(
                intent.controller_damage
            )
            details["controller_damage_dealt"] = int(intent.controller_damage)

        rider: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "source_controller": intent.controller,
            "target_ref": intent.target_ref,
            "target_controller": target_controller,
            "replacement": "exile_instead_of_die",
            "expires_turn_sequence": turn_seq,
            "active": True,
            "consumed": False,
        }
        rider_owner = players.get(intent.controller) or target_pstate
        if rider_owner is not None:
            _ensure_stats_list(rider_owner, BURN_RIDER_STATS_KEY).append(rider)
        ann = _ensure_annotations(target)
        ann[BURN_EXILE_ANNOTATION] = {
            "source_ref": intent.source_ref,
            "source_controller": intent.controller,
            "expires_turn_sequence": turn_seq,
            "replacement": "exile_instead_of_die",
        }
        details["exile_rider_installed"] = True
        details["resolved"] = True
        details["reason"] = "damage_dealt_and_exile_rider_installed"

    caster_pstate = players.get(intent.controller)
    if caster_pstate is not None:
        _ensure_stats_list(caster_pstate, BURN_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BURN_EVENT,
        f"{BURN_NAME}: {details['reason']} ({intent.target_ref})",
        details,
    )
    return intent.controller, details


def execute_p2_b7_02_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, VenomConnoisseurIntent):
        return _execute_venom_connoisseur(sink, intent)
    if isinstance(intent, BurnTheAccursedIntent):
        return _execute_burn_the_accursed(sink, intent)
    raise TypeError(f"Unsupported p2_b7_02 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_02_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_02_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound


# === p2_b7_18_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TAVERN_SWINDLER_NAME = "Tavern Swindler"
TAVERN_SWINDLER_TEMPLATE_ID = "p2-b7-18-tavern-swindler-v1"
TAVERN_SWINDLER_OP = "p2_b7_18_tavern_swindler"
TAVERN_SWINDLER_HANDLER_ID = "choice.p2_b7_18.tavern_swindler.v1"
TAVERN_SWINDLER_CAPABILITY = "activated.tavern_swindler.coin_flip_gain_life"
TAVERN_SWINDLER_EVENT = "p2.b7_18.tavern_swindler.resolved"
TAVERN_SWINDLER_STATS_KEY = "p2_b7_18_tavern_swindler_records"
TAVERN_SWINDLER_LIFE_COST = 3
TAVERN_SWINDLER_LIFE_GAIN = 6

BACK_FOR_MORE_NAME = "Back for More"
BACK_FOR_MORE_TEMPLATE_ID = "p2-b7-18-back-for-more-v1"
BACK_FOR_MORE_OP = "p2_b7_18_back_for_more"
BACK_FOR_MORE_FIGHT_OP = "p2_b7_18_back_for_more_fight"
BACK_FOR_MORE_HANDLER_ID = "choice.p2_b7_18.back_for_more.v1"
BACK_FOR_MORE_FIGHT_HANDLER_ID = "choice.p2_b7_18.back_for_more_fight.v1"
BACK_FOR_MORE_CAPABILITY = "spell.back_for_more.reanimate_reflexive_fight"
BACK_FOR_MORE_EVENT = "p2.b7_18.back_for_more.resolved"
BACK_FOR_MORE_FIGHT_EVENT = "p2.b7_18.back_for_more.fight_resolved"
BACK_FOR_MORE_STATS_KEY = "p2_b7_18_back_for_more_records"

P2_B7_18_OPS: frozenset[str] = frozenset(
    {
        TAVERN_SWINDLER_OP,
        BACK_FOR_MORE_OP,
        BACK_FOR_MORE_FIGHT_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------













def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    types_found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        types_found.update(t.lower() for t in types)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added = ann.get("added_types")
        if isinstance(added, (list, tuple, set, frozenset)):
            types_found.update(str(t).strip().lower() for t in added if str(t).strip())
    return "creature" in types_found


def _card_power(host_or_query: Any, card: Any) -> int:
    if card is None:
        return 0
    numeric_stat = getattr(host_or_query, "_numeric_stat", None)
    if callable(numeric_stat) and getattr(card, "object_id", None) is not None:
        try:
            return max(0, int(numeric_stat(card.object_id, "power")))
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and "power" in ann:
        try:
            return max(0, int(ann["power"]))
        except (TypeError, ValueError):
            pass
    rec = _card_record_for(host_or_query, card)
    raw = getattr(rec, "power", None) if rec is not None else None
    if raw is not None:
        try:
            return max(0, int(raw))
        except (TypeError, ValueError):
            pass
    return 0






def _execute_fight(
    sink: Any,
    actor: str,
    fighter_a: Any,
    fighter_b: Any,
    *,
    reason: str = "back_for_more_fight",
) -> dict[str, Any]:
    """Have ``fighter_a`` and ``fighter_b`` fight each other (CR 701.12)."""
    if (
        fighter_a is None
        or fighter_b is None
        or getattr(fighter_a, "object_id", None) == getattr(fighter_b, "object_id", None)
        or getattr(fighter_a, "zone", None) != "battlefield"
        or getattr(fighter_b, "zone", None) != "battlefield"
        or bool(getattr(fighter_a, "phased_out", False))
        or bool(getattr(fighter_b, "phased_out", False))
        or not _is_creature_card(sink, fighter_a)
        or not _is_creature_card(sink, fighter_b)
    ):
        return {"fought": False, "a_damage": 0, "b_damage": 0}

    power_a = _card_power(sink, fighter_a)
    power_b = _card_power(sink, fighter_b)

    state = _resolve_state(sink)
    used_engine_damage = False
    if (
        hasattr(state, "event_sequence")
        and callable(getattr(sink, "_numeric_stat", None))
        and callable(getattr(sink, "active_seats", None))
    ):
        try:
            from ..damage import damage_proposal, resolve_damage_batch

            seq = int(getattr(state, "event_sequence", 0) or 0) + 1
            rev = int(getattr(state, "revision", 0) or 0)
            proposals = []
            if power_a > 0:
                proposals.append(
                    damage_proposal(
                        sink,
                        proposal_id=f"damage.back_for_more_fight:{rev}:{seq}:0",
                        actor=actor,
                        source_ref=fighter_a.ref,
                        target=fighter_b.ref,
                        amount=power_a,
                        combat=False,
                        reason=reason,
                    )
                )
            if power_b > 0:
                proposals.append(
                    damage_proposal(
                        sink,
                        proposal_id=f"damage.back_for_more_fight:{rev}:{seq}:1",
                        actor=actor,
                        source_ref=fighter_b.ref,
                        target=fighter_a.ref,
                        amount=power_b,
                        combat=False,
                        reason=reason,
                    )
                )
            if proposals:
                resolve_damage_batch(sink, proposals)
            used_engine_damage = True
        except Exception:
            used_engine_damage = False

    if not used_engine_damage:
        if power_a > 0:
            fighter_b.marked_damage = int(getattr(fighter_b, "marked_damage", 0) or 0) + power_a
        if power_b > 0:
            fighter_a.marked_damage = int(getattr(fighter_a, "marked_damage", 0) or 0) + power_b

    return {
        "fought": True,
        "a_ref": str(getattr(fighter_a, "ref", "") or ""),
        "b_ref": str(getattr(fighter_b, "ref", "") or ""),
        "a_damage": power_b,
        "b_damage": power_a,
    }


# ---------------------------------------------------------------------------
# Tavern Swindler helpers
# ---------------------------------------------------------------------------

def can_activate_tavern_swindler(
    host_or_query: Any,
    controller: str,
    card: Any | None,
) -> bool:
    """Return True iff ``controller`` can pay Tavern Swindler's ``{T}, Pay 3 life`` cost."""
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "controller", None) != controller:
        return False
    if bool(getattr(card, "tapped", False)):
        return False
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    return int(getattr(pstate, "life", 0) or 0) >= TAVERN_SWINDLER_LIFE_COST


def tavern_swindler_flip_coin(
    host_or_query: Any,
    *,
    actor: str,
    source_ref: str,
    stack_ref: str = "",
) -> bool:
    """Perform one deterministic coin flip for Tavern Swindler (CR 705.1)."""
    turn_seq = _current_turn_sequence(host_or_query)
    seed = _game_seed(host_or_query)
    instruction_key = (
        f"p2_b7_18:tavern_swindler:{source_ref}:{turn_seq}:{stack_ref}"
    )
    return flip_fixed_coin(
        seed=seed,
        instruction_key=instruction_key,
        seat=actor,
    )


# ---------------------------------------------------------------------------
# Back for More helpers
# ---------------------------------------------------------------------------

def legal_back_for_more_graveyard_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of creature cards in ``controller``'s graveyard."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in pstate.zones.get("graveyard") or ():
        card = cards.get(oid)
        if card is None:
            continue
        if _is_creature_card(host_or_query, card) and getattr(card, "ref", None):
            refs.append(str(card.ref))
    return tuple(refs)


def legal_back_for_more_fight_refs(
    host_or_query: Any,
    controller: str,
    *,
    exclude_ref: str = "",
) -> tuple[str, ...]:
    """Return refs of creatures on the battlefield not controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if bool(getattr(card, "phased_out", False)):
            continue
        if str(getattr(card, "controller", "") or "") == controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref == exclude_ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TavernSwindlerIntent:
    controller: str
    source_ref: str
    won_flip: bool
    capability: str = TAVERN_SWINDLER_CAPABILITY


@dataclass(frozen=True)
class BackForMoreIntent:
    controller: str
    source_ref: str
    reanimated_ref: str = ""
    fight_target_ref: str | None = None
    capability: str = BACK_FOR_MORE_CAPABILITY


@dataclass(frozen=True)
class BackForMoreFightIntent:
    controller: str
    source_ref: str
    reanimated_ref: str
    fight_target_ref: str | None = None
    capability: str = BACK_FOR_MORE_CAPABILITY


P2_B7_18_INTENT_TYPES = (
    TavernSwindlerIntent,
    BackForMoreIntent,
    BackForMoreFightIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_tavern_swindler(
    sink: Any,
    intent: TavernSwindlerIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    life_gained = 0
    if intent.won_flip and pstate is not None:
        pstate.life = int(getattr(pstate, "life", 0) or 0) + TAVERN_SWINDLER_LIFE_GAIN
        life_gained = TAVERN_SWINDLER_LIFE_GAIN
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "won_flip": bool(intent.won_flip),
        "life_gained": life_gained,
        "life_after": int(getattr(pstate, "life", 0) or 0) if pstate is not None else 0,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, TAVERN_SWINDLER_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        TAVERN_SWINDLER_EVENT,
        f"{TAVERN_SWINDLER_NAME}: {'won flip, gained 6 life' if intent.won_flip else 'lost flip'}",
        details,
    )
    return intent.controller, details


def _move_graveyard_creature_to_battlefield(
    sink: Any,
    controller: str,
    card: Any,
) -> bool:
    state = _resolve_state(sink)
    oid = getattr(card, "object_id", None)
    if oid is None:
        return False
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "battlefield", controller=controller)
        return getattr(card, "zone", None) == "battlefield"

    owner = str(getattr(card, "owner", controller) or controller)
    owner_state = (getattr(state, "players", None) or {}).get(owner)
    ctrl_state = (getattr(state, "players", None) or {}).get(controller)
    if owner_state is not None:
        gy = owner_state.zones.get("graveyard")
        if isinstance(gy, list) and oid in gy:
            gy.remove(oid)
    if ctrl_state is not None:
        bf = ctrl_state.zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
    card.zone = "battlefield"
    card.controller = controller
    card.tapped = False
    card.marked_damage = 0
    return True


def _execute_back_for_more(
    sink: Any,
    intent: BackForMoreIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    reanimated = False
    fight_result: dict[str, Any] = {"fought": False, "a_damage": 0, "b_damage": 0}
    reason = "no_legal_target"

    if intent.reanimated_ref:
        card = _card_by_ref(sink, intent.reanimated_ref)
        if (
            card is not None
            and getattr(card, "zone", None) == "graveyard"
            and str(getattr(card, "owner", "") or "") == intent.controller
            and _is_creature_card(sink, card)
        ):
            reanimated = _move_graveyard_creature_to_battlefield(
                sink, intent.controller, card
            )
            if reanimated:
                reason = "reanimated"
                if intent.fight_target_ref:
                    opp_card = _card_by_ref(sink, intent.fight_target_ref)
                    if (
                        opp_card is not None
                        and getattr(opp_card, "zone", None) == "battlefield"
                        and str(getattr(opp_card, "controller", "") or "") != intent.controller
                        and _is_creature_card(sink, opp_card)
                    ):
                        fight_result = _execute_fight(
                            sink,
                            intent.controller,
                            card,
                            opp_card,
                            reason="back_for_more_reflexive_fight",
                        )
                        if fight_result.get("fought"):
                            reason = "reanimated_and_fought"
                    else:
                        reason = "reanimated_illegal_fight_target"
        else:
            reason = "reanimated_target_illegal"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "reanimated_ref": intent.reanimated_ref,
        "reanimated": reanimated,
        "fight_target_ref": intent.fight_target_ref,
        "fought": bool(fight_result.get("fought", False)),
        "reanimated_damage_taken": int(fight_result.get("a_damage", 0)),
        "opponent_damage_taken": int(fight_result.get("b_damage", 0)),
        "reason": reason,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, BACK_FOR_MORE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BACK_FOR_MORE_EVENT,
        f"{BACK_FOR_MORE_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_back_for_more_fight(
    sink: Any,
    intent: BackForMoreFightIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    fight_result: dict[str, Any] = {"fought": False, "a_damage": 0, "b_damage": 0}
    reason = "declined_fight"

    if intent.fight_target_ref:
        reanimated_card = _card_by_ref(sink, intent.reanimated_ref)
        opp_card = _card_by_ref(sink, intent.fight_target_ref)
        if (
            reanimated_card is not None
            and opp_card is not None
            and str(getattr(opp_card, "controller", "") or "") != intent.controller
        ):
            fight_result = _execute_fight(
                sink,
                intent.controller,
                reanimated_card,
                opp_card,
                reason="back_for_more_reflexive_fight",
            )
            reason = "fought" if fight_result.get("fought") else "illegal_fight_target"
        else:
            reason = "illegal_fight_target"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "reanimated_ref": intent.reanimated_ref,
        "fight_target_ref": intent.fight_target_ref,
        "fought": bool(fight_result.get("fought", False)),
        "reanimated_damage_taken": int(fight_result.get("a_damage", 0)),
        "opponent_damage_taken": int(fight_result.get("b_damage", 0)),
        "reason": reason,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, BACK_FOR_MORE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BACK_FOR_MORE_FIGHT_EVENT,
        f"{BACK_FOR_MORE_NAME} (reflexive fight): {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_18_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TavernSwindlerIntent):
        return _execute_tavern_swindler(sink, intent)
    if isinstance(intent, BackForMoreIntent):
        return _execute_back_for_more(sink, intent)
    if isinstance(intent, BackForMoreFightIntent):
        return _execute_back_for_more_fight(sink, intent)
    raise TypeError(f"Unsupported p2_b7_18 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_18_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_18_OPS:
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
        if op == TAVERN_SWINDLER_OP:
            if "coin_flip_won_override" not in bound and "coin_flip_won_override" in item_ctx:
                bound["coin_flip_won_override"] = item_ctx["coin_flip_won_override"]
        elif op == BACK_FOR_MORE_OP:
            for key in ("reanimated_ref", "fight_target_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == BACK_FOR_MORE_FIGHT_OP:
            for key in ("reanimated_ref", "fight_target_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# === p2_b7_36_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BURNING_TREE_SHAMAN_NAME = "Burning-Tree Shaman"
BURNING_TREE_SHAMAN_TEMPLATE_ID = "p2-b7-36-burning-tree-shaman-v1"
BURNING_TREE_SHAMAN_OP = "p2_b7_36_burning_tree_shaman"
BURNING_TREE_SHAMAN_HANDLER_ID = "choice.p2_b7_36.burning_tree_shaman.v1"
BURNING_TREE_SHAMAN_CAPABILITY = "trigger.burning_tree_shaman.non_mana_ability_damage"
BURNING_TREE_SHAMAN_EVENT = "p2.b7_36.burning_tree_shaman.resolved"
BURNING_TREE_SHAMAN_STATS_KEY = "p2_b7_36_burning_tree_shaman_records"

JAGGED_POPPET_NAME = "Jagged Poppet"
JAGGED_POPPET_DEALT_DAMAGE_TEMPLATE_ID = "p2-b7-36-jagged-poppet-dealt-damage-v1"
JAGGED_POPPET_DEALT_DAMAGE_OP = "p2_b7_36_jagged_poppet_dealt_damage"
JAGGED_POPPET_DEALT_DAMAGE_HANDLER_ID = "choice.p2_b7_36.jagged_poppet_dealt_damage.v1"
JAGGED_POPPET_DEALT_DAMAGE_CAPABILITY = "trigger.jagged_poppet.dealt_damage_discard"
JAGGED_POPPET_DEALT_DAMAGE_EVENT = "p2.b7_36.jagged_poppet.dealt_damage.resolved"
JAGGED_POPPET_DEALT_DAMAGE_STATS_KEY = "p2_b7_36_jagged_poppet_dealt_damage_records"

JAGGED_POPPET_HELLBENT_TEMPLATE_ID = "p2-b7-36-jagged-poppet-hellbent-v1"
JAGGED_POPPET_HELLBENT_OP = "p2_b7_36_jagged_poppet_hellbent"
JAGGED_POPPET_HELLBENT_HANDLER_ID = "choice.p2_b7_36.jagged_poppet_hellbent.v1"
JAGGED_POPPET_HELLBENT_CAPABILITY = "trigger.jagged_poppet.hellbent_combat_damage_discard"
JAGGED_POPPET_HELLBENT_EVENT = "p2.b7_36.jagged_poppet.hellbent.resolved"
JAGGED_POPPET_HELLBENT_STATS_KEY = "p2_b7_36_jagged_poppet_hellbent_records"

P2_B7_36_OPS: frozenset[str] = frozenset(
    {
        BURNING_TREE_SHAMAN_OP,
        JAGGED_POPPET_DEALT_DAMAGE_OP,
        JAGGED_POPPET_HELLBENT_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------













def _coerce_non_negative_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return max(0, value)
    if isinstance(value, str) and value.strip().isdigit():
        return max(0, int(value.strip()))
    return default


def player_hand_cards(host_or_query: Any, seat: str) -> list[Any]:
    """Return card instances currently in ``seat``'s hand in zone order."""
    if not seat:
        return []
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return []
    cards = getattr(state, "cards", None) or {}
    zones = getattr(pstate, "zones", None) or {}
    hand_ids = list(zones.get("hand") or ())
    result: list[Any] = []
    seen_oids: set[str] = set()
    for oid in hand_ids:
        card = cards.get(oid)
        if card is not None and getattr(card, "zone", None) == "hand":
            result.append(card)
            seen_oids.add(str(oid))
    for oid, card in cards.items():
        if str(oid) in seen_oids:
            continue
        if getattr(card, "zone", None) == "hand" and str(getattr(card, "owner", "") or "") == seat:
            result.append(card)
    return result


def player_hand_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return refs of cards currently in ``seat``'s hand."""
    return tuple(
        str(getattr(card, "ref", "") or "")
        for card in player_hand_cards(host_or_query, seat)
        if getattr(card, "ref", None)
    )


def is_hellbent(host_or_query: Any, seat: str) -> bool:
    """Return True iff ``seat`` has no cards in hand (Hellbent)."""
    return len(player_hand_cards(host_or_query, seat)) == 0


def is_non_mana_ability_activation(
    data: Mapping[str, Any] | None = None,
    *,
    is_mana_ability: bool | None = None,
) -> bool:
    """Return True iff the activated ability is not a mana ability (CR 605.1a)."""
    if is_mana_ability is not None:
        return not bool(is_mana_ability)
    if not isinstance(data, Mapping):
        return True
    if "is_mana_ability" in data:
        return not bool(data["is_mana_ability"])
    if "mana_ability" in data:
        return not bool(data["mana_ability"])
    ability_kind = str(data.get("ability_kind") or "").strip().lower()
    if ability_kind == "mana":
        return False
    return True


def _discard_cards(
    sink: Any,
    seat: str,
    discard_refs: tuple[str, ...],
) -> list[str]:
    """Move ``discard_refs`` from ``seat``'s hand to graveyard (CR 701.8a)."""
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return []
    discarded: list[str] = []
    use_zto = callable(getattr(sink, "active_seats", None))
    for ref in discard_refs:
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if getattr(card, "zone", None) != "hand":
            continue
        if str(getattr(card, "owner", "") or "") != seat:
            continue
        oid = str(card.object_id)
        if use_zto:
            from ..zone_transitions import ZoneTransitionOwner

            ZoneTransitionOwner(sink).move_card(oid, "graveyard")
        else:
            _remove_from_all_zones(state, oid)
            pstate.zones.setdefault("graveyard", []).append(oid)
            card.zone = "graveyard"
            card.controller = seat
        discarded.append(ref)
    return discarded


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BurningTreeShamanDamageIntent:
    controller: str
    source_ref: str
    activating_player: str
    is_mana_ability: bool = False
    damage_amount: int = 1
    capability: str = BURNING_TREE_SHAMAN_CAPABILITY


@dataclass(frozen=True)
class JaggedPoppetDealtDamageDiscardIntent:
    controller: str
    source_ref: str
    damage_amount: int
    discard_refs: tuple[str, ...] = ()
    capability: str = JAGGED_POPPET_DEALT_DAMAGE_CAPABILITY

    def __post_init__(self) -> None:
        if self.damage_amount < 0:
            raise SemanticNodeError(
                f"{JAGGED_POPPET_NAME} damage_amount must be non-negative, got {self.damage_amount!r}"
            )


@dataclass(frozen=True)
class JaggedPoppetHellbentDiscardIntent:
    controller: str
    source_ref: str
    damaged_player: str
    damage_amount: int
    discard_refs: tuple[str, ...] = ()
    is_combat_damage: bool = True
    capability: str = JAGGED_POPPET_HELLBENT_CAPABILITY

    def __post_init__(self) -> None:
        if self.damage_amount < 0:
            raise SemanticNodeError(
                f"{JAGGED_POPPET_NAME} damage_amount must be non-negative, got {self.damage_amount!r}"
            )


P2_B7_36_INTENT_TYPES = (
    BurningTreeShamanDamageIntent,
    JaggedPoppetDealtDamageDiscardIntent,
    JaggedPoppetHellbentDiscardIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_burning_tree_shaman(
    sink: Any,
    intent: BurningTreeShamanDamageIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    applied = False
    damage_dealt = 0
    reason = ""
    target_seat = intent.activating_player

    if intent.is_mana_ability:
        reason = "mana_ability_ignored"
    elif not target_seat:
        reason = "missing_activating_player"
    else:
        target_pstate = (getattr(state, "players", None) or {}).get(target_seat)
        if target_pstate is None:
            reason = "unknown_activating_player"
        else:
            amount = max(0, int(intent.damage_amount))
            target_pstate.life = int(getattr(target_pstate, "life", 0)) - amount
            applied = amount > 0
            damage_dealt = amount
            reason = "dealt_damage_to_activating_player"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "activating_player": target_seat,
        "is_mana_ability": bool(intent.is_mana_ability),
        "damage_dealt": damage_dealt,
        "applied": applied,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, BURNING_TREE_SHAMAN_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BURNING_TREE_SHAMAN_EVENT,
        f"{BURNING_TREE_SHAMAN_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_jagged_poppet_dealt_damage(
    sink: Any,
    intent: JaggedPoppetDealtDamageDiscardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    discarded: list[str] = []
    reason = ""

    if intent.damage_amount <= 0:
        reason = "no_damage"
    elif not intent.controller:
        reason = "missing_controller"
    else:
        available = player_hand_refs(sink, intent.controller)
        if not available:
            reason = "hand_empty"
        else:
            requested = tuple(intent.discard_refs)
            if not requested and len(available) <= intent.damage_amount:
                requested = available
            discarded = _discard_cards(sink, intent.controller, requested)
            reason = "discarded_cards" if discarded else "no_cards_discarded"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "damage_amount": int(intent.damage_amount),
        "discarded_refs": list(discarded),
        "discard_count": len(discarded),
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, JAGGED_POPPET_DEALT_DAMAGE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        JAGGED_POPPET_DEALT_DAMAGE_EVENT,
        f"{JAGGED_POPPET_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_jagged_poppet_hellbent(
    sink: Any,
    intent: JaggedPoppetHellbentDiscardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    discarded: list[str] = []
    hellbent_met = is_hellbent(sink, intent.controller)
    reason = ""

    if not intent.is_combat_damage:
        reason = "not_combat_damage"
    elif not intent.damaged_player:
        reason = "missing_damaged_player"
    elif intent.damage_amount <= 0:
        reason = "no_damage"
    elif not hellbent_met:
        # Intervening-if rechecked on resolution (CR 603.4).
        reason = "hellbent_not_met"
    else:
        available = player_hand_refs(sink, intent.damaged_player)
        if not available:
            reason = "target_hand_empty"
        else:
            requested = tuple(intent.discard_refs)
            if not requested and len(available) <= intent.damage_amount:
                requested = available
            discarded = _discard_cards(sink, intent.damaged_player, requested)
            reason = "target_discarded_cards" if discarded else "no_cards_discarded"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "damaged_player": intent.damaged_player,
        "damage_amount": int(intent.damage_amount),
        "is_combat_damage": bool(intent.is_combat_damage),
        "hellbent_met": hellbent_met,
        "discarded_refs": list(discarded),
        "discard_count": len(discarded),
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, JAGGED_POPPET_HELLBENT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        JAGGED_POPPET_HELLBENT_EVENT,
        f"{JAGGED_POPPET_NAME} (Hellbent): {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_36_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BurningTreeShamanDamageIntent):
        return _execute_burning_tree_shaman(sink, intent)
    if isinstance(intent, JaggedPoppetDealtDamageDiscardIntent):
        return _execute_jagged_poppet_dealt_damage(sink, intent)
    if isinstance(intent, JaggedPoppetHellbentDiscardIntent):
        return _execute_jagged_poppet_hellbent(sink, intent)
    raise TypeError(f"Unsupported p2_b7_36 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_36_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_36_OPS:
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
        if op == BURNING_TREE_SHAMAN_OP:
            for key in ("activating_player", "is_mana_ability", "mana_ability", "ability_kind"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == JAGGED_POPPET_DEALT_DAMAGE_OP:
            if "damage_amount" not in bound and "damage_amount" in item_ctx:
                bound["damage_amount"] = item_ctx["damage_amount"]
            elif "damage_amount" not in bound and "amount" in item_ctx:
                bound["damage_amount"] = item_ctx["amount"]
        elif op == JAGGED_POPPET_HELLBENT_OP:
            for key in ("damaged_player", "is_combat_damage"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
            if "damage_amount" not in bound and "damage_amount" in item_ctx:
                bound["damage_amount"] = item_ctx["damage_amount"]
            elif "damage_amount" not in bound and "amount" in item_ctx:
                bound["damage_amount"] = item_ctx["amount"]

    if op == BURNING_TREE_SHAMAN_OP:
        bound["is_mana_ability"] = not is_non_mana_ability_activation(bound)
    elif op == JAGGED_POPPET_DEALT_DAMAGE_OP:
        bound["damage_amount"] = _coerce_non_negative_int(bound.get("damage_amount", 0))
    elif op == JAGGED_POPPET_HELLBENT_OP:
        bound["damage_amount"] = _coerce_non_negative_int(bound.get("damage_amount", 0))
        if "is_combat_damage" in bound:
            bound["is_combat_damage"] = bool(bound["is_combat_damage"])

    return bound
