"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-164`` (``p2-b4-44``).

Cards covered:
1. Awaken the Sky Tyrant (``0607b289-74a6-4f3a-b15c-a639244873b6``)
   - ``When a source an opponent controls deals damage to you, sacrifice this
     enchantment. If you do, create a 5/5 red Dragon creature token with
     flying.``

2. Biomantic Mastery (``c302d64b-8026-401a-a8dd-52cf01160046``)
   - ``Draw a card for each creature target player controls, then draw a card
     for each creature another target player controls.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..model import CardInstance
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

AWAKEN_SKY_TYRANT_ORACLE_ID = "0607b289-74a6-4f3a-b15c-a639244873b6"
AWAKEN_SKY_TYRANT_NAME = "Awaken the Sky Tyrant"
AWAKEN_SKY_TYRANT_CAPABILITY = (
    "trigger.damage_to_you.sacrifice_for_dragon_token"
)
AWAKEN_SKY_TYRANT_TEMPLATE_ID = "p2-b4-44-awaken-sky-tyrant-v1"
AWAKEN_SKY_TYRANT_OP = "p2_b4_44_awaken_sky_tyrant"
AWAKEN_SKY_TYRANT_HANDLER_ID = "choice.p2_b4_44.awaken_sky_tyrant.v1"
AWAKEN_SKY_TYRANT_EVENT = "p2.b4_44.awaken_sky_tyrant.resolved"
AWAKEN_SKY_TYRANT_NO_SAC_EVENT = "p2.b4_44.awaken_sky_tyrant.no_sacrifice"
AWAKEN_SKY_TYRANT_STATS_KEY = "p2_b4_44_awaken_sky_tyrant_records"
AWAKEN_SKY_TYRANT_TOKEN_ANNOTATION = "p2_b4_44_dragon_token"

BIOMANTIC_MASTERY_ORACLE_ID = "c302d64b-8026-401a-a8dd-52cf01160046"
BIOMANTIC_MASTERY_NAME = "Biomantic Mastery"
BIOMANTIC_MASTERY_CAPABILITY = (
    "spell.draw_for_two_distinct_target_players_creatures"
)
BIOMANTIC_MASTERY_TEMPLATE_ID = "p2-b4-44-biomantic-mastery-v1"
BIOMANTIC_MASTERY_OP = "p2_b4_44_biomantic_mastery"
BIOMANTIC_MASTERY_HANDLER_ID = "choice.p2_b4_44.biomantic_mastery.v1"
BIOMANTIC_MASTERY_EVENT = "p2.b4_44.biomantic_mastery.resolved"
BIOMANTIC_MASTERY_FIZZLE_EVENT = "p2.b4_44.biomantic_mastery.fizzled"
BIOMANTIC_MASTERY_STATS_KEY = "p2_b4_44_biomantic_mastery_records"

P2_B4_44_ORACLE_IDS: dict[str, str] = {
    AWAKEN_SKY_TYRANT_NAME: AWAKEN_SKY_TYRANT_ORACLE_ID,
    BIOMANTIC_MASTERY_NAME: BIOMANTIC_MASTERY_ORACLE_ID,
}

P2_B4_44_OPS: frozenset[str] = frozenset(
    {
        AWAKEN_SKY_TYRANT_OP,
        BIOMANTIC_MASTERY_OP,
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


def _is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if not _on_battlefield(card):
        return False
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        if "creature" in types:
            return True
    return False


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


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        return anns
    anns = []
    setattr(state, "annotations", anns)
    return anns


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
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=_current_turn_sequence(state),
            )
        )


def _next_token_object_id(state: Any, prefix: str = "sky_tyrant_dragon") -> str:
    cards = getattr(state, "cards", None) or {}
    seq = len(cards) + 1
    while f"{prefix}_{seq}" in cards:
        seq += 1
    return f"{prefix}_{seq}"


def _sacrifice_card_safe(sink: Any, card: Any, *, controller: str) -> bool:
    """Move ``card`` from battlefield to owner's graveyard using ZoneTransitionOwner."""
    if not _on_battlefield(card):
        return False
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "graveyard", controller=controller)
        return not _on_battlefield(card)
    except Exception:
        pass
    card_owner = _card_owner(card)
    players = getattr(state, "players", None) or {}
    ctrl_state = players.get(controller)
    if ctrl_state is not None:
        zones = getattr(ctrl_state, "zones", None)
        if isinstance(zones, dict):
            bf = zones.get("battlefield")
            if isinstance(bf, list):
                bf[:] = [
                    x
                    for x in bf
                    if x != object_id and x != getattr(card, "ref", None)
                ]
    owner_state = players.get(card_owner)
    if owner_state is not None:
        zones = getattr(owner_state, "zones", None)
        if isinstance(zones, dict):
            bf = zones.get("battlefield")
            if isinstance(bf, list):
                bf[:] = [
                    x
                    for x in bf
                    if x != object_id and x != getattr(card, "ref", None)
                ]
            gy = zones.get("graveyard")
            if isinstance(gy, list) and object_id not in gy:
                gy.append(object_id)
    card.zone = "graveyard"
    card.tapped = False
    return True


