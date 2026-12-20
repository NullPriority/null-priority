"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-289`` (``p2-b6-49``).

Cards covered:
1. Multiple Choice (Sorcery, ``{X}{U}``)
   - ``If X is 1, scry 1, then draw a card.
     If X is 2, you may choose a player. They return a creature they control
     to its owner's hand.
     If X is 3, create a 4/4 blue and red Elemental creature token.
     If X is 4 or more, do all of the above.``

2. Not Forgotten (Sorcery, ``{1}{W}``)
   - ``Put target card from a graveyard on your choice of the top or bottom
     of its owner's library. Create a 1/1 white Spirit creature token with
     flying.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MULTIPLE_CHOICE_NAME = "Multiple Choice"
MULTIPLE_CHOICE_TEMPLATE_ID = "p2-b6-49-multiple-choice-v1"
MULTIPLE_CHOICE_OP = "p2_b6_49_multiple_choice"
MULTIPLE_CHOICE_BOUNCE_PLAYER_OP = "p2_b6_49_multiple_choice_bounce_player"
MULTIPLE_CHOICE_BOUNCE_CREATURE_OP = "p2_b6_49_multiple_choice_bounce_creature"
MULTIPLE_CHOICE_TOKEN_OP = "p2_b6_49_multiple_choice_token"
MULTIPLE_CHOICE_HANDLER_ID = "choice.p2_b6_49.multiple_choice.v1"
MULTIPLE_CHOICE_BOUNCE_PLAYER_HANDLER_ID = "choice.p2_b6_49.multiple_choice_bounce_player.v1"
MULTIPLE_CHOICE_BOUNCE_CREATURE_HANDLER_ID = "choice.p2_b6_49.multiple_choice_bounce_creature.v1"
MULTIPLE_CHOICE_TOKEN_HANDLER_ID = "choice.p2_b6_49.multiple_choice_token.v1"
MULTIPLE_CHOICE_CAPABILITY = "spell.multiple_choice.x_modes_scry_bounce_elemental_token"
MULTIPLE_CHOICE_EVENT = "p2.b6_49.multiple_choice.resolved"
MULTIPLE_CHOICE_STATS_KEY = "p2_b6_49_multiple_choice_records"

OPTION_DECLINE = "decline"
POSITION_TOP = "top"
POSITION_BOTTOM = "bottom"
LEGAL_LIBRARY_POSITIONS: tuple[str, str] = (POSITION_TOP, POSITION_BOTTOM)

NOT_FORGOTTEN_NAME = "Not Forgotten"
NOT_FORGOTTEN_TEMPLATE_ID = "p2-b6-49-not-forgotten-v1"
NOT_FORGOTTEN_OP = "p2_b6_49_not_forgotten"
NOT_FORGOTTEN_POSITION_OP = "p2_b6_49_not_forgotten_position"
NOT_FORGOTTEN_HANDLER_ID = "choice.p2_b6_49.not_forgotten.v1"
NOT_FORGOTTEN_POSITION_HANDLER_ID = "choice.p2_b6_49.not_forgotten_position.v1"
NOT_FORGOTTEN_CAPABILITY = "spell.not_forgotten.graveyard_to_library_top_or_bottom_spirit_token"
NOT_FORGOTTEN_EVENT = "p2.b6_49.not_forgotten.resolved"
NOT_FORGOTTEN_STATS_KEY = "p2_b6_49_not_forgotten_records"

ELEMENTAL_TOKEN_SPEC: dict[str, Any] = {
    "name": "Elemental",
    "type_line": "Token Creature — Elemental",
    "colors": ("U", "R"),
    "power": 4,
    "toughness": 4,
    "oracle_text": "",
    "keywords": (),
}

SPIRIT_TOKEN_SPEC: dict[str, Any] = {
    "name": "Spirit",
    "type_line": "Token Creature — Spirit",
    "colors": ("W",),
    "power": 1,
    "toughness": 1,
    "oracle_text": "Flying",
    "keywords": ("Flying",),
}

