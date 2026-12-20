"""Consolidated P2 Stage B runtime module: combat_triggers_18_runtime.

Bundles: p2_b7_01_runtime, p2_b7_35_runtime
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
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list
from .semantic_runtime_helpers_03 import shared_log_event_1bf4bccd as _log_event
from .semantic_runtime_helpers_03 import shared_card_types_and_subtypes_4639e64a as _card_types_and_subtypes
from .semantic_runtime_helpers_01 import shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones
from .semantic_runtime_helpers_01 import shared_extract_target_ref_8673c423 as _extract_target_ref


# === p2_b7_01_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TAINTED_INDULGENCE_NAME = "Tainted Indulgence"
TAINTED_INDULGENCE_TEMPLATE_ID = "p2-b7-01-tainted-indulgence-v1"
TAINTED_INDULGENCE_OP = "p2_b7_01_tainted_indulgence"
TAINTED_INDULGENCE_DISCARD_OP = "p2_b7_01_tainted_indulgence_discard"
TAINTED_INDULGENCE_HANDLER_ID = "choice.p2_b7_01.tainted_indulgence.v1"
TAINTED_INDULGENCE_DISCARD_HANDLER_ID = "choice.p2_b7_01.tainted_indulgence_discard.v1"
TAINTED_INDULGENCE_CAPABILITY = "spell.tainted_indulgence.draw_two_conditional_discard"
TAINTED_INDULGENCE_DRAW_EVENT = "p2.b7_01.tainted_indulgence.drew"
TAINTED_INDULGENCE_DISCARD_EVENT = "p2.b7_01.tainted_indulgence.discarded"
TAINTED_INDULGENCE_STATS_KEY = "p2_b7_01_tainted_indulgence_records"
TAINTED_INDULGENCE_MV_THRESHOLD = 5

TAKE_TO_THE_STREETS_NAME = "Take to the Streets"
TAKE_TO_THE_STREETS_TEMPLATE_ID = "p2-b7-01-take-to-the-streets-v1"
TAKE_TO_THE_STREETS_OP = "p2_b7_01_take_to_the_streets"
TAKE_TO_THE_STREETS_HANDLER_ID = "choice.p2_b7_01.take_to_the_streets.v1"
TAKE_TO_THE_STREETS_CAPABILITY = "spell.take_to_the_streets.team_pump_citizen_bonus_vigilance"
TAKE_TO_THE_STREETS_EVENT = "p2.b7_01.take_to_the_streets.resolved"
TAKE_TO_THE_STREETS_STATS_KEY = "p2_b7_01_take_to_the_streets_records"
TAKE_TO_THE_STREETS_ANNOTATION = "p2_b7_01_take_to_the_streets_buffs"

P2_B7_01_OPS: frozenset[str] = frozenset(
    {
        TAINTED_INDULGENCE_OP,
        TAINTED_INDULGENCE_DISCARD_OP,
        TAKE_TO_THE_STREETS_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------













def _card_subtypes(host_or_query: Any, card: Any) -> frozenset[str]:
    found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        _, subtypes, _ = type_parts(tl)
        found.update(st.lower() for st in subtypes)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("added_subtypes", "subtypes"):
            extra = ann.get(key)
            if isinstance(extra, (list, tuple, set, frozenset)):
                found.update(str(st).strip().lower() for st in extra if str(st).strip())
    return frozenset(found)


def _is_citizen(host_or_query: Any, card: Any) -> bool:
    if "citizen" in _card_subtypes(host_or_query, card):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and bool(ann.get("all_creature_types")):
        return True
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        kws = getattr(rec, "keywords", ()) or ()
        if any(str(kw).strip().lower() == "changeling" for kw in kws):
            return True
    return False


def _card_mana_value(host_or_query: Any, card: Any) -> int | float:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and "mana_value" in ann:
        raw_mv = ann["mana_value"]
        if isinstance(raw_mv, (int, float)) and not isinstance(raw_mv, bool):
            fval = float(raw_mv)
            return int(fval) if fval.is_integer() else round(fval, 4)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        raw_mv = getattr(rec, "mana_value", None)
        if isinstance(raw_mv, (int, float)) and not isinstance(raw_mv, bool):
            fval = float(raw_mv)
            return int(fval) if fval.is_integer() else round(fval, 4)
    return 0






def _move_card_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    owner_seat: str,
) -> None:
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(str(card.object_id), destination)
        return
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "")
    old_owner = str(getattr(card, "owner", owner_seat) or owner_seat)
    old_pstate = players.get(old_owner)
    oid = str(card.object_id)
    if old_pstate is not None and old_zone:
        src_list = getattr(old_pstate, "zones", {}).get(old_zone)
        if isinstance(src_list, list) and oid in src_list:
            src_list.remove(oid)
    dst_pstate = players.get(old_owner)
    if dst_pstate is not None:
        dst_list = dst_pstate.zones.setdefault(destination, [])
        if oid not in dst_list:
            dst_list.append(oid)
    card.zone = destination


# ---------------------------------------------------------------------------
# Public legality & query helpers
# ---------------------------------------------------------------------------

def legal_hand_cards(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and getattr(card, "zone", None) == "hand"
        and str(getattr(card, "owner", getattr(card, "controller", "")) or "") == controller
    ]
    return tuple(sorted(set(refs)))


def distinct_graveyard_mana_values(
    host_or_query: Any,
    controller: str,
) -> tuple[int | float, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    mvs: set[int | float] = set()
    for card in cards.values():
        if getattr(card, "zone", None) != "graveyard":
            continue
        owner = str(getattr(card, "owner", getattr(card, "controller", "")) or "")
        if owner != controller:
            continue
        mvs.add(_card_mana_value(host_or_query, card))
    return tuple(sorted(mvs))


def controlled_battlefield_creatures(
    host_or_query: Any,
    controller: str,
) -> tuple[Any, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    found = [
        card
        for card in cards.values()
        if getattr(card, "zone", None) == "battlefield"
        and str(getattr(card, "controller", "") or "") == controller
        and "creature" in _card_types(host_or_query, card)
    ]
    found.sort(key=lambda c: str(getattr(c, "ref", "") or getattr(c, "object_id", "")))
    return tuple(found)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TaintedIndulgenceDrawIntent:
    controller: str
    source_ref: str
    count: int = 2
    capability: str = TAINTED_INDULGENCE_CAPABILITY


@dataclass(frozen=True)
class TaintedIndulgenceDiscardIntent:
    controller: str
    source_ref: str
    discard_ref: str
    capability: str = TAINTED_INDULGENCE_CAPABILITY


@dataclass(frozen=True)
class TakeToTheStreetsIntent:
    controller: str
    source_ref: str
    turn_sequence: int = 0
    capability: str = TAKE_TO_THE_STREETS_CAPABILITY


P2_B7_01_INTENT_TYPES = (
    TaintedIndulgenceDrawIntent,
    TaintedIndulgenceDiscardIntent,
    TakeToTheStreetsIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_tainted_indulgence_draw(
    sink: Any,
    intent: TaintedIndulgenceDrawIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    cards = getattr(state, "cards", None) or {}

    drawn_refs: list[str] = []
    empty_library_draws = 0
    for _ in range(max(0, int(intent.count))):
        if pstate is None:
            empty_library_draws += 1
            continue
        lib = pstate.zones.setdefault("library", [])
        if not lib:
            empty_library_draws += 1
            continue
        top_oid = lib[-1]
        card = cards.get(top_oid)
        if card is None:
            lib.pop()
            empty_library_draws += 1
            continue
        _move_card_zone(sink, card, "hand", owner_seat=intent.controller)
        drawn_refs.append(str(card.ref))

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "step": "draw",
        "requested": int(intent.count),
        "cards_drawn": len(drawn_refs),
        "drawn_refs": drawn_refs,
        "empty_library_draws": empty_library_draws,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, TAINTED_INDULGENCE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        TAINTED_INDULGENCE_DRAW_EVENT,
        f"{TAINTED_INDULGENCE_NAME}: drew {len(drawn_refs)} card(s)",
        details,
    )
    return intent.controller, details


def _execute_tainted_indulgence_discard(
    sink: Any,
    intent: TaintedIndulgenceDiscardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    card = _card_by_ref(sink, intent.discard_ref)
    distinct_mvs = distinct_graveyard_mana_values(sink, intent.controller)

    discarded = False
    if (
        card is not None
        and getattr(card, "zone", None) == "hand"
        and str(getattr(card, "owner", getattr(card, "controller", "")) or "") == intent.controller
    ):
        _move_card_zone(sink, card, "graveyard", owner_seat=intent.controller)
        discarded = True

    post_mvs = distinct_graveyard_mana_values(sink, intent.controller)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "step": "discard",
        "discard_ref": intent.discard_ref,
        "discarded": discarded,
        "pre_distinct_mv_count": len(distinct_mvs),
        "post_distinct_mv_count": len(post_mvs),
        "post_distinct_mvs": list(post_mvs),
    }
    if pstate is not None:
        _ensure_stats_list(pstate, TAINTED_INDULGENCE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        TAINTED_INDULGENCE_DISCARD_EVENT,
        f"{TAINTED_INDULGENCE_NAME}: discarded={discarded} ({intent.discard_ref})",
        details,
    )
    return intent.controller, details


def _execute_take_to_the_streets(
    sink: Any,
    intent: TakeToTheStreetsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    turn_seq = int(intent.turn_sequence or _current_turn_sequence(state))

    creatures = controlled_battlefield_creatures(sink, intent.controller)
    affected_refs: list[str] = []
    citizen_refs: list[str] = []
    non_citizen_refs: list[str] = []

    for card in creatures:
        ref = str(getattr(card, "ref", "") or "")
        is_cit = _is_citizen(sink, card)
        power_delta = 3 if is_cit else 2
        toughness_delta = 3 if is_cit else 2
        granted_keywords = ("vigilance",) if is_cit else ()

        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            ann = dict(ann) if isinstance(ann, Mapping) else {}
            card.annotations = ann

        buffs = ann.get(TAKE_TO_THE_STREETS_ANNOTATION)
        if not isinstance(buffs, list):
            buffs = list(buffs) if isinstance(buffs, (tuple,)) else []
            ann[TAKE_TO_THE_STREETS_ANNOTATION] = buffs
        buffs.append(
            {
                "source_ref": intent.source_ref,
                "power_delta": power_delta,
                "toughness_delta": toughness_delta,
                "granted_keywords": list(granted_keywords),
                "is_citizen": is_cit,
                "duration": "until_end_of_turn",
                "turn_sequence": turn_seq,
            }
        )

        ann["temp_power_bonus"] = int(ann.get("temp_power_bonus", 0) or 0) + power_delta
        ann["temp_toughness_bonus"] = int(ann.get("temp_toughness_bonus", 0) or 0) + toughness_delta

        if granted_keywords:
            existing_kw = ann.get("granted_keywords")
            if not isinstance(existing_kw, list):
                existing_kw = (
                    list(existing_kw)
                    if isinstance(existing_kw, (tuple, set, frozenset))
                    else []
                )
                ann["granted_keywords"] = existing_kw
            for kw in granted_keywords:
                if kw not in [str(x).strip().lower() for x in existing_kw]:
                    existing_kw.append(kw)

        affected_refs.append(ref)
        if is_cit:
            citizen_refs.append(ref)
        else:
            non_citizen_refs.append(ref)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "turn_sequence": turn_seq,
        "affected_refs": affected_refs,
        "citizen_refs": citizen_refs,
        "non_citizen_refs": non_citizen_refs,
        "non_citizen_bonus": "+2/+2",
        "citizen_bonus": "+3/+3+vigilance",
    }
    if pstate is not None:
        _ensure_stats_list(pstate, TAKE_TO_THE_STREETS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        TAKE_TO_THE_STREETS_EVENT,
        f"{TAKE_TO_THE_STREETS_NAME}: buffed {len(affected_refs)} creature(s) ({len(citizen_refs)} Citizen(s))",
        details,
    )
    return intent.controller, details


def execute_p2_b7_01_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TaintedIndulgenceDrawIntent):
        return _execute_tainted_indulgence_draw(sink, intent)
    if isinstance(intent, TaintedIndulgenceDiscardIntent):
        return _execute_tainted_indulgence_discard(sink, intent)
    if isinstance(intent, TakeToTheStreetsIntent):
        return _execute_take_to_the_streets(sink, intent)
    raise TypeError(f"Unsupported p2_b7_01 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_01_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_01_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound


# === p2_b7_35_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DEMONFIRE_NAME = "Demonfire"
DEMONFIRE_TEMPLATE_ID = "p2-b7-35-demonfire-v1"
DEMONFIRE_OP = "p2_b7_35_demonfire"
DEMONFIRE_HANDLER_ID = "choice.p2_b7_35.demonfire.v1"
DEMONFIRE_CAPABILITY = "spell.demonfire.x_damage_exile_on_die_hellbent"
DEMONFIRE_EVENT = "p2.b7_35.demonfire.resolved"
DEMONFIRE_EXILE_EVENT = "p2.b7_35.demonfire.exile_replacement"
DEMONFIRE_STATS_KEY = "p2_b7_35_demonfire_records"
DEMONFIRE_EXILE_RIDERS_KEY = "p2_b7_35_demonfire_exile_riders"

RUBBLEBELT_RAIDERS_NAME = "Rubblebelt Raiders"
RUBBLEBELT_RAIDERS_TEMPLATE_ID = "p2-b7-35-rubblebelt-raiders-v1"
RUBBLEBELT_RAIDERS_OP = "p2_b7_35_rubblebelt_raiders"
RUBBLEBELT_RAIDERS_HANDLER_ID = "choice.p2_b7_35.rubblebelt_raiders.v1"
RUBBLEBELT_RAIDERS_CAPABILITY = (
    "trigger.attacks.rubblebelt_raiders_counters_per_attacker"
)
RUBBLEBELT_RAIDERS_EVENT = "p2.b7_35.rubblebelt_raiders.resolved"
RUBBLEBELT_RAIDERS_STATS_KEY = "p2_b7_35_rubblebelt_raiders_records"

P2_B7_35_OPS: frozenset[str] = frozenset(
    {
        DEMONFIRE_OP,
        RUBBLEBELT_RAIDERS_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------













def _is_battlefield_creature(host_or_query: Any, card: Any | None) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def _is_battlefield_planeswalker(host_or_query: Any, card: Any | None) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "planeswalker" in types


def _is_battlefield_battle(host_or_query: Any, card: Any | None) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "battle" in types


def _is_card_attacking(host_or_query: Any, card: Any | None) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "attacking", None):
        return True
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
        if isinstance(attackers, Mapping) and (
            {str(k) for k in attackers.keys()} & identifiers
        ):
            return True
        if isinstance(attackers, (list, tuple, set, frozenset)):
            for entry in attackers:
                if str(entry) in identifiers:
                    return True
                entry_ref = getattr(entry, "attacker_ref", None) or getattr(
                    entry, "ref", None
                )
                entry_oid = getattr(entry, "attacker_object_id", None) or getattr(
                    entry, "object_id", None
                )
                if (entry_ref and str(entry_ref) in identifiers) or (
                    entry_oid and str(entry_oid) in identifiers
                ):
                    return True
    state_attackers = getattr(state, "attackers", None)
    if isinstance(state_attackers, Mapping) and (
        {str(k) for k in state_attackers.keys()} & identifiers
    ):
        return True
    if isinstance(state_attackers, (list, tuple, set, frozenset)):
        if any(str(entry) in identifiers for entry in state_attackers):
            return True
    return False








def _extract_nonneg_int(val: Any, default: int = 0) -> int:
    if isinstance(val, bool) or val is None:
        return default
    try:
        parsed = int(val)
    except (TypeError, ValueError):
        return default
    return max(0, parsed)




def _extract_target_player(item: Any, effect: Mapping[str, Any]) -> str:
    for key in ("target_player", "selected_target_player"):
        val = effect.get(key)
        if isinstance(val, str) and val:
            return val
    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        for key in ("target_player", "selected_target_player"):
            val = item_ctx.get(key)
            if isinstance(val, str) and val:
                return val
    return ""


def _extract_x_value(item: Any, effect: Mapping[str, Any]) -> int:
    for key in ("x_value", "x", "amount"):
        if key in effect and effect.get(key) is not None:
            return _extract_nonneg_int(effect.get(key), 0)
    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        for key in ("x_value", "x", "amount"):
            if key in item_ctx and item_ctx.get(key) is not None:
                return _extract_nonneg_int(item_ctx.get(key), 0)
    return 0


# ---------------------------------------------------------------------------
# Demonfire helpers
# ---------------------------------------------------------------------------

def is_demonfire_hellbent(host_or_query: Any, controller: str) -> bool:
    """Return True iff ``controller`` has no cards in hand (hellbent, CR 207.2c)."""
    if not controller:
        return False
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    zones = getattr(pstate, "zones", None) or {}
    hand = zones.get("hand") or []
    return len(hand) == 0


def demonfire_cant_be_countered(host_or_query: Any, controller: str) -> bool:
    """Return True iff Demonfire can't be countered (hellbent is active)."""
    return is_demonfire_hellbent(host_or_query, controller)


