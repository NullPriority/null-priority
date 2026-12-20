"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-218`` (``p2-b5-38``).

Cards covered:
1. Casey & Raph, Hotheads (``f20a5297-31ba-4bbd-810e-be23175a116f``)
   - ``When Casey & Raph enter, choose one or both. Each mode must target a
     different player.``
     - ``Target player exiles the top card of their library. Until that
       player's next end step, they may play that card without paying its
       mana cost.``
     - ``Target player creates two Treasure tokens.``

2. Donatello's Science Lesson (``cd61a01c-dfe1-4c1e-8063-7f90fcd0c452``)
   - ``Tap up to two target creatures. Up to two target players each draw a
     card.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CASEY_RAPH_ORACLE_ID = "f20a5297-31ba-4bbd-810e-be23175a116f"
CASEY_RAPH_NAME = "Casey & Raph, Hotheads"
CASEY_RAPH_CAPABILITY = "trigger.etb.casey_raph_modal_distinct_player_impulse_or_treasures"
CASEY_RAPH_TEMPLATE_ID = "p2-b5-38-casey-raph-hotheads-v1"
CASEY_RAPH_OP = "p2_b5_38_casey_raph_hotheads"
CASEY_RAPH_HANDLER_ID = "choice.p2_b5_38.casey_raph_hotheads.v1"
CASEY_RAPH_MODE_EVENT = "p2.b5_38.casey_raph_hotheads.modes_chosen"

CASEY_RAPH_EXILE_TOP_OP = "p2_b5_38_casey_raph_exile_top"
CASEY_RAPH_EXILE_TOP_HANDLER_ID = "choice.p2_b5_38.casey_raph_exile_top.v1"
CASEY_RAPH_EXILE_TOP_EVENT = "p2.b5_38.casey_raph_hotheads.exile_top_resolved"

CASEY_RAPH_TREASURES_OP = "p2_b5_38_casey_raph_treasures"
CASEY_RAPH_TREASURES_HANDLER_ID = "choice.p2_b5_38.casey_raph_treasures.v1"
CASEY_RAPH_TREASURES_EVENT = "p2.b5_38.casey_raph_hotheads.treasures_created"

CASEY_RAPH_MODE_EXILE_TOP = "exile_top"
CASEY_RAPH_MODE_TREASURES = "create_treasures"
CASEY_RAPH_MODES: tuple[str, ...] = (
    CASEY_RAPH_MODE_EXILE_TOP,
    CASEY_RAPH_MODE_TREASURES,
)
CASEY_RAPH_TREASURE_COUNT = 2
CASEY_RAPH_IMPULSE_STATS_KEY = "p2_b5_38_casey_raph_impulse_exile"

DONATELLO_ORACLE_ID = "cd61a01c-dfe1-4c1e-8063-7f90fcd0c452"
DONATELLO_NAME = "Donatello's Science Lesson"
DONATELLO_CAPABILITY = "spell.donatello_science_lesson.tap_creatures_players_draw"
DONATELLO_TEMPLATE_ID = "p2-b5-38-donatello-science-lesson-v1"
DONATELLO_OP = "p2_b5_38_donatello_science_lesson"
DONATELLO_HANDLER_ID = "choice.p2_b5_38.donatello_science_lesson.v1"
DONATELLO_EVENT = "p2.b5_38.donatello_science_lesson.resolved"
DONATELLO_MAX_CREATURES = 2
DONATELLO_MAX_PLAYERS = 2

P2_B5_38_ORACLE_IDS: dict[str, str] = {
    CASEY_RAPH_NAME: CASEY_RAPH_ORACLE_ID,
    DONATELLO_NAME: DONATELLO_ORACLE_ID,
}

