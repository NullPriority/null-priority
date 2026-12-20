"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-219`` (``p2-b5-39``).

Cards covered:
1. Donnie & April, Adorkable Duo (``7b33368f-0668-4233-8bbf-725c66c771cb``)
   - ``When Donnie & April enter, choose one or both. Each mode must target a
     different player.``
     - ``Target player draws two cards.``
     - ``Target player returns an artifact, instant, or sorcery card from their
       graveyard to their hand.``

2. Leo's Guidance (``f386bca6-a08e-462b-b1d9-c3b03929c68d``)
   - ``Put a +1/+1 counter on each of up to three target creatures. Untap them.``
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

DONNIE_APRIL_ORACLE_ID = "7b33368f-0668-4233-8bbf-725c66c771cb"
DONNIE_APRIL_NAME = "Donnie & April, Adorkable Duo"
DONNIE_APRIL_CAPABILITY = "trigger.etb.donnie_april_modal_different_players"
DONNIE_APRIL_TEMPLATE_ID = "p2-b5-39-donnie-april-adorkable-duo-v1"
DONNIE_APRIL_OP = "p2_b5_39_donnie_april"
DONNIE_APRIL_HANDLER_ID = "choice.p2_b5_39.donnie_april.v1"
DONNIE_APRIL_DRAW_EVENT = "p2.b5_39.donnie_april.draw_resolved"
DONNIE_APRIL_RETURN_OP = "p2_b5_39_donnie_april_return"
DONNIE_APRIL_RETURN_HANDLER_ID = "choice.p2_b5_39.donnie_april_return.v1"
DONNIE_APRIL_RETURN_EVENT = "p2.b5_39.donnie_april.return_resolved"
DONNIE_APRIL_MODE_DRAW = "draw_two"
DONNIE_APRIL_MODE_RETURN = "return_card"
DONNIE_APRIL_MODES: tuple[str, ...] = (
    DONNIE_APRIL_MODE_DRAW,
    DONNIE_APRIL_MODE_RETURN,
)
DONNIE_APRIL_RETURN_TYPES: frozenset[str] = frozenset({"artifact", "instant", "sorcery"})
DONNIE_APRIL_DRAW_COUNT = 2

LEOS_GUIDANCE_ORACLE_ID = "f386bca6-a08e-462b-b1d9-c3b03929c68d"
LEOS_GUIDANCE_NAME = "Leo's Guidance"
LEOS_GUIDANCE_CAPABILITY = "spell.leos_guidance.counters_and_untap_up_to_three"
LEOS_GUIDANCE_TEMPLATE_ID = "p2-b5-39-leos-guidance-v1"
LEOS_GUIDANCE_OP = "p2_b5_39_leos_guidance"
LEOS_GUIDANCE_HANDLER_ID = "choice.p2_b5_39.leos_guidance.v1"
LEOS_GUIDANCE_EVENT = "p2.b5_39.leos_guidance.resolved"
LEOS_GUIDANCE_MAX_TARGETS = 3
LEOS_GUIDANCE_COUNTER_NAME = "+1/+1"

P2_B5_39_ORACLE_IDS: dict[str, str] = {
    DONNIE_APRIL_NAME: DONNIE_APRIL_ORACLE_ID,
    LEOS_GUIDANCE_NAME: LEOS_GUIDANCE_ORACLE_ID,
}