def demonfire_damage_cant_be_prevented(host_or_query: Any, controller: str) -> bool:
    """Return True iff Demonfire's damage can't be prevented (hellbent is active)."""
    return is_demonfire_hellbent(host_or_query, controller)


def demonfire_legal_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return legal Demonfire targets as ordered string identifiers.

    Includes all player seats in ``turn_order`` (or ``players``) and all
    creatures, planeswalkers, and battles on the battlefield.
    """
    state = _resolve_state(host_or_query)
    targets: list[str] = []
    players = getattr(state, "players", None) or {}
    turn_order = list(getattr(state, "turn_order", None) or players.keys())
    for seat in turn_order:
        pstate = players.get(seat)
        if pstate is not None and getattr(pstate, "in_game", True):
            targets.append(str(seat))
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if (
            _is_battlefield_creature(host_or_query, card)
            or _is_battlefield_planeswalker(host_or_query, card)
            or _is_battlefield_battle(host_or_query, card)
        ):
            ref = getattr(card, "ref", None)
            if isinstance(ref, str) and ref and ref not in targets:
                targets.append(ref)
    return tuple(targets)


def demonfire_should_exile_instead(
    host_or_query: Any,
    target_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff ``target_ref`` has an active Demonfire exile-instead-of-die rider this turn."""
    if not target_ref:
        return False
    state = _resolve_state(host_or_query)
    tseq = (
        _current_turn_sequence(state)
        if turn_sequence is None
        else int(turn_sequence)
    )
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(DEMONFIRE_EXILE_RIDERS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, Mapping):
                continue
            if (
                str(rider.get("target_ref", "")) == target_ref
                and int(rider.get("turn_sequence", -1)) == tseq
                and not rider.get("consumed", False)
            ):
                return True
    return False


