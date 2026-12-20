"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-206`` (``p2-b5-26``).

Cards covered:
1. Bob, Reluctant HYDRA Agent (``9caa490e-dc28-4069-9ffb-4b1afd8fdd54``)
   - ``Whenever Bob attacks alone, return him to his owner's hand. If you do,
     each opponent loses 2 life and you gain 2 life.``

2. Call Damage Control (``49a32f34-01a9-4f25-bf38-b4d46ca67b2d``)
   - ``Choose up to two. Return those cards from your graveyard to your hand.``
     - ``Target artifact card.``
     - ``Target creature card.``
     - ``Target enchantment card.``
     - ``Target land card.``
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

BOB_ORACLE_ID = "9caa490e-dc28-4069-9ffb-4b1afd8fdd54"
BOB_NAME = "Bob, Reluctant HYDRA Agent"
BOB_CAPABILITY = "trigger.attacks_alone.bounce_self_drain_opponents"
BOB_TEMPLATE_ID = "p2-b5-26-bob-reluctant-hydra-agent-v1"
BOB_OP = "p2_b5_26_bob_reluctant_hydra_agent"
BOB_HANDLER_ID = "choice.p2_b5_26.bob_reluctant_hydra_agent.v1"
BOB_EVENT = "p2.b5_26.bob_reluctant_hydra_agent.resolved"
BOB_LIFE_AMOUNT = 2

CALL_DAMAGE_CONTROL_ORACLE_ID = "49a32f34-01a9-4f25-bf38-b4d46ca67b2d"
CALL_DAMAGE_CONTROL_NAME = "Call Damage Control"
CALL_DAMAGE_CONTROL_CAPABILITY = "spell.call_damage_control.modal_return_graveyard_cards"
CALL_DAMAGE_CONTROL_TEMPLATE_ID = "p2-b5-26-call-damage-control-v1"
CALL_DAMAGE_CONTROL_OP = "p2_b5_26_call_damage_control"
CALL_DAMAGE_CONTROL_HANDLER_ID = "choice.p2_b5_26.call_damage_control.v1"
CALL_DAMAGE_CONTROL_MODE_EVENT = "p2.b5_26.call_damage_control.modes_chosen"

CALL_DAMAGE_CONTROL_RETURN_OP = "p2_b5_26_call_damage_control_return"
CALL_DAMAGE_CONTROL_RETURN_HANDLER_ID = "choice.p2_b5_26.call_damage_control_return.v1"
CALL_DAMAGE_CONTROL_RETURN_EVENT = "p2.b5_26.call_damage_control.cards_returned"

CALL_DAMAGE_CONTROL_MODE_ARTIFACT = "artifact"
CALL_DAMAGE_CONTROL_MODE_CREATURE = "creature"
CALL_DAMAGE_CONTROL_MODE_ENCHANTMENT = "enchantment"
CALL_DAMAGE_CONTROL_MODE_LAND = "land"
CALL_DAMAGE_CONTROL_MODES: tuple[str, ...] = (
    CALL_DAMAGE_CONTROL_MODE_ARTIFACT,
    CALL_DAMAGE_CONTROL_MODE_CREATURE,
    CALL_DAMAGE_CONTROL_MODE_ENCHANTMENT,
    CALL_DAMAGE_CONTROL_MODE_LAND,
)
CALL_DAMAGE_CONTROL_MAX_MODES = 2

P2_B5_26_ORACLE_IDS: dict[str, str] = {
    BOB_NAME: BOB_ORACLE_ID,
    CALL_DAMAGE_CONTROL_NAME: CALL_DAMAGE_CONTROL_ORACLE_ID,
}

