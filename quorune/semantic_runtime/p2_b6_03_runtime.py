"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-243`` (``p2-b6-03``).

Cards covered:
1. Fire Prophecy (``b5e51171-2e36-4b09-b43d-e5d437a19305``)
   - ``Fire Prophecy deals 3 damage to target creature. You may put a card from
     your hand on the bottom of your library. If you do, draw a card.``

2. Necrotic Wound (``a30159ae-f6a6-4e29-bca2-769d3657d310``)
   - ``Undergrowth — Target creature gets -X/-X until end of turn, where X is
     the number of creature cards in your graveyard. If that creature would die
     this turn, exile it instead.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FIRE_PROPHECY_ORACLE_ID = "b5e51171-2e36-4b09-b43d-e5d437a19305"
FIRE_PROPHECY_NAME = "Fire Prophecy"
FIRE_PROPHECY_TEMPLATE_ID = "p2-b6-03-fire-prophecy-v1"
FIRE_PROPHECY_OP = "p2_b6_03_fire_prophecy"
FIRE_PROPHECY_RUMMAGE_OP = "p2_b6_03_fire_prophecy_rummage"
FIRE_PROPHECY_HANDLER_ID = "choice.p2_b6_03.fire_prophecy.v1"
FIRE_PROPHECY_RUMMAGE_HANDLER_ID = "choice.p2_b6_03.fire_prophecy_rummage.v1"
FIRE_PROPHECY_CAPABILITY = "spell.fire_prophecy.damage_creature_optional_bottom_draw"
FIRE_PROPHECY_DAMAGE_EVENT = "p2.b6_03.fire_prophecy.damage_dealt"
FIRE_PROPHECY_RUMMAGE_EVENT = "p2.b6_03.fire_prophecy.rummage_resolved"
FIRE_PROPHECY_OPTION_DECLINE = "decline"
FIRE_PROPHECY_DAMAGE_AMOUNT = 3

NECROTIC_WOUND_ORACLE_ID = "a30159ae-f6a6-4e29-bca2-769d3657d310"
NECROTIC_WOUND_NAME = "Necrotic Wound"
NECROTIC_WOUND_TEMPLATE_ID = "p2-b6-03-necrotic-wound-v1"
NECROTIC_WOUND_OP = "p2_b6_03_necrotic_wound"
NECROTIC_WOUND_HANDLER_ID = "choice.p2_b6_03.necrotic_wound.v1"
NECROTIC_WOUND_CAPABILITY = "spell.necrotic_wound.undergrowth_minus_x_exile_on_death"
NECROTIC_WOUND_EVENT = "p2.b6_03.necrotic_wound.resolved"
NECROTIC_WOUND_EXILE_EVENT = "p2.b6_03.necrotic_wound.exiled_instead_of_dying"
NECROTIC_WOUND_PUMP_ANNOTATION = "p2_b6_03_necrotic_wound_minus_x"
NECROTIC_WOUND_EXILE_ANNOTATION = "p2_b6_03_necrotic_wound_exile_on_death"
NECROTIC_WOUND_STATS_KEY = "p2_b6_03_necrotic_wound_riders"
NECROTIC_WOUND_EXILE_STATS_KEY = "p2_b6_03_necrotic_wound_exile_riders"

P2_B6_03_ORACLE_IDS: dict[str, str] = {
    FIRE_PROPHECY_NAME: FIRE_PROPHECY_ORACLE_ID,
    NECROTIC_WOUND_NAME: NECROTIC_WOUND_ORACLE_ID,
}

