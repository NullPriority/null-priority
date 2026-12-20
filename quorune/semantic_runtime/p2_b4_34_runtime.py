"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-154`` (``p2-b4-34``).

Cards covered:
1. Road of Return (``0007c283-5b7a-4c00-9ca1-b455c8dff8c3``)
   - ``Choose one —``
   - ``• Return target permanent card from your graveyard to your hand.``
   - ``• Put your commander into your hand from the command zone.``
   - ``Entwine {2}``

2. Runic Repetition (``8ab99b5e-c9e0-45c2-8df2-864ab0ad1caf``)
   - ``Return target exiled card with flashback you own to your hand.``
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ROAD_OF_RETURN_ORACLE_ID = "0007c283-5b7a-4c00-9ca1-b455c8dff8c3"
ROAD_OF_RETURN_NAME = "Road of Return"
ROAD_OF_RETURN_CAPABILITY = (
    "spell.road_of_return.modal_entwine_regrowth_or_commander"
)
ROAD_OF_RETURN_TEMPLATE_ID = "p2-b4-34-road-of-return-v1"
ROAD_OF_RETURN_OP = "p2_b4_34_road_of_return"
ROAD_OF_RETURN_HANDLER_ID = "choice.p2_b4_34.road_of_return.v1"
ROAD_OF_RETURN_EVENT = "p2.b4_34.road_of_return.resolved"
ROAD_OF_RETURN_MODE_GRAVEYARD = "return_permanent_from_graveyard"
ROAD_OF_RETURN_MODE_COMMANDER = "commander_to_hand"
ROAD_OF_RETURN_MODE_BOTH = "both"
ROAD_OF_RETURN_LEGAL_MODES: tuple[str, ...] = (
    ROAD_OF_RETURN_MODE_GRAVEYARD,
    ROAD_OF_RETURN_MODE_COMMANDER,
    ROAD_OF_RETURN_MODE_BOTH,
)

RUNIC_REPETITION_ORACLE_ID = "8ab99b5e-c9e0-45c2-8df2-864ab0ad1caf"
RUNIC_REPETITION_NAME = "Runic Repetition"
RUNIC_REPETITION_CAPABILITY = (
    "spell.runic_repetition.return_exiled_flashback_owned"
)
RUNIC_REPETITION_TEMPLATE_ID = "p2-b4-34-runic-repetition-v1"
RUNIC_REPETITION_OP = "p2_b4_34_runic_repetition"
RUNIC_REPETITION_HANDLER_ID = "choice.p2_b4_34.runic_repetition.v1"
RUNIC_REPETITION_EVENT = "p2.b4_34.runic_repetition.resolved"

P2_B4_34_ORACLE_IDS: dict[str, str] = {
    ROAD_OF_RETURN_NAME: ROAD_OF_RETURN_ORACLE_ID,
    RUNIC_REPETITION_NAME: RUNIC_REPETITION_ORACLE_ID,
}

P2_B4_34_OPS: frozenset[str] = frozenset(
    {
        ROAD_OF_RETURN_OP,
        RUNIC_REPETITION_OP,
    }
)

_PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)
_FLASHBACK_LINE_RE = re.compile(r"^\s*flashback\b", re.IGNORECASE | re.MULTILINE)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _resolve_db(host_or_query: Any) -> Any | None:
    db = getattr(host_or_query, "db", None)
    if db is not None:
        return db
    db = getattr(host_or_query, "card_db", None)
    if db is not None:
        return db
    state = _resolve_state(host_or_query)
    return getattr(state, "card_db", None)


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
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def _card_record(host_or_query: Any, card: Any) -> Any | None:
    if card is None:
        return None
    db = _resolve_db(host_or_query)
    if db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id and hasattr(db, "by_oracle_id"):
        try:
            rec = db.by_oracle_id(oracle_id)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None)
    if name and hasattr(db, "by_name"):
        try:
            return db.by_name(name)
        except Exception:
            return None
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = _card_record(host_or_query, card)
    if rec is not None:
        tl = getattr(rec, "type_line", None)
        if isinstance(tl, str) and tl:
            return tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    return ""


def _is_permanent_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return bool(set(types) & _PERMANENT_TYPES)


def _is_face_down(card: Any) -> bool:
    if bool(getattr(card, "face_down", False)):
        return True
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        if bool(annotations.get("face_down", False)):
            return True
    return False