P2_B5_26_OPS: frozenset[str] = frozenset(
    {
        BOB_OP,
        CALL_DAMAGE_CONTROL_OP,
        CALL_DAMAGE_CONTROL_RETURN_OP,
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


def _in_graveyard(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "graveyard"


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


def _card_has_type(host_or_query: Any, card: Any, card_type: str) -> bool:
    want = card_type.lower()
    tl = _card_type_line(host_or_query, card)
    if tl and want in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get(f"is_{want}") is True:
            return True
    return False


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


def _return_card_to_owner_hand(sink: Any, card: Any) -> bool:
    """Move ``card`` to its owner's hand (lazily using ``ZoneTransitionOwner``)."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    card_owner = _card_owner(card)
    if not card_owner:
        return False

    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(
            object_id,
            "hand",
            controller=card_owner,
        )
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = _card_controller(card)
    players = getattr(state, "players", None) or {}
    for seat in dict.fromkeys((old_ctrl, card_owner)):
        pstate = players.get(seat)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_list = zones.get(old_zone)
            if isinstance(src_list, list):
                src_list[:] = [
                    x for x in src_list if x != object_id and x != getattr(card, "ref", None)
                ]

    dst_pstate = players.get(card_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            hand_list = zones.setdefault("hand", [])
            if isinstance(hand_list, list) and object_id not in hand_list:
                hand_list.append(object_id)

    card.zone = "hand"
    card.controller = card_owner
    card.tapped = False
    return True


def _opponent_seats_in_order(state: Any, actor: str) -> tuple[str, ...]:
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or ())
    active = str(getattr(state, "active_player", "") or "")
    if turn_order and active in turn_order:
        ordered = apnap_order(turn_order, active)
    else:
        ordered = tuple(str(seat) for seat in players.keys())
    seats: list[str] = []
    for seat in ordered:
        seat_str = str(seat)
        if seat_str == actor:
            continue
        pstate = players.get(seat_str)
        if pstate is not None and getattr(pstate, "in_game", True) and seat_str not in seats:
            seats.append(seat_str)
    return tuple(seats)


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_graveyard_cards_for_mode(
    host_or_query: Any,
    seat: str,
    mode: str,
) -> tuple[str, ...]:
    """Return refs of cards in ``seat``'s graveyard matching ``mode``."""
    if mode not in CALL_DAMAGE_CONTROL_MODES:
        return ()
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_graveyard(card):
            continue
        if _card_owner(card) != seat:
            continue
        if _card_has_type(host_or_query, card, mode):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_graveyard_cards_for_modes(
    host_or_query: Any,
    seat: str,
    modes: tuple[str, ...],
) -> tuple[str, ...]:
    """Return sorted union of legal graveyard card refs across ``modes``."""
    refs: set[str] = set()
    for mode in modes:
        refs.update(legal_graveyard_cards_for_mode(host_or_query, seat, mode))
    return tuple(sorted(refs))


def validate_modes_and_cards(
    host_or_query: Any,
    seat: str,
    modes: tuple[str, ...],
    card_refs: tuple[str, ...],
) -> tuple[bool, str]:
    """Check that ``card_refs`` satisfy the chosen distinct ``modes``."""
    if len(modes) > CALL_DAMAGE_CONTROL_MAX_MODES:
        return False, f"Choose at most {CALL_DAMAGE_CONTROL_MAX_MODES} modes for {CALL_DAMAGE_CONTROL_NAME}"
    if len(set(modes)) != len(modes):
        return False, f"Modes must be distinct for {CALL_DAMAGE_CONTROL_NAME}"
    for mode in modes:
        if mode not in CALL_DAMAGE_CONTROL_MODES:
            return False, f"Illegal mode for {CALL_DAMAGE_CONTROL_NAME}: {mode}"
    if len(card_refs) > len(modes):
        return False, f"Too many targets selected for {CALL_DAMAGE_CONTROL_NAME}"
    if len(set(card_refs)) != len(card_refs):
        return False, f"Targets must be distinct for {CALL_DAMAGE_CONTROL_NAME}"

    if not card_refs:
        return True, ""

    # Check there exists a valid injective assignment from card_refs -> modes
    legal_by_mode = {
        mode: set(legal_graveyard_cards_for_mode(host_or_query, seat, mode))
        for mode in modes
    }
    remaining = list(card_refs)

    def _assign(idx: int, used_modes: set[str]) -> bool:
        if idx >= len(remaining):
            return True
        ref = remaining[idx]
        for mode in modes:
            if mode in used_modes:
                continue
            if ref in legal_by_mode[mode]:
                used_modes.add(mode)
                if _assign(idx + 1, used_modes):
                    return True
                used_modes.remove(mode)
        return False

    if not _assign(0, set()):
        return False, f"Selected cards do not match chosen modes for {CALL_DAMAGE_CONTROL_NAME}"
    return True, ""


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BobReluctantHydraAgentIntent:
    actor: str
    source_ref: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class CallDamageControlIntent:
    actor: str
    source_ref: str
    modes: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class CallDamageControlReturnIntent:
    actor: str
    source_ref: str
    modes: tuple[str, ...]
    card_refs: tuple[str, ...]
    turn_sequence: int


P2_B5_26_INTENT_TYPES = (
    BobReluctantHydraAgentIntent,
    CallDamageControlIntent,
    CallDamageControlReturnIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_26_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_26_OPS:
        return None
    if raw_effect.get("p2_b5_26_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_26_version for {op}")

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
        if op == CALL_DAMAGE_CONTROL_OP:
            if "modes" not in bound and "modes" in item_ctx:
                raw_modes = item_ctx.get("modes") or ()
                bound["modes"] = list(raw_modes)
            if "card_refs" not in bound and "card_refs" in item_ctx:
                raw_refs = item_ctx.get("card_refs") or ()
                bound["card_refs"] = list(raw_refs)
        elif op == CALL_DAMAGE_CONTROL_RETURN_OP:
            if "modes" not in bound and "modes" in item_ctx:
                raw_modes = item_ctx.get("modes") or ()
                bound["modes"] = list(raw_modes)
            if "card_refs" not in bound and "card_refs" in item_ctx:
                raw_refs = item_ctx.get("card_refs") or ()
                bound["card_refs"] = list(raw_refs)

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_bob(
    sink: Any,
    intent: BobReluctantHydraAgentIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    card = _card_by_object_id_or_ref(state, intent.source_ref) if intent.source_ref else None
    returned = False
    life_lost_by: dict[str, int] = {}
    life_gained = 0

    if card is not None and _on_battlefield(card):
        returned = _return_card_to_owner_hand(sink, card)

    if returned:
        players = getattr(state, "players", None) or {}
        for opp in _opponent_seats_in_order(state, actor):
            pstate = players.get(opp)
            if pstate is None:
                continue
            pstate.life = int(getattr(pstate, "life", 0)) - BOB_LIFE_AMOUNT
            life_lost_by[opp] = BOB_LIFE_AMOUNT

        actor_pstate = players.get(actor)
        if actor_pstate is not None:
            actor_pstate.life = int(getattr(actor_pstate, "life", 0)) + BOB_LIFE_AMOUNT
            life_gained = BOB_LIFE_AMOUNT

    details = {
        "source_ref": intent.source_ref,
        "returned": returned,
        "life_lost_by": life_lost_by,
        "life_gained": life_gained,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{BOB_NAME}: returned to owner's hand; each opponent loses {BOB_LIFE_AMOUNT} life "
        f"and {actor} gains {BOB_LIFE_AMOUNT} life"
        if returned
        else f"{BOB_NAME}: no longer on battlefield; not returned"
    )
    _log_event(sink, actor, BOB_EVENT, summary, details)
    return actor, details


def _execute_call_damage_control_modes(
    sink: Any,
    intent: CallDamageControlIntent,
) -> tuple[str, dict[str, Any]]:
    details = {
        "source_ref": intent.source_ref,
        "modes": list(intent.modes),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        CALL_DAMAGE_CONTROL_MODE_EVENT,
        f"{CALL_DAMAGE_CONTROL_NAME}: chose modes {list(intent.modes)}",
        details,
    )
    return intent.actor, details


def _execute_call_damage_control_return(
    sink: Any,
    intent: CallDamageControlReturnIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    returned_refs: list[str] = []
    skipped_refs: list[str] = []

    for ref in intent.card_refs:
        card = _card_by_object_id_or_ref(state, ref)
        if card is None or not _in_graveyard(card) or _card_owner(card) != actor:
            skipped_refs.append(ref)
            continue
        if not any(_card_has_type(sink, card, mode) for mode in intent.modes):
            skipped_refs.append(ref)
            continue
        if _return_card_to_owner_hand(sink, card):
            returned_refs.append(str(getattr(card, "ref", ref)))
        else:
            skipped_refs.append(ref)

    details = {
        "source_ref": intent.source_ref,
        "modes": list(intent.modes),
        "returned_refs": returned_refs,
        "skipped_refs": skipped_refs,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        CALL_DAMAGE_CONTROL_RETURN_EVENT,
        f"{CALL_DAMAGE_CONTROL_NAME}: returned {len(returned_refs)} card(s) to hand",
        details,
    )
    return actor, details


def execute_p2_b5_26_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BobReluctantHydraAgentIntent):
        return _execute_bob(sink, intent)
    if isinstance(intent, CallDamageControlIntent):
        return _execute_call_damage_control_modes(sink, intent)
    if isinstance(intent, CallDamageControlReturnIntent):
        return _execute_call_damage_control_return(sink, intent)
    raise TypeError(f"Unsupported p2_b5_26 intent type: {type(intent).__name__}")