def apply_demonfire_exile_replacement(
    sink: Any,
    target_ref: str,
    *,
    turn_sequence: int | None = None,
) -> dict[str, Any]:
    """If ``target_ref`` would die this turn under a Demonfire rider, exile it instead."""
    state = _resolve_state(sink)
    tseq = (
        _current_turn_sequence(state)
        if turn_sequence is None
        else int(turn_sequence)
    )
    card = _card_by_ref(sink, target_ref)
    if card is None:
        return {"replaced": False, "target_ref": target_ref, "reason": "missing_card"}
    if not demonfire_should_exile_instead(sink, target_ref, turn_sequence=tseq):
        return {"replaced": False, "target_ref": target_ref, "reason": "no_active_rider"}

    rider_controller = ""
    players = getattr(state, "players", None) or {}
    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(DEMONFIRE_EXILE_RIDERS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if (
                isinstance(rider, dict)
                and str(rider.get("target_ref", "")) == target_ref
                and int(rider.get("turn_sequence", -1)) == tseq
                and not rider.get("consumed", False)
            ):
                rider["consumed"] = True
                if not rider_controller:
                    rider_controller = str(rider.get("controller") or seat)

    oid = str(card.object_id)
    owner = str(getattr(card, "owner", "") or "")
    owner_state = players.get(owner)
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            oid, "exile", exiling_controller=rider_controller or owner
        )
    else:
        _remove_from_all_zones(state, oid)
        if owner_state is not None:
            owner_state.zones.setdefault("exile", []).append(oid)
        card.zone = "exile"

    details = {
        "replaced": True,
        "target_ref": target_ref,
        "object_id": oid,
        "owner": owner,
        "turn_sequence": tseq,
        "reason": "exiled_instead_of_dying",
    }
    _log_event(
        sink,
        rider_controller or owner,
        DEMONFIRE_EXILE_EVENT,
        f"{DEMONFIRE_NAME}: exiled {target_ref} instead of dying",
        details,
    )
    return details


