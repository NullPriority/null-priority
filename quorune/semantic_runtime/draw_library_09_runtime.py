"""Consolidated P2 Stage B runtime module: draw_library_09_runtime.

Bundles: p2_b3_59_runtime, p2_b6_58_runtime
"""
from __future__ import annotations

from .op_guarded_effect_binder import make_op_guarded_host_effect_binder

import random
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import effective_type_line, type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError, shared_require_version_flag
from .card_type_queries import card_type_line_eff_ann_card_db as shared_card_type_line_80ceb73c

def _is_creature_card(host: Any, card: Any) -> bool:
    tl = shared_card_type_line_80ceb73c(host, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types

def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: dict[str, Any],
    *,
    changed_players: list[str] | tuple[str, ...] = (),
    actor: str | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            code,
            summary,
            dict(details),
            importance=2,
            changed_players=list(changed_players),
        )
        return
    emit = getattr(sink, "_emit", None) or getattr(sink, "emit", None)
    if callable(emit):
        try:
            emit(code, summary, details, changed_players=list(changed_players))
            return
        except TypeError:
            try:
                emit(code, summary, details)
                return
            except TypeError:
                pass
    if actor and hasattr(sink.state, "annotations") and isinstance(sink.state.annotations, list):
        sink.state.annotations.append({"code": code, "actor": actor, **details})
from .state_access import resolve_state as _resolve_state
from .state_access import current_turn_sequence_strict as _current_turn_sequence
from .state_mutators import ensure_stats_list as _ensure_stats_list
from .event_logging import log_sink_event as _log_event
from .card_lookup import card_by_ref_str_unchecked as _card_by_ref
from .effect_source_binding import (
    bind_item_controller_first_actor_source as shared_bind_item_controller_first_actor_source,
)


# === p2_b3_59_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

STITCH_IN_TIME_ORACLE_ID = "59b2a90e-542f-4fb0-b290-ac79dc2892a4"
STITCH_IN_TIME_NAME = "Stitch in Time"
STITCH_IN_TIME_CAPABILITY = "spell.stitch_in_time.coin_flip_extra_turn"
STITCH_IN_TIME_TEMPLATE_ID = "p2-b3-59-stitch-in-time-v1"
STITCH_IN_TIME_OP = "p2_b3_59_stitch_in_time"
STITCH_IN_TIME_HANDLER_ID = "choice.p2_b3_59.stitch_in_time.v1"
STITCH_IN_TIME_EVENT = "p2.b3_59.stitch_in_time.resolved"

COLLISION_OF_REALMS_ORACLE_ID = "40cbf2c0-041a-44df-a775-580012caab67"
COLLISION_OF_REALMS_NAME = "Collision of Realms"
COLLISION_OF_REALMS_CAPABILITY = "spell.collision_of_realms.shuffle_creatures_and_reveal_into_play"
COLLISION_OF_REALMS_TEMPLATE_ID = "p2-b3-59-collision-of-realms-v1"
COLLISION_OF_REALMS_OP = "p2_b3_59_collision_of_realms"
COLLISION_OF_REALMS_HANDLER_ID = "choice.p2_b3_59.collision_of_realms.v1"
COLLISION_OF_REALMS_EVENT = "p2.b3_59.collision_of_realms.resolved"

P2_B3_59_ORACLE_IDS: dict[str, str] = {
    STITCH_IN_TIME_NAME: STITCH_IN_TIME_ORACLE_ID,
    COLLISION_OF_REALMS_NAME: COLLISION_OF_REALMS_ORACLE_ID,
}

