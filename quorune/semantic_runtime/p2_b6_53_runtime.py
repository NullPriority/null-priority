"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-293`` (``p2-b6-53``).

Cards covered:
1. Spark of Creativity (Sorcery, ``{R}``)
   - ``Choose target creature. Exile the top card of your library. You may
     have Spark of Creativity deal damage to that creature equal to the exiled
     card's mana value. If you don't, you may play that card until end of
     turn.``

2. Tragic Lesson (Instant, ``{2}{U}``)
   - ``Draw two cards. Then discard a card unless you return a land you
     control to its owner's hand.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SPARK_NAME = "Spark of Creativity"
SPARK_TEMPLATE_ID = "p2-b6-53-spark-of-creativity-v1"
SPARK_OP = "p2_b6_53_spark_of_creativity"
SPARK_DECISION_OP = "p2_b6_53_spark_of_creativity_choice"
SPARK_HANDLER_ID = "choice.p2_b6_53.spark_of_creativity.v1"
SPARK_DECISION_HANDLER_ID = "choice.p2_b6_53.spark_of_creativity_choice.v1"
SPARK_CAPABILITY = "spell.spark_of_creativity.exile_top_damage_or_play"
SPARK_EXILE_EVENT = "p2.b6_53.spark_of_creativity.exiled"
SPARK_RESOLVE_EVENT = "p2.b6_53.spark_of_creativity.resolved"
SPARK_EXILE_STATS_KEY = "p2_b6_53_spark_of_creativity_exiles"
SPARK_RESOLVE_STATS_KEY = "p2_b6_53_spark_of_creativity_records"
SPARK_PLAY_PERMISSIONS_KEY = "p2_b6_53_spark_play_until_eot"
SPARK_MODE_DEAL_DAMAGE = "deal_damage"
SPARK_MODE_PLAY_UNTIL_EOT = "play_until_eot"

TRAGIC_NAME = "Tragic Lesson"
TRAGIC_TEMPLATE_ID = "p2-b6-53-tragic-lesson-v1"
TRAGIC_DRAW_OP = "p2_b6_53_tragic_lesson_draw"
TRAGIC_CHOOSE_OP = "p2_b6_53_tragic_lesson_choose"
TRAGIC_RETURN_LAND_OP = "p2_b6_53_tragic_lesson_return_land"
TRAGIC_DISCARD_OP = "p2_b6_53_tragic_lesson_discard"
TRAGIC_DRAW_HANDLER_ID = "choice.p2_b6_53.tragic_lesson_draw.v1"
TRAGIC_CHOOSE_HANDLER_ID = "choice.p2_b6_53.tragic_lesson_choose.v1"
TRAGIC_RETURN_LAND_HANDLER_ID = "choice.p2_b6_53.tragic_lesson_return_land.v1"
TRAGIC_DISCARD_HANDLER_ID = "choice.p2_b6_53.tragic_lesson_discard.v1"
TRAGIC_CAPABILITY = "spell.tragic_lesson.draw_two_bounce_land_or_discard"
TRAGIC_DRAW_EVENT = "p2.b6_53.tragic_lesson.drew"
TRAGIC_RETURN_LAND_EVENT = "p2.b6_53.tragic_lesson.returned_land"
TRAGIC_DISCARD_EVENT = "p2.b6_53.tragic_lesson.discarded"
TRAGIC_STATS_KEY = "p2_b6_53_tragic_lesson_records"
TRAGIC_ACTION_RETURN_LAND = "return_land"
TRAGIC_ACTION_DISCARD = "discard"

