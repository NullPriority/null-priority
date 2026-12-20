"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-268`` (``p2-b6-28``).

Cards covered:
1. Glorfindel, Dauntless Rescuer (``93842030-2017-4233-a7ac-7112361c019f``)
   - ``Whenever you scry, choose one and Glorfindel gets +1/+1 until end of turn.
     • Glorfindel must be blocked this turn if able.
     • Glorfindel can't be blocked by more than one creature each combat this turn.``

2. Gorbag of Minas Morgul (``e77e97d7-58ff-4454-ba49-66182e550f12``)
   - ``Whenever a Goblin or Orc you control deals combat damage to a player, you may
     sacrifice it. When you do, choose one —
     • Draw a card.
     • Create a Treasure token.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GLORFINDEL_ORACLE_ID = "93842030-2017-4233-a7ac-7112361c019f"
GLORFINDEL_NAME = "Glorfindel, Dauntless Rescuer"
GLORFINDEL_TEMPLATE_ID = "p2-b6-28-glorfindel-dauntless-rescuer-v1"
GLORFINDEL_OP = "p2_b6_28_glorfindel_dauntless_rescuer"
GLORFINDEL_HANDLER_ID = "choice.p2_b6_28.glorfindel_dauntless_rescuer.v1"
GLORFINDEL_CAPABILITY = "triggered.glorfindel_dauntless_rescuer.scry_modal_pump_and_evasion"
GLORFINDEL_EVENT = "p2.b6_28.glorfindel_dauntless_rescuer.resolved"
GLORFINDEL_MODE_MUST_BE_BLOCKED = "must_be_blocked"
GLORFINDEL_MODE_CANT_BE_BLOCKED_BY_MORE_THAN_ONE = "cant_be_blocked_by_more_than_one"
GLORFINDEL_MODES: tuple[str, ...] = (
    GLORFINDEL_MODE_MUST_BE_BLOCKED,
    GLORFINDEL_MODE_CANT_BE_BLOCKED_BY_MORE_THAN_ONE,
)
GLORFINDEL_STATS_KEY = "p2_b6_28_glorfindel_riders"
GLORFINDEL_ANNOTATION_KEY = "p2_b6_28_glorfindel_buffs"

GORBAG_ORACLE_ID = "e77e97d7-58ff-4454-ba49-66182e550f12"
GORBAG_NAME = "Gorbag of Minas Morgul"
GORBAG_TEMPLATE_ID = "p2-b6-28-gorbag-of-minas-morgul-v1"
GORBAG_OP = "p2_b6_28_gorbag_of_minas_morgul"
GORBAG_MODE_OP = "p2_b6_28_gorbag_mode"
GORBAG_HANDLER_ID = "choice.p2_b6_28.gorbag_of_minas_morgul.v1"
GORBAG_MODE_HANDLER_ID = "choice.p2_b6_28.gorbag_mode.v1"
GORBAG_CAPABILITY = "triggered.gorbag_of_minas_morgul.goblin_or_orc_combat_damage_sac_modal"
GORBAG_EVENT = "p2.b6_28.gorbag_of_minas_morgul.resolved"
GORBAG_DECLINED_EVENT = "p2.b6_28.gorbag_of_minas_morgul.declined"
GORBAG_OPTION_SACRIFICE = "sacrifice"
GORBAG_OPTION_DECLINE = "decline"
GORBAG_SACRIFICE_OPTIONS: tuple[str, ...] = (
    GORBAG_OPTION_SACRIFICE,
    GORBAG_OPTION_DECLINE,
)
GORBAG_MODE_DRAW = "draw"
GORBAG_MODE_TREASURE = "treasure"
GORBAG_MODES: tuple[str, ...] = (
    GORBAG_MODE_DRAW,
    GORBAG_MODE_TREASURE,
)
GORBAG_STATS_KEY = "p2_b6_28_gorbag_riders"

P2_B6_28_ORACLE_IDS: dict[str, str] = {
    GLORFINDEL_NAME: GLORFINDEL_ORACLE_ID,
    GORBAG_NAME: GORBAG_ORACLE_ID,
}

