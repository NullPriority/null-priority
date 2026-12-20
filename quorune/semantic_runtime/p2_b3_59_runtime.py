"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-119`` (``p2-b3-59``).

Cards covered:
1. Stitch in Time (``59b2a90e-542f-4fb0-b290-ac79dc2892a4``, GPT)
   - ``Flip a coin. If you win the flip, take an extra turn after this one.``

2. Collision of Realms (``40cbf2c0-041a-44df-a775-580012caab67``, NEC)
   - ``Each player shuffles all creatures they own into their library. Each
     player who shuffled a nontoken creature into their library this way
     reveals cards from the top of their library until they reveal a creature
     card, then puts that card onto the battlefield and the rest on the bottom
     of their library in a random order.``
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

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

def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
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
    db = getattr(host, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _is_creature_card(host: Any, card: Any) -> bool:
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _is_token_card(card: Any) -> bool:
    if bool(getattr(card, "is_token", False)):
        return True
    if getattr(card, "token_definition", None) is not None:
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and bool(ann.get("is_token", False)):
        return True
    return False


def _engine_seed(sink: Any) -> Any:
    state = getattr(sink, "state", None)
    config = getattr(state, "config", None)
    if config is not None and hasattr(config, "seed"):
        return config.seed
    return 0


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

def bind_p2_b3_59_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_59_OPS:
        return None
    if raw_effect.get("p2_b3_59_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_59_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    return bound