P2_B6_53_OPS: frozenset[str] = frozenset(
    {
        SPARK_OP,
        SPARK_DECISION_OP,
        TRAGIC_DRAW_OP,
        TRAGIC_CHOOSE_OP,
        TRAGIC_RETURN_LAND_OP,
        TRAGIC_DISCARD_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id and hasattr(card_db, "by_oracle_id"):
        try:
            rec = card_db.by_oracle_id(oracle_id)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and "creature" in _card_types(host_or_query, card)
    )


def _is_battlefield_land(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and "land" in _card_types(host_or_query, card)
    )


def _card_mana_value(host_or_query: Any, card: Any) -> int:
    raw = getattr(card, "mana_value", None)
    if raw is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            raw = ann.get("mana_value")
    if raw is None:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, "mana_value", None)
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return max(0, int(raw))
    if isinstance(raw, str):
        try:
            return max(0, int(float(raw.strip())))
        except ValueError:
            return 0
    return 0


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, list):
        entry = []
        stats[key] = entry
    return entry


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if not isinstance(events, list):
        return
    from ..model import Event

    next_id = len(events) + 1
    events.append(
        Event(
            event_id=next_id,
            revision=int(getattr(state, "revision", 0) or 0),
            turn_sequence=_current_turn_sequence(state),
            active_player=str(getattr(state, "active_player", actor) or actor),
            phase=str(getattr(state, "phase", "main1") or "main1"),
            step=str(getattr(state, "step", "main1") or "main1"),
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
    )


def _move_card_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str,
    exiling_controller: str | None = None,
) -> None:
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or controller)
    if callable(getattr(sink, "move_card", None)) and callable(
        getattr(sink, "active_seats", None)
    ):
        from ..zone_transitions import ZoneTransitionOwner

        kwargs: dict[str, Any] = {"controller": controller}
        if destination == "exile" and exiling_controller is not None:
            kwargs["exiling_controller"] = exiling_controller
        ZoneTransitionOwner(sink).move_card(oid, destination, **kwargs)
        return
    state = _resolve_state(sink)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", "") or owner)
    players = getattr(state, "players", None) or {}
    for pseat in dict.fromkeys((old_controller, owner, controller)):
        ps = players.get(pseat)
        if ps is not None and old_zone in ps.zones:
            while oid in ps.zones[old_zone]:
                ps.zones[old_zone].remove(oid)
    card.zone = destination
    card.controller = controller
    if destination != "battlefield":
        card.tapped = False
    dest_ps = players.get(controller)
    if dest_ps is not None:
        dest_zone = dest_ps.zones.setdefault(destination, [])
        if oid not in dest_zone:
            dest_zone.append(oid)


def _draw_cards(sink: Any, seat: str, count: int) -> list[str]:
    if count <= 0:
        return []
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return []
    if callable(getattr(sink, "draw_cards", None)):
        try:
            before = list(pstate.zones.get("hand", []))
            sink.draw_cards(seat, count)
            after = list(pstate.zones.get("hand", []))
            return [str(oid) for oid in after if oid not in before]
        except Exception:
            pass
    drawn: list[str] = []
    library = pstate.zones.get("library")
    if not isinstance(library, list):
        return drawn
    hand = pstate.zones.setdefault("hand", [])
    cards = getattr(state, "cards", None) or {}
    for _ in range(count):
        if not library:
            break
        oid = library.pop(0)
        hand.append(oid)
        card = cards.get(oid)
        if card is not None:
            card.zone = "hand"
            card.controller = seat
        drawn.append(str(oid))
    return drawn


# ---------------------------------------------------------------------------
# Public legality & lookup helpers
# ---------------------------------------------------------------------------

def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_controlled_lands(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_battlefield_land(host_or_query, card)
        and str(getattr(card, "controller", "") or "") == controller
    ]
    return tuple(sorted(set(refs)))


def legal_hand_cards(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    hand = pstate.zones.get("hand") or []
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in hand:
        card = cards.get(oid)
        if card is not None and getattr(card, "ref", None):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def latest_spark_exile_record(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    target_ref: str,
) -> Mapping[str, Any] | None:
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None) or {}
    entries = stats.get(SPARK_EXILE_STATS_KEY)
    if not isinstance(entries, list):
        return None
    for entry in reversed(entries):
        if (
            isinstance(entry, Mapping)
            and entry.get("source_ref") == source_ref
            and entry.get("target_ref") == target_ref
        ):
            return entry
    return None


