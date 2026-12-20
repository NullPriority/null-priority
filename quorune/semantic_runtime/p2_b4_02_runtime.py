"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-122`` (``p2-b4-02``).

Cards covered:
1. Falkenrath Gorger (``26aba6fa-830f-4a7f-8618-488d8e00215a``, SOI)
   - ``Each Vampire creature card you own that isn't on the battlefield has
     madness. The madness cost is equal to its mana cost.``

2. Flood of Tears (``3d92f2e6-27df-4329-b552-cf905f7616ba``, M20)
   - ``Return all nonland permanents to their owners' hands. If you return four
     or more nontoken permanents you control this way, you may put a permanent
     card from your hand onto the battlefield.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..model import Event
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FALKENRATH_GORGER_ORACLE_ID = "26aba6fa-830f-4a7f-8618-488d8e00215a"
FALKENRATH_GORGER_NAME = "Falkenrath Gorger"
FALKENRATH_GORGER_CAPABILITY = "static.falkenrath_gorger.grant_vampire_madness"
FALKENRATH_GORGER_TEMPLATE_ID = "p2-b4-02-falkenrath-gorger-v1"
FALKENRATH_GORGER_DISCARD_OP = "p2_b4_02_falkenrath_gorger_madness_discard"
FALKENRATH_GORGER_MADNESS_OP = "p2_b4_02_falkenrath_gorger_madness_choice"
FALKENRATH_GORGER_DISCARD_HANDLER_ID = "choice.p2_b4_02.falkenrath_gorger_discard.v1"
FALKENRATH_GORGER_MADNESS_HANDLER_ID = "choice.p2_b4_02.falkenrath_gorger_madness.v1"
FALKENRATH_GORGER_DISCARD_EVENT = "p2.b4_02.falkenrath_gorger.madness_discarded"
FALKENRATH_GORGER_CAST_EVENT = "p2.b4_02.falkenrath_gorger.madness_cast"
FALKENRATH_GORGER_GY_EVENT = "p2.b4_02.falkenrath_gorger.madness_to_graveyard"

FLOOD_OF_TEARS_ORACLE_ID = "3d92f2e6-27df-4329-b552-cf905f7616ba"
FLOOD_OF_TEARS_NAME = "Flood of Tears"
FLOOD_OF_TEARS_CAPABILITY = "spell.flood_of_tears.bounce_and_put_permanent"
FLOOD_OF_TEARS_TEMPLATE_ID = "p2-b4-02-flood-of-tears-v1"
FLOOD_OF_TEARS_OP = "p2_b4_02_flood_of_tears"
FLOOD_OF_TEARS_PUT_OP = "p2_b4_02_flood_of_tears_put"
FLOOD_OF_TEARS_HANDLER_ID = "choice.p2_b4_02.flood_of_tears.v1"
FLOOD_OF_TEARS_PUT_HANDLER_ID = "choice.p2_b4_02.flood_of_tears_put.v1"
FLOOD_OF_TEARS_BOUNCE_EVENT = "p2.b4_02.flood_of_tears.bounced"
FLOOD_OF_TEARS_PUT_EVENT = "p2.b4_02.flood_of_tears.put_onto_battlefield"

PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)

P2_B4_02_ORACLE_IDS: dict[str, str] = {
    FALKENRATH_GORGER_NAME: FALKENRATH_GORGER_ORACLE_ID,
    FLOOD_OF_TEARS_NAME: FLOOD_OF_TEARS_ORACLE_ID,
}