def _card_has_flashback(host_or_query: Any, card: Any) -> bool:
    if card is None or _is_face_down(card):
        return False
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        if bool(annotations.get("has_flashback", False)):
            return True
        ann_kw = annotations.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            if any(str(k).strip().lower() == "flashback" for k in ann_kw):
                return True
        ann_text = annotations.get("oracle_text")
        if isinstance(ann_text, str) and _FLASHBACK_LINE_RE.search(ann_text):
            return True
    rec = _card_record(host_or_query, card)
    if rec is not None:
        keywords = getattr(rec, "keywords", None)
        if isinstance(keywords, (list, tuple, set, frozenset)):
            if any(str(k).strip().lower() == "flashback" for k in keywords):
                return True
        oracle_text = getattr(rec, "oracle_text", None)
        if isinstance(oracle_text, str) and _FLASHBACK_LINE_RE.search(oracle_text):
            return True
    return False


def _player_zone_cards(state: Any, player_id: str, zone_name: str) -> list[Any]:
    player = state.players.get(player_id)
    if player is None:
        return []
    zone_ids = player.zones.get(zone_name, ())
    cards: list[Any] = []
    for oid in zone_ids:
        card = state.cards.get(oid)
        if card is not None and card.zone == zone_name:
            cards.append(card)
    if cards:
        return cards
    return [
        card
        for card in state.cards.values()
        if card.zone == zone_name and card.owner == player_id
    ]


def legal_graveyard_permanent_cards(
    host_or_query: Any,
    controller: str,
) -> tuple[Any, ...]:
    """Return permanent cards currently in ``controller``'s graveyard."""
    if not controller:
        return ()
    state = _resolve_state(host_or_query)
    seen: set[str] = set()
    result: list[Any] = []
    for card in _player_zone_cards(state, controller, "graveyard"):
        if card.owner != controller:
            continue
        if card.object_id in seen:
            continue
        if _is_permanent_card(host_or_query, card):
            seen.add(card.object_id)
            result.append(card)
    return tuple(result)


def legal_command_zone_commanders(
    host_or_query: Any,
    controller: str,
) -> tuple[Any, ...]:
    """Return commander cards owned by ``controller`` in the command zone."""
    if not controller:
        return ()
    state = _resolve_state(host_or_query)
    player = state.players.get(controller)
    commander_ids = set(getattr(player, "commanders", ()) or ()) if player else set()
    commander_names: set[str] = set()
    for cid in commander_ids:
        c = state.cards.get(cid)
        if c is not None and c.printed_name:
            commander_names.add(c.printed_name)
    seen: set[str] = set()
    result: list[Any] = []
    for card in _player_zone_cards(state, controller, "command"):
        if card.owner != controller:
            continue
        if card.object_id in seen:
            continue
        annotations = getattr(card, "annotations", None) or {}
        is_cmd = (
            card.object_id in commander_ids
            or card.ref in commander_ids
            or bool(getattr(card, "is_commander", False))
            or (isinstance(annotations, Mapping) and bool(annotations.get("is_commander", False)))
        )
        if is_cmd:
            seen.add(card.object_id)
            result.append(card)
    return tuple(result)


def legal_exiled_flashback_cards(
    host_or_query: Any,
    controller: str,
) -> tuple[Any, ...]:
    """Return face-up exiled cards with flashback owned by ``controller``."""
    if not controller:
        return ()
    state = _resolve_state(host_or_query)
    seen: set[str] = set()
    result: list[Any] = []
    for card in state.cards.values():
        if card.zone != "exile":
            continue
        if card.owner != controller:
            continue
        if card.object_id in seen:
            continue
        if _card_has_flashback(host_or_query, card):
            seen.add(card.object_id)
            result.append(card)
    return tuple(result)


def _move_to_hand(sink: Any, card: Any, owner: str) -> None:
    if hasattr(sink, "move_card"):
        try:
            sink.move_card(card.object_id, "hand", controller=owner)
            return
        except Exception as exc:
            if (
                card.zone == "command"
                and type(exc).__name__ == "ReplacementChoiceRequired"
                and hasattr(exc, "pending")
            ):
                from ..replacement.ordering import ReplacementSelection

                pending = exc.pending
                selections = (
                    ReplacementSelection(
                        event_id=pending.event_id,
                        path=pending.path,
                        chooser=pending.choice.chooser,
                        effect_id=None,
                    ),
                )
                sink.move_card(
                    card.object_id,
                    "hand",
                    controller=owner,
                    replacement_selections=selections,
                )
                return
            raise
    state = _resolve_state(sink)
    old_zone = card.zone
    old_player = state.players.get(card.owner)
    if old_player is not None:
        old_list = old_player.zones.get(old_zone)
        if isinstance(old_list, list) and card.object_id in old_list:
            old_list.remove(card.object_id)
    target_player = state.players.get(owner)
    if target_player is not None:
        hand_list = target_player.zones.setdefault("hand", [])
        if card.object_id not in hand_list:
            hand_list.append(card.object_id)
    card.zone = "hand"
    card.controller = owner


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RoadOfReturnIntent:
    actor: str
    source_ref: str
    mode: str
    entwined: bool = False
    target_ref: str = ""
    commander_ref: str = ""


