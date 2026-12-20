"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-151`` (``p2-b4-31``).

Cards covered:
1. Bane of the Living (``c99e4768-192c-49bf-8f51-c204a2248326``)
   - ``Morph {X}{B}{B}`` (CR 107.3c, 702.37, 702.37f)
   - ``When this creature is turned face up, all creatures get -X/-X until end
     of turn.`` (CR 603.2, 611.2c, 613.4c, 702.37f, 708.8)
   Delegates directly to the existing ``resolve_bane_of_the_living`` runtime in
   ``quorune.rules.p2_morph_flip_triggers`` and ``MORPH_TURN_UP_X_ANNOTATION``
   helpers in ``quorune.morph``.

2. Boneyard Parley (``a3d048c8-e8df-4b50-a422-fc94a69f44bb``)
   - ``Exile up to five target creature cards from graveyards. An opponent
     separates those cards into two piles. Put all cards from the pile of your
     choice onto the battlefield under your control and the rest into their
     owners' graveyards.`` (CR 115.1a, 400.7, 608.2c, 700.3)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..morph import (
    MORPH_CAST_METHOD,
    MORPH_TURN_UP_X_ANNOTATION,
    VARIABLE_X_MORPH_CAPABILITY_ID,
    current_morph_turn_up_x,
    morph_turn_up_x_annotation,
)
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BANE_OF_THE_LIVING_ORACLE_ID = "c99e4768-192c-49bf-8f51-c204a2248326"
BANE_OF_THE_LIVING_NAME = "Bane of the Living"
BANE_MORPH_X_OP = "p2_b4_31_bane_of_the_living_morph_x"
BANE_MORPH_X_HANDLER_ID = "choice.p2_b4_31.bane_of_the_living_morph_x.v1"
BANE_MORPH_X_CAPABILITY = VARIABLE_X_MORPH_CAPABILITY_ID
BANE_MORPH_X_EVENT = "p2.b4_31.bane_of_the_living.morph_x"

BANE_TRIGGER_OP = "p2_b4_31_bane_of_the_living_trigger"
BANE_TRIGGER_HANDLER_ID = "choice.p2_b4_31.bane_of_the_living_trigger.v1"
BANE_TRIGGER_CAPABILITY = "trigger.turn_face_up.all_creatures_minus_x"
BANE_TRIGGER_EVENT = "p2.b4_31.bane_of_the_living.trigger_resolved"

BONEYARD_PARLEY_ORACLE_ID = "a3d048c8-e8df-4b50-a422-fc94a69f44bb"
BONEYARD_PARLEY_NAME = "Boneyard Parley"
BONEYARD_PARLEY_OP = "p2_b4_31_boneyard_parley"
BONEYARD_PARLEY_HANDLER_ID = "choice.p2_b4_31.boneyard_parley.v1"
BONEYARD_PARLEY_CAPABILITY = "spell.boneyard_parley.exile_graveyard_piles"
BONEYARD_PARLEY_EXILE_EVENT = "p2.b4_31.boneyard_parley.exiled"
BONEYARD_PARLEY_EVENT = "p2.b4_31.boneyard_parley.resolved"
BONEYARD_PARLEY_PILE_CHOICES: tuple[str, ...] = ("pile_1", "pile_2")
BONEYARD_PARLEY_MAX_TARGETS = 5

P2_B4_31_ORACLE_IDS: dict[str, str] = {
    BANE_OF_THE_LIVING_NAME: BANE_OF_THE_LIVING_ORACLE_ID,
    BONEYARD_PARLEY_NAME: BONEYARD_PARLEY_ORACLE_ID,
}