def _draw_one_card(sink: Any, seat: str) -> str | None:
    """Draw a single card for ``seat``, returning its object_id or None if library is empty."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, dict):
            stats["empty_library_draw_attempted"] = True
        return None

    top_id = library.pop(0)
    card = (getattr(state, "cards", None) or {}).get(top_id)
    if card is not None:
        try:
            from ..zone_transitions import ZoneTransitionOwner

            owner = ZoneTransitionOwner(sink)
            # Put card back briefly so ZoneTransitionOwner handles removal cleanly.
            library.insert(0, top_id)
            owner.move_card(top_id, "hand", controller=seat)
            return str(top_id)
        except Exception:
            if top_id in library:
                library.remove(top_id)
            card.zone = "hand"
            card.controller = seat
    hand = zones.get("hand")
    if isinstance(hand, list) and top_id not in hand:
        hand.append(top_id)
    return str(top_id)


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def should_trigger_awaken_sky_tyrant(
    host_or_query: Any,
    *,
    enchantment_ref_or_id: str,
    damage_source_controller: str,
    damaged_player: str,
    amount: int = 1,
) -> bool:
    """Return True if damage dealt satisfies Awaken the Sky Tyrant's trigger condition."""
    if amount <= 0:
        return False
    card = _card_by_object_id_or_ref(host_or_query, enchantment_ref_or_id)
    if card is None or not _on_battlefield(card):
        return False
    controller = _card_controller(card)
    if not controller or damaged_player != controller:
        return False
    if not damage_source_controller or damage_source_controller == controller:
        return False
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    if damage_source_controller in players:
        src_pstate = players[damage_source_controller]
        if not getattr(src_pstate, "in_game", True):
            return False
    return True