# ---------------------------------------------------------------------------
# Rubblebelt Raiders helpers
# ---------------------------------------------------------------------------

def count_attacking_creatures_controlled_by(
    host_or_query: Any,
    controller: str,
    *,
    source_card: Any | None = None,
    explicit_count: int | None = None,
) -> int:
    """Return the number of attacking creatures controlled by ``controller``."""
    if explicit_count is not None:
        return max(0, int(explicit_count))
    if not controller:
        return 0
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    attacking_ids: set[str] = set()
    for card in cards.values():
        if str(getattr(card, "controller", "") or "") != controller:
            continue
        if not _is_battlefield_creature(host_or_query, card):
            continue
        if _is_card_attacking(host_or_query, card):
            attacking_ids.add(str(getattr(card, "object_id", "")))
    if (
        source_card is not None
        and str(getattr(source_card, "controller", "") or "") == controller
        and getattr(source_card, "zone", None) == "battlefield"
    ):
        attacking_ids.add(str(getattr(source_card, "object_id", "")))
    return len(attacking_ids)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DemonfireIntent:
    controller: str
    source_ref: str
    x_value: int
    target_ref: str = ""
    target_player: str = ""
    prevent_damage: bool = False
    capability: str = DEMONFIRE_CAPABILITY

    def __post_init__(self) -> None:
        if isinstance(self.x_value, bool) or self.x_value < 0:
            raise SemanticNodeError(
                f"{DEMONFIRE_NAME} x_value must be a non-negative integer, got {self.x_value!r}"
            )