P2_B4_02_OPS: frozenset[str] = frozenset(
    {
        FALKENRATH_GORGER_DISCARD_OP,
        FALKENRATH_GORGER_MADNESS_OP,
        FLOOD_OF_TEARS_OP,
        FLOOD_OF_TEARS_PUT_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(host: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    state = getattr(host, "state", None)
    if state is None:
        return None
    return next(
        (card for card in state.cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_record(host: Any, card: Any) -> Any | None:
    fn = getattr(host, "card_record", None)
    if callable(fn):
        try:
            return fn(card)
        except Exception:
            return None
    db = getattr(host, "db", None)
    if db is not None and callable(getattr(db, "lookup", None)):
        name = getattr(card, "printed_name", None)
        if isinstance(name, str) and name:
            return db.lookup(name)
    return None


def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    rec = _card_record(host, card)
    if rec is not None:
        tl = getattr(rec, "type_line", None)
        if isinstance(tl, str) and tl.strip():
            return tl
    return ""


def _card_mana_cost(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                mc = data.get("mana_cost")
                if isinstance(mc, str):
                    return mc
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        mc = ann.get("mana_cost")
        if isinstance(mc, str):
            return mc
    rec = _card_record(host, card)
    if rec is not None:
        mc = getattr(rec, "mana_cost", None)
        if isinstance(mc, str):
            return mc
    return ""


def _card_is_token(card: Any) -> bool:
    if bool(getattr(card, "is_token", False)):
        return True
    if getattr(card, "object_kind", "card") == "token":
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and bool(ann.get("is_token")):
        return True
    return False


def _card_is_vampire_creature(host: Any, card: Any) -> bool:
    if _card_is_token(card):
        return False
    tl = _card_type_line(host, card)
    types, subtypes, _supertypes = type_parts(tl)
    return "creature" in types and "vampire" in subtypes


def _card_is_permanent_card(host: Any, card: Any) -> bool:
    if _card_is_token(card):
        return False
    tl = _card_type_line(host, card)
    types, _subtypes, _supertypes = type_parts(tl)
    return bool(types & PERMANENT_TYPES)


def _card_is_nonland_permanent(host: Any, card: Any) -> bool:
    if getattr(card, "zone", None) != "battlefield":
        return False
    tl = _card_type_line(host, card)
    types, _subtypes, _supertypes = type_parts(tl)
    return "land" not in types


def _record_annotation(sink: Any, payload: Mapping[str, Any]) -> None:
    state = getattr(sink, "state", None)
    if state is None:
        return
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        anns.append(dict(payload))


def _emit_log(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
        return
    state = getattr(sink, "state", None)
    if state is None:
        return
    events = getattr(state, "events", None)
    if isinstance(events, list):
        events.append(
            Event(
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=getattr(state, "turn_sequence", 0),
            )
        )


def _move_card_safely(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
    reason: str = "",
) -> Any:
    """Move ``card`` using the canonical engine/ZoneTransitionOwner API."""
    if destination == "exile" and exiling_controller is not None:
        zto = getattr(sink, "_zone_transition_owner", None)
        if zto is not None and callable(getattr(zto, "move_card", None)):
            return zto.move_card(
                card.object_id,
                destination,
                controller=controller,
                exiling_controller=exiling_controller,
                reason=reason,
            )
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        kwargs: dict[str, Any] = {"reason": reason}
        if controller is not None:
            kwargs["controller"] = controller
        return move_fn(card.object_id, destination, **kwargs)

    # Minimal fallback for stub sinks in isolated unit tests.
    state = getattr(sink, "state", None)
    if state is not None:
        old_ctrl = getattr(card, "controller", None) or getattr(card, "owner", None)
        old_zone = getattr(card, "zone", None)
        if old_ctrl in state.players and old_zone in state.players[old_ctrl].zones:
            zlist = state.players[old_ctrl].zones[old_zone]
            if card.object_id in zlist:
                zlist.remove(card.object_id)
        new_ctrl = controller if controller is not None else getattr(card, "owner", old_ctrl)
        if new_ctrl in state.players and destination in state.players[new_ctrl].zones:
            if not (destination == "hand" and _card_is_token(card)):
                state.players[new_ctrl].zones[destination].append(card.object_id)
        card.zone = destination
        if destination == "battlefield":
            card.controller = new_ctrl
    return card


def _record_rider_stat(sink: Any, player_id: str, key: str, value: Any) -> None:
    """Store CR 400.7 riders on ``PlayerState.stats`` when available."""
    state = getattr(sink, "state", None)
    if state is None:
        return
    player = state.players.get(player_id)
    if player is None:
        return
    stats = getattr(player, "stats", None)
    if isinstance(stats, dict):
        stats[key] = value


def _get_rider_stat(host: Any, player_id: str, key: str, default: Any = None) -> Any:
    state = getattr(host, "state", None)
    if state is None:
        return default
    player = state.players.get(player_id)
    if player is None:
        return default
    stats = getattr(player, "stats", None)
    if isinstance(stats, Mapping):
        return stats.get(key, default)
    return default


# ---------------------------------------------------------------------------
# Card 1: Falkenrath Gorger — static madness grant helpers
# ---------------------------------------------------------------------------

def falkenrath_gorger_on_battlefield(host: Any, controller: str) -> bool:
    """Return True if ``controller`` controls a Falkenrath Gorger on the battlefield."""
    state = getattr(host, "state", None)
    if state is None:
        return False
    for card in state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        oracle_id = getattr(card, "oracle_id", None)
        name = getattr(card, "printed_name", None)
        if oracle_id == FALKENRATH_GORGER_ORACLE_ID or name == FALKENRATH_GORGER_NAME:
            return True
    return False


def card_has_granted_madness(host: Any, card: Any, controller: str) -> bool:
    """Return True if Falkenrath Gorger grants madness to ``card`` for ``controller``.

    CR 702.35 / Gorger oracle text:
    "Each Vampire creature card you own that isn't on the battlefield has madness.
    The madness cost is equal to its mana cost."
    """
    if card is None:
        return False
    if not falkenrath_gorger_on_battlefield(host, controller):
        return False
    if getattr(card, "owner", None) != controller:
        return False
    if getattr(card, "zone", None) == "battlefield":
        return False
    return _card_is_vampire_creature(host, card)


def granted_madness_cost(host: Any, card: Any, controller: str) -> str | None:
    """Return the madness mana cost string granted by Falkenrath Gorger, or None."""
    if not card_has_granted_madness(host, card, controller):
        return None
    cost = _card_mana_cost(host, card)
    return cost if cost else None


def eligible_madness_discard_refs(host: Any, controller: str) -> tuple[str, ...]:
    """Return refs of Vampire creature cards in ``controller``'s hand granted madness."""
    if not falkenrath_gorger_on_battlefield(host, controller):
        return ()
    state = getattr(host, "state", None)
    if state is None:
        return ()
    refs: list[str] = []
    for card in state.cards.values():
        if getattr(card, "zone", None) != "hand":
            continue
        if getattr(card, "owner", None) != controller:
            continue
        if _card_is_vampire_creature(host, card):
            ref = getattr(card, "ref", None)
            if isinstance(ref, str) and ref:
                refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Card 2: Flood of Tears — query helpers
# ---------------------------------------------------------------------------

def permanent_card_refs_in_hand(host: Any, player_id: str) -> tuple[str, ...]:
    """Return refs of all permanent cards in ``player_id``'s hand."""
    state = getattr(host, "state", None)
    if state is None:
        return ()
    refs: list[str] = []
    for card in state.cards.values():
        if getattr(card, "zone", None) != "hand":
            continue
        if getattr(card, "owner", None) != player_id:
            continue
        if _card_is_permanent_card(host, card):
            ref = getattr(card, "ref", None)
            if isinstance(ref, str) and ref:
                refs.append(ref)
    return tuple(refs)


def flood_of_tears_rider_key(source_ref: str) -> str:
    return f"p2_b4_02.flood_of_tears.returned_nontoken:{source_ref}"


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FalkenrathGorgerMadnessDiscardIntent:
    actor: str
    source_ref: str
    card_ref: str


@dataclass(frozen=True, slots=True)
class FalkenrathGorgerMadnessResolveIntent:
    actor: str
    source_ref: str
    card_ref: str
    decision: str  # "cast" or "graveyard"
    madness_cost: str


@dataclass(frozen=True, slots=True)
class FloodOfTearsBounceIntent:
    actor: str
    source_ref: str


@dataclass(frozen=True, slots=True)
class FloodOfTearsPutIntent:
    actor: str
    source_ref: str
    chosen_ref: str | None


P2_B4_02_INTENT_TYPES: tuple[type, ...] = (
    FalkenrathGorgerMadnessDiscardIntent,
    FalkenrathGorgerMadnessResolveIntent,
    FloodOfTearsBounceIntent,
    FloodOfTearsPutIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_falkenrath_gorger_discard_intent(
    sink: Any, intent: FalkenrathGorgerMadnessDiscardIntent
) -> tuple[str, dict[str, Any]]:
    card = _card_by_ref(sink, intent.card_ref)
    if card is None or getattr(card, "zone", None) != "hand":
        raise SemanticNodeError(
            f"Falkenrath Gorger madness discard card {intent.card_ref!r} is not in hand"
        )
    madness_cost = granted_madness_cost(sink, card, intent.actor)
    if madness_cost is None:
        raise SemanticNodeError(
            f"Card {intent.card_ref!r} does not have madness granted by {FALKENRATH_GORGER_NAME}"
        )

    _move_card_safely(
        sink,
        card,
        "exile",
        controller=intent.actor,
        exiling_controller=intent.actor,
        reason="falkenrath_gorger_madness_discard",
    )
    rider_key = f"p2_b4_02.madness_exiled:{intent.card_ref}"
    _record_rider_stat(
        sink,
        intent.actor,
        rider_key,
        {
            "source_ref": intent.source_ref,
            "card_ref": intent.card_ref,
            "madness_cost": madness_cost,
        },
    )
    turn_seq = getattr(sink.state, "turn_sequence", 0)
    details = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "card_ref": intent.card_ref,
        "card_name": getattr(card, "printed_name", None),
        "madness_cost": madness_cost,
        "destination": "exile",
    }
    _record_annotation(
        sink,
        {
            "kind": "p2_b4_02_falkenrath_gorger_discard",
            "turn_sequence": turn_seq,
            **details,
        },
    )
    _emit_log(
        sink,
        intent.actor,
        FALKENRATH_GORGER_DISCARD_EVENT,
        (
            f"{FALKENRATH_GORGER_NAME}: {intent.actor} discarded "
            f"{getattr(card, 'printed_name', intent.card_ref)} into exile "
            f"(madness cost {madness_cost})."
        ),
        details,
    )
    return intent.actor, details


def execute_falkenrath_gorger_resolve_intent(
    sink: Any, intent: FalkenrathGorgerMadnessResolveIntent
) -> tuple[str, dict[str, Any]]:
    if intent.decision not in {"cast", "graveyard"}:
        raise SemanticNodeError(
            f"Invalid Falkenrath Gorger madness decision: {intent.decision!r}"
        )
    card = _card_by_ref(sink, intent.card_ref)
    if card is None or getattr(card, "zone", None) != "exile":
        raise SemanticNodeError(
            f"Falkenrath Gorger madness card {intent.card_ref!r} is not in exile"
        )

    turn_seq = getattr(sink.state, "turn_sequence", 0)
    rider_key = f"p2_b4_02.madness_exiled:{intent.card_ref}"
    if intent.decision == "cast":
        _move_card_safely(
            sink,
            card,
            "stack",
            controller=intent.actor,
            reason="falkenrath_gorger_madness_cast",
        )
        _record_rider_stat(sink, intent.actor, rider_key, None)
        details = {
            "source_ref": intent.source_ref,
            "controller": intent.actor,
            "card_ref": intent.card_ref,
            "card_name": getattr(card, "printed_name", None),
            "madness_cost": intent.madness_cost,
            "decision": "cast",
            "destination": "stack",
        }
        _record_annotation(
            sink,
            {
                "kind": "p2_b4_02_falkenrath_gorger_cast",
                "turn_sequence": turn_seq,
                **details,
            },
        )
        _emit_log(
            sink,
            intent.actor,
            FALKENRATH_GORGER_CAST_EVENT,
            (
                f"{FALKENRATH_GORGER_NAME}: {intent.actor} cast "
                f"{getattr(card, 'printed_name', intent.card_ref)} for madness cost "
                f"{intent.madness_cost}."
            ),
            details,
        )
        return intent.actor, details

    _move_card_safely(
        sink,
        card,
        "graveyard",
        controller=getattr(card, "owner", intent.actor),
        reason="falkenrath_gorger_madness_declined",
    )
    _record_rider_stat(sink, intent.actor, rider_key, None)
    details = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "card_ref": intent.card_ref,
        "card_name": getattr(card, "printed_name", None),
        "madness_cost": intent.madness_cost,
        "decision": "graveyard",
        "destination": "graveyard",
    }
    _record_annotation(
        sink,
        {
            "kind": "p2_b4_02_falkenrath_gorger_graveyard",
            "turn_sequence": turn_seq,
            **details,
        },
    )
    _emit_log(
        sink,
        intent.actor,
        FALKENRATH_GORGER_GY_EVENT,
        (
            f"{FALKENRATH_GORGER_NAME}: {intent.actor} put "
            f"{getattr(card, 'printed_name', intent.card_ref)} into their graveyard."
        ),
        details,
    )
    return intent.actor, details


def execute_flood_of_tears_bounce_intent(
    sink: Any, intent: FloodOfTearsBounceIntent
) -> tuple[str, dict[str, Any]]:
    state = getattr(sink, "state", None)
    if state is None:
        raise SemanticNodeError("Flood of Tears requires game state")

    to_bounce = [
        card
        for card in list(state.cards.values())
        if _card_is_nonland_permanent(sink, card)
    ]

    bounced_refs: list[str] = []
    returned_nontoken_controlled = 0
    returned_token_controlled = 0
    for card in to_bounce:
        is_token = _card_is_token(card)
        prev_ctrl = getattr(card, "controller", None)
        owner = getattr(card, "owner", prev_ctrl)
        if prev_ctrl == intent.actor:
            if is_token:
                returned_token_controlled += 1
            else:
                returned_nontoken_controlled += 1
        _move_card_safely(
            sink,
            card,
            "hand",
            controller=owner,
            reason="flood_of_tears_bounce",
        )
        ref = getattr(card, "ref", None)
        if isinstance(ref, str) and ref:
            bounced_refs.append(ref)

    qualifies_for_put = returned_nontoken_controlled >= 4
    _record_rider_stat(
        sink,
        intent.actor,
        flood_of_tears_rider_key(intent.source_ref),
        {
            "returned_nontoken_controlled": returned_nontoken_controlled,
            "returned_token_controlled": returned_token_controlled,
            "qualifies_for_put": qualifies_for_put,
            "bounced_refs": tuple(bounced_refs),
        },
    )

    turn_seq = getattr(state, "turn_sequence", 0)
    details = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "bounced_count": len(bounced_refs),
        "bounced_refs": bounced_refs,
        "returned_nontoken_controlled": returned_nontoken_controlled,
        "returned_token_controlled": returned_token_controlled,
        "qualifies_for_put": qualifies_for_put,
    }
    _record_annotation(
        sink,
        {
            "kind": "p2_b4_02_flood_of_tears_bounce",
            "turn_sequence": turn_seq,
            **details,
        },
    )
    _emit_log(
        sink,
        intent.actor,
        FLOOD_OF_TEARS_BOUNCE_EVENT,
        (
            f"{FLOOD_OF_TEARS_NAME}: returned {len(bounced_refs)} nonland permanent(s) "
            f"({returned_nontoken_controlled} nontoken controlled by {intent.actor}; "
            f"qualifies={qualifies_for_put})."
        ),
        details,
    )
    return intent.actor, details


def execute_flood_of_tears_put_intent(
    sink: Any, intent: FloodOfTearsPutIntent
) -> tuple[str, dict[str, Any]]:
    state = getattr(sink, "state", None)
    if state is None:
        raise SemanticNodeError("Flood of Tears put requires game state")

    rider = _get_rider_stat(
        sink, intent.actor, flood_of_tears_rider_key(intent.source_ref)
    )
    if not isinstance(rider, Mapping) or not rider.get("qualifies_for_put"):
        raise SemanticNodeError(
            "Flood of Tears put requires four or more nontoken permanents returned"
        )

    chosen_ref = intent.chosen_ref
    put_succeeded = False
    chosen_name: str | None = None
    if chosen_ref is not None:
        card = _card_by_ref(sink, chosen_ref)
        if card is None or getattr(card, "zone", None) != "hand":
            raise SemanticNodeError(
                f"Flood of Tears chosen card {chosen_ref!r} is not in hand"
            )
        if getattr(card, "owner", None) != intent.actor:
            raise SemanticNodeError(
                f"Flood of Tears chosen card {chosen_ref!r} is not owned by {intent.actor}"
            )
        if not _card_is_permanent_card(sink, card):
            raise SemanticNodeError(
                f"Flood of Tears chosen card {chosen_ref!r} is not a permanent card"
            )
        _move_card_safely(
            sink,
            card,
            "battlefield",
            controller=intent.actor,
            reason="flood_of_tears_put",
        )
        put_succeeded = True
        chosen_name = getattr(card, "printed_name", None)

    _record_rider_stat(
        sink, intent.actor, flood_of_tears_rider_key(intent.source_ref), None
    )

    turn_seq = getattr(state, "turn_sequence", 0)
    details = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "chosen_ref": chosen_ref,
        "chosen_name": chosen_name,
        "put_succeeded": put_succeeded,
    }
    _record_annotation(
        sink,
        {
            "kind": "p2_b4_02_flood_of_tears_put",
            "turn_sequence": turn_seq,
            **details,
        },
    )
    _emit_log(
        sink,
        intent.actor,
        FLOOD_OF_TEARS_PUT_EVENT,
        (
            f"{FLOOD_OF_TEARS_NAME}: {intent.actor} put {chosen_name or chosen_ref} "
            f"onto the battlefield."
            if put_succeeded
            else f"{FLOOD_OF_TEARS_NAME}: {intent.actor} declined to put a permanent card onto the battlefield."
        ),
        details,
    )
    return intent.actor, details


def execute_p2_b4_02_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, FalkenrathGorgerMadnessDiscardIntent):
        return execute_falkenrath_gorger_discard_intent(sink, intent)
    if isinstance(intent, FalkenrathGorgerMadnessResolveIntent):
        return execute_falkenrath_gorger_resolve_intent(sink, intent)
    if isinstance(intent, FloodOfTearsBounceIntent):
        return execute_flood_of_tears_bounce_intent(sink, intent)
    if isinstance(intent, FloodOfTearsPutIntent):
        return execute_flood_of_tears_put_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_02 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_02_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_02_OPS:
        return None
    if raw_effect.get("p2_b4_02_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b4_02_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    return bound