def legal_biomantic_mastery_players(
    host_or_query: Any,
    *,
    active_seat: str | None = None,
) -> tuple[str, ...]:
    """Return legal target players (``in_game``) in APNAP order."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or players.keys())
    if not turn_order:
        return ()
    anchor = active_seat if active_seat in turn_order else turn_order[0]
    ordered = apnap_order(turn_order, anchor)
    return tuple(
        seat
        for seat in ordered
        if seat in players and bool(getattr(players[seat], "in_game", True))
    )


def count_creatures_controlled_by(host_or_query: Any, seat: str) -> int:
    """Count creatures currently on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return sum(
        1
        for card in cards.values()
        if _is_creature_on_battlefield(host_or_query, card)
        and _card_controller(card) == seat
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AwakenSkyTyrantIntent:
    actor: str
    source_ref: str
    source_object_id: str
    damage_source_ref: str | None
    damage_source_controller: str | None
    damage_amount: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class BiomanticMasteryIntent:
    actor: str
    source_ref: str
    first_target_player: str | None
    second_target_player: str | None
    turn_sequence: int


P2_B4_44_INTENT_TYPES = (
    AwakenSkyTyrantIntent,
    BiomanticMasteryIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_44_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_44_OPS:
        return None
    if raw_effect.get("p2_b4_44_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_44_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    source_oid = str(
        bound.get("_source_object_id")
        or getattr(item, "source_object_id", "")
        or getattr(item, "card_object_id", "")
        or ""
    )
    if source_oid and not source_ref:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    elif source_ref and not source_oid:
        card = _card_by_ref(host, source_ref)
        if card is not None:
            source_oid = str(getattr(card, "object_id", "") or "")
    bound["_source_ref"] = source_ref
    if source_oid:
        bound["_source_object_id"] = source_oid

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == AWAKEN_SKY_TYRANT_OP:
            for key in (
                "damage_source_ref",
                "damage_source_controller",
                "damage_amount",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == BIOMANTIC_MASTERY_OP:
            for key in ("first_target_player", "second_target_player"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_awaken_sky_tyrant(
    sink: Any,
    intent: AwakenSkyTyrantIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    card = _card_by_object_id_or_ref(
        sink, intent.source_object_id or intent.source_ref
    )
    controller = intent.actor

    # CR 400.7: must still be the exact same object on the battlefield.
    if (
        card is None
        or not _on_battlefield(card)
        or (
            intent.source_object_id
            and str(getattr(card, "object_id", "") or "") != intent.source_object_id
        )
    ):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": intent.source_object_id,
            "sacrificed": False,
            "token_created": False,
            "reason": "source_not_on_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            controller,
            AWAKEN_SKY_TYRANT_NO_SAC_EVENT,
            f"{AWAKEN_SKY_TYRANT_NAME}: not on battlefield at resolution; no Dragon token created",
            details,
        )
        return controller, details

    controller = _card_controller(card) or intent.actor
    card_oid = str(getattr(card, "object_id", "") or "")
    card_ref = str(getattr(card, "ref", "") or "")

    sacrificed = _sacrifice_card_safe(sink, card, controller=controller)
    if not sacrificed:
        details = {
            "source_ref": card_ref,
            "source_object_id": card_oid,
            "sacrificed": False,
            "token_created": False,
            "reason": "sacrifice_failed",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            controller,
            AWAKEN_SKY_TYRANT_NO_SAC_EVENT,
            f"{AWAKEN_SKY_TYRANT_NAME}: could not be sacrificed; no Dragon token created",
            details,
        )
        return controller, details

    # "If you do, create a 5/5 red Dragon creature token with flying."
    token_oid = _next_token_object_id(state)
    token_ref = f"token:{token_oid}"
    token = CardInstance(
        object_id=token_oid,
        ref=token_ref,
        oracle_id=AWAKEN_SKY_TYRANT_ORACLE_ID,
        printed_name="Dragon",
        marked_damage=0,
        annotations={
            "is_token": True,
            "is_creature": True,
            "kind": AWAKEN_SKY_TYRANT_TOKEN_ANNOTATION,
            "type_line": "Token Creature — Dragon",
            "power": 5,
            "toughness": 5,
            "colors": ["R"],
            "keywords": ["flying"],
            "created_by_source_ref": card_ref,
            "created_by_source_object_id": card_oid,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    token.is_token = True
    cards = getattr(state, "cards", None)
    if isinstance(cards, dict):
        cards[token_oid] = token
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller) or players.get(intent.actor)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.get("battlefield")
            if isinstance(bf, list) and token_oid not in bf:
                bf.append(token_oid)

    record = {
        "source_ref": card_ref,
        "source_object_id": card_oid,
        "controller": controller,
        "damage_source_ref": intent.damage_source_ref,
        "damage_source_controller": intent.damage_source_controller,
        "damage_amount": int(intent.damage_amount),
        "sacrificed": True,
        "token_created": True,
        "token_object_id": token_oid,
        "token_ref": token_ref,
        "token_name": "Dragon",
        "token_power": 5,
        "token_toughness": 5,
        "token_colors": ["R"],
        "token_keywords": ["flying"],
        "turn_sequence": intent.turn_sequence,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, AWAKEN_SKY_TYRANT_STATS_KEY).append(record)
    _ensure_annotations_list(state).append(
        {"kind": AWAKEN_SKY_TYRANT_TOKEN_ANNOTATION, **record}
    )

    _log_event(
        sink,
        controller,
        AWAKEN_SKY_TYRANT_EVENT,
        f"{AWAKEN_SKY_TYRANT_NAME}: sacrificed to create a 5/5 red Dragon token with flying",
        record,
    )
    return controller, record


def _execute_biomantic_mastery(
    sink: Any,
    intent: BiomanticMasteryIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    controller = intent.actor

    first = intent.first_target_player
    second = intent.second_target_player

    first_legal = (
        first is not None
        and first in players
        and bool(getattr(players[first], "in_game", True))
    )
    second_legal = (
        second is not None
        and second != first
        and second in players
        and bool(getattr(players[second], "in_game", True))
    )

    if not first_legal and not second_legal:
        details = {
            "source_ref": intent.source_ref,
            "controller": controller,
            "first_target_player": first,
            "second_target_player": second,
            "first_creature_count": 0,
            "second_creature_count": 0,
            "first_drawn_count": 0,
            "second_drawn_count": 0,
            "total_drawn": 0,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            controller,
            BIOMANTIC_MASTERY_FIZZLE_EVENT,
            f"{BIOMANTIC_MASTERY_NAME}: no legal target players at resolution",
            details,
        )
        return controller, details

    first_count = 0
    first_drawn: list[str] = []
    if first_legal and first is not None:
        first_count = count_creatures_controlled_by(sink, first)
        for _ in range(first_count):
            drawn_id = _draw_one_card(sink, controller)
            if drawn_id is None:
                break
            first_drawn.append(drawn_id)

    second_count = 0
    second_drawn: list[str] = []
    if second_legal and second is not None:
        second_count = count_creatures_controlled_by(sink, second)
        for _ in range(second_count):
            drawn_id = _draw_one_card(sink, controller)
            if drawn_id is None:
                break
            second_drawn.append(drawn_id)

    record = {
        "source_ref": intent.source_ref,
        "controller": controller,
        "first_target_player": first,
        "second_target_player": second,
        "first_legal": first_legal,
        "second_legal": second_legal,
        "first_creature_count": first_count,
        "second_creature_count": second_count,
        "first_drawn_count": len(first_drawn),
        "second_drawn_count": len(second_drawn),
        "first_drawn_ids": first_drawn,
        "second_drawn_ids": second_drawn,
        "total_drawn": len(first_drawn) + len(second_drawn),
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    pstate = players.get(controller)
    if pstate is not None:
        _ensure_stats_list(pstate, BIOMANTIC_MASTERY_STATS_KEY).append(record)

    _log_event(
        sink,
        controller,
        BIOMANTIC_MASTERY_EVENT,
        f"{BIOMANTIC_MASTERY_NAME}: drew {record['total_drawn']} card(s) ({len(first_drawn)} + {len(second_drawn)})",
        record,
    )
    return controller, record


def execute_p2_b4_44_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, AwakenSkyTyrantIntent):
        return _execute_awaken_sky_tyrant(sink, intent)
    if isinstance(intent, BiomanticMasteryIntent):
        return _execute_biomantic_mastery(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_44 intent: {type(intent).__name__}")