@dataclass(frozen=True)
class RubblebeltRaidersIntent:
    controller: str
    source_ref: str
    explicit_attacking_count: int | None = None
    capability: str = RUBBLEBELT_RAIDERS_CAPABILITY


P2_B7_35_INTENT_TYPES = (
    DemonfireIntent,
    RubblebeltRaidersIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_demonfire(
    sink: Any,
    intent: DemonfireIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tseq = _current_turn_sequence(state)
    players = getattr(state, "players", None) or {}
    hellbent = is_demonfire_hellbent(sink, intent.controller)
    cant_be_countered = hellbent
    damage_cant_be_prevented = hellbent
    damage_amount = max(0, int(intent.x_value))
    damage_prevented = False
    damage_dealt = 0
    exile_rider_applied = False
    target_kind = "none"
    reason = "missing_target"

    if intent.target_player:
        target_pstate = players.get(intent.target_player)
        if target_pstate is not None and getattr(target_pstate, "in_game", True):
            target_kind = "player"
            if damage_amount > 0:
                if intent.prevent_damage and not damage_cant_be_prevented:
                    damage_prevented = True
                    reason = "player_damage_prevented"
                else:
                    target_pstate.life = int(getattr(target_pstate, "life", 0)) - damage_amount
                    damage_dealt = damage_amount
                    reason = "dealt_damage_to_player"
            else:
                reason = "zero_damage_to_player"
        else:
            reason = "illegal_target_player"
    elif intent.target_ref:
        target_card = _card_by_ref(sink, intent.target_ref)
        if target_card is None or getattr(target_card, "zone", None) != "battlefield":
            reason = "illegal_or_missing_target"
        elif _is_battlefield_creature(sink, target_card):
            target_kind = "creature"
            if damage_amount > 0:
                if intent.prevent_damage and not damage_cant_be_prevented:
                    damage_prevented = True
                    reason = "creature_damage_prevented"
                else:
                    target_card.marked_damage = (
                        int(getattr(target_card, "marked_damage", 0) or 0) + damage_amount
                    )
                    damage_dealt = damage_amount
                    # Register CR 400.7 / 614.1a exile-instead-of-die rider on PlayerState.stats
                    pstate = players.get(intent.controller)
                    if pstate is not None:
                        _ensure_stats_list(pstate, DEMONFIRE_EXILE_RIDERS_KEY).append(
                            {
                                "source_ref": intent.source_ref,
                                "controller": intent.controller,
                                "target_ref": intent.target_ref,
                                "object_id": str(target_card.object_id),
                                "turn_sequence": tseq,
                                "consumed": False,
                            }
                        )
                    exile_rider_applied = True
                    reason = "dealt_damage_to_creature_with_exile_rider"
            else:
                reason = "zero_damage_to_creature"
        elif _is_battlefield_planeswalker(sink, target_card):
            target_kind = "planeswalker"
            if damage_amount > 0:
                if intent.prevent_damage and not damage_cant_be_prevented:
                    damage_prevented = True
                    reason = "planeswalker_damage_prevented"
                else:
                    counters = getattr(target_card, "counters", None)
                    if isinstance(counters, dict) and "loyalty" in counters:
                        counters["loyalty"] = max(0, int(counters["loyalty"]) - damage_amount)
                    damage_dealt = damage_amount
                    reason = "dealt_damage_to_planeswalker"
            else:
                reason = "zero_damage_to_planeswalker"
        elif _is_battlefield_battle(sink, target_card):
            target_kind = "battle"
            if damage_amount > 0:
                if intent.prevent_damage and not damage_cant_be_prevented:
                    damage_prevented = True
                    reason = "battle_damage_prevented"
                else:
                    counters = getattr(target_card, "counters", None)
                    if isinstance(counters, dict) and "defense" in counters:
                        counters["defense"] = max(0, int(counters["defense"]) - damage_amount)
                    damage_dealt = damage_amount
                    reason = "dealt_damage_to_battle"
            else:
                reason = "zero_damage_to_battle"
        else:
            reason = "illegal_target_type"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "x_value": damage_amount,
        "target_ref": intent.target_ref,
        "target_player": intent.target_player,
        "target_kind": target_kind,
        "hellbent": hellbent,
        "cant_be_countered": cant_be_countered,
        "damage_cant_be_prevented": damage_cant_be_prevented,
        "damage_prevented": damage_prevented,
        "damage_dealt": damage_dealt,
        "exile_rider_applied": exile_rider_applied,
        "turn_sequence": tseq,
        "reason": reason,
    }
    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, DEMONFIRE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        DEMONFIRE_EVENT,
        f"{DEMONFIRE_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_rubblebelt_raiders(
    sink: Any,
    intent: RubblebeltRaidersIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    source_card = _card_by_ref(sink, intent.source_ref)
    counters_added = 0
    attacking_count = 0
    reason = ""

    if source_card is None or getattr(source_card, "zone", None) != "battlefield":
        reason = "source_left_battlefield"
    else:
        attacking_count = count_attacking_creatures_controlled_by(
            sink,
            intent.controller,
            source_card=source_card,
            explicit_count=intent.explicit_attacking_count,
        )
        counters = getattr(source_card, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            setattr(source_card, "counters", counters)
        if attacking_count > 0:
            counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + attacking_count
            counters_added = attacking_count
            reason = "added_plus_one_counters"
        else:
            reason = "no_attacking_creatures"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "attacking_count": attacking_count,
        "counters_added": counters_added,
        "reason": reason,
    }
    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, RUBBLEBELT_RAIDERS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        RUBBLEBELT_RAIDERS_EVENT,
        f"{RUBBLEBELT_RAIDERS_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_35_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DemonfireIntent):
        return _execute_demonfire(sink, intent)
    if isinstance(intent, RubblebeltRaidersIntent):
        return _execute_rubblebelt_raiders(sink, intent)
    raise TypeError(f"Unsupported p2_b7_35 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_35_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_35_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == DEMONFIRE_OP:
        bound["x_value"] = _extract_x_value(item, bound)
        target_ref = _extract_target_ref(item, bound)
        target_player = _extract_target_player(item, bound)
        if target_ref:
            bound["target_ref"] = target_ref
        if target_player:
            bound["target_player"] = target_player
        if isinstance(item_ctx, Mapping) and "prevent_damage" not in bound and "prevent_damage" in item_ctx:
            bound["prevent_damage"] = bool(item_ctx["prevent_damage"])
        hellbent = is_demonfire_hellbent(host, controller)
        bound["hellbent"] = hellbent
        bound["cant_be_countered"] = hellbent
        bound["damage_cant_be_prevented"] = hellbent
    elif op == RUBBLEBELT_RAIDERS_OP:
        if isinstance(item_ctx, Mapping):
            if "explicit_attacking_count" not in bound and "attacking_count" in item_ctx:
                bound["explicit_attacking_count"] = _extract_nonneg_int(
                    item_ctx["attacking_count"], 0
                )

    return bound