P2_B5_38_OPS: frozenset[str] = frozenset(
    {
        CASEY_RAPH_OP,
        CASEY_RAPH_EXILE_TOP_OP,
        CASEY_RAPH_TREASURES_OP,
        DONATELLO_OP,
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


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_creature") is True:
            return True
    return False


def _player_seats_in_order(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    in_game = {
        str(seat)
        for seat, pstate in players.items()
        if getattr(pstate, "in_game", True)
    }
    turn_order = tuple(str(s) for s in (getattr(state, "turn_order", None) or ()))
    active = str(getattr(state, "active_player", "") or "")
    if turn_order and active in turn_order:
        ordered = apnap_order(turn_order, active)
    else:
        ordered = tuple(str(seat) for seat in players.keys())
    return tuple(seat for seat in ordered if seat in in_game)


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


def _exile_top_library_card(sink: Any, seat: str) -> Any | None:
    """Exile the top card of ``seat``'s library (lazily using ``ZoneTransitionOwner``)."""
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
        return None
    top_id = library[0]
    card = _card_by_object_id_or_ref(state, str(top_id))
    if card is None:
        library.pop(0)
        exile_list = zones.setdefault("exile", [])
        if isinstance(exile_list, list):
            exile_list.append(top_id)
        return None

    object_id = str(getattr(card, "object_id", "") or "")
    if object_id:
        try:
            from ..zone_transitions import ZoneTransitionOwner

            owner = ZoneTransitionOwner(sink)
            owner.move_card(
                object_id,
                "exile",
                exiling_controller=seat,
            )
            return card
        except Exception:
            pass

    library[:] = [
        x for x in library if x != object_id and x != getattr(card, "ref", None)
    ]
    exile_list = zones.setdefault("exile", [])
    if isinstance(exile_list, list) and object_id not in exile_list:
        exile_list.append(object_id)
    card.zone = "exile"
    card.controller = _card_owner(card)
    card.tapped = False
    return card


def _create_treasure_token(sink: Any, controller: str, source_ref: str) -> Any:
    """Create an untapped Treasure artifact token under ``controller``'s control."""
    from ..model import CardInstance

    state = _resolve_state(sink)
    cards = getattr(state, "cards", None)
    if not isinstance(cards, dict):
        cards = {}
        setattr(state, "cards", cards)

    seq = len(cards) + 1
    while f"tok_treasure_{seq}" in cards:
        seq += 1
    token_oid = f"tok_treasure_{seq}"
    token_ref = f"treasure:{seq}"
    token = CardInstance(
        object_id=token_oid,
        ref=token_ref,
        oracle_id="token-treasure-artifact",
        printed_name="Treasure",
        marked_damage=0,
        annotations={
            "is_token": True,
            "token_type": "Treasure",
            "type_line": "Artifact — Treasure",
            "oracle_text": "{T}, Sacrifice this artifact: Add one mana of any color.",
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
            bf = zones.setdefault("battlefield", [])
            if isinstance(bf, list):
                bf.append(token_oid)
    return token


def _draw_one_card(sink: Any, seat: str) -> str | None:
    """Draw a single card for ``seat``, returning its ref (or None if library empty)."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    player = players.get(seat)
    if player is None:
        return None
    zones = getattr(player, "zones", None)
    if not isinstance(zones, dict):
        return None
    library = zones.get("library", [])
    if not isinstance(library, list) or not library:
        return None
    hand = zones.setdefault("hand", [])
    cards = getattr(state, "cards", None) or {}
    oid = library.pop(0)
    card = cards.get(oid)
    if card is not None:
        card.zone = "hand"
        card.controller = seat
        drawn_ref = str(getattr(card, "ref", oid))
    else:
        drawn_ref = str(oid)
    if isinstance(hand, list):
        hand.append(oid)
    return drawn_ref


def _record_impulse_rider(
    state: Any,
    target_player: str,
    card_ref: str,
    object_id: str,
    source_ref: str,
    turn_sequence: int,
) -> dict[str, Any]:
    """Store a CR 400.7 impulse-play rider on ``PlayerState.stats``."""
    players = getattr(state, "players", None) or {}
    pstate = players.get(target_player)
    entry = {
        "card_ref": card_ref,
        "object_id": object_id,
        "source_ref": source_ref,
        "player": target_player,
        "without_mana_cost": True,
        "until": "next_end_step_of_target_player",
        "created_turn_sequence": turn_sequence,
        "active": True,
    }
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, dict):
            riders = stats.setdefault(CASEY_RAPH_IMPULSE_STATS_KEY, [])
            if isinstance(riders, list):
                riders.append(entry)
    return entry


# ---------------------------------------------------------------------------
# Public query & validation helpers
# ---------------------------------------------------------------------------

def legal_target_players(host_or_query: Any) -> tuple[str, ...]:
    return _player_seats_in_order(host_or_query)


def legal_target_creatures(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if _on_battlefield(card) and _card_is_creature(host_or_query, card):
            refs.append(str(getattr(card, "ref", "") or getattr(card, "object_id", "")))
    return tuple(sorted(r for r in refs if r))


def validate_casey_raph_modes_and_targets(
    host_or_query: Any,
    modes: tuple[str, ...],
    exile_target: str | None = None,
    treasure_target: str | None = None,
) -> tuple[bool, str]:
    if not modes:
        return False, f"Choose one or both modes for {CASEY_RAPH_NAME}"
    if len(modes) > 2:
        return False, f"Choose at most two modes for {CASEY_RAPH_NAME}"
    if len(set(modes)) != len(modes):
        return False, f"Modes must be distinct for {CASEY_RAPH_NAME}"
    for mode in modes:
        if mode not in CASEY_RAPH_MODES:
            return False, f"Illegal mode for {CASEY_RAPH_NAME}: {mode}"

    legal = set(legal_target_players(host_or_query))
    if CASEY_RAPH_MODE_EXILE_TOP in modes and exile_target is not None:
        if exile_target not in legal:
            return False, f"Illegal exile target player for {CASEY_RAPH_NAME}: {exile_target}"
    if CASEY_RAPH_MODE_TREASURES in modes and treasure_target is not None:
        if treasure_target not in legal:
            return False, f"Illegal Treasure target player for {CASEY_RAPH_NAME}: {treasure_target}"
    if (
        CASEY_RAPH_MODE_EXILE_TOP in modes
        and CASEY_RAPH_MODE_TREASURES in modes
        and exile_target is not None
        and treasure_target is not None
        and exile_target == treasure_target
    ):
        return False, f"Each mode of {CASEY_RAPH_NAME} must target a different player"
    return True, ""


def validate_donatello_targets(
    host_or_query: Any,
    creature_refs: tuple[str, ...],
    target_players: tuple[str, ...],
) -> tuple[bool, str]:
    if len(creature_refs) > DONATELLO_MAX_CREATURES:
        return False, f"Choose at most {DONATELLO_MAX_CREATURES} target creatures for {DONATELLO_NAME}"
    if len(set(creature_refs)) != len(creature_refs):
        return False, f"Target creatures must be distinct for {DONATELLO_NAME}"
    if len(target_players) > DONATELLO_MAX_PLAYERS:
        return False, f"Choose at most {DONATELLO_MAX_PLAYERS} target players for {DONATELLO_NAME}"
    if len(set(target_players)) != len(target_players):
        return False, f"Target players must be distinct for {DONATELLO_NAME}"

    legal_creatures = set(legal_target_creatures(host_or_query))
    for ref in creature_refs:
        card = _card_by_object_id_or_ref(host_or_query, ref)
        card_ref = str(getattr(card, "ref", "")) if card is not None else ""
        if ref not in legal_creatures and card_ref not in legal_creatures:
            return False, f"Illegal creature target for {DONATELLO_NAME}: {ref}"

    legal_players = set(legal_target_players(host_or_query))
    for seat in target_players:
        if seat not in legal_players:
            return False, f"Illegal player target for {DONATELLO_NAME}: {seat}"
    return True, ""


# ---------------------------------------------------------------------------
# Intent dataclasses
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CaseyRaphHotheadsIntent:
    actor: str
    source_ref: str
    modes: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class CaseyRaphExileTopIntent:
    actor: str
    source_ref: str
    target_player: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class CaseyRaphTreasuresIntent:
    actor: str
    source_ref: str
    target_player: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class DonatelloScienceLessonIntent:
    actor: str
    source_ref: str
    creature_refs: tuple[str, ...]
    target_players: tuple[str, ...]
    turn_sequence: int


P2_B5_38_INTENT_TYPES = (
    CaseyRaphHotheadsIntent,
    CaseyRaphExileTopIntent,
    CaseyRaphTreasuresIntent,
    DonatelloScienceLessonIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_38_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_38_OPS:
        return None
    if raw_effect.get("p2_b5_38_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_38_version for {op}")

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
        if op == CASEY_RAPH_OP:
            for key in ("modes", "exile_target", "treasure_target"):
                if key not in bound and key in item_ctx:
                    val = item_ctx.get(key)
                    bound[key] = list(val) if isinstance(val, (list, tuple)) else val
        elif op in (CASEY_RAPH_EXILE_TOP_OP, CASEY_RAPH_TREASURES_OP):
            if "target_player" not in bound and "target_player" in item_ctx:
                bound["target_player"] = item_ctx.get("target_player")
            if "excluded_player" not in bound and "excluded_player" in item_ctx:
                bound["excluded_player"] = item_ctx.get("excluded_player")
        elif op == DONATELLO_OP:
            for key in ("creature_refs", "target_players"):
                if key not in bound and key in item_ctx:
                    val = item_ctx.get(key) or ()
                    bound[key] = list(val)

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_casey_raph_modes(
    sink: Any,
    intent: CaseyRaphHotheadsIntent,
) -> tuple[str, dict[str, Any]]:
    details = {
        "source_ref": intent.source_ref,
        "modes": list(intent.modes),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        CASEY_RAPH_MODE_EVENT,
        f"{CASEY_RAPH_NAME}: chose modes {list(intent.modes)}",
        details,
    )
    return intent.actor, details


def _execute_casey_raph_exile_top(
    sink: Any,
    intent: CaseyRaphExileTopIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    target = intent.target_player
    legal = set(legal_target_players(state))
    exiled_ref: str | None = None
    rider: dict[str, Any] | None = None
    skipped_reason: str | None = None

    if target not in legal:
        skipped_reason = "target_player_not_in_game"
    else:
        card = _exile_top_library_card(sink, target)
        if card is None:
            skipped_reason = "library_empty"
        else:
            exiled_ref = str(getattr(card, "ref", "") or getattr(card, "object_id", ""))
            object_id = str(getattr(card, "object_id", "") or exiled_ref)
            rider = _record_impulse_rider(
                state,
                target,
                exiled_ref,
                object_id,
                intent.source_ref,
                intent.turn_sequence,
            )

    details = {
        "source_ref": intent.source_ref,
        "target_player": target,
        "exiled_ref": exiled_ref,
        "impulse_rider": rider,
        "skipped_reason": skipped_reason,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{CASEY_RAPH_NAME}: {target} exiled {exiled_ref} (playable free until their next end step)"
        if exiled_ref is not None
        else f"{CASEY_RAPH_NAME}: exile mode skipped ({skipped_reason})"
    )
    _log_event(sink, intent.actor, CASEY_RAPH_EXILE_TOP_EVENT, summary, details)
    return intent.actor, details


def _execute_casey_raph_treasures(
    sink: Any,
    intent: CaseyRaphTreasuresIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    target = intent.target_player
    legal = set(legal_target_players(state))
    token_refs: list[str] = []
    skipped_reason: str | None = None

    if target not in legal:
        skipped_reason = "target_player_not_in_game"
    else:
        for _ in range(CASEY_RAPH_TREASURE_COUNT):
            tok = _create_treasure_token(sink, target, intent.source_ref)
            token_refs.append(str(getattr(tok, "ref", "") or getattr(tok, "object_id", "")))

    details = {
        "source_ref": intent.source_ref,
        "target_player": target,
        "treasure_refs": token_refs,
        "treasure_count": len(token_refs),
        "skipped_reason": skipped_reason,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{CASEY_RAPH_NAME}: {target} created {len(token_refs)} Treasure token(s)"
        if token_refs
        else f"{CASEY_RAPH_NAME}: Treasure mode skipped ({skipped_reason})"
    )
    _log_event(sink, intent.actor, CASEY_RAPH_TREASURES_EVENT, summary, details)
    return intent.actor, details


def _execute_donatello_science_lesson(
    sink: Any,
    intent: DonatelloScienceLessonIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    legal_players = set(legal_target_players(state))

    still_legal_creatures: list[Any] = []
    skipped_creatures: list[str] = []
    for ref in intent.creature_refs:
        card = _card_by_object_id_or_ref(state, ref)
        if card is not None and _on_battlefield(card) and _card_is_creature(sink, card):
            still_legal_creatures.append(card)
        else:
            skipped_creatures.append(ref)

    still_legal_players: list[str] = []
    skipped_players: list[str] = []
    for seat in intent.target_players:
        if seat in legal_players:
            still_legal_players.append(seat)
        else:
            skipped_players.append(seat)

    had_targets = bool(intent.creature_refs or intent.target_players)
    fizzled = had_targets and not still_legal_creatures and not still_legal_players

    tapped_refs: list[str] = []
    drawn_by: dict[str, str | None] = {}

    if not fizzled:
        for card in still_legal_creatures:
            card.tapped = True
            tapped_refs.append(str(getattr(card, "ref", "") or getattr(card, "object_id", "")))
        for seat in still_legal_players:
            drawn_by[seat] = _draw_one_card(sink, seat)

    details = {
        "source_ref": intent.source_ref,
        "fizzled": fizzled,
        "tapped_refs": tapped_refs,
        "skipped_creatures": skipped_creatures,
        "drawn_by": drawn_by,
        "skipped_players": skipped_players,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{DONATELLO_NAME}: fizzled (all targets illegal)"
        if fizzled
        else (
            f"{DONATELLO_NAME}: tapped {len(tapped_refs)} creature(s), "
            f"{len(still_legal_players)} player(s) drew a card"
        )
    )
    _log_event(sink, intent.actor, DONATELLO_EVENT, summary, details)
    return intent.actor, details


def execute_p2_b5_38_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CaseyRaphHotheadsIntent):
        return _execute_casey_raph_modes(sink, intent)
    if isinstance(intent, CaseyRaphExileTopIntent):
        return _execute_casey_raph_exile_top(sink, intent)
    if isinstance(intent, CaseyRaphTreasuresIntent):
        return _execute_casey_raph_treasures(sink, intent)
    if isinstance(intent, DonatelloScienceLessonIntent):
        return _execute_donatello_science_lesson(sink, intent)
    raise TypeError(f"Unsupported p2_b5_38 intent type: {type(intent).__name__}")
