"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-298`` (``p2-b6-58``).

Cards covered:
1. Case the Joint (Instant)
   - ``Draw two cards, then look at the top card of each player's library.``

2. Deathbonnet Sprout // Deathbonnet Hulk (Creature — Fungus // Fungus Horror)
   - Front face (Deathbonnet Sprout):
     ``At the beginning of your upkeep, mill a card. Then if there are three or
     more creature cards in your graveyard, transform this creature.``
   - Back face (Deathbonnet Hulk):
     ``At the beginning of your upkeep, you may exile a card from a graveyard.
     If a creature card was exiled this way, put a +1/+1 counter on this
     creature.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import SemanticNodeError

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


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _card_by_object_id(host_or_query: Any, object_id: str) -> Any | None:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(object_id)


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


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
            tl = getattr(rec, "type_line", "") or ""
            from ..characteristic_evaluation import type_parts

            types, _subtypes, _supertypes = type_parts(tl)
            if "creature" in types:
                return True
            if types:
                return False
    tl_attr = getattr(card, "type_line", None)
    if isinstance(tl_attr, str) and tl_attr:
        from ..characteristic_evaluation import type_parts

        types, _subtypes, _supertypes = type_parts(tl_attr)
        return "creature" in types
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            from ..characteristic_evaluation import type_parts

            types, _subtypes, _supertypes = type_parts(ann_tl)
            return "creature" in types
        if annotations.get("is_creature") is True:
            return True
    return False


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
        card.counters = counters
    new_total = int(counters.get("+1/+1", 0)) + amount
    counters["+1/+1"] = new_total
    return new_total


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
