"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-333`` (``p2-b7-33``).

Cards covered:
1. Blood for Bones (Sorcery, ``{3}{B}``)
   - ``As an additional cost to cast this spell, sacrifice a creature.``
   - ``Return a creature card from your graveyard to the battlefield, then return
     another creature card from your graveyard to your hand.``

2. Combine Guildmage (Creature — Merfolk Wizard, ``{G}{U}``, 2/2)
   - ``{1}{G}, {T}: This turn, each creature you control enters with an
     additional +1/+1 counter on it.``
   - ``{1}{U}, {T}: Move a +1/+1 counter from target creature you control onto
     another target creature you control.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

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

from .p2_runtime_helpers_1 import shared_resolve_state_87928090 as _resolve_state


from .p2_runtime_helpers_2 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence


from .p2_runtime_helpers_2 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .p2_runtime_helpers_1 import shared_card_record_for_1d70c5ca as _card_record_for


from .p2_runtime_helpers_2 import shared_card_type_line_e0a3a392 as _card_type_line


from .p2_runtime_helpers_3 import shared_card_types_and_subtypes_4639e64a as _card_types_and_subtypes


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


from .p2_runtime_helpers_1 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters) if isinstance(counters, Mapping) else {}
        setattr(card, "counters", counters)
    return counters


from .p2_runtime_helpers_3 import shared_log_event_1bf4bccd as _log_event


from .p2_runtime_helpers_1 import shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones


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