P2_B6_28_OPS: frozenset[str] = frozenset(
    {
        GLORFINDEL_OP,
        GORBAG_OP,
        GORBAG_MODE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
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
    oid = getattr(card, "oracle_id", None)
    if oid and callable(getattr(card_db, "by_oracle_id", None)):
        try:
            rec = card_db.by_oracle_id(oid)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name or not callable(getattr(card_db, "lookup", None)):
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        tl = annotations.get("type_line")
        if isinstance(tl, str) and tl:
            return tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        tl = getattr(rec, "type_line", None)
        if isinstance(tl, str) and tl:
            return tl
    return ""


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", None) or getattr(card, "controller", None) or "")


def _is_goblin_or_orc(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    _, subtypes, _ = type_parts(tl)
    return "goblin" in subtypes or "orc" in subtypes


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _ensure_player_stats_list(state: Any, seat: str, key: str) -> list[dict[str, Any]]:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return []
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entries = stats.get(key)
    if not isinstance(entries, list):
        entries = []
        stats[key] = entries
    return entries


def _resolve_trigger_subject(host_or_query: Any, item: Any, effect: Mapping[str, Any]) -> Any | None:
    """Resolve the Goblin or Orc permanent referenced by Gorbag's trigger."""
    ctx = getattr(item, "context", None) if item is not None else None
    candidates: list[str] = []
    for key in ("subject_ref", "attacker_ref", "source_creature_ref", "damage_source_ref", "target_ref", "card_ref"):
        val = effect.get(key)
        if isinstance(val, str) and val:
            candidates.append(val)
    if isinstance(ctx, Mapping):
        for key in ("subject_ref", "attacker_ref", "source_creature_ref", "damage_source_ref", "damage_source_object_id", "subject_object_id", "attacker_object_id"):
            val = ctx.get(key)
            if isinstance(val, str) and val:
                candidates.append(val)
    for ident in candidates:
        card = _card_by_object_id_or_ref(host_or_query, ident)
        if card is not None:
            return card
    return None


def _move_to_graveyard(sink: Any, card: Any) -> bool:
    """Sacrifice ``card`` by moving it from battlefield to its owner's graveyard."""
    if getattr(card, "zone", None) != "battlefield":
        return False
    oid = str(getattr(card, "object_id", ""))
    owner = _card_owner(card)
    if callable(getattr(sink, "move_card", None)):
        sink.move_card(oid, "graveyard", controller=owner)
        return getattr(card, "zone", None) == "graveyard"
    from ..zone_transitions import ZoneTransitionOwner

    state = _resolve_state(sink)
    if (
        hasattr(sink, "state")
        and hasattr(sink, "card_db")
        and callable(getattr(sink, "active_seats", None))
    ):
        ZoneTransitionOwner(sink).move_card(oid, "graveyard", controller=owner)
        return getattr(card, "zone", None) == "graveyard"
    # Lightweight state-only fallback for unit tests
    prev_controller = str(getattr(card, "controller", owner))
    players = getattr(state, "players", None) or {}
    for seat in (prev_controller, owner):
        pstate = players.get(seat)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.get("battlefield")
            if isinstance(bf, list) and oid in bf:
                bf.remove(oid)
    card.zone = "graveyard"
    card.controller = owner
    if hasattr(card, "tapped"):
        card.tapped = False
    owner_state = players.get(owner)
    if owner_state is not None:
        zones = getattr(owner_state, "zones", None)
        if isinstance(zones, dict):
            gy = zones.setdefault("graveyard", [])
            if isinstance(gy, list) and oid not in gy:
                gy.append(oid)
    return True


def _draw_one_card(sink: Any, controller: str) -> str | None:
    """Draw a single card for ``controller`` and return its ref if drawn."""
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        draw_fn(controller, 1)
        state = _resolve_state(sink)
        pstate = (getattr(state, "players", None) or {}).get(controller)
        if pstate is not None:
            hand = (getattr(pstate, "zones", None) or {}).get("hand") or []
            if hand:
                card = _card_by_object_id_or_ref(sink, hand[-1])
                return str(getattr(card, "ref", hand[-1])) if card is not None else str(hand[-1])
        return None
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return None
    oid = library.pop(0)
    hand = zones.setdefault("hand", [])
    if isinstance(hand, list) and oid not in hand:
        hand.append(oid)
    card = _card_by_object_id_or_ref(sink, oid)
    if card is not None:
        card.zone = "hand"
        card.controller = controller
        return str(getattr(card, "ref", oid))
    return str(oid)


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
            "type_line": "Token Artifact — Treasure",
            "oracle_text": "{T}, Sacrifice this token: Add one mana of any color.",
            "created_by_ref": source_ref,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
        is_token=True,
    )
    token.tapped = False
    cards[token_oid] = token

    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.setdefault("battlefield", [])
            if isinstance(bf, list) and token_oid not in bf:
                bf.append(token_oid)
    return token


# ---------------------------------------------------------------------------
# Public query helpers for Glorfindel's current-turn riders
# ---------------------------------------------------------------------------

def glorfindel_active_buffs(host_or_query: Any, card: Any) -> list[dict[str, Any]]:
    """Return active Glorfindel buff entries for ``card`` on the current turn."""
    if card is None or getattr(card, "zone", None) != "battlefield":
        return []
    turn_seq = _current_turn_sequence(host_or_query)
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, Mapping):
        return []
    raw = annotations.get(GLORFINDEL_ANNOTATION_KEY)
    if not isinstance(raw, list):
        return []
    return [
        dict(entry)
        for entry in raw
        if isinstance(entry, Mapping)
        and entry.get("turn_sequence") == turn_seq
        and entry.get("object_id") == getattr(card, "object_id", None)
    ]


def glorfindel_pt_bonus(host_or_query: Any, card: Any) -> tuple[int, int]:
    """Return cumulative ``(+power, +toughness)`` from Glorfindel triggers this turn."""
    buffs = glorfindel_active_buffs(host_or_query, card)
    return (sum(int(b.get("power_bonus", 1)) for b in buffs), sum(int(b.get("toughness_bonus", 1)) for b in buffs))


def glorfindel_must_be_blocked(host_or_query: Any, card: Any) -> bool:
    """Return True if Glorfindel must be blocked this turn if able."""
    return any(b.get("mode") == GLORFINDEL_MODE_MUST_BE_BLOCKED for b in glorfindel_active_buffs(host_or_query, card))


def glorfindel_cant_be_blocked_by_more_than_one(host_or_query: Any, card: Any) -> bool:
    """Return True if Glorfindel can't be blocked by more than one creature this turn."""
    return any(
        b.get("mode") == GLORFINDEL_MODE_CANT_BE_BLOCKED_BY_MORE_THAN_ONE
        for b in glorfindel_active_buffs(host_or_query, card)
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GlorfindelDauntlessRescuerIntent:
    """Applies Glorfindel's chosen blocking mode and +1/+1 until end of turn."""

    actor: str
    source_ref: str
    stack_ref: str
    mode: str
    turn_sequence: int
    instruction_pointer: int = 0
    reason: str = "glorfindel_dauntless_rescuer_trigger"


@dataclass(frozen=True)
class GorbagOfMinasMorgulIntent:
    """Optionally sacrifices a Goblin or Orc and executes the chosen modal reward."""

    actor: str
    source_ref: str
    stack_ref: str
    subject_ref: str
    action: str
    mode: str
    turn_sequence: int
    instruction_pointer: int = 0
    reason: str = "gorbag_of_minas_morgul_trigger"


P2_B6_28_INTENT_TYPES = (
    GlorfindelDauntlessRescuerIntent,
    GorbagOfMinasMorgulIntent,
)


# ---------------------------------------------------------------------------
# Stack binders
# ---------------------------------------------------------------------------

def bind_p2_b6_28_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    """Bind ``p2_b6_28`` operations on stack resolution."""
    op = raw_effect.get("op")
    if op not in P2_B6_28_OPS:
        return None
    controller = str(getattr(item, "controller", ""))
    source_oid = getattr(item, "source_object_id", None)
    source_card = _card_by_object_id_or_ref(host, str(source_oid)) if source_oid else None
    source_ref = str(getattr(source_card, "ref", "")) if source_card is not None else str(raw_effect.get("source_ref", ""))
    bound: dict[str, Any] = {
        **dict(raw_effect),
        "player": controller,
        "source_ref": source_ref,
        "stack_ref": str(getattr(item, "ref", "")),
        "turn_sequence": _current_turn_sequence(host),
    }
    if op in (GORBAG_OP, GORBAG_MODE_OP):
        subject = _resolve_trigger_subject(host, item, raw_effect)
        if subject is not None:
            bound["subject_ref"] = str(getattr(subject, "ref", ""))
    return bound


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_glorfindel(sink: Any, intent: GlorfindelDauntlessRescuerIntent) -> tuple[str, tuple[str, ...]]:
    if intent.mode not in GLORFINDEL_MODES:
        raise SemanticNodeError(f"Unsupported Glorfindel mode: {intent.mode!r}")
    state = _resolve_state(sink)
    card = _card_by_object_id_or_ref(sink, intent.source_ref)
    if card is None or getattr(card, "zone", None) != "battlefield":
        _log_event(
            sink,
            intent.actor,
            GLORFINDEL_EVENT,
            f"{GLORFINDEL_NAME} trigger had no permanent on the battlefield to modify.",
            {
                "stack_ref": intent.stack_ref,
                "source_ref": intent.source_ref,
                "mode": intent.mode,
                "applied": False,
                "turn_sequence": intent.turn_sequence,
            },
        )
        return intent.actor, ()

    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, dict):
        annotations = {}
        setattr(card, "annotations", annotations)
    buffs = annotations.get(GLORFINDEL_ANNOTATION_KEY)
    if not isinstance(buffs, list):
        buffs = []
        annotations[GLORFINDEL_ANNOTATION_KEY] = buffs

    entry = {
        "object_id": str(getattr(card, "object_id", "")),
        "source_ref": str(getattr(card, "ref", intent.source_ref)),
        "stack_ref": intent.stack_ref,
        "mode": intent.mode,
        "power_bonus": 1,
        "toughness_bonus": 1,
        "turn_sequence": intent.turn_sequence,
        "duration": "until_end_of_turn",
    }
    buffs.append(entry)

    riders = _ensure_player_stats_list(state, intent.actor, GLORFINDEL_STATS_KEY)
    riders.append(dict(entry))

    _log_event(
        sink,
        intent.actor,
        GLORFINDEL_EVENT,
        f"{GLORFINDEL_NAME} gets +1/+1 until end of turn ({intent.mode}).",
        {
            "stack_ref": intent.stack_ref,
            "source_ref": str(getattr(card, "ref", intent.source_ref)),
            "mode": intent.mode,
            "power_bonus": 1,
            "toughness_bonus": 1,
            "applied": True,
            "turn_sequence": intent.turn_sequence,
        },
    )
    return intent.actor, (str(getattr(card, "ref", intent.source_ref)),)


def _execute_gorbag(sink: Any, intent: GorbagOfMinasMorgulIntent) -> tuple[str, tuple[str, ...]]:
    state = _resolve_state(sink)
    if intent.action != GORBAG_OPTION_SACRIFICE:
        _log_event(
            sink,
            intent.actor,
            GORBAG_DECLINED_EVENT,
            f"Declined to sacrifice for {GORBAG_NAME}.",
            {
                "stack_ref": intent.stack_ref,
                "source_ref": intent.source_ref,
                "subject_ref": intent.subject_ref,
                "action": intent.action,
                "turn_sequence": intent.turn_sequence,
            },
        )
        return intent.actor, ()

    if intent.mode not in GORBAG_MODES:
        raise SemanticNodeError(f"Unsupported Gorbag mode: {intent.mode!r}")

    subject = _card_by_object_id_or_ref(sink, intent.subject_ref)
    if (
        subject is None
        or getattr(subject, "zone", None) != "battlefield"
        or getattr(subject, "controller", None) != intent.actor
        or not _is_goblin_or_orc(sink, subject)
    ):
        _log_event(
            sink,
            intent.actor,
            GORBAG_DECLINED_EVENT,
            f"Subject for {GORBAG_NAME} could not be sacrificed.",
            {
                "stack_ref": intent.stack_ref,
                "source_ref": intent.source_ref,
                "subject_ref": intent.subject_ref,
                "sacrificed": False,
                "turn_sequence": intent.turn_sequence,
            },
        )
        return intent.actor, ()

    sacrificed = _move_to_graveyard(sink, subject)
    if not sacrificed:
        _log_event(
            sink,
            intent.actor,
            GORBAG_DECLINED_EVENT,
            f"Sacrifice failed for {GORBAG_NAME}.",
            {
                "stack_ref": intent.stack_ref,
                "source_ref": intent.source_ref,
                "subject_ref": intent.subject_ref,
                "sacrificed": False,
                "turn_sequence": intent.turn_sequence,
            },
        )
        return intent.actor, ()

    result_refs: list[str] = []
    reward_details: dict[str, Any] = {}
    if intent.mode == GORBAG_MODE_DRAW:
        drawn_ref = _draw_one_card(sink, intent.actor)
        if drawn_ref:
            result_refs.append(drawn_ref)
            reward_details["drawn_ref"] = drawn_ref
    else:
        token = _create_treasure_token(sink, intent.actor, intent.source_ref)
        token_ref = str(getattr(token, "ref", ""))
        if token_ref:
            result_refs.append(token_ref)
            reward_details["token_ref"] = token_ref

    riders = _ensure_player_stats_list(state, intent.actor, GORBAG_STATS_KEY)
    riders.append(
        {
            "stack_ref": intent.stack_ref,
            "source_ref": intent.source_ref,
            "subject_ref": intent.subject_ref,
            "mode": intent.mode,
            "turn_sequence": intent.turn_sequence,
            **reward_details,
        }
    )

    _log_event(
        sink,
        intent.actor,
        GORBAG_EVENT,
        f"Sacrificed {getattr(subject, 'printed_name', intent.subject_ref)} for {GORBAG_NAME} ({intent.mode}).",
        {
            "stack_ref": intent.stack_ref,
            "source_ref": intent.source_ref,
            "subject_ref": intent.subject_ref,
            "sacrificed": True,
            "mode": intent.mode,
            "turn_sequence": intent.turn_sequence,
            **reward_details,
        },
    )
    return intent.actor, tuple(result_refs)


def execute_p2_b6_28_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, GlorfindelDauntlessRescuerIntent):
        return _execute_glorfindel(sink, intent)
    if isinstance(intent, GorbagOfMinasMorgulIntent):
        return _execute_gorbag(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b6_28 intent: {type(intent).__name__}")