P2_B6_03_OPS: frozenset[str] = frozenset(
    {
        FIRE_PROPHECY_OP,
        FIRE_PROPHECY_RUMMAGE_OP,
        NECROTIC_WOUND_OP,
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


def _card_by_object_id_or_ref(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return _card_by_ref(host_or_query, ident)


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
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


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if ann is None:
        new_list: list[dict[str, Any]] = []
        setattr(state, "annotations", new_list)
        return new_list
    if isinstance(ann, dict):
        bucket = ann.setdefault("p2_b6_03_riders", [])
        if not isinstance(bucket, list):
            bucket = []
            ann["p2_b6_03_riders"] = bucket
        return bucket
    return []


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.setdefault(key, [])
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    return "creature" in _card_types(host_or_query, card)


# ---------------------------------------------------------------------------
# Public legality & query helpers
# ---------------------------------------------------------------------------

def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and _is_legal_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_hand_cards(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    hand_ids = list((getattr(pstate, "zones", None) or {}).get("hand", ()))
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in hand_ids:
        card = cards.get(oid)
        if card is not None and getattr(card, "zone", None) == "hand" and getattr(card, "ref", None):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def count_creature_cards_in_graveyard(host_or_query: Any, seat: str) -> int:
    """Return the number of creature cards in ``seat``'s graveyard (Undergrowth)."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return 0
    gy_ids = list((getattr(pstate, "zones", None) or {}).get("graveyard", ()))
    cards = getattr(state, "cards", None) or {}
    count = 0
    for oid in gy_ids:
        card = cards.get(oid)
        if card is None or getattr(card, "zone", None) != "graveyard":
            continue
        if "creature" in _card_types(host_or_query, card):
            count += 1
    return count


def should_exile_instead_of_dying_necrotic_wound(
    host_or_query: Any,
    card: Any,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if ``card`` currently carries an active Necrotic Wound
    death-replacement rider for this turn.
    """
    if card is None:
        return False
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    target_oid = str(getattr(card, "object_id", "") or "")
    target_ref = str(getattr(card, "ref", "") or "")

    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None) or {}
        riders = stats.get(NECROTIC_WOUND_EXILE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            if (target_oid and entry.get("target_object_id") == target_oid) or (
                target_ref and entry.get("target_ref") == target_ref
            ):
                if entry.get("exile_if_would_die"):
                    return True
    return False


def apply_necrotic_wound_death_replacement(
    sink: Any,
    card: Any,
    *,
    exiling_controller: str | None = None,
    turn_sequence: int | None = None,
) -> bool:
    """If ``card`` has an active Necrotic Wound rider, exile it instead of
    putting it into a graveyard and return True. Otherwise return False.
    """
    if not should_exile_instead_of_dying_necrotic_wound(sink, card, turn_sequence=turn_sequence):
        return False
    actor = str(exiling_controller or getattr(card, "controller", None) or getattr(card, "owner", "") or "")
    _move_card_to_exile(sink, card, exiling_controller=actor)
    _log_event(
        sink,
        actor,
        NECROTIC_WOUND_EXILE_EVENT,
        f"{NECROTIC_WOUND_NAME}: exiled {getattr(card, 'ref', '')} instead of dying",
        {
            "card_ref": str(getattr(card, "ref", "") or ""),
            "card_object_id": str(getattr(card, "object_id", "") or ""),
            "exiling_controller": actor,
            "exiled_instead": True,
        },
    )
    return True


# ---------------------------------------------------------------------------
# Zone movement helpers
# ---------------------------------------------------------------------------

def _move_card_to_library_bottom(sink: Any, card: Any, owner: str) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            oid,
            "library",
            controller=owner,
            position="bottom",
            reason=FIRE_PROPHECY_NAME,
        )
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("library", [])
        if oid in dest_zone:
            dest_zone.remove(oid)
        dest_zone.insert(0, oid)
    card.zone = "library"
    card.controller = owner
    card.tapped = False


def _draw_one_card(sink: Any, seat: str) -> str | None:
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        state = _resolve_state(sink)
        players = getattr(state, "players", {}) or {}
        pstate = players.get(seat)
        before_hand = list(pstate.zones.get("hand", ())) if pstate is not None else []
        draw_fn(seat, 1)
        after_hand = list(pstate.zones.get("hand", ())) if pstate is not None else []
        drawn = [oid for oid in after_hand if oid not in before_hand]
        return drawn[0] if drawn else None

    state = _resolve_state(sink)
    players = getattr(state, "players", {}) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    library = pstate.zones.setdefault("library", [])
    if not library:
        return None
    oid = library.pop()
    hand = pstate.zones.setdefault("hand", [])
    hand.append(oid)
    card = (getattr(state, "cards", None) or {}).get(oid)
    if card is not None:
        card.zone = "hand"
        card.controller = seat
    return oid


def _move_card_to_exile(sink: Any, card: Any, *, exiling_controller: str) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or exiling_controller)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            oid,
            "exile",
            controller=owner,
            exiling_controller=exiling_controller,
            reason=NECROTIC_WOUND_NAME,
        )
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("exile", [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = "exile"
    card.controller = owner
    card.tapped = False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FireProphecyDamageIntent:
    controller: str
    source_ref: str
    target_ref: str
    damage: int = FIRE_PROPHECY_DAMAGE_AMOUNT
    capability: str = FIRE_PROPHECY_CAPABILITY


@dataclass(frozen=True)
class FireProphecyRummageIntent:
    controller: str
    source_ref: str
    card_ref: str
    capability: str = FIRE_PROPHECY_CAPABILITY


@dataclass(frozen=True)
class NecroticWoundIntent:
    controller: str
    source_ref: str
    target_ref: str
    turn_sequence: int
    capability: str = NECROTIC_WOUND_CAPABILITY


P2_B6_03_INTENT_TYPES = (
    FireProphecyDamageIntent,
    FireProphecyRummageIntent,
    NecroticWoundIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_fire_prophecy_damage(
    sink: Any,
    intent: FireProphecyDamageIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "damage_dealt": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            FIRE_PROPHECY_DAMAGE_EVENT,
            f"{FIRE_PROPHECY_NAME}: fizzled (target {intent.target_ref} is not a creature on the battlefield)",
            details,
        )
        return actor, details

    amount = int(intent.damage)
    before = int(getattr(target, "marked_damage", 0) or 0)
    target.marked_damage = before + amount
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "damage_dealt": amount,
        "marked_damage": target.marked_damage,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        FIRE_PROPHECY_DAMAGE_EVENT,
        f"{FIRE_PROPHECY_NAME}: dealt {amount} damage to {target.ref}",
        details,
    )
    return actor, details


def _execute_fire_prophecy_rummage(
    sink: Any,
    intent: FireProphecyRummageIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    if not intent.card_ref:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "card_ref": "",
            "put_on_bottom": False,
            "drew": False,
            "declined": True,
        }
        _log_event(
            sink,
            actor,
            FIRE_PROPHECY_RUMMAGE_EVENT,
            f"{FIRE_PROPHECY_NAME}: declined to put a card on the bottom of library",
            details,
        )
        return actor, details

    card = _card_by_object_id_or_ref(sink, intent.card_ref)
    if (
        card is None
        or getattr(card, "zone", None) != "hand"
        or getattr(card, "controller", None) != actor
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "card_ref": intent.card_ref,
            "put_on_bottom": False,
            "drew": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            FIRE_PROPHECY_RUMMAGE_EVENT,
            f"{FIRE_PROPHECY_NAME}: card {intent.card_ref} is no longer in {actor}'s hand",
            details,
        )
        return actor, details

    owner = str(getattr(card, "owner", None) or actor)
    _move_card_to_library_bottom(sink, card, owner)
    drawn_oid = _draw_one_card(sink, actor)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "card_ref": str(card.ref),
        "card_object_id": str(getattr(card, "object_id", "") or ""),
        "put_on_bottom": True,
        "drew": drawn_oid is not None,
        "drawn_object_id": drawn_oid or "",
        "declined": False,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        FIRE_PROPHECY_RUMMAGE_EVENT,
        f"{FIRE_PROPHECY_NAME}: put {card.ref} on bottom of library and drew={drawn_oid is not None}",
        details,
    )
    return actor, details


def _execute_necrotic_wound(
    sink: Any,
    intent: NecroticWoundIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "x_value": 0,
            "pump_applied": False,
            "exile_replacement_registered": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            NECROTIC_WOUND_EVENT,
            f"{NECROTIC_WOUND_NAME}: fizzled (target {intent.target_ref} is not a creature on the battlefield)",
            details,
        )
        return actor, details

    x_value = count_creature_cards_in_graveyard(sink, actor)
    target_oid = str(getattr(target, "object_id", "") or "")
    target_ref = str(target.ref)

    pump_rider = {
        "kind": NECROTIC_WOUND_PUMP_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": target_oid,
        "target_ref": target_ref,
        "power_delta": -x_value,
        "toughness_delta": -x_value,
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    exile_rider = {
        "kind": NECROTIC_WOUND_EXILE_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": target_oid,
        "target_ref": target_ref,
        "exile_if_would_die": True,
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }

    players = getattr(state, "players", {}) or {}
    pstate = players.get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, NECROTIC_WOUND_STATS_KEY).append(dict(pump_rider))
        _ensure_stats_list(pstate, NECROTIC_WOUND_EXILE_STATS_KEY).append(dict(exile_rider))

    annotations = _ensure_annotations_list(state)
    annotations.append(dict(pump_rider))
    annotations.append(dict(exile_rider))

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": target_ref,
        "target_object_id": target_oid,
        "x_value": x_value,
        "power_delta": -x_value,
        "toughness_delta": -x_value,
        "pump_applied": True,
        "exile_replacement_registered": True,
        "turn_sequence": intent.turn_sequence,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        NECROTIC_WOUND_EVENT,
        f"{NECROTIC_WOUND_NAME}: {target_ref} gets -{x_value}/-{x_value} and is exiled if it would die this turn",
        details,
    )
    return actor, details


def execute_p2_b6_03_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, FireProphecyDamageIntent):
        return _execute_fire_prophecy_damage(sink, intent)
    if isinstance(intent, FireProphecyRummageIntent):
        return _execute_fire_prophecy_rummage(sink, intent)
    if isinstance(intent, NecroticWoundIntent):
        return _execute_necrotic_wound(sink, intent)
    raise TypeError(f"Unsupported p2_b6_03 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_03_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_03_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