@dataclass(frozen=True, slots=True)
class RunicRepetitionIntent:
    actor: str
    source_ref: str
    target_ref: str = ""


P2_B4_34_INTENT_TYPES: tuple[type, ...] = (
    RoadOfReturnIntent,
    RunicRepetitionIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_road_of_return(sink: Any, intent: RoadOfReturnIntent) -> tuple[str, None]:
    state = _resolve_state(sink)
    actor = intent.actor
    entwined = bool(intent.entwined or intent.mode == ROAD_OF_RETURN_MODE_BOTH)
    do_graveyard = entwined or intent.mode == ROAD_OF_RETURN_MODE_GRAVEYARD
    do_commander = entwined or intent.mode == ROAD_OF_RETURN_MODE_COMMANDER

    returned_graveyard_ref = ""
    returned_commander_ref = ""

    # Mode 1: Return target permanent card from your graveyard to your hand.
    if do_graveyard and intent.target_ref:
        card = _card_by_ref(sink, intent.target_ref)
        if (
            card is not None
            and card.zone == "graveyard"
            and card.owner == actor
            and _is_permanent_card(sink, card)
        ):
            _move_to_hand(sink, card, actor)
            returned_graveyard_ref = str(card.ref)

    # Mode 2: Put your commander into your hand from the command zone.
    if do_commander:
        cmd_card = None
        if intent.commander_ref:
            candidate = _card_by_ref(sink, intent.commander_ref)
            if (
                candidate is not None
                and candidate.zone == "command"
                and candidate.owner == actor
            ):
                cmd_card = candidate
        if cmd_card is None:
            commanders = legal_command_zone_commanders(sink, actor)
            if commanders:
                cmd_card = commanders[0]
        if cmd_card is not None and cmd_card.zone == "command" and cmd_card.owner == actor:
            _move_to_hand(sink, cmd_card, actor)
            returned_commander_ref = str(cmd_card.ref)

    summary_parts: list[str] = []
    if returned_graveyard_ref:
        summary_parts.append(f"returned permanent {returned_graveyard_ref} from graveyard")
    if returned_commander_ref:
        summary_parts.append(f"put commander {returned_commander_ref} into hand")
    if not summary_parts:
        summary_parts.append("no cards moved")

    sink._log(
        actor,
        ROAD_OF_RETURN_EVENT,
        f"{ROAD_OF_RETURN_NAME}: " + "; ".join(summary_parts),
        {
            "card_name": ROAD_OF_RETURN_NAME,
            "source_ref": intent.source_ref,
            "mode": ROAD_OF_RETURN_MODE_BOTH if entwined else intent.mode,
            "entwined": entwined,
            "target_ref": intent.target_ref,
            "returned_graveyard_ref": returned_graveyard_ref,
            "returned_commander_ref": returned_commander_ref,
            "turn_sequence": _current_turn_sequence(state),
        },
    )
    return actor, None


def _execute_runic_repetition(
    sink: Any,
    intent: RunicRepetitionIntent,
) -> tuple[str, None]:
    state = _resolve_state(sink)
    actor = intent.actor
    returned_ref = ""

    if intent.target_ref:
        card = _card_by_ref(sink, intent.target_ref)
        if (
            card is not None
            and card.zone == "exile"
            and card.owner == actor
            and _card_has_flashback(sink, card)
        ):
            _move_to_hand(sink, card, actor)
            returned_ref = str(card.ref)

    summary = (
        f"{RUNIC_REPETITION_NAME}: returned exiled flashback card {returned_ref} to hand"
        if returned_ref
        else f"{RUNIC_REPETITION_NAME}: no legal target returned"
    )
    sink._log(
        actor,
        RUNIC_REPETITION_EVENT,
        summary,
        {
            "card_name": RUNIC_REPETITION_NAME,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "returned_ref": returned_ref,
            "turn_sequence": _current_turn_sequence(state),
        },
    )
    return actor, None


def execute_p2_b4_34_intent(sink: Any, intent: Any) -> tuple[str, None]:
    if isinstance(intent, RoadOfReturnIntent):
        return _execute_road_of_return(sink, intent)
    if isinstance(intent, RunicRepetitionIntent):
        return _execute_runic_repetition(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_34 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_34_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_34_OPS:
        return None
    if raw_effect.get("p2_b4_34_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_34_version for {op}")

    controller = str(getattr(item, "controller", "") or "")
    source_object_id = getattr(item, "source_object_id", None)
    state = _resolve_state(host)
    source_card = state.cards.get(source_object_id) if source_object_id else None
    source_ref = str(getattr(source_card, "ref", "") or getattr(item, "ref", "") or "")

    bound = dict(raw_effect)
    bound["_actor"] = controller
    bound["_source_ref"] = source_ref
    return bound
