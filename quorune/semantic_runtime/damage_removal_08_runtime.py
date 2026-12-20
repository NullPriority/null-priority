"""Consolidated P2 Stage B runtime module: damage_removal_08_runtime.

Bundles: p2_b5_42_runtime, p2_b5_44_runtime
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
from .semantic_runtime_helpers_02 import shared_in_library_320add69 as _in_library
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record
from .semantic_runtime_helpers_03 import shared_card_type_line_53d94f30 as _card_type_line
from .semantic_runtime_helpers_03 import shared_card_is_creature_7c9639e3 as _card_is_creature
from .semantic_runtime_helpers_03 import shared_log_event_69e6ee2a as _log_event
from .semantic_runtime_helpers_03 import shared_shuffle_player_library_a70e7f6d as _shuffle_player_library
from .semantic_runtime_helpers_03 import shared_is_creature_a9791df8 as _is_creature
from .semantic_runtime_helpers_03 import shared_is_land_64c1fcf1 as _is_land
from .semantic_runtime_helpers_03 import shared_card_has_indestructible_fad24fe8 as _card_has_indestructible
from .semantic_runtime_helpers_03 import shared_destroy_permanent_14fb7c7d as _destroy_permanent


# === p2_b5_42_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TURTLE_TRACKS_ORACLE_ID = "4921dac2-4adf-4ac4-b1f4-d53385afd802"
TURTLE_TRACKS_NAME = "Turtle Tracks"
TURTLE_TRACKS_CAPABILITY = "spell.turtle_tracks.any_number_players_search_basic_land"
TURTLE_TRACKS_TEMPLATE_ID = "p2-b5-42-turtle-tracks-v1"
TURTLE_TRACKS_OP = "p2_b5_42_turtle_tracks"
TURTLE_TRACKS_HANDLER_ID = "choice.p2_b5_42.turtle_tracks.v1"
TURTLE_TRACKS_TARGETS_EVENT = "p2.b5_42.turtle_tracks.targets_chosen"

TURTLE_TRACKS_SEARCH_OP = "p2_b5_42_turtle_tracks_search"
TURTLE_TRACKS_SEARCH_HANDLER_ID = "choice.p2_b5_42.turtle_tracks_search.v1"
TURTLE_TRACKS_SEARCH_EVENT = "p2.b5_42.turtle_tracks.search_resolved"

HEARTLESS_ACT_ORACLE_ID = "3641d572-8335-4804-88ad-edf4dc67a8e4"
HEARTLESS_ACT_NAME = "Heartless Act"
HEARTLESS_ACT_CAPABILITY = "spell.heartless_act.modal_destroy_or_remove_counters"
HEARTLESS_ACT_TEMPLATE_ID = "p2-b5-42-heartless-act-v1"
HEARTLESS_ACT_OP = "p2_b5_42_heartless_act"
HEARTLESS_ACT_HANDLER_ID = "choice.p2_b5_42.heartless_act.v1"
HEARTLESS_ACT_MODE_EVENT = "p2.b5_42.heartless_act.mode_chosen"

HEARTLESS_ACT_DESTROY_TEMPLATE_ID = "p2-b5-42-heartless-act-destroy-v1"
HEARTLESS_ACT_DESTROY_OP = "p2_b5_42_heartless_act_destroy"
HEARTLESS_ACT_DESTROY_HANDLER_ID = "choice.p2_b5_42.heartless_act_destroy.v1"
HEARTLESS_ACT_DESTROY_EVENT = "p2.b5_42.heartless_act.destroyed"

HEARTLESS_ACT_REMOVE_TEMPLATE_ID = "p2-b5-42-heartless-act-remove-v1"
HEARTLESS_ACT_REMOVE_OP = "p2_b5_42_heartless_act_remove"
HEARTLESS_ACT_REMOVE_HANDLER_ID = "choice.p2_b5_42.heartless_act_remove.v1"
HEARTLESS_ACT_REMOVE_EVENT = "p2.b5_42.heartless_act.counters_removed"

HEARTLESS_ACT_MODE_DESTROY = "destroy_no_counters"
HEARTLESS_ACT_MODE_REMOVE = "remove_counters"
HEARTLESS_ACT_MODES: tuple[str, ...] = (
    HEARTLESS_ACT_MODE_DESTROY,
    HEARTLESS_ACT_MODE_REMOVE,
)
HEARTLESS_ACT_MAX_REMOVE_COUNTERS = 3

P2_B5_42_ORACLE_IDS: dict[str, str] = {
    TURTLE_TRACKS_NAME: TURTLE_TRACKS_ORACLE_ID,
    HEARTLESS_ACT_NAME: HEARTLESS_ACT_ORACLE_ID,
}

P2_B5_42_OPS: frozenset[str] = frozenset(
    {
        TURTLE_TRACKS_OP,
        TURTLE_TRACKS_SEARCH_OP,
        HEARTLESS_ACT_OP,
        HEARTLESS_ACT_DESTROY_OP,
        HEARTLESS_ACT_REMOVE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------























def _card_is_basic_land(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, supertypes = type_parts(tl)
        if "basic" in supertypes and "land" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_basic_land") is True:
            return True
        if annotations.get("is_basic") is True and annotations.get("is_land") is True:
            return True
    return False




def _card_is_indestructible(host_or_query: Any, card: Any) -> bool:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("indestructible") is True:
            return True
        kws = annotations.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "indestructible" for k in kws):
                return True
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        kws = getattr(rec, "keywords", None)
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "indestructible" for k in kws):
                return True
    return False


def _card_counters_dict(card: Any) -> dict[str, int]:
    raw = getattr(card, "counters", None)
    if not isinstance(raw, Mapping):
        return {}
    result: dict[str, int] = {}
    for k, v in raw.items():
        if isinstance(v, int) and not isinstance(v, bool) and v > 0:
            result[str(k)] = v
    return result


def _total_counters(card: Any) -> int:
    return sum(_card_counters_dict(card).values())




def _move_card_to_zone(
    sink: Any,
    card: Any,
    dest_zone: str,
    *,
    controller: str,
    tapped: bool = False,
) -> bool:
    """Move ``card`` to ``dest_zone`` (lazily using ``ZoneTransitionOwner``)."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(
            object_id,
            dest_zone,
            controller=controller,
            tapped=tapped,
        )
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

    dst_seat = card_owner if dest_zone in ("graveyard", "hand", "library") else controller
    dst_pstate = players.get(dst_seat)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.setdefault(dest_zone, [])
            if isinstance(dst_list, list) and object_id not in dst_list:
                dst_list.append(object_id)

    card.zone = dest_zone
    card.controller = controller
    card.tapped = tapped
    return True




# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_players_in_apnap_order(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or ())
    active = str(getattr(state, "active_player", "") or "")
    if turn_order and active in turn_order:
        ordered = apnap_order(turn_order, active)
    else:
        ordered = tuple(str(seat) for seat in players.keys())
    result: list[str] = []
    for seat in ordered:
        seat_str = str(seat)
        pstate = players.get(seat_str)
        if pstate is not None and getattr(pstate, "in_game", True) and seat_str not in result:
            result.append(seat_str)
    return tuple(result)


def order_players_apnap(host_or_query: Any, seats: tuple[str, ...]) -> tuple[str, ...]:
    ordered = legal_players_in_apnap_order(host_or_query)
    want = set(seats)
    result = [seat for seat in ordered if seat in want]
    for seat in seats:
        if seat not in result:
            result.append(seat)
    return tuple(result)


def legal_basic_lands_in_library(
    host_or_query: Any,
    seat: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_library(card):
            continue
        if _card_owner(card) != seat:
            continue
        if _card_is_basic_land(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_creatures_no_counters(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _card_is_creature(host_or_query, card):
            continue
        if _total_counters(card) == 0:
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_creatures_any(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _card_is_creature(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in refs:
            refs.append(ref)
    return tuple(sorted(refs))


def validate_counter_removals(
    card: Any,
    requested: Mapping[str, int] | None,
) -> tuple[bool, str, dict[str, int]]:
    if requested is None:
        return True, "", {}
    available = _card_counters_dict(card)
    total = 0
    cleaned: dict[str, int] = {}
    for ctype, amount in requested.items():
        if not isinstance(amount, int) or isinstance(amount, bool) or amount < 0:
            return False, f"Invalid counter removal amount for {ctype}: {amount}", {}
        if amount == 0:
            continue
        have = available.get(str(ctype), 0)
        if amount > have:
            return False, f"Cannot remove {amount} {ctype} counter(s); only {have} present", {}
        cleaned[str(ctype)] = amount
        total += amount
    if total > HEARTLESS_ACT_MAX_REMOVE_COUNTERS:
        return (
            False,
            f"Cannot remove more than {HEARTLESS_ACT_MAX_REMOVE_COUNTERS} counters with {HEARTLESS_ACT_NAME}",
            {},
        )
    return True, "", cleaned


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TurtleTracksTargetsIntent:
    actor: str
    source_ref: str
    target_players: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TurtleTracksSearchIntent:
    actor: str
    controller: str
    source_ref: str
    card_ref: str | None
    decline: bool
    shuffle: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class HeartlessActModeIntent:
    actor: str
    source_ref: str
    mode: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class HeartlessActDestroyIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class HeartlessActRemoveCountersIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    counters: tuple[tuple[str, int], ...] | None
    turn_sequence: int


P2_B5_42_INTENT_TYPES = (
    TurtleTracksTargetsIntent,
    TurtleTracksSearchIntent,
    HeartlessActModeIntent,
    HeartlessActDestroyIntent,
    HeartlessActRemoveCountersIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_42_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_42_OPS:
        return None
    if raw_effect.get("p2_b5_42_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_42_version for {op}")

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
        if op == TURTLE_TRACKS_OP:
            if "target_players" not in bound and "target_players" in item_ctx:
                bound["target_players"] = list(item_ctx.get("target_players") or ())
        elif op == TURTLE_TRACKS_SEARCH_OP:
            for key in ("card_ref", "decline"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx.get(key)
        elif op == HEARTLESS_ACT_OP:
            for key in ("mode", "target_ref", "counters"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx.get(key)
        elif op == HEARTLESS_ACT_DESTROY_OP:
            if "target_ref" not in bound and "target_ref" in item_ctx:
                bound["target_ref"] = item_ctx.get("target_ref")
        elif op == HEARTLESS_ACT_REMOVE_OP:
            for key in ("target_ref", "counters"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx.get(key)

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_turtle_tracks_targets(
    sink: Any,
    intent: TurtleTracksTargetsIntent,
) -> tuple[str, dict[str, Any]]:
    details = {
        "source_ref": intent.source_ref,
        "target_players": list(intent.target_players),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        TURTLE_TRACKS_TARGETS_EVENT,
        f"{TURTLE_TRACKS_NAME}: targeted players {list(intent.target_players)}",
        details,
    )
    return intent.actor, details


def _execute_turtle_tracks_search(
    sink: Any,
    intent: TurtleTracksSearchIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    found_ref: str | None = None
    shuffled = False

    if not intent.decline:
        if intent.card_ref:
            card = _card_by_object_id_or_ref(state, intent.card_ref)
            if (
                card is not None
                and _in_library(card)
                and _card_owner(card) == actor
                and _card_is_basic_land(sink, card)
            ):
                if _move_card_to_zone(
                    sink,
                    card,
                    "battlefield",
                    controller=actor,
                    tapped=False,
                ):
                    found_ref = str(getattr(card, "ref", intent.card_ref))
        if intent.shuffle:
            _shuffle_player_library(sink, actor)
            shuffled = True

    details = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "player": actor,
        "found_ref": found_ref,
        "decline": intent.decline,
        "shuffled": shuffled,
        "turn_sequence": intent.turn_sequence,
    }
    if intent.decline:
        summary = f"{TURTLE_TRACKS_NAME}: {actor} declined to search library"
    elif found_ref:
        summary = f"{TURTLE_TRACKS_NAME}: {actor} put basic land {found_ref} onto the battlefield and shuffled"
    else:
        summary = f"{TURTLE_TRACKS_NAME}: {actor} searched library (no basic land put onto battlefield) and shuffled"
    _log_event(sink, actor, TURTLE_TRACKS_SEARCH_EVENT, summary, details)
    return actor, details


def _execute_heartless_act_mode(
    sink: Any,
    intent: HeartlessActModeIntent,
) -> tuple[str, dict[str, Any]]:
    details = {
        "source_ref": intent.source_ref,
        "mode": intent.mode,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        HEARTLESS_ACT_MODE_EVENT,
        f"{HEARTLESS_ACT_NAME}: chose mode {intent.mode}",
        details,
    )
    return intent.actor, details


def _execute_heartless_act_destroy(
    sink: Any,
    intent: HeartlessActDestroyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    destroyed = False
    reason = ""

    if not intent.target_ref:
        reason = "no_target"
    else:
        card = _card_by_object_id_or_ref(state, intent.target_ref)
        if card is None or not _on_battlefield(card) or not _card_is_creature(sink, card):
            reason = "illegal_target_on_resolution"
        elif _total_counters(card) > 0:
            reason = "target_has_counters"
        elif _card_is_indestructible(sink, card):
            reason = "indestructible"
        else:
            card_owner = _card_owner(card)
            destroyed = _move_card_to_zone(
                sink,
                card,
                "graveyard",
                controller=card_owner,
                tapped=False,
            )
            reason = "destroyed" if destroyed else "move_failed"

    details = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "destroyed": destroyed,
        "reason": reason,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{HEARTLESS_ACT_NAME}: destroyed creature {intent.target_ref}"
        if destroyed
        else f"{HEARTLESS_ACT_NAME}: did not destroy {intent.target_ref} ({reason})"
    )
    _log_event(sink, actor, HEARTLESS_ACT_DESTROY_EVENT, summary, details)
    return actor, details


def _execute_heartless_act_remove(
    sink: Any,
    intent: HeartlessActRemoveCountersIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    removed: dict[str, int] = {}
    remaining: dict[str, int] = {}
    reason = ""

    if not intent.target_ref:
        reason = "no_target"
    else:
        card = _card_by_object_id_or_ref(state, intent.target_ref)
        if card is None or not _on_battlefield(card) or not _card_is_creature(sink, card):
            reason = "illegal_target_on_resolution"
        else:
            counters = getattr(card, "counters", None)
            if not isinstance(counters, dict):
                counters = {}
            available = _card_counters_dict(card)
            if intent.counters is not None:
                budget = HEARTLESS_ACT_MAX_REMOVE_COUNTERS
                for ctype, amount in intent.counters:
                    if budget <= 0:
                        break
                    have = available.get(ctype, 0)
                    take = min(int(amount), have, budget)
                    if take > 0:
                        new_val = have - take
                        if new_val > 0:
                            counters[ctype] = new_val
                        else:
                            counters.pop(ctype, None)
                        removed[ctype] = removed.get(ctype, 0) + take
                        budget -= take
            else:
                budget = HEARTLESS_ACT_MAX_REMOVE_COUNTERS
                for ctype in sorted(available.keys()):
                    if budget <= 0:
                        break
                    have = available[ctype]
                    take = min(have, budget)
                    if take > 0:
                        new_val = have - take
                        if new_val > 0:
                            counters[ctype] = new_val
                        else:
                            counters.pop(ctype, None)
                        removed[ctype] = take
                        budget -= take
            if hasattr(card, "counters"):
                card.counters = counters
            remaining = _card_counters_dict(card)
            reason = "removed" if removed else "no_counters_removed"

    details = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "removed": removed,
        "total_removed": sum(removed.values()),
        "remaining": remaining,
        "reason": reason,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        HEARTLESS_ACT_REMOVE_EVENT,
        f"{HEARTLESS_ACT_NAME}: removed {sum(removed.values())} counter(s) from {intent.target_ref}",
        details,
    )
    return actor, details


def execute_p2_b5_42_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TurtleTracksTargetsIntent):
        return _execute_turtle_tracks_targets(sink, intent)
    if isinstance(intent, TurtleTracksSearchIntent):
        return _execute_turtle_tracks_search(sink, intent)
    if isinstance(intent, HeartlessActModeIntent):
        return _execute_heartless_act_mode(sink, intent)
    if isinstance(intent, HeartlessActDestroyIntent):
        return _execute_heartless_act_destroy(sink, intent)
    if isinstance(intent, HeartlessActRemoveCountersIntent):
        return _execute_heartless_act_remove(sink, intent)
    raise TypeError(f"Unsupported p2_b5_42 intent type: {type(intent).__name__}")


# === p2_b5_44_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

RAZOR_RINGS_ORACLE_ID = "eb5afbd7-4d21-4449-9204-eeb4ebf6a72a"
RAZOR_RINGS_NAME = "Razor Rings"
RAZOR_RINGS_CAPABILITY = "spell.razor_rings.damage_attacker_or_blocker_gain_excess_life"
RAZOR_RINGS_TEMPLATE_ID = "p2-b5-44-razor-rings-v1"
RAZOR_RINGS_OP = "p2_b5_44_razor_rings"
RAZOR_RINGS_HANDLER_ID = "choice.p2_b5_44.razor_rings.v1"
RAZOR_RINGS_EVENT = "p2.b5_44.razor_rings.resolved"
RAZOR_RINGS_DAMAGE = 4

BUMI_BASH_ORACLE_ID = "629f247c-1e64-4c32-8892-0716ed469d1c"
BUMI_BASH_NAME = "Bumi Bash"
BUMI_BASH_CAPABILITY = (
    "spell.bumi_bash.modal_land_count_damage_or_destroy_land_creature_nonbasic"
)
BUMI_BASH_TEMPLATE_ID = "p2-b5-44-bumi-bash-v1"
BUMI_BASH_OP = "p2_b5_44_bumi_bash"
BUMI_BASH_TARGET_OP = "p2_b5_44_bumi_bash_target"
BUMI_BASH_HANDLER_ID = "choice.p2_b5_44.bumi_bash.v1"
BUMI_BASH_TARGET_HANDLER_ID = "choice.p2_b5_44.bumi_bash_target.v1"
BUMI_BASH_EVENT = "p2.b5_44.bumi_bash.resolved"

BUMI_BASH_MODE_DAMAGE = "damage_creature"
BUMI_BASH_MODE_DESTROY = "destroy_land_creature_or_nonbasic_land"
BUMI_BASH_MODES: tuple[str, ...] = (
    BUMI_BASH_MODE_DAMAGE,
    BUMI_BASH_MODE_DESTROY,
)

P2_B5_44_ORACLE_IDS: dict[str, str] = {
    RAZOR_RINGS_NAME: RAZOR_RINGS_ORACLE_ID,
    BUMI_BASH_NAME: BUMI_BASH_ORACLE_ID,
}

P2_B5_44_OPS: frozenset[str] = frozenset(
    {
        RAZOR_RINGS_OP,
        BUMI_BASH_OP,
        BUMI_BASH_TARGET_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

























def _is_basic_land(host_or_query: Any, card: Any) -> bool:
    if not _is_land(host_or_query, card):
        return False
    tl = _card_type_line(host_or_query, card)
    if tl and "basic" in type_parts(tl)[2]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("basic") is True:
        return True
    return False


def _is_land_creature_or_nonbasic_land(host_or_query: Any, card: Any) -> bool:
    if not _on_battlefield(card):
        return False
    if not _is_land(host_or_query, card):
        return False
    if _is_creature(host_or_query, card):
        return True
    return not _is_basic_land(host_or_query, card)


def _is_attacking_or_blocking(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is currently an attacking or blocking creature."""
    if not _on_battlefield(card) or not _is_creature(host_or_query, card):
        return False
    state = _resolve_state(host_or_query)
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    ids = {x for x in (oid, ref) if x}

    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, Mapping) and any(k in attackers for k in ids):
            return True
        if isinstance(attackers, (set, frozenset, list, tuple)) and any(k in attackers for k in ids):
            return True
        if hasattr(combat, "blocker_object_ids"):
            try:
                blocker_ids = set(combat.blocker_object_ids())
                if any(k in blocker_ids for k in ids):
                    return True
            except Exception:
                pass
        else:
            blockers = getattr(combat, "blockers", None)
            if isinstance(blockers, Mapping):
                for assigned in blockers.values():
                    if any(k in assigned for k in ids):
                        return True
            detached = getattr(combat, "detached_blocker_ids", None) or ()
            if any(k in detached for k in ids):
                return True

    if getattr(card, "attacking", False) or getattr(card, "blocking", False):
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("attacking") is True or annotations.get("blocking") is True:
            return True
    return False


def _parse_int(val: Any) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        return int(val)
    if isinstance(val, str):
        stripped = val.strip()
        if stripped.lstrip("-").isdigit():
            return int(stripped)
    return None


def _creature_toughness(host_or_query: Any, card: Any) -> int:
    """Resolve current effective toughness of a creature on the battlefield."""
    try:
        from ..characteristic_evaluation import effective_toughness

        val = effective_toughness(host_or_query, card, _maximum_layer=None)
        parsed = _parse_int(val)
        if parsed is not None:
            return parsed
    except Exception:
        pass

    base = _parse_int(getattr(card, "toughness", None))
    if base is None:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            base = _parse_int(annotations.get("toughness"))
    if base is None:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            base = _parse_int(getattr(rec, "toughness", None))
    if base is None:
        base = 0

    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        plus = _parse_int(counters.get("+1/+1", 0)) or 0
        minus = _parse_int(counters.get("-1/-1", 0)) or 0
        base += plus - minus
    return base








# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_razor_rings_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of attacking or blocking creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if _is_attacking_or_blocking(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def count_controlled_lands(host_or_query: Any, seat: str) -> int:
    """Count lands on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    total = 0
    for card in cards.values():
        if _on_battlefield(card) and _card_controller(card) == seat and _is_land(host_or_query, card):
            total += 1
    return total


def legal_bumi_bash_targets(host_or_query: Any, mode: str) -> tuple[str, ...]:
    """Return sorted legal target refs for the given ``Bumi Bash`` mode."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if mode == BUMI_BASH_MODE_DAMAGE:
            if not _is_creature(host_or_query, card):
                continue
        elif mode == BUMI_BASH_MODE_DESTROY:
            if not _is_land_creature_or_nonbasic_land(host_or_query, card):
                continue
        else:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in refs:
            refs.append(ref)
    return tuple(sorted(refs))


def legal_bumi_bash_modes(host_or_query: Any) -> tuple[str, ...]:
    """Return modes of ``Bumi Bash`` that currently have at least one legal target."""
    return tuple(
        mode for mode in BUMI_BASH_MODES if legal_bumi_bash_targets(host_or_query, mode)
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RazorRingsIntent:
    actor: str
    source_ref: str
    target_ref: str
    damage: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class BumiBashIntent:
    actor: str
    source_ref: str
    mode: str
    target_ref: str
    turn_sequence: int


P2_B5_44_INTENT_TYPES = (
    RazorRingsIntent,
    BumiBashIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_44_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_44_OPS:
        return None
    if raw_effect.get("p2_b5_44_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_44_version for {op}")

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
        if op == RAZOR_RINGS_OP:
            for key in ("target_ref", "damage"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op in {BUMI_BASH_OP, BUMI_BASH_TARGET_OP}:
            for key in ("mode", "target_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_razor_rings(
    sink: Any,
    intent: RazorRingsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target_ref = intent.target_ref
    damage_dealt = 0
    lethal_damage = 0
    excess_damage = 0
    life_gained = 0
    resolved = False

    if target_ref:
        card = _card_by_object_id_or_ref(state, target_ref)
        if card is not None and _is_attacking_or_blocking(sink, card):
            resolved = True
            target_ref = str(getattr(card, "ref", target_ref))
            damage_dealt = max(0, int(intent.damage))
            toughness = _creature_toughness(sink, card)
            existing_marked = max(0, int(getattr(card, "marked_damage", 0) or 0))
            lethal_damage = max(0, toughness - existing_marked)
            excess_damage = max(0, damage_dealt - lethal_damage)
            card.marked_damage = existing_marked + damage_dealt

            if excess_damage > 0:
                players = getattr(state, "players", None) or {}
                pstate = players.get(actor)
                if pstate is not None:
                    pstate.life = int(getattr(pstate, "life", 0)) + excess_damage
                    life_gained = excess_damage

    details = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "resolved": resolved,
        "damage_dealt": damage_dealt,
        "lethal_damage": lethal_damage,
        "excess_damage": excess_damage,
        "life_gained": life_gained,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{RAZOR_RINGS_NAME}: dealt {damage_dealt} damage to {target_ref}, "
        f"excess={excess_damage}, life_gained={life_gained}"
        if resolved
        else f"{RAZOR_RINGS_NAME}: target {target_ref} no longer legal"
    )
    _log_event(sink, actor, RAZOR_RINGS_EVENT, summary, details)
    return actor, details


def _execute_bumi_bash(
    sink: Any,
    intent: BumiBashIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    mode = intent.mode
    target_ref = intent.target_ref
    damage_dealt = 0
    destroyed = False
    resolved = False

    if target_ref:
        card = _card_by_object_id_or_ref(state, target_ref)
        if card is not None and _on_battlefield(card):
            if mode == BUMI_BASH_MODE_DAMAGE and _is_creature(sink, card):
                resolved = True
                target_ref = str(getattr(card, "ref", target_ref))
                damage_dealt = count_controlled_lands(sink, actor)
                existing_marked = max(0, int(getattr(card, "marked_damage", 0) or 0))
                card.marked_damage = existing_marked + damage_dealt
            elif mode == BUMI_BASH_MODE_DESTROY and _is_land_creature_or_nonbasic_land(sink, card):
                resolved = True
                target_ref = str(getattr(card, "ref", target_ref))
                destroyed = _destroy_permanent(sink, card)

    details = {
        "source_ref": intent.source_ref,
        "mode": mode,
        "target_ref": target_ref,
        "resolved": resolved,
        "damage_dealt": damage_dealt,
        "destroyed": destroyed,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{BUMI_BASH_NAME}: mode={mode} target={target_ref} "
        f"damage_dealt={damage_dealt} destroyed={destroyed}"
        if resolved
        else f"{BUMI_BASH_NAME}: mode={mode} target={target_ref} no longer legal"
    )
    _log_event(sink, actor, BUMI_BASH_EVENT, summary, details)
    return actor, details


def execute_p2_b5_44_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RazorRingsIntent):
        return _execute_razor_rings(sink, intent)
    if isinstance(intent, BumiBashIntent):
        return _execute_bumi_bash(sink, intent)
    raise TypeError(f"Unsupported p2_b5_44 intent type: {type(intent).__name__}")