P2_B3_59_OPS: frozenset[str] = frozenset(
    {
        STITCH_IN_TIME_OP,
        COLLISION_OF_REALMS_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------





def _is_token_card(card: Any) -> bool:
    if bool(getattr(card, "is_token", False)):
        return True
    if getattr(card, "token_definition", None) is not None:
        return True
    ann = getattr(card, "annotations", None)
    return isinstance(ann, Mapping) and bool(ann.get("is_token", False))


def _engine_seed(sink: Any) -> Any:
    state = getattr(sink, "state", None)
    config = getattr(state, "config", None)
    if config is not None and hasattr(config, "seed"):
        return config.seed
    return 0




def _player_seats(sink: Any, actor: str) -> tuple[str, ...]:
    state = sink.state
    seats = list(getattr(state, "turn_order", None) or state.players.keys())
    active = getattr(state, "active_player", None)
    if active not in seats:
        active = actor if actor in seats else seats[0]
    return apnap_order(seats, active)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class StitchInTimeIntent:
    actor: str
    source_ref: str = ""
    reason: str = STITCH_IN_TIME_NAME


@dataclass(frozen=True, slots=True)
class CollisionOfRealmsIntent:
    actor: str
    source_ref: str = ""
    reason: str = COLLISION_OF_REALMS_NAME


P2_B3_59_INTENT_TYPES = (
    StitchInTimeIntent,
    CollisionOfRealmsIntent,
)


# ---------------------------------------------------------------------------
# Execution dispatch
# ---------------------------------------------------------------------------

def execute_p2_b3_59_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, StitchInTimeIntent):
        return intent.actor, _execute_stitch_in_time(sink, intent)
    if isinstance(intent, CollisionOfRealmsIntent):
        return intent.actor, _execute_collision_of_realms(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_59 intent type: {type(intent).__name__}")


def _execute_stitch_in_time(sink: Any, intent: StitchInTimeIntent) -> dict[str, Any]:
    state = sink.state
    player = state.players[intent.actor]
    flip_seq = int(player.stats.get("coin_flips", 0)) + 1
    player.stats["coin_flips"] = flip_seq

    seed = _engine_seed(sink)
    stream = f"{seed}|p2_b3_59_coin_flip|{intent.actor}|{flip_seq}"
    won = bool(random.Random(stream).randint(0, 1))

    if hasattr(state, "annotations") and isinstance(state.annotations, list):
        state.annotations.append(
            {
                "kind": "coin_flip",
                "controller": intent.actor,
                "source": intent.reason or STITCH_IN_TIME_NAME,
                "source_ref": intent.source_ref,
                "flip_seq": flip_seq,
                "won": won,
            }
        )

    extra_turn_scheduled = False
    if won:
        schedule = getattr(sink, "schedule_extra_turn", None)
        if callable(schedule):
            schedule(intent.actor, source=intent.reason or STITCH_IN_TIME_NAME)
            extra_turn_scheduled = True
        else:
            turn_steps = getattr(sink, "turn_steps", None)
            if turn_steps is not None and callable(getattr(turn_steps, "schedule_extra_turn", None)):
                turn_steps.schedule_extra_turn(intent.actor, source=intent.reason or STITCH_IN_TIME_NAME)
                extra_turn_scheduled = True

    outcome_word = "won" if won else "lost"
    _emit_event(
        sink,
        STITCH_IN_TIME_EVENT,
        (
            f"{STITCH_IN_TIME_NAME}: {intent.actor} {outcome_word} the coin flip"
            + (" and takes an extra turn after this one." if extra_turn_scheduled else ".")
        ),
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "flip_seq": flip_seq,
            "won": won,
            "extra_turn_scheduled": extra_turn_scheduled,
        },
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return {
        "won": won,
        "extra_turn_scheduled": extra_turn_scheduled,
        "flip_seq": flip_seq,
    }


def _execute_collision_of_realms(sink: Any, intent: CollisionOfRealmsIntent) -> dict[str, Any]:
    state = sink.state
    ordered_seats = _player_seats(sink, intent.actor)
    reason = intent.reason or COLLISION_OF_REALMS_NAME
    seed = _engine_seed(sink)
    turn_seq = getattr(state, "turn_sequence", 0)

    # Snapshot all creatures currently on the battlefield, grouped by owner.
    owned_creatures: dict[str, list[Any]] = {seat: [] for seat in ordered_seats}
    seen_ids: set[str] = set()
    for seat in ordered_seats:
        bf_ids = list(state.players[seat].zones.get("battlefield", ()))
        for oid in bf_ids:
            if oid in seen_ids:
                continue
            card = state.cards.get(oid)
            if card is None or getattr(card, "zone", None) != "battlefield":
                continue
            if not _is_creature_card(sink, card):
                continue
            seen_ids.add(oid)
            owner = getattr(card, "owner", None)
            if owner in owned_creatures:
                owned_creatures[owner].append(card)

    shuffled_nontoken_by_seat: dict[str, bool] = {}
    shuffled_count_by_seat: dict[str, int] = {}

    # Part 1: Each player shuffles all creatures they own into their library.
    for seat in ordered_seats:
        creatures = owned_creatures[seat]
        moved_count = 0
        moved_nontoken = False
        for card in creatures:
            was_token = _is_token_card(card)
            moved = sink.move_card(
                card.object_id,
                "library",
                position="top",
                reason=reason,
            )
            moved_zone = getattr(moved, "zone", None) if moved is not None else getattr(card, "zone", None)
            if was_token:
                moved_count += 1
                if moved_zone == "library":
                    sink.move_card(
                        card.object_id,
                        "outside",
                        reason=f"{reason} (token ceases to exist)",
                        log=False,
                    )
            elif moved_zone == "library":
                moved_count += 1
                moved_nontoken = True
        sink.shuffle_library(seat, reason=reason, actor=seat)
        shuffled_count_by_seat[seat] = moved_count
        shuffled_nontoken_by_seat[seat] = moved_nontoken

    # Part 2: Each player who shuffled a nontoken creature into their library
    # this way reveals cards from the top of their library until they reveal a
    # creature card, then puts that card onto the battlefield and the rest on
    # the bottom of their library in a random order.
    per_player: list[dict[str, Any]] = []
    for seat in ordered_seats:
        if not shuffled_nontoken_by_seat[seat]:
            per_player.append(
                {
                    "seat": seat,
                    "shuffled_creatures": shuffled_count_by_seat[seat],
                    "shuffled_nontoken": False,
                    "revealed_count": 0,
                    "put_onto_battlefield_ref": None,
                    "bottom_count": 0,
                }
            )
            continue

        library = state.players[seat].zones["library"]
        found_oid: str | None = None
        rest_oids: list[str] = []
        revealed_count = 0

        # Library top is index -1; bottom is index 0.
        for oid in reversed(library):
            card = state.cards.get(oid)
            if card is None or _is_token_card(card):
                continue
            revealed_count += 1
            if _is_creature_card(sink, card):
                found_oid = oid
                break
            rest_oids.append(oid)

        put_ref: str | None = None
        if found_oid is not None:
            found_card = state.cards[found_oid]
            put_ref = getattr(found_card, "ref", None)
            sink.move_card(
                found_oid,
                "battlefield",
                controller=seat,
                reason=reason,
            )

        if rest_oids:
            stream = f"{seed}|p2_b3_59_collision_bottom|{seat}|{turn_seq}|{len(rest_oids)}"
            shuffled_bottom = list(rest_oids)
            random.Random(stream).shuffle(shuffled_bottom)
            rest_set = set(shuffled_bottom)
            remaining = [oid for oid in library if oid not in rest_set]
            # Bottom of library is index 0.
            library[:] = shuffled_bottom + remaining

        per_player.append(
            {
                "seat": seat,
                "shuffled_creatures": shuffled_count_by_seat[seat],
                "shuffled_nontoken": True,
                "revealed_count": revealed_count,
                "put_onto_battlefield_ref": put_ref,
                "bottom_count": len(rest_oids),
            }
        )

    _emit_event(
        sink,
        COLLISION_OF_REALMS_EVENT,
        f"{COLLISION_OF_REALMS_NAME} resolved across {len(ordered_seats)} player(s).",
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "players": tuple(per_player),
        },
        changed_players=list(ordered_seats),
        actor=intent.actor,
    )
    return {
        "players": tuple(per_player),
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def _bind_p2_b3_59_effect_impl(_host: Any, item: Any, raw_effect: Mapping[str, Any], op: Any) -> dict[str, Any]:
    shared_require_version_flag(raw_effect, "p2_b3_59_version", op, prefix="Invalid", op_label="op ", repr_op=True)
    bound = dict(raw_effect)
    shared_bind_item_controller_first_actor_source(item, bound)
    return bound


bind_p2_b3_59_effect = make_op_guarded_host_effect_binder(P2_B3_59_OPS, _bind_p2_b3_59_effect_impl)


# === p2_b6_58_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CASE_THE_JOINT_NAME = "Case the Joint"
CASE_THE_JOINT_TEMPLATE_ID = "p2-b6-58-case-the-joint-v1"
CASE_THE_JOINT_OP = "p2_b6_58_case_the_joint"
CASE_THE_JOINT_HANDLER_ID = "choice.p2_b6_58.case_the_joint.v1"
CASE_THE_JOINT_CAPABILITY = "spell.case_the_joint.draw_two_look_top_each_library"
CASE_THE_JOINT_EVENT = "p2.b6_58.case_the_joint.resolved"
CASE_THE_JOINT_STATS_KEY = "p2_b6_58_case_the_joint_records"
CASE_THE_JOINT_DRAW_COUNT = 2

DEATHBONNET_NAME = "Deathbonnet Sprout // Deathbonnet Hulk"
DEATHBONNET_FRONT_FACE = "Deathbonnet Sprout"
DEATHBONNET_BACK_FACE = "Deathbonnet Hulk"

DEATHBONNET_SPROUT_TEMPLATE_ID = "p2-b6-58-deathbonnet-sprout-v1"
DEATHBONNET_SPROUT_OP = "p2_b6_58_deathbonnet_sprout_upkeep"
DEATHBONNET_SPROUT_HANDLER_ID = "choice.p2_b6_58.deathbonnet_sprout.v1"
DEATHBONNET_SPROUT_CAPABILITY = (
    "trigger.deathbonnet_sprout.upkeep_mill_conditional_transform"
)
DEATHBONNET_SPROUT_EVENT = "p2.b6_58.deathbonnet_sprout.resolved"
DEATHBONNET_SPROUT_STATS_KEY = "p2_b6_58_deathbonnet_sprout_records"
DEATHBONNET_CREATURE_THRESHOLD = 3

DEATHBONNET_HULK_TEMPLATE_ID = "p2-b6-58-deathbonnet-hulk-v1"
DEATHBONNET_HULK_OP = "p2_b6_58_deathbonnet_hulk_upkeep"
DEATHBONNET_HULK_HANDLER_ID = "choice.p2_b6_58.deathbonnet_hulk.v1"
DEATHBONNET_HULK_CAPABILITY = (
    "trigger.deathbonnet_hulk.upkeep_may_exile_gy_counter"
)
DEATHBONNET_HULK_EVENT = "p2.b6_58.deathbonnet_hulk.resolved"
DEATHBONNET_HULK_STATS_KEY = "p2_b6_58_deathbonnet_hulk_records"

P2_B6_58_OPS: frozenset[str] = frozenset(
    {CASE_THE_JOINT_OP, DEATHBONNET_SPROUT_OP, DEATHBONNET_HULK_OP}
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------









def _card_by_object_id(host_or_query: Any, object_id: str) -> Any | None:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(object_id)




def _seat_order(host_or_query: Any, active_seat: str) -> tuple[str, ...]:
    from ..rules.p2_common import apnap_order

    state = _resolve_state(host_or_query)
    turn_order = tuple(getattr(state, "turn_order", None) or ())
    if not turn_order:
        players = getattr(state, "players", None) or {}
        turn_order = tuple(players.keys())
    if active_seat and active_seat in turn_order:
        return apnap_order(turn_order, active_seat)
    return turn_order


def _card_db(host_or_query: Any) -> Any | None:
    db = getattr(host_or_query, "card_db", None)
    if db is not None:
        return db
    engine = getattr(host_or_query, "engine", None)
    if engine is not None:
        return getattr(engine, "card_db", None)
    return None


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is a creature card (checking DB then annotations)."""
    if card is None:
        return False
    db = _card_db(host_or_query)
    oracle_id = getattr(card, "oracle_id", None)
    if db is not None and oracle_id:
        lookup = getattr(db, "by_oracle_id", None)
        rec = lookup(oracle_id) if callable(lookup) else None
        if rec is not None:
            types, _subtypes, _supertypes = type_parts(getattr(rec, "type_line", "") or "")
            if types:
                return "creature" in types
    tl = effective_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    ann = getattr(card, "annotations", None)
    return isinstance(ann, Mapping) and ann.get("is_creature") is True


def _move_card_via_owner_or_direct(
    sink: Any,
    card: Any,
    destination: str,
    *,
    owner_seat: str | None = None,
    exiling_controller: str | None = None,
    to_top: bool = False,
) -> bool:
    """Move a card cleanly using ZoneTransitionOwner when supported, else state zones."""
    oid = str(getattr(card, "object_id", ""))
    if not oid:
        return False
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        zto = ZoneTransitionOwner(sink)
        kwargs: dict[str, Any] = {}
        if exiling_controller is not None:
            kwargs["exiling_controller"] = exiling_controller
        if owner_seat is not None:
            kwargs["controller"] = owner_seat
        zto.move_card(oid, destination, **kwargs)
        return True

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "")
    card_owner = str(getattr(card, "owner", "") or owner_seat or "")
    src_player = players.get(card_owner)
    if src_player is not None and isinstance(getattr(src_player, "zones", None), dict):
        src_list = src_player.zones.get(old_zone)
        if isinstance(src_list, list) and oid in src_list:
            src_list.remove(oid)

    dest_player_seat = owner_seat if owner_seat else card_owner
    dest_player = players.get(dest_player_seat)
    if dest_player is not None and isinstance(getattr(dest_player, "zones", None), dict):
        dest_list = dest_player.zones.setdefault(destination, [])
        if oid not in dest_list:
            if to_top:
                dest_list.insert(0, oid)
            else:
                dest_list.append(oid)

    card.zone = destination
    if destination == "exile" and exiling_controller is not None:
        annotations = getattr(card, "annotations", None)
        if not isinstance(annotations, dict):
            annotations = {}
            card.annotations = annotations
        annotations["exiled_by"] = exiling_controller
    return True


def _top_library_object_id(state: Any, seat: str) -> str | None:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None) or {}
    lib = zones.get("library")
    if not isinstance(lib, list) or not lib:
        return None
    return str(lib[-1])


def _graveyard_refs(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for seat in _seat_order(host_or_query, ""):
        pstate = players.get(seat)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None) or {}
        gy = zones.get("graveyard")
        if not isinstance(gy, list):
            continue
        for oid in gy:
            card = cards.get(str(oid))
            if card is None:
                continue
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def _count_creatures_in_graveyard(host_or_query: Any, seat: str) -> int:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return 0
    zones = getattr(pstate, "zones", None) or {}
    gy = zones.get("graveyard")
    if not isinstance(gy, list):
        return 0
    cards = getattr(state, "cards", None) or {}
    count = 0
    for oid in gy:
        card = cards.get(str(oid))
        if _card_is_creature(host_or_query, card):
            count += 1
    return count


def _add_plus_one_counter(card: Any, amount: int = 1) -> int:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        setattr(card, "counters", counters)
    new_val = int(counters.get("+1/+1", 0)) + amount
    counters["+1/+1"] = new_val
    return new_val


def _transform_to_back_face(card: Any, back_face_name: str) -> bool:
    """Transform ``card`` to its back face if not already transformed."""
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, dict):
        annotations = {}
        card.annotations = annotations

    if getattr(card, "transformed", False) or annotations.get("transformed") is True:
        return False

    if hasattr(card, "transformed"):
        card.transformed = True
    if hasattr(card, "transform_count"):
        card.transform_count = int(getattr(card, "transform_count", 0) or 0) + 1
    if hasattr(card, "active_face_index"):
        card.active_face_index = 1
    if hasattr(card, "current_face_name"):
        card.current_face_name = back_face_name

    annotations["transformed"] = True
    annotations["active_face"] = back_face_name
    annotations["transform_count"] = int(annotations.get("transform_count", 0)) + 1
    return True


# ---------------------------------------------------------------------------
# Intent dataclasses
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CaseTheJointIntent:
    controller: str
    source_ref: str
    source_object_id: str = ""
    draw_count: int = CASE_THE_JOINT_DRAW_COUNT


@dataclass(frozen=True)
class DeathbonnetSproutUpkeepIntent:
    controller: str
    source_ref: str
    source_object_id: str = ""


@dataclass(frozen=True)
class DeathbonnetHulkUpkeepIntent:
    controller: str
    source_ref: str
    source_object_id: str = ""
    target_ref: str = ""


P2_B6_58_INTENT_TYPES: tuple[type, ...] = (
    CaseTheJointIntent,
    DeathbonnetSproutUpkeepIntent,
    DeathbonnetHulkUpkeepIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_case_the_joint_intent(
    sink: Any,
    intent: CaseTheJointIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    controller = intent.controller
    pstate = players.get(controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat: {controller!r}")

    drawn_refs: list[str] = []
    draw_fn = getattr(sink, "draw_card", None)
    for _ in range(intent.draw_count):
        top_oid = _top_library_object_id(state, controller)
        if top_oid is None:
            break
        card = _card_by_object_id(state, top_oid)
        if callable(draw_fn):
            draw_fn(controller)
        elif card is not None:
            _move_card_via_owner_or_direct(
                sink, card, "hand", owner_seat=controller
            )
        if card is not None:
            drawn_refs.append(str(getattr(card, "ref", "") or top_oid))

    looked_entries: list[dict[str, Any]] = []
    looked_seats: list[str] = []
    for seat in _seat_order(state, controller):
        target_player = players.get(seat)
        if target_player is None or not getattr(target_player, "in_game", True):
            continue
        looked_seats.append(seat)
        top_oid = _top_library_object_id(state, seat)
        if top_oid is None:
            looked_entries.append(
                {
                    "seat": seat,
                    "top_ref": None,
                    "card_name": None,
                    "empty_library": True,
                }
            )
            continue
        top_card = _card_by_object_id(state, top_oid)
        looked_entries.append(
            {
                "seat": seat,
                "top_ref": str(getattr(top_card, "ref", "") or top_oid),
                "card_name": str(getattr(top_card, "printed_name", "") or ""),
                "empty_library": False,
            }
        )

    private_record: dict[str, Any] = {
        "turn_sequence": _current_turn_sequence(state),
        "source_ref": intent.source_ref,
        "drawn_refs": list(drawn_refs),
        "drawn_count": len(drawn_refs),
        "looked_entries": looked_entries,
    }
    _ensure_stats_list(pstate, CASE_THE_JOINT_STATS_KEY).append(private_record)

    # Public event intentionally omits hidden top-card identities (CR 401.2 / 401.3).
    public_details: dict[str, Any] = {
        "controller": controller,
        "source_ref": intent.source_ref,
        "drawn_count": len(drawn_refs),
        "looked_seats": looked_seats,
        "looked_count": sum(1 for entry in looked_entries if not entry["empty_library"]),
    }
    _log_event(
        sink,
        controller,
        CASE_THE_JOINT_EVENT,
        f"{controller} resolved {CASE_THE_JOINT_NAME}: drew {len(drawn_refs)} and looked at {len(looked_seats)} libraries",
        public_details,
    )
    return {
        "controller": controller,
        "drawn_refs": tuple(drawn_refs),
        "drawn_count": len(drawn_refs),
        "looked_seats": tuple(looked_seats),
        "looked_entries": tuple(looked_entries),
    }


def execute_deathbonnet_sprout_upkeep_intent(
    sink: Any,
    intent: DeathbonnetSproutUpkeepIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    controller = intent.controller
    pstate = players.get(controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat: {controller!r}")

    milled_ref: str | None = None
    top_oid = _top_library_object_id(state, controller)
    if top_oid is not None:
        top_card = _card_by_object_id(state, top_oid)
        if top_card is not None:
            _move_card_via_owner_or_direct(
                sink, top_card, "graveyard", owner_seat=controller
            )
            milled_ref = str(getattr(top_card, "ref", "") or top_oid)

    creature_count = _count_creatures_in_graveyard(sink, controller)
    source_card = None
    if intent.source_object_id:
        source_card = _card_by_object_id(state, intent.source_object_id)
    if source_card is None and intent.source_ref:
        source_card = _card_by_ref(state, intent.source_ref)

    transformed = False
    if (
        creature_count >= DEATHBONNET_CREATURE_THRESHOLD
        and source_card is not None
        and str(getattr(source_card, "zone", "") or "") == "battlefield"
    ):
        transformed = _transform_to_back_face(source_card, DEATHBONNET_BACK_FACE)

    record: dict[str, Any] = {
        "turn_sequence": _current_turn_sequence(state),
        "source_ref": intent.source_ref,
        "milled_ref": milled_ref,
        "graveyard_creature_count": creature_count,
        "transformed": transformed,
    }
    _ensure_stats_list(pstate, DEATHBONNET_SPROUT_STATS_KEY).append(record)
    _log_event(
        sink,
        controller,
        DEATHBONNET_SPROUT_EVENT,
        f"{DEATHBONNET_FRONT_FACE} upkeep resolved (milled={milled_ref is not None}, creatures={creature_count}, transformed={transformed})",
        record,
    )
    return record


def execute_deathbonnet_hulk_upkeep_intent(
    sink: Any,
    intent: DeathbonnetHulkUpkeepIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    controller = intent.controller
    pstate = players.get(controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat: {controller!r}")

    exiled_ref: str | None = None
    exiled_was_creature = False
    counter_added = False
    new_counter_total: int | None = None

    if intent.target_ref:
        target_card = _card_by_ref(state, intent.target_ref)
        if target_card is not None and str(getattr(target_card, "zone", "") or "") == "graveyard":
            # Check creature status before exiling (CR 608.2h).
            exiled_was_creature = _card_is_creature(sink, target_card)
            _move_card_via_owner_or_direct(
                sink,
                target_card,
                "exile",
                exiling_controller=controller,
            )
            exiled_ref = str(getattr(target_card, "ref", "") or intent.target_ref)

            if exiled_was_creature:
                source_card = None
                if intent.source_object_id:
                    source_card = _card_by_object_id(state, intent.source_object_id)
                if source_card is None and intent.source_ref:
                    source_card = _card_by_ref(state, intent.source_ref)
                if (
                    source_card is not None
                    and str(getattr(source_card, "zone", "") or "") == "battlefield"
                ):
                    new_counter_total = _add_plus_one_counter(source_card, 1)
                    counter_added = True

    record: dict[str, Any] = {
        "turn_sequence": _current_turn_sequence(state),
        "source_ref": intent.source_ref,
        "exiled_ref": exiled_ref,
        "exiled_was_creature": exiled_was_creature,
        "counter_added": counter_added,
        "plus_one_counters": new_counter_total,
    }
    _ensure_stats_list(pstate, DEATHBONNET_HULK_STATS_KEY).append(record)
    _log_event(
        sink,
        controller,
        DEATHBONNET_HULK_EVENT,
        f"{DEATHBONNET_BACK_FACE} upkeep resolved (exiled={exiled_ref}, creature={exiled_was_creature}, counter={counter_added})",
        record,
    )
    return record


def execute_p2_b6_58_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, CaseTheJointIntent):
        return intent.controller, execute_case_the_joint_intent(sink, intent)
    if isinstance(intent, DeathbonnetSproutUpkeepIntent):
        return intent.controller, execute_deathbonnet_sprout_upkeep_intent(sink, intent)
    if isinstance(intent, DeathbonnetHulkUpkeepIntent):
        return intent.controller, execute_deathbonnet_hulk_upkeep_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b6_58 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_58_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_58_OPS:
        return None
    controller = str(getattr(item, "controller", "") or "")
    source_ref = str(getattr(item, "ref", "") or "")
    source_object_id = str(getattr(item, "source_object_id", "") or "")
    return {
        "op": op,
        "p2_b6_58_version": 1,
        "controller": controller,
        "source_ref": source_ref,
        "source_object_id": source_object_id,
    }


__all__ = [
    "CASE_THE_JOINT_CAPABILITY",
    "CASE_THE_JOINT_DRAW_COUNT",
    "CASE_THE_JOINT_EVENT",
    "CASE_THE_JOINT_HANDLER_ID",
    "CASE_THE_JOINT_NAME",
    "CASE_THE_JOINT_OP",
    "CASE_THE_JOINT_STATS_KEY",
    "CASE_THE_JOINT_TEMPLATE_ID",
    "CaseTheJointIntent",
    "DEATHBONNET_BACK_FACE",
    "DEATHBONNET_CREATURE_THRESHOLD",
    "DEATHBONNET_FRONT_FACE",
    "DEATHBONNET_HULK_CAPABILITY",
    "DEATHBONNET_HULK_EVENT",
    "DEATHBONNET_HULK_HANDLER_ID",
    "DEATHBONNET_HULK_OP",
    "DEATHBONNET_HULK_STATS_KEY",
    "DEATHBONNET_HULK_TEMPLATE_ID",
    "DEATHBONNET_NAME",
    "DEATHBONNET_SPROUT_CAPABILITY",
    "DEATHBONNET_SPROUT_EVENT",
    "DEATHBONNET_SPROUT_HANDLER_ID",
    "DEATHBONNET_SPROUT_OP",
    "DEATHBONNET_SPROUT_STATS_KEY",
    "DEATHBONNET_SPROUT_TEMPLATE_ID",
    "DeathbonnetHulkUpkeepIntent",
    "DeathbonnetSproutUpkeepIntent",
    "P2_B6_58_INTENT_TYPES",
    "P2_B6_58_OPS",
    "_graveyard_refs",
    "bind_p2_b6_58_effect",
    "execute_case_the_joint_intent",
    "execute_deathbonnet_hulk_upkeep_intent",
    "execute_deathbonnet_sprout_upkeep_intent",
    "execute_p2_b6_58_intent",
]