P2_B6_49_OPS: frozenset[str] = frozenset(
    {
        MULTIPLE_CHOICE_OP,
        MULTIPLE_CHOICE_BOUNCE_PLAYER_OP,
        MULTIPLE_CHOICE_BOUNCE_CREATURE_OP,
        MULTIPLE_CHOICE_TOKEN_OP,
        NOT_FORGOTTEN_OP,
        NOT_FORGOTTEN_POSITION_OP,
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


def _next_token_id(state: Any, prefix: str) -> tuple[str, str]:
    cards = getattr(state, "cards", None) or {}
    idx = 1
    while True:
        oid = f"tok_{prefix}_{idx}"
        ref = f"tok_ref_{prefix}_{idx}"
        if oid not in cards and not any(getattr(c, "ref", None) == ref for c in cards.values()):
            return oid, ref
        idx += 1


def _create_token(
    sink: Any,
    *,
    controller: str,
    spec: Mapping[str, Any],
) -> Any:
    """Create a token on the battlefield under ``controller``."""
    from ..model import CardInstance

    state = _resolve_state(sink)
    name = str(spec["name"])
    prefix = name.lower().replace(" ", "_")
    oid, ref = _next_token_id(state, prefix)
    turn_seq = _current_turn_sequence(state)
    colors = list(spec.get("colors", ()))
    keywords = list(spec.get("keywords", ()))
    annotations: dict[str, Any] = {
        "type_line": str(spec["type_line"]),
        "colors": colors,
        "oracle_text": str(spec.get("oracle_text", "")),
        "is_token": True,
    }
    if spec.get("power") is not None:
        annotations["power"] = int(spec["power"])
    if spec.get("toughness") is not None:
        annotations["toughness"] = int(spec["toughness"])
    if keywords:
        annotations["keywords"] = keywords
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id="",
        printed_name=name,
        marked_damage=0,
        annotations=annotations,
        zone="battlefield",
        owner=controller,
        controller=controller,
        is_token=True,
        entered_battlefield_turn_sequence=turn_seq,
    )
    state.cards[oid] = token
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is not None:
        bf = pstate.zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
    return token


def _draw_one_card(sink: Any, seat: str) -> str | None:
    if hasattr(sink, "draw_cards"):
        try:
            state = _resolve_state(sink)
            pstate = (getattr(state, "players", None) or {}).get(seat)
            before = list(pstate.zones.get("hand", [])) if pstate is not None else []
            sink.draw_cards(seat, 1)
            after = list(pstate.zones.get("hand", [])) if pstate is not None else []
            new_oids = [oid for oid in after if oid not in before]
            return str(new_oids[0]) if new_oids else None
        except Exception:
            pass
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return None
    library = pstate.zones.get("library")
    if not isinstance(library, list) or not library:
        return None
    oid = library.pop(0)
    hand = pstate.zones.setdefault("hand", [])
    hand.append(oid)
    card = (getattr(state, "cards", None) or {}).get(oid)
    if card is not None:
        card.zone = "hand"
        card.controller = seat
    return str(oid)


def _move_card_to_owner_hand(sink: Any, card: Any, actor: str) -> None:
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    if callable(getattr(sink, "move_card", None)) and callable(getattr(sink, "active_seats", None)):
        try:
            from ..zone_transitions import ZoneTransitionOwner

            ZoneTransitionOwner(sink).move_card(oid, "hand", controller=owner)
            return
        except Exception:
            pass
    elif callable(getattr(sink, "move_card", None)):
        try:
            sink.move_card(oid, "hand", controller=owner)
            return
        except Exception:
            pass
    state = _resolve_state(sink)
    old_zone = str(getattr(card, "zone", ""))
    old_controller = str(getattr(card, "controller", "") or owner)
    players = getattr(state, "players", {}) or {}
    for pseat in (old_controller, owner, actor):
        ps = players.get(pseat)
        if ps is not None and old_zone in ps.zones:
            while oid in ps.zones[old_zone]:
                ps.zones[old_zone].remove(oid)
    card.zone = "hand"
    card.controller = owner
    card.tapped = False
    owner_ps = players.get(owner)
    if owner_ps is not None:
        hand = owner_ps.zones.setdefault("hand", [])
        if oid not in hand:
            hand.append(oid)


def _move_card_to_owner_library(
    sink: Any,
    card: Any,
    position: str,
    actor: str,
) -> None:
    """Move ``card`` from a graveyard to top (index 0) or bottom (end) of its owner's library."""
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    state = _resolve_state(sink)
    old_zone = str(getattr(card, "zone", ""))
    old_controller = str(getattr(card, "controller", "") or owner)
    players = getattr(state, "players", {}) or {}
    for pseat in (old_controller, owner, actor):
        ps = players.get(pseat)
        if ps is not None and old_zone in ps.zones:
            while oid in ps.zones[old_zone]:
                ps.zones[old_zone].remove(oid)
    card.zone = "library"
    card.controller = owner
    card.tapped = False
    owner_ps = players.get(owner)
    if owner_ps is not None:
        library = owner_ps.zones.setdefault("library", [])
        while oid in library:
            library.remove(oid)
        if position == POSITION_TOP:
            library.insert(0, oid)
        else:
            library.append(oid)


def _coerce_x_value(item: Any, effect: Mapping[str, Any]) -> int:
    raw = effect.get("x_value")
    if raw is None:
        raw = getattr(item, "x_value", 0)
    if isinstance(raw, bool):
        return 0
    if isinstance(raw, int):
        return max(0, raw)
    if isinstance(raw, float):
        return max(0, int(raw))
    if isinstance(raw, str):
        try:
            return max(0, int(raw.strip()))
        except ValueError:
            return 0
    return 0


def multiple_choice_modes(x_value: int) -> tuple[bool, bool, bool]:
    """Return ``(do_scry_draw, do_bounce, do_token)`` for ``Multiple Choice``."""
    x = max(0, int(x_value))
    return (x == 1 or x >= 4, x == 2 or x >= 4, x == 3 or x >= 4)


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_in_game_players(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    seats = [
        str(seat)
        for seat, pstate in players.items()
        if getattr(pstate, "in_game", True)
    ]
    return tuple(sorted(set(seats)))


def legal_controlled_battlefield_creatures(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_battlefield_creature(host_or_query, card)
        and str(getattr(card, "controller", "") or "") == controller
    ]
    return tuple(sorted(set(refs)))


def legal_graveyard_cards(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and getattr(card, "zone", None) == "graveyard"
    ]
    return tuple(sorted(set(refs)))


def player_has_library_cards(host_or_query: Any, seat: str) -> bool:
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    library = pstate.zones.get("library")
    return isinstance(library, list) and len(library) > 0


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MultipleChoiceScryDrawIntent:
    controller: str
    source_ref: str
    scry_position: str
    capability: str = MULTIPLE_CHOICE_CAPABILITY


@dataclass(frozen=True)
class MultipleChoiceBounceIntent:
    controller: str
    source_ref: str
    chosen_player: str
    target_ref: str | None = None
    declined: bool = False
    capability: str = MULTIPLE_CHOICE_CAPABILITY


@dataclass(frozen=True)
class MultipleChoiceTokenIntent:
    controller: str
    source_ref: str
    capability: str = MULTIPLE_CHOICE_CAPABILITY


@dataclass(frozen=True)
class NotForgottenIntent:
    controller: str
    source_ref: str
    target_ref: str
    position: str
    capability: str = NOT_FORGOTTEN_CAPABILITY


P2_B6_49_INTENT_TYPES = (
    MultipleChoiceScryDrawIntent,
    MultipleChoiceBounceIntent,
    MultipleChoiceTokenIntent,
    NotForgottenIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_multiple_choice_scry_draw(
    sink: Any,
    intent: MultipleChoiceScryDrawIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    scried_oid: str | None = None
    if pstate is not None:
        library = pstate.zones.get("library")
        if isinstance(library, list) and library:
            scried_oid = str(library[0])
            if intent.scry_position == POSITION_BOTTOM and len(library) > 1:
                top_oid = library.pop(0)
                library.append(top_oid)
    drawn_oid = _draw_one_card(sink, intent.controller)
    details: dict[str, Any] = {
        "mode": "scry_draw",
        "source_ref": intent.source_ref,
        "scried_object_id": scried_oid,
        "scry_position": intent.scry_position if scried_oid is not None else None,
        "drew_card": drawn_oid is not None,
        "drawn_object_id": drawn_oid,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, MULTIPLE_CHOICE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        MULTIPLE_CHOICE_EVENT,
        f"{MULTIPLE_CHOICE_NAME}: scry 1 ({details['scry_position']}), drew={details['drew_card']}",
        details,
    )
    return intent.controller, details


def _execute_multiple_choice_bounce(
    sink: Any,
    intent: MultipleChoiceBounceIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    bounced = False
    reason = "declined" if intent.declined else "no_legal_creature"
    if not intent.declined and intent.target_ref:
        card = _card_by_ref(sink, intent.target_ref)
        if (
            card is not None
            and _is_battlefield_creature(sink, card)
            and str(getattr(card, "controller", "") or "") == intent.chosen_player
        ):
            _move_card_to_owner_hand(sink, card, intent.chosen_player)
            bounced = True
            reason = "bounced"
        else:
            reason = "target_no_longer_controlled_creature"
    details: dict[str, Any] = {
        "mode": "bounce",
        "source_ref": intent.source_ref,
        "chosen_player": None if intent.declined else intent.chosen_player,
        "target_ref": intent.target_ref,
        "bounced": bounced,
        "declined": bool(intent.declined),
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, MULTIPLE_CHOICE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        MULTIPLE_CHOICE_EVENT,
        f"{MULTIPLE_CHOICE_NAME}: bounce {reason}",
        details,
    )
    return intent.controller, details


def _execute_multiple_choice_token(
    sink: Any,
    intent: MultipleChoiceTokenIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    token = _create_token(sink, controller=intent.controller, spec=ELEMENTAL_TOKEN_SPEC)
    details: dict[str, Any] = {
        "mode": "token",
        "source_ref": intent.source_ref,
        "token_object_id": str(token.object_id),
        "token_ref": str(token.ref),
        "token_name": str(ELEMENTAL_TOKEN_SPEC["name"]),
        "power": int(ELEMENTAL_TOKEN_SPEC["power"]),
        "toughness": int(ELEMENTAL_TOKEN_SPEC["toughness"]),
        "colors": list(ELEMENTAL_TOKEN_SPEC["colors"]),
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, MULTIPLE_CHOICE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        MULTIPLE_CHOICE_EVENT,
        f"{MULTIPLE_CHOICE_NAME}: created 4/4 blue and red Elemental token {token.ref}",
        details,
    )
    return intent.controller, details


def _execute_not_forgotten(
    sink: Any,
    intent: NotForgottenIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    card = _card_by_ref(sink, intent.target_ref)
    moved = False
    owner: str | None = None
    reason = ""
    if card is None or getattr(card, "zone", None) != "graveyard":
        reason = "target_no_longer_in_graveyard"
    else:
        owner = str(getattr(card, "owner", None) or intent.controller)
        pos = POSITION_TOP if intent.position == POSITION_TOP else POSITION_BOTTOM
        _move_card_to_owner_library(sink, card, pos, intent.controller)
        moved = True
        reason = f"moved_to_library_{pos}"

    token = _create_token(sink, controller=intent.controller, spec=SPIRIT_TOKEN_SPEC)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "target_owner": owner,
        "position": intent.position,
        "moved": moved,
        "reason": reason,
        "token_object_id": str(token.object_id),
        "token_ref": str(token.ref),
        "token_name": str(SPIRIT_TOKEN_SPEC["name"]),
        "token_keywords": list(SPIRIT_TOKEN_SPEC["keywords"]),
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, NOT_FORGOTTEN_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        NOT_FORGOTTEN_EVENT,
        f"{NOT_FORGOTTEN_NAME}: {reason}, created Spirit token {token.ref}",
        details,
    )
    return intent.controller, details


def execute_p2_b6_49_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, MultipleChoiceScryDrawIntent):
        return _execute_multiple_choice_scry_draw(sink, intent)
    if isinstance(intent, MultipleChoiceBounceIntent):
        return _execute_multiple_choice_bounce(sink, intent)
    if isinstance(intent, MultipleChoiceTokenIntent):
        return _execute_multiple_choice_token(sink, intent)
    if isinstance(intent, NotForgottenIntent):
        return _execute_not_forgotten(sink, intent)
    raise TypeError(f"Unsupported p2_b6_49 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_49_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_49_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op == MULTIPLE_CHOICE_OP:
        bound["x_value"] = _coerce_x_value(item, raw_effect)
    return bound