P2_B4_31_OPS: frozenset[str] = frozenset(
    {
        BANE_MORPH_X_OP,
        BANE_TRIGGER_OP,
        BONEYARD_PARLEY_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _is_nonnegative_int(value: Any) -> bool:
    return type(value) is int and value >= 0


def _card_by_ref(host: Any, ref: str) -> Any | None:
    if not isinstance(ref, str) or not ref:
        return None
    return next(
        (card for card in host.state.cards.values() if card.ref == ref),
        None,
    )


def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = getattr(host, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _is_creature_card(host: Any, card: Any) -> bool:
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def graveyard_creature_refs(host: Any) -> tuple[str, ...]:
    """Return sorted refs of all creature cards currently in any graveyard."""
    refs: list[str] = []
    for card in host.state.cards.values():
        if getattr(card, "zone", None) == "graveyard" and _is_creature_card(host, card):
            refs.append(card.ref)
    refs.sort()
    return tuple(refs)


def ordered_opponents(host: Any, controller: str) -> tuple[str, ...]:
    """Return active opponents in APNAP order starting from the active player."""
    state = host.state
    turn_order = tuple(getattr(state, "turn_order", ()))
    active = getattr(state, "active_player", None) or (turn_order[0] if turn_order else controller)
    ordered = apnap_order(turn_order, active) if turn_order else ()
    opponents: list[str] = []
    players = getattr(state, "players", {})
    for seat in ordered:
        if seat == controller:
            continue
        player = players.get(seat)
        if player is None or not getattr(player, "in_game", True):
            continue
        opponents.append(seat)
    return tuple(opponents)


def _zone_move(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
    reason: str = "effect",
) -> Any:
    """Move a card using ZoneTransitionOwner when available (preserving exiling_controller)."""
    from ..zone_transitions import ZoneTransitionOwner

    zto = ZoneTransitionOwner(sink)
    kwargs: dict[str, Any] = {"reason": reason}
    if controller is not None:
        kwargs["controller"] = controller
    if destination == "exile" and exiling_controller is not None:
        kwargs["exiling_controller"] = exiling_controller
    return zto.move_card(card.object_id, destination, **kwargs)


def _move_simultaneous(
    sink: Any,
    moves: list[tuple[Any, str, str]],
    *,
    reason: str = "effect",
) -> None:
    """Move (card, destination, dest_controller) tuples simultaneously."""
    if not moves:
        return
    from ..zone_transitions import ZoneTransitionOwner

    zto = ZoneTransitionOwner(sink)
    changes = [(card.object_id, dest) for card, dest, _ctrl in moves]
    dest_controllers = {card.object_id: ctrl for card, _dest, ctrl in moves}
    zto.move_cards_simultaneously(
        changes,
        reason=reason,
        destination_controllers=dest_controllers,
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BaneOfTheLivingMorphXIntent:
    controller: str
    source_ref: str
    source_object_id: str | None = None
    announced_x: int = 0


@dataclass(frozen=True, slots=True)
class BaneOfTheLivingTriggerIntent:
    controller: str
    source_ref: str
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    source_stack_ref: str | None = None
    announced_x: int = 0


@dataclass(frozen=True, slots=True)
class BoneyardParleyExileIntent:
    controller: str
    target_refs: tuple[str, ...]
    source_ref: str = ""


@dataclass(frozen=True, slots=True)
class BoneyardParleyIntent:
    controller: str
    opponent: str
    pile_1: tuple[str, ...]
    pile_2: tuple[str, ...]
    chosen_pile: str
    source_ref: str = ""


P2_B4_31_INTENT_TYPES: tuple[type, ...] = (
    BaneOfTheLivingMorphXIntent,
    BaneOfTheLivingTriggerIntent,
    BoneyardParleyExileIntent,
    BoneyardParleyIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_31_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_31_OPS:
        return None
    if raw_effect.get("p2_b4_31_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_31_version for {op}")

    controller = getattr(item, "controller", None)
    if type(controller) is not str or not controller:
        controller = raw_effect.get("_actor") or raw_effect.get("player")
    if type(controller) is not str or not controller:
        raise SemanticNodeError(f"Missing controller for {op}")

    source_ref = ""
    source_object_id = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None)
    source_logical_id: str | None = None
    if isinstance(source_object_id, str) and source_object_id:
        src_card = host.state.cards.get(source_object_id)
        if src_card is not None:
            source_ref = src_card.ref
            source_logical_id = getattr(src_card, "logical_object_id", None)
    if not source_ref:
        raw_src = raw_effect.get("_source_ref")
        if isinstance(raw_src, str) and raw_src:
            source_ref = raw_src
            src_card = _card_by_ref(host, raw_src)
            if src_card is not None:
                source_object_id = src_card.object_id
                source_logical_id = getattr(src_card, "logical_object_id", None)

    bound: dict[str, Any] = {
        **dict(raw_effect),
        "op": op,
        "p2_b4_31_version": 1,
        "player": controller,
        "_actor": controller,
        "_source_ref": source_ref,
        "_source_object_id": source_object_id or "",
        "_source_logical_object_id": source_logical_id or "",
        "_source_stack_ref": getattr(item, "ref", None) or "",
    }

    if op in (BANE_MORPH_X_OP, BANE_TRIGGER_OP):
        announced_x: int | None = None
        if "announced_x" in raw_effect and raw_effect["announced_x"] is not None:
            val = raw_effect["announced_x"]
            if not _is_nonnegative_int(val):
                raise SemanticNodeError("announced_x must be a nonnegative integer")
            announced_x = val
        if announced_x is None and isinstance(item.context, Mapping):
            val = item.context.get("announced_x")
            if _is_nonnegative_int(val):
                announced_x = val
        if announced_x is None and isinstance(source_object_id, str) and source_object_id:
            src_card = host.state.cards.get(source_object_id)
            if src_card is not None:
                announced_x = current_morph_turn_up_x(src_card)
        bound["announced_x"] = announced_x if announced_x is not None else 0

    return bound


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_bane_morph_x(sink: Any, intent: BaneOfTheLivingMorphXIntent) -> tuple[str, dict[str, Any]]:
    x = intent.announced_x
    if not _is_nonnegative_int(x):
        raise SemanticNodeError("announced_x must be a nonnegative integer")
    card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    if card is None and intent.source_ref:
        card = _card_by_ref(sink, intent.source_ref)
    if card is not None and isinstance(getattr(card, "annotations", None), dict):
        if card.annotations.get(MORPH_TURN_UP_X_ANNOTATION) is None:
            card.annotations[MORPH_TURN_UP_X_ANNOTATION] = morph_turn_up_x_annotation(
                card,
                method=MORPH_CAST_METHOD,
                announced_x=x,
            )
    details = {
        "source": intent.source_ref,
        "announced_x": x,
    }
    sink._log(
        intent.controller,
        BANE_MORPH_X_EVENT,
        f"Bane of the Living morph turn-up X={x}.",
        details,
    )
    return intent.controller, details


def _execute_bane_trigger(sink: Any, intent: BaneOfTheLivingTriggerIntent) -> tuple[str, dict[str, Any]]:
    x = intent.announced_x
    if not _is_nonnegative_int(x):
        raise SemanticNodeError("announced_x must be a nonnegative integer")

    card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    if card is None and intent.source_ref:
        card = _card_by_ref(sink, intent.source_ref)

    object_id = intent.source_object_id or (card.object_id if card is not None else "")
    logical_id = (
        intent.source_logical_object_id
        or (getattr(card, "logical_object_id", None) if card is not None else None)
        or object_id
    )
    source_ref = intent.source_ref or (card.ref if card is not None else "")

    from ..rules.p2_morph_flip_triggers import (
        CAPABILITY_ALL_CREATURES_MINUS_X,
        MorphFlipTriggerBinding,
        MorphFlipTriggerKind,
        resolve_bane_of_the_living,
    )

    binding = MorphFlipTriggerBinding(
        kind=MorphFlipTriggerKind.ALL_CREATURES_MINUS_X.value,
        capability_id=CAPABILITY_ALL_CREATURES_MINUS_X,
        controller=intent.controller,
        source_ref=source_ref,
        source_object_id=object_id,
        source_logical_object_id=logical_id,
        announced_x=x,
    )
    affected = resolve_bane_of_the_living(
        sink,
        binding,
        source_stack_ref=intent.source_stack_ref or source_ref,
    )
    details = {
        "source": source_ref,
        "announced_x": x,
        "affected_objects": list(affected),
    }
    sink._log(
        intent.controller,
        BANE_TRIGGER_EVENT,
        f"Bane of the Living: all creatures get -{x}/-{x} until end of turn.",
        details,
    )
    return intent.controller, details


def _execute_boneyard_parley_exile(
    sink: Any,
    intent: BoneyardParleyExileIntent,
) -> tuple[str, dict[str, Any]]:
    exiled: list[str] = []
    for ref in intent.target_refs:
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if getattr(card, "zone", None) != "graveyard":
            continue
        if not _is_creature_card(sink, card):
            continue
        _zone_move(
            sink,
            card,
            "exile",
            exiling_controller=intent.controller,
            reason=BONEYARD_PARLEY_OP,
        )
        exiled.append(card.ref)
    details = {
        "source": intent.source_ref,
        "exiled_refs": exiled,
    }
    sink._log(
        intent.controller,
        BONEYARD_PARLEY_EXILE_EVENT,
        f"Boneyard Parley exiled {len(exiled)} creature card(s) from graveyards.",
        details,
    )
    return intent.controller, details


def _execute_boneyard_parley(
    sink: Any,
    intent: BoneyardParleyIntent,
) -> tuple[str, dict[str, Any]]:
    if intent.chosen_pile not in BONEYARD_PARLEY_PILE_CHOICES:
        raise SemanticNodeError(f"Invalid chosen pile: {intent.chosen_pile!r}")

    chosen_refs = intent.pile_1 if intent.chosen_pile == "pile_1" else intent.pile_2
    rest_refs = intent.pile_2 if intent.chosen_pile == "pile_1" else intent.pile_1

    to_battlefield: list[str] = []
    to_graveyard: list[str] = []
    moves: list[tuple[Any, str, str]] = []

    for ref in chosen_refs:
        card = _card_by_ref(sink, ref)
        if card is None or getattr(card, "zone", None) != "exile":
            continue
        moves.append((card, "battlefield", intent.controller))
        to_battlefield.append(card.ref)

    for ref in rest_refs:
        card = _card_by_ref(sink, ref)
        if card is None or getattr(card, "zone", None) != "exile":
            continue
        owner = getattr(card, "owner", intent.controller)
        moves.append((card, "graveyard", owner))
        to_graveyard.append(card.ref)

    _move_simultaneous(sink, moves, reason=BONEYARD_PARLEY_OP)

    details = {
        "source": intent.source_ref,
        "opponent": intent.opponent,
        "pile_1": list(intent.pile_1),
        "pile_2": list(intent.pile_2),
        "chosen_pile": intent.chosen_pile,
        "returned_to_battlefield": to_battlefield,
        "returned_to_graveyard": to_graveyard,
    }
    sink._log(
        intent.controller,
        BONEYARD_PARLEY_EVENT,
        (
            f"Boneyard Parley: chose {intent.chosen_pile}; "
            f"{len(to_battlefield)} to battlefield, {len(to_graveyard)} to graveyards."
        ),
        details,
    )
    return intent.controller, details


def execute_p2_b4_31_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BaneOfTheLivingMorphXIntent):
        return _execute_bane_morph_x(sink, intent)
    if isinstance(intent, BaneOfTheLivingTriggerIntent):
        return _execute_bane_trigger(sink, intent)
    if isinstance(intent, BoneyardParleyExileIntent):
        return _execute_boneyard_parley_exile(sink, intent)
    if isinstance(intent, BoneyardParleyIntent):
        return _execute_boneyard_parley(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_31 intent: {type(intent).__name__}")
