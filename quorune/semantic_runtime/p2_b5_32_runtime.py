"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-212`` (``p2-b5-32``).

Cards covered:
1. Robot Domination (``4f69d2f9-c16a-4752-9026-794a29d73af8``)
   - ``Whenever one or more creature cards are put into your graveyard from
     anywhere, you draw a card, lose 1 life, and put a plan counter on this
     enchantment.``
   - ``When the third plan counter is put on this enchantment, sacrifice it and
     create three 2/2 colorless Robot Villain artifact creature tokens.``

2. Strategic Intervention (``b8d019fa-3893-453e-a46d-aa53fc3f2f0e``)
   - ``Whenever a creature you control attacks alone, it gets +1/+1 until end
     of turn. Tap up to one target creature defending player controls.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ROBOT_DOMINATION_ORACLE_ID = "4f69d2f9-c16a-4752-9026-794a29d73af8"
ROBOT_DOMINATION_NAME = "Robot Domination"
ROBOT_DOMINATION_GRAVEYARD_CAPABILITY = (
    "trigger.graveyard.robot_domination_draw_lose_plan_counter"
)
ROBOT_DOMINATION_THIRD_PLAN_CAPABILITY = (
    "trigger.counter.robot_domination_third_plan_sacrifice_robots"
)
ROBOT_DOMINATION_GRAVEYARD_TEMPLATE_ID = "p2-b5-32-robot-domination-graveyard-v1"
ROBOT_DOMINATION_THIRD_PLAN_TEMPLATE_ID = "p2-b5-32-robot-domination-third-plan-v1"
ROBOT_DOMINATION_GRAVEYARD_OP = "p2_b5_32_robot_domination_graveyard"
ROBOT_DOMINATION_THIRD_PLAN_OP = "p2_b5_32_robot_domination_third_plan"
ROBOT_DOMINATION_GRAVEYARD_HANDLER_ID = "choice.p2_b5_32.robot_domination_graveyard.v1"
ROBOT_DOMINATION_THIRD_PLAN_HANDLER_ID = "choice.p2_b5_32.robot_domination_third_plan.v1"
ROBOT_DOMINATION_GRAVEYARD_EVENT = "p2.b5_32.robot_domination.graveyard_resolved"
ROBOT_DOMINATION_THIRD_PLAN_EVENT = "p2.b5_32.robot_domination.third_plan_resolved"
ROBOT_DOMINATION_STATS_KEY = "p2_b5_32_robot_domination_riders"
PLAN_COUNTER_KEY = "plan"
THIRD_PLAN_THRESHOLD = 3
ROBOT_TOKEN_COUNT = 3
ROBOT_TOKEN_ORACLE_ID = "token-robot-villain-2-2"
ROBOT_TOKEN_NAME = "Robot Villain"
ROBOT_TOKEN_TYPE_LINE = "Artifact Creature — Robot Villain"

STRATEGIC_INTERVENTION_ORACLE_ID = "b8d019fa-3893-453e-a46d-aa53fc3f2f0e"
STRATEGIC_INTERVENTION_NAME = "Strategic Intervention"
STRATEGIC_INTERVENTION_CAPABILITY = (
    "trigger.attacks_alone.strategic_intervention_pump_tap"
)
STRATEGIC_INTERVENTION_TEMPLATE_ID = "p2-b5-32-strategic-intervention-v1"
STRATEGIC_INTERVENTION_OP = "p2_b5_32_strategic_intervention"
STRATEGIC_INTERVENTION_HANDLER_ID = "choice.p2_b5_32.strategic_intervention.v1"
STRATEGIC_INTERVENTION_EVENT = "p2.b5_32.strategic_intervention.resolved"
STRATEGIC_INTERVENTION_STATS_KEY = "p2_b5_32_strategic_intervention_riders"
STRATEGIC_INTERVENTION_PUMP_ANNOTATION = "p2_b5_32_strategic_intervention_pump"

P2_B5_32_ORACLE_IDS: dict[str, str] = {
    ROBOT_DOMINATION_NAME: ROBOT_DOMINATION_ORACLE_ID,
    STRATEGIC_INTERVENTION_NAME: STRATEGIC_INTERVENTION_ORACLE_ID,
}