def spark_play_permissions_for(host_or_query: Any, controller: str) -> tuple[Mapping[str, Any], ...]:
    """Return active end-of-turn play permissions granted by Spark of Creativity."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    cur_turn = _current_turn_sequence(state)
    stats = getattr(pstate, "stats", None) or {}
    entries = stats.get(SPARK_PLAY_PERMISSIONS_KEY)
    if not isinstance(entries, list):
        return ()
    return tuple(
        entry
        for entry in entries
        if isinstance(entry, Mapping)
        and entry.get("expires") == "end_of_turn"
        and entry.get("turn_sequence") == cur_turn
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SparkOfCreativityExileIntent:
    controller: str
    source_ref: str
    target_ref: str
    capability: str = SPARK_CAPABILITY


@dataclass(frozen=True)
class SparkOfCreativityResolveIntent:
    controller: str
    source_ref: str
    target_ref: str
    exiled_ref: str
    mana_value: int
    mode: str
    turn_sequence: int
    capability: str = SPARK_CAPABILITY


@dataclass(frozen=True)
class TragicLessonDrawIntent:
    controller: str
    source_ref: str
    count: int = 2
    capability: str = TRAGIC_CAPABILITY


@dataclass(frozen=True)
class TragicLessonReturnLandIntent:
    controller: str
    source_ref: str
    land_ref: str
    capability: str = TRAGIC_CAPABILITY


@dataclass(frozen=True)
class TragicLessonDiscardIntent:
    controller: str
    source_ref: str
    card_ref: str
    capability: str = TRAGIC_CAPABILITY


P2_B6_53_INTENT_TYPES = (
    SparkOfCreativityExileIntent,
    SparkOfCreativityResolveIntent,
    TragicLessonDrawIntent,
    TragicLessonReturnLandIntent,
    TragicLessonDiscardIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_spark_exile(
    sink: Any,
    intent: SparkOfCreativityExileIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    turn_seq = _current_turn_sequence(state)
    target = _card_by_ref(sink, intent.target_ref)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "exiled_object_id": None,
        "exiled_ref": "",
        "exiled_name": "",
        "mana_value": 0,
        "fizzled": False,
        "library_empty": False,
        "turn_sequence": turn_seq,
    }
    if not _is_battlefield_creature(sink, target):
        details["fizzled"] = True
    else:
        pstate = (getattr(state, "players", None) or {}).get(actor)
        library = pstate.zones.get("library") if pstate is not None else None
        if not isinstance(library, list) or not library:
            details["library_empty"] = True
        else:
            top_oid = library[0]
            top_card = (getattr(state, "cards", None) or {}).get(top_oid)
            if top_card is None:
                details["library_empty"] = True
            else:
                owner = str(getattr(top_card, "owner", None) or actor)
                _move_card_zone(
                    sink,
                    top_card,
                    "exile",
                    controller=owner,
                    exiling_controller=actor,
                )
                details["exiled_object_id"] = str(getattr(top_card, "object_id", ""))
                details["exiled_ref"] = str(getattr(top_card, "ref", "") or "")
                details["exiled_name"] = str(getattr(top_card, "printed_name", "") or "")
                details["mana_value"] = _card_mana_value(sink, top_card)

    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, SPARK_EXILE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        SPARK_EXILE_EVENT,
        f"{SPARK_NAME}: exiled={details['exiled_ref'] or 'none'} mv={details['mana_value']} fizzled={details['fizzled']}",
        details,
    )
    return actor, details


def _execute_spark_resolve(
    sink: Any,
    intent: SparkOfCreativityResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    turn_seq = intent.turn_sequence
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "exiled_ref": intent.exiled_ref,
        "mana_value": max(0, int(intent.mana_value)),
        "mode": intent.mode,
        "damage_dealt": 0,
        "play_permission_granted": False,
        "turn_sequence": turn_seq,
    }
    if intent.mode == SPARK_MODE_DEAL_DAMAGE:
        target = _card_by_ref(sink, intent.target_ref)
        damage = max(0, int(intent.mana_value))
        if _is_battlefield_creature(sink, target) and damage > 0:
            target.marked_damage = int(getattr(target, "marked_damage", 0) or 0) + damage
            details["damage_dealt"] = damage
    elif intent.mode == SPARK_MODE_PLAY_UNTIL_EOT:
        exiled_card = _card_by_ref(sink, intent.exiled_ref)
        exiled_oid = str(getattr(exiled_card, "object_id", "")) if exiled_card is not None else ""
        if exiled_card is not None and getattr(exiled_card, "zone", None) == "exile":
            permission = {
                "kind": SPARK_PLAY_PERMISSIONS_KEY,
                "source_ref": intent.source_ref,
                "controller": actor,
                "object_id": exiled_oid,
                "ref": intent.exiled_ref,
                "expires": "end_of_turn",
                "turn_sequence": turn_seq,
            }
            pstate = (getattr(state, "players", None) or {}).get(actor)
            if pstate is not None:
                _ensure_stats_list(pstate, SPARK_PLAY_PERMISSIONS_KEY).append(permission)
            ann = getattr(exiled_card, "annotations", None)
            if not isinstance(ann, dict):
                ann = dict(ann) if isinstance(ann, Mapping) else {}
                exiled_card.annotations = ann
            ann["playable_until_eot"] = True
            ann["playable_until_eot_turn_sequence"] = turn_seq
            playable_by = ann.get("playable_by")
            if not isinstance(playable_by, list):
                playable_by = []
                ann["playable_by"] = playable_by
            if actor not in playable_by:
                playable_by.append(actor)
            details["play_permission_granted"] = True

    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, SPARK_RESOLVE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        SPARK_RESOLVE_EVENT,
        f"{SPARK_NAME}: mode={intent.mode} damage={details['damage_dealt']} play_eot={details['play_permission_granted']}",
        details,
    )
    return actor, details


def _execute_tragic_draw(
    sink: Any,
    intent: TragicLessonDrawIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    drawn_oids = _draw_cards(sink, actor, max(0, int(intent.count)))
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "requested_count": max(0, int(intent.count)),
        "drawn_count": len(drawn_oids),
        "drawn_object_ids": drawn_oids,
    }
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, TRAGIC_STATS_KEY).append(
            {"step": "draw", **details}
        )
    _log_event(
        sink,
        actor,
        TRAGIC_DRAW_EVENT,
        f"{TRAGIC_NAME}: drew {len(drawn_oids)} card(s)",
        details,
    )
    return actor, details


def _execute_tragic_return_land(
    sink: Any,
    intent: TragicLessonReturnLandIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    land = _card_by_ref(sink, intent.land_ref)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "land_ref": intent.land_ref,
        "owner": None,
        "returned": False,
    }
    if (
        land is not None
        and _is_battlefield_land(sink, land)
        and str(getattr(land, "controller", "") or "") == actor
    ):
        owner = str(getattr(land, "owner", None) or actor)
        _move_card_zone(sink, land, "hand", controller=owner)
        details["owner"] = owner
        details["returned"] = True

    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, TRAGIC_STATS_KEY).append(
            {"step": "return_land", **details}
        )
    _log_event(
        sink,
        actor,
        TRAGIC_RETURN_LAND_EVENT,
        f"{TRAGIC_NAME}: returned_land={details['returned']} ({intent.land_ref})",
        details,
    )
    return actor, details


def _execute_tragic_discard(
    sink: Any,
    intent: TragicLessonDiscardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    card = _card_by_ref(sink, intent.card_ref)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "card_ref": intent.card_ref,
        "owner": None,
        "discarded": False,
    }
    if (
        card is not None
        and getattr(card, "zone", None) == "hand"
        and str(getattr(card, "controller", "") or getattr(card, "owner", "") or "") == actor
    ):
        owner = str(getattr(card, "owner", None) or actor)
        _move_card_zone(sink, card, "graveyard", controller=owner)
        details["owner"] = owner
        details["discarded"] = True

    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, TRAGIC_STATS_KEY).append(
            {"step": "discard", **details}
        )
    _log_event(
        sink,
        actor,
        TRAGIC_DISCARD_EVENT,
        f"{TRAGIC_NAME}: discarded={details['discarded']} ({intent.card_ref})",
        details,
    )
    return actor, details


def execute_p2_b6_53_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SparkOfCreativityExileIntent):
        return _execute_spark_exile(sink, intent)
    if isinstance(intent, SparkOfCreativityResolveIntent):
        return _execute_spark_resolve(sink, intent)
    if isinstance(intent, TragicLessonDrawIntent):
        return _execute_tragic_draw(sink, intent)
    if isinstance(intent, TragicLessonReturnLandIntent):
        return _execute_tragic_return_land(sink, intent)
    if isinstance(intent, TragicLessonDiscardIntent):
        return _execute_tragic_discard(sink, intent)
    raise TypeError(f"Unsupported p2_b6_53 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_53_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_53_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