P2_B5_39_OPS: frozenset[str] = frozenset(
    {
        DONNIE_APRIL_OP,
        DONNIE_APRIL_RETURN_OP,
        LEOS_GUIDANCE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .p2_runtime_helpers_1 import shared_resolve_state_87928090 as _resolve_state


from .p2_runtime_helpers_2 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence


from .p2_runtime_helpers_2 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .p2_runtime_helpers_3 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref


from .p2_runtime_helpers_1 import shared_card_controller_0e92d43a as _card_controller


from .p2_runtime_helpers_1 import shared_card_owner_b8fc6491 as _card_owner


from .p2_runtime_helpers_1 import shared_on_battlefield_b40dc9a3 as _on_battlefield


from .p2_runtime_helpers_2 import shared_in_graveyard_4c762151 as _in_graveyard


from .p2_runtime_helpers_1 import shared_resolve_card_db_d6935d21 as _resolve_card_db


from .p2_runtime_helpers_2 import shared_lookup_card_record_f7917812 as _lookup_card_record


from .p2_runtime_helpers_3 import shared_card_type_line_53d94f30 as _card_type_line


from .p2_runtime_helpers_3 import shared_card_has_any_type_3882a08e as _card_has_any_type


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    return _card_has_any_type(host_or_query, card, frozenset({"creature"}))


from .p2_runtime_helpers_3 import shared_log_event_69e6ee2a as _log_event


def _move_card_to_owner_hand(sink: Any, card: Any) -> bool:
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
        owner.move_card(object_id, "hand", controller=card_owner)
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


def _draw_cards(sink: Any, player_seat: str, count: int) -> list[str]:
    """Draw up to ``count`` cards for ``player_seat`` and return drawn refs."""
    if count <= 0:
        return []
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(player_seat)
    if pstate is None:
        return []
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return []
    library = zones.get("library")
    if not isinstance(library, list):
        return []
    drawn_refs: list[str] = []
    cards = getattr(state, "cards", None) or {}
    for _ in range(count):
        if not library:
            break
        oid = library[-1]
        card = cards.get(oid) or _card_by_object_id_or_ref(state, str(oid))
        if card is None:
            library.pop()
            continue
        if _move_card_to_owner_hand(sink, card):
            drawn_refs.append(str(getattr(card, "ref", oid)))
        else:
            break
    return drawn_refs


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_player_seats(host_or_query: Any) -> tuple[str, ...]:
    """Return in-game player seats in APNAP order."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or ())
    active = str(getattr(state, "active_player", "") or "")
    if turn_order and active in turn_order:
        ordered = apnap_order(turn_order, active)
    else:
        ordered = tuple(str(s) for s in players.keys())
    result: list[str] = []
    for seat in ordered:
        s = str(seat)
        pstate = players.get(s)
        if pstate is not None and getattr(pstate, "in_game", True) and s not in result:
            result.append(s)
    return tuple(result)


def legal_returnable_graveyard_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of artifact, instant, or sorcery cards in ``seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_graveyard(card):
            continue
        if _card_owner(card) != seat:
            continue
        if _card_has_any_type(host_or_query, card, DONNIE_APRIL_RETURN_TYPES):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def validate_donnie_april_modes(
    host_or_query: Any,
    modes: tuple[str, ...],
    draw_target: str | None,
    return_target: str | None,
) -> tuple[bool, str]:
    """Validate mode selection and player targeting for Donnie & April."""
    if not modes:
        return False, f"Must choose one or both modes for {DONNIE_APRIL_NAME}"
    if len(set(modes)) != len(modes):
        return False, f"Modes must be distinct for {DONNIE_APRIL_NAME}"
    for m in modes:
        if m not in DONNIE_APRIL_MODES:
            return False, f"Illegal mode for {DONNIE_APRIL_NAME}: {m}"

    seats = set(legal_player_seats(host_or_query))
    has_draw = DONNIE_APRIL_MODE_DRAW in modes
    has_return = DONNIE_APRIL_MODE_RETURN in modes

    if has_draw:
        if not draw_target or draw_target not in seats:
            return False, f"Illegal draw target player for {DONNIE_APRIL_NAME}: {draw_target!r}"
    if has_return:
        if not return_target or return_target not in seats:
            return False, f"Illegal return target player for {DONNIE_APRIL_NAME}: {return_target!r}"
    if has_draw and has_return and draw_target == return_target:
        return False, f"Each mode of {DONNIE_APRIL_NAME} must target a different player"
    return True, ""


def validate_leos_guidance_targets(
    host_or_query: Any,
    target_refs: tuple[str, ...],
) -> tuple[bool, str]:
    """Validate up to three distinct creature targets for Leo's Guidance."""
    if len(target_refs) > LEOS_GUIDANCE_MAX_TARGETS:
        return False, f"Choose at most {LEOS_GUIDANCE_MAX_TARGETS} targets for {LEOS_GUIDANCE_NAME}"
    if len(set(target_refs)) != len(target_refs):
        return False, f"Targets must be distinct for {LEOS_GUIDANCE_NAME}"
    legal = set(legal_creature_refs(host_or_query))
    for ref in target_refs:
        if ref not in legal:
            return False, f"Illegal creature target for {LEOS_GUIDANCE_NAME}: {ref}"
    return True, ""


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DonnieAprilDrawIntent:
    actor: str
    source_ref: str
    target_player: str
    modes: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class DonnieAprilReturnIntent:
    actor: str
    source_ref: str
    target_player: str
    card_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class LeosGuidanceIntent:
    actor: str
    source_ref: str
    target_refs: tuple[str, ...]
    turn_sequence: int


P2_B5_39_INTENT_TYPES = (
    DonnieAprilDrawIntent,
    DonnieAprilReturnIntent,
    LeosGuidanceIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_39_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_39_OPS:
        return None
    if raw_effect.get("p2_b5_39_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_39_version for {op}")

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
        if op == DONNIE_APRIL_OP:
            for key in ("modes", "draw_target", "return_target", "return_card_ref"):
                if key not in bound and key in item_ctx:
                    val = item_ctx.get(key)
                    bound[key] = list(val) if isinstance(val, (list, tuple)) else val
        elif op == DONNIE_APRIL_RETURN_OP:
            for key in ("target_player", "return_card_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx.get(key)
        elif op == LEOS_GUIDANCE_OP:
            if "target_refs" not in bound and "target_refs" in item_ctx:
                bound["target_refs"] = list(item_ctx.get("target_refs") or ())

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_donnie_april_draw(
    sink: Any,
    intent: DonnieAprilDrawIntent,
) -> tuple[str, dict[str, Any]]:
    drawn_refs: list[str] = []
    if DONNIE_APRIL_MODE_DRAW in intent.modes and intent.target_player:
        drawn_refs = _draw_cards(sink, intent.target_player, DONNIE_APRIL_DRAW_COUNT)

    details = {
        "source_ref": intent.source_ref,
        "modes": list(intent.modes),
        "target_player": intent.target_player,
        "drawn_refs": drawn_refs,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        DONNIE_APRIL_DRAW_EVENT,
        f"{DONNIE_APRIL_NAME}: {intent.target_player} drew {len(drawn_refs)} card(s)",
        details,
    )
    return intent.actor, details


def _execute_donnie_april_return(
    sink: Any,
    intent: DonnieAprilReturnIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    returned_ref: str | None = None
    if intent.card_ref and intent.target_player:
        card = _card_by_object_id_or_ref(state, intent.card_ref)
        if (
            card is not None
            and _in_graveyard(card)
            and _card_owner(card) == intent.target_player
            and _card_has_any_type(sink, card, DONNIE_APRIL_RETURN_TYPES)
            and _move_card_to_owner_hand(sink, card)
        ):
            returned_ref = str(getattr(card, "ref", intent.card_ref))

    details = {
        "source_ref": intent.source_ref,
        "target_player": intent.target_player,
        "returned_ref": returned_ref,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.target_player or intent.actor,
        DONNIE_APRIL_RETURN_EVENT,
        (
            f"{DONNIE_APRIL_NAME}: {intent.target_player} returned {returned_ref} to hand"
            if returned_ref
            else f"{DONNIE_APRIL_NAME}: no card returned from {intent.target_player}'s graveyard"
        ),
        details,
    )
    return intent.target_player or intent.actor, details


def _execute_leos_guidance(
    sink: Any,
    intent: LeosGuidanceIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    affected_refs: list[str] = []
    skipped_refs: list[str] = []

    for ref in intent.target_refs:
        card = _card_by_object_id_or_ref(state, ref)
        if card is None or not _on_battlefield(card) or not _card_is_creature(sink, card):
            skipped_refs.append(ref)
            continue
        counters = getattr(card, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            card.counters = counters
        counters[LEOS_GUIDANCE_COUNTER_NAME] = int(counters.get(LEOS_GUIDANCE_COUNTER_NAME, 0)) + 1
        card.tapped = False
        affected_refs.append(str(getattr(card, "ref", ref)))

    details = {
        "source_ref": intent.source_ref,
        "affected_refs": affected_refs,
        "skipped_refs": skipped_refs,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        LEOS_GUIDANCE_EVENT,
        f"{LEOS_GUIDANCE_NAME}: put a +1/+1 counter on and untapped {len(affected_refs)} creature(s)",
        details,
    )
    return intent.actor, details


def execute_p2_b5_39_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DonnieAprilDrawIntent):
        return _execute_donnie_april_draw(sink, intent)
    if isinstance(intent, DonnieAprilReturnIntent):
        return _execute_donnie_april_return(sink, intent)
    if isinstance(intent, LeosGuidanceIntent):
        return _execute_leos_guidance(sink, intent)
    raise TypeError(f"Unsupported p2_b5_39 intent type: {type(intent).__name__}")