P2_B5_32_OPS: frozenset[str] = frozenset(
    {
        ROBOT_DOMINATION_GRAVEYARD_OP,
        ROBOT_DOMINATION_THIRD_PLAN_OP,
        STRATEGIC_INTERVENTION_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    for attr in ("turn_sequence", "turn_number"):
        val = getattr(state, attr, None)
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


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _resolve_card_db(host_or_query: Any) -> Any | None:
    for attr in ("card_db", "db"):
        db = getattr(host_or_query, attr, None)
        if db is not None:
            return db
    host = getattr(host_or_query, "host", None)
    if host is not None:
        for attr in ("card_db", "db"):
            db = getattr(host, attr, None)
            if db is not None:
                return db
    return None


def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    rec = getattr(card, "card_record", None) or getattr(card, "record", None)
    if rec is not None:
        return rec
    db = _resolve_card_db(host_or_query)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    if oracle_id and hasattr(db, "by_oracle_id"):
        try:
            found = db.by_oracle_id(oracle_id)
            if found is not None:
                return found
        except Exception:
            pass
    name = str(getattr(card, "printed_name", "") or "")
    if name and hasattr(db, "lookup"):
        try:
            found = db.lookup(name)
            if found is not None:
                return found
        except Exception:
            pass
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
        copied = annotations.get("copied_characteristics")
        if isinstance(copied, Mapping):
            ctl = copied.get("type_line")
            if isinstance(ctl, str) and ctl:
                return ctl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        return anns
    anns = []
    setattr(state, "annotations", anns)
    return anns


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    existing = stats.get(key)
    if isinstance(existing, list):
        return existing
    created: list[dict[str, Any]] = []
    stats[key] = created
    return created


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    counters = {}
    setattr(card, "counters", counters)
    return counters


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
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _remove_from_zone_list(zone_list: list[Any], card: Any) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    for idx in range(len(zone_list) - 1, -1, -1):
        entry = zone_list[idx]
        if entry == oid or (ref and entry == ref) or entry is card:
            zone_list.pop(idx)


def _move_card_zone_fallback(
    state: Any,
    card: Any,
    destination: str,
    *,
    owner_seat: str | None = None,
    controller: str | None = None,
) -> bool:
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_owner = _card_owner(card)
    old_ctrl = _card_controller(card)
    for seat_key in (old_owner, old_ctrl):
        pstate = players.get(seat_key)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict) and old_zone in zones and isinstance(zones[old_zone], list):
            _remove_from_zone_list(zones[old_zone], card)

    dst_seat = owner_seat or old_owner
    if destination == "battlefield" and controller:
        dst_seat = controller
    dst_pstate = players.get(dst_seat) or players.get(old_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.get(destination)
            if isinstance(dst_list, list):
                _remove_from_zone_list(dst_list, card)
                dst_list.append(oid)
    card.zone = destination
    if destination == "battlefield":
        card.controller = controller or old_owner
        card.tapped = False
    return True


def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
) -> bool:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        if destination == "battlefield":
            owner.move_card(oid, "battlefield", controller=controller or _card_owner(card))
        else:
            owner.move_card(oid, destination)
        return True
    except Exception:
        pass
    return _move_card_zone_fallback(
        state,
        card,
        destination,
        owner_seat=_card_owner(card),
        controller=controller,
    )


def _draw_one_card(sink: Any, seat: str) -> str | None:
    """Draw a single card from ``seat``'s library into their hand."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None
    lib = zones.get("library")
    if not isinstance(lib, list) or not lib:
        return None
    top_id = str(lib[0])
    card = _card_by_object_id_or_ref(state, top_id)
    if card is None:
        lib.pop(0)
        return top_id
    _move_card_to_zone(sink, card, "hand")
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or top_id)


def _create_robot_villain_token(sink: Any, controller: str, source_ref: str) -> Any:
    """Create a 2/2 colorless Robot Villain artifact creature token."""
    from ..model import CardInstance

    state = _resolve_state(sink)
    cards = getattr(state, "cards", None)
    if not isinstance(cards, dict):
        cards = {}
        setattr(state, "cards", cards)

    seq = len(cards) + 1
    while f"tok_robot_villain_{seq}" in cards:
        seq += 1
    token_oid = f"tok_robot_villain_{seq}"
    token_ref = f"robot_villain:{seq}"
    token = CardInstance(
        object_id=token_oid,
        ref=token_ref,
        oracle_id=ROBOT_TOKEN_ORACLE_ID,
        printed_name=ROBOT_TOKEN_NAME,
        marked_damage=0,
        annotations={
            "is_token": True,
            "is_creature": True,
            "is_artifact": True,
            "token_type": ROBOT_TOKEN_NAME,
            "type_line": ROBOT_TOKEN_TYPE_LINE,
            "power": "2",
            "toughness": "2",
            "colors": [],
            "created_by_ref": source_ref,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    token.tapped = False
    cards[token_oid] = token

    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.get("battlefield")
            if isinstance(bf, list):
                bf.append(token_oid)
    return token


def legal_defending_creatures(
    host_or_query: Any,
    controller: str,
    defending_player: str = "",
) -> tuple[str, ...]:
    """Return sorted refs of creatures controlled by ``defending_player`` (or any opponent)."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ctrl = _card_controller(card)
        if defending_player:
            if ctrl != defending_player:
                continue
        elif ctrl == controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RobotDominationGraveyardIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class RobotDominationThirdPlanIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class StrategicInterventionIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    attacker_ref: str | None
    defending_player: str
    target_ref: str | None
    turn_sequence: int


P2_B5_32_INTENT_TYPES = (
    RobotDominationGraveyardIntent,
    RobotDominationThirdPlanIntent,
    StrategicInterventionIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_32_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_32_OPS:
        return None
    if raw_effect.get("p2_b5_32_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_32_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller

    source_oid = str(
        bound.get("_source_object_id")
        or getattr(item, "source_object_id", "")
        or getattr(item, "card_object_id", "")
        or ""
    )
    source_ref = str(bound.get("_source_ref") or "")
    if source_oid and not source_ref:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    if source_ref:
        bound["_source_ref"] = source_ref
    if source_oid:
        bound["_source_object_id"] = source_oid

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping) and op == STRATEGIC_INTERVENTION_OP:
        for key in ("attacker_ref", "defending_player", "target_ref", "legal_target_refs"):
            if key not in bound and key in item_ctx and item_ctx[key] is not None:
                bound[key] = item_ctx[key]

    targets = getattr(item, "targets", None)
    if targets and op == STRATEGIC_INTERVENTION_OP:
        first_target = targets[0]
        if "target_ref" not in bound and isinstance(first_target, str):
            bound["target_ref"] = first_target

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_robot_domination_graveyard(
    sink: Any,
    intent: RobotDominationGraveyardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)

    drawn_ref = _draw_one_card(sink, actor)
    drew_card = drawn_ref is not None
    empty_library = drawn_ref is None

    life_before: int | None = None
    life_after: int | None = None
    if pstate is not None:
        life_before = int(getattr(pstate, "life", 0) or 0)
        life_after = life_before - 1
        pstate.life = life_after

    source = None
    if intent.source_object_id:
        source = _card_by_object_id_or_ref(state, intent.source_object_id)
    if source is None and intent.source_ref:
        source = _card_by_ref(state, intent.source_ref)

    plan_before: int | None = None
    plan_after: int | None = None
    third_plan_triggered = False

    if source is not None and _on_battlefield(source):
        src_counters = _ensure_counters_dict(source)
        plan_before = int(src_counters.get(PLAN_COUNTER_KEY, 0) or 0)
        plan_after = plan_before + 1
        src_counters[PLAN_COUNTER_KEY] = plan_after
        if plan_before < THIRD_PLAN_THRESHOLD <= plan_after:
            third_plan_triggered = True

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "drew_card": drew_card,
        "drawn_ref": drawn_ref,
        "empty_library": empty_library,
        "life_before": life_before,
        "life_after": life_after,
        "plan_counters_before": plan_before,
        "plan_counters_after": plan_after,
        "third_plan_triggered": third_plan_triggered,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        ROBOT_DOMINATION_GRAVEYARD_EVENT,
        (
            f"{ROBOT_DOMINATION_NAME}: drew={drew_card}, life {life_before} -> {life_after}, "
            f"plan counters {plan_before} -> {plan_after}"
        ),
        details,
    )
    return actor, details


def _execute_robot_domination_third_plan(
    sink: Any,
    intent: RobotDominationThirdPlanIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor

    source = None
    if intent.source_object_id:
        source = _card_by_object_id_or_ref(state, intent.source_object_id)
    if source is None and intent.source_ref:
        source = _card_by_ref(state, intent.source_ref)

    sacrificed = False
    if source is not None and _on_battlefield(source) and _card_controller(source) == actor:
        sacrificed = _move_card_to_zone(sink, source, "graveyard")

    # Oracle text says "sacrifice it and create three 2/2 colorless Robot Villain
    # artifact creature tokens" (no intervening "when you do" / "if you do").
    token_refs: list[str] = []
    token_oids: list[str] = []
    for _ in range(ROBOT_TOKEN_COUNT):
        tok = _create_robot_villain_token(sink, actor, intent.source_ref)
        token_oids.append(str(getattr(tok, "object_id", "") or ""))
        token_refs.append(str(getattr(tok, "ref", "") or ""))

    rider = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "actor": actor,
        "sacrificed": sacrificed,
        "tokens_created": len(token_oids),
        "token_refs": token_refs,
        "token_object_ids": token_oids,
        "turn_sequence": intent.turn_sequence,
    }
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, ROBOT_DOMINATION_STATS_KEY).append(rider)

    details: dict[str, Any] = dict(rider)
    _log_event(
        sink,
        actor,
        ROBOT_DOMINATION_THIRD_PLAN_EVENT,
        (
            f"{ROBOT_DOMINATION_NAME}: sacrificed={sacrificed}, "
            f"created {len(token_oids)} Robot Villain token(s)"
        ),
        details,
    )
    return actor, details


def _execute_strategic_intervention(
    sink: Any,
    intent: StrategicInterventionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor

    pumped = False
    attacker_ref = intent.attacker_ref
    if attacker_ref:
        attacker = _card_by_object_id_or_ref(state, attacker_ref)
        if attacker is not None and _on_battlefield(attacker) and _is_creature_card(sink, attacker):
            pump_rider = {
                "kind": STRATEGIC_INTERVENTION_PUMP_ANNOTATION,
                "source_ref": intent.source_ref,
                "controller": actor,
                "target_object_id": str(getattr(attacker, "object_id", "") or ""),
                "target_ref": str(getattr(attacker, "ref", "") or attacker_ref),
                "power_delta": 1,
                "toughness_delta": 1,
                "expires": "end_of_turn",
                "turn_sequence": intent.turn_sequence,
            }
            _ensure_annotations_list(state).append(pump_rider)
            pumped = True

    tapped = False
    tap_reason: str | None = None
    target_ref = intent.target_ref
    if target_ref:
        target = _card_by_object_id_or_ref(state, target_ref)
        if (
            target is None
            or not _on_battlefield(target)
            or not _is_creature_card(sink, target)
        ):
            tap_reason = "illegal_or_missing_target"
        elif intent.defending_player and _card_controller(target) != intent.defending_player:
            tap_reason = "not_controlled_by_defending_player"
        elif not intent.defending_player and _card_controller(target) == actor:
            tap_reason = "not_controlled_by_opponent"
        else:
            target.tapped = True
            tapped = True
    else:
        tap_reason = "no_target_chosen"

    rider = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "actor": actor,
        "attacker_ref": attacker_ref,
        "pumped": pumped,
        "power_delta": 1 if pumped else 0,
        "toughness_delta": 1 if pumped else 0,
        "defending_player": intent.defending_player,
        "target_ref": target_ref,
        "tapped": tapped,
        "turn_sequence": intent.turn_sequence,
    }
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, STRATEGIC_INTERVENTION_STATS_KEY).append(rider)

    details: dict[str, Any] = dict(rider)
    if tap_reason is not None:
        details["tap_reason"] = tap_reason

    _log_event(
        sink,
        actor,
        STRATEGIC_INTERVENTION_EVENT,
        (
            f"{STRATEGIC_INTERVENTION_NAME}: pumped={pumped} ({attacker_ref}), "
            f"tapped={tapped} ({target_ref})"
        ),
        details,
    )
    return actor, details


def execute_p2_b5_32_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RobotDominationGraveyardIntent):
        return _execute_robot_domination_graveyard(sink, intent)
    if isinstance(intent, RobotDominationThirdPlanIntent):
        return _execute_robot_domination_third_plan(sink, intent)
    if isinstance(intent, StrategicInterventionIntent):
        return _execute_strategic_intervention(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_32 intent: {type(intent).__name__}")
