"""Semantic runtime for bounce-then-discard and mill-X-drain-per-creature spells.

Cards implemented:
1. Compelling Deterrence (`fb0c9048-73ee-434b-a018-dbfbe32e56f5`, {1}{U}, Instant):
   "Return target nonland permanent to its owner's hand. Then that player discards a card
   if you control a Zombie."
   Rulings enforced:
   - Returned card may be the card discarded; if it is the only card in that player's hand,
     it must be discarded if you control a Zombie.
   - Checks whether you control a Zombie *after* the target nonland permanent is returned to
     its owner's hand (bouncing your only Zombie means no discard occurs).
   - If the target nonland permanent is illegal on resolution, the spell does not resolve:
     nothing is returned and no player discards a card.
2. Liliana's Indignation (`c724dd2e-c62d-4a20-a1b9-54264d0b811a`, {X}{B}, Sorcery):
   "Mill X cards. Target player loses 2 life for each creature card put into your graveyard
   this way."
   Rulings enforced:
   - X may be greater than or equal to the number of cards in your library; having zero cards
     in library does not cause a game loss until instructed to draw a card.
   - If the target player is illegal on resolution, the spell does not resolve and no cards
     are milled.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
    shared_current_turn_sequence_3606e6e2 as _current_turn_sequence,
    shared_move_card_276ac44c as _move_card,
    shared_move_card_to_graveyard_aed72672 as _move_card_to_graveyard,
)
from .semantic_runtime_helpers_03 import (
    shared_card_by_object_id_or_ref_457fd0d8 as _card_by_oid_or_ref,
    shared_log_event_1bf4bccd as _log_event,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

COMPELLING_DETERRENCE_NAME = "Compelling Deterrence"
COMPELLING_DETERRENCE_TEMPLATE_ID = "bounce-discard-compelling-deterrence-v1"
COMPELLING_DETERRENCE_OP = "bounce_nonland_then_owner_discards_if_zombie"
COMPELLING_DETERRENCE_DISCARD_OP = "bounce_discard_owner_card_choice"
COMPELLING_DETERRENCE_HANDLER_ID = "choice.bounce_discard.compelling_deterrence.v1"
COMPELLING_DETERRENCE_DISCARD_HANDLER_ID = "choice.bounce_discard.owner_card_choice.v1"
COMPELLING_DETERRENCE_CAPABILITY = "spell.bounce_nonland.then_owner_discards_if_zombie"
COMPELLING_DETERRENCE_EVENT = "bounce_discard.compelling_deterrence.resolved"
COMPELLING_DETERRENCE_STATS_KEY = "bounce_discard_records"

LILIANAS_INDIGNATION_NAME = "Liliana's Indignation"
LILIANAS_INDIGNATION_TEMPLATE_ID = "mill-drain-lilianas-indignation-v1"
LILIANAS_INDIGNATION_OP = "mill_x_target_player_loses_2_per_creature"
LILIANAS_INDIGNATION_HANDLER_ID = "choice.mill_drain.lilianas_indignation.v1"
LILIANAS_INDIGNATION_CAPABILITY = "spell.mill_x.target_player_loses_2_per_creature"
LILIANAS_INDIGNATION_EVENT = "mill_drain.lilianas_indignation.resolved"
LILIANAS_INDIGNATION_STATS_KEY = "mill_drain_records"

BOUNCE_DISCARD_MILL_DRAIN_OPS: frozenset[str] = frozenset(
    {
        COMPELLING_DETERRENCE_OP,
        COMPELLING_DETERRENCE_DISCARD_OP,
        LILIANAS_INDIGNATION_OP,
    }
)


# ---------------------------------------------------------------------------
# Characteristic helpers
# ---------------------------------------------------------------------------

def card_types_and_subtypes(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str]]:
    """Return lowercased (card_types, subtypes) using CR 205 `type_parts`."""
    types_found: set[str] = set()
    subtypes_found: set[str] = set()
    type_line = _card_type_line(host_or_query, card)
    if type_line:
        for segment in type_line.split("//"):
            seg = segment.strip()
            if not seg:
                continue
            types, subtypes, _ = type_parts(seg)
            types_found.update(t.lower() for t in types)
            subtypes_found.update(s.lower() for s in subtypes)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key, bucket in (
            ("added_types", types_found),
            ("added_subtypes", subtypes_found),
        ):
            raw = ann.get(key)
            if isinstance(raw, (list, tuple, set, frozenset)):
                bucket.update(str(v).strip().lower() for v in raw if str(v).strip())
    return frozenset(types_found), frozenset(subtypes_found)


def is_nonland_permanent(host_or_query: Any, card: Any | None) -> bool:
    """Return True iff `card` is currently a nonland permanent on the battlefield."""
    if card is None or str(getattr(card, "zone", "") or "").lower() != "battlefield":
        return False
    types, _ = card_types_and_subtypes(host_or_query, card)
    return "land" not in types


def is_creature_card(host_or_query: Any, card: Any | None) -> bool:
    """Return True iff `card` has the creature card type."""
    if card is None:
        return False
    types, _ = card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def controller_controls_zombie(host_or_query: Any, seat: str) -> bool:
    """Return True iff `seat` currently controls at least one Zombie permanent."""
    if not seat:
        return False
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "zone", "") or "").lower() != "battlefield":
            continue
        ctrl = str(getattr(card, "controller", None) or getattr(card, "owner", "") or "")
        if ctrl != seat:
            continue
        _, subtypes = card_types_and_subtypes(host_or_query, card)
        if "zombie" in subtypes:
            return True
    return False


def legal_nonland_permanent_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all nonland permanents currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        ref = getattr(card, "ref", None)
        if isinstance(ref, str) and ref and is_nonland_permanent(host_or_query, card):
            refs.append(ref)
    return tuple(sorted(set(refs)))


def legal_owner_hand_refs(host_or_query: Any, owner_seat: str) -> tuple[str, ...]:
    """Return sorted refs of all cards currently in `owner_seat`'s hand."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(owner_seat)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, Mapping):
        return ()
    hand = zones.get("hand") or []
    refs: list[str] = []
    for oid in hand:
        card = _card_by_oid_or_ref(state, str(oid))
        if card is None:
            continue
        if str(getattr(card, "zone", "") or "").lower() != "hand":
            continue
        ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")
        if ref:
            refs.append(ref)
    return tuple(sorted(dict.fromkeys(refs)))


def legal_target_player_seats(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted seats of all players currently in the game."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    seats = [
        str(seat)
        for seat, pstate in players.items()
        if bool(getattr(pstate, "in_game", True))
    ]
    return tuple(sorted(seats))


def extract_single_target_ref(item: Any, effect: Mapping[str, Any]) -> str:
    """Extract an announced target permanent ref from effect or stack item context."""
    for source in (effect, getattr(item, "context", None)):
        if not isinstance(source, Mapping):
            continue
        for key in ("target_ref", "selected_ref"):
            val = source.get(key)
            if isinstance(val, str) and val:
                return val
        targets = source.get("target_refs") or source.get("targets")
        if isinstance(targets, (list, tuple)) and targets:
            first = targets[0]
            if isinstance(first, str) and first:
                return first
            if isinstance(first, Mapping):
                ref = first.get("ref") or first.get("target_ref")
                if isinstance(ref, str) and ref:
                    return ref
    return ""


def extract_target_player_seat(item: Any, effect: Mapping[str, Any]) -> str:
    """Extract an announced target player seat from effect or stack item context."""
    for source in (effect, getattr(item, "context", None)):
        if not isinstance(source, Mapping):
            continue
        for key in ("target_seat", "target_player", "target_player_seat"):
            val = source.get(key)
            if isinstance(val, str) and val:
                return val
    return ""


def extract_x_value(item: Any, effect: Mapping[str, Any]) -> int:
    """Extract non-negative X value from effect, stack item context, or item."""
    for source in (effect, getattr(item, "context", None)):
        if not isinstance(source, Mapping):
            continue
        for key in ("x_value", "x", "X"):
            raw = source.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                return max(0, raw)
    raw_attr = getattr(item, "x_value", None)
    if isinstance(raw_attr, int) and not isinstance(raw_attr, bool):
        return max(0, raw_attr)
    return 0


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BounceNonlandIntent:
    """Return target nonland permanent to its owner's hand, then check Zombie control."""

    controller: str
    source_ref: str
    target_ref: str
    expected_owner: str = ""
    discard_ref: str | None = None
    fizzled: bool = False


@dataclass(frozen=True, slots=True)
class OwnerDiscardIntent:
    """Discard one chosen card from `owner_seat`'s hand to their graveyard."""

    controller: str
    source_ref: str
    owner_seat: str
    discard_ref: str | None = None
    bounced_ref: str = ""
    controls_zombie_after_bounce: bool = False


@dataclass(frozen=True, slots=True)
class MillXDrainCreatureCountIntent:
    """Mill up to X cards; target player loses 2 life per creature card milled."""

    controller: str
    source_ref: str
    target_seat: str
    x_value: int
    fizzled: bool = False


BOUNCE_DISCARD_MILL_DRAIN_INTENT_TYPES: tuple[type, ...] = (
    BounceNonlandIntent,
    OwnerDiscardIntent,
    MillXDrainCreatureCountIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _record_bounce_discard(
    sink: Any,
    *,
    controller: str,
    source_ref: str,
    target_ref: str,
    owner_seat: str,
    bounced: bool,
    controls_zombie_after_bounce: bool,
    discarded_ref: str | None,
    fizzled: bool,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    record: dict[str, Any] = {
        "card_name": COMPELLING_DETERRENCE_NAME,
        "controller": controller,
        "source_ref": source_ref,
        "target_ref": target_ref,
        "owner_seat": owner_seat,
        "bounced": bounced,
        "controls_zombie_after_bounce": controls_zombie_after_bounce,
        "discarded_ref": discarded_ref,
        "fizzled": fizzled,
        "turn_sequence": _current_turn_sequence(state),
    }
    pstate = players.get(controller)
    if pstate is not None:
        _ensure_stats_list(pstate, COMPELLING_DETERRENCE_STATS_KEY).append(record)
    _log_event(
        sink,
        controller,
        COMPELLING_DETERRENCE_EVENT,
        (
            f"{COMPELLING_DETERRENCE_NAME}: fizzled"
            if fizzled
            else (
                f"{COMPELLING_DETERRENCE_NAME}: bounced {target_ref} to {owner_seat}'s hand"
                + (f", discarded {discarded_ref}" if discarded_ref else "")
            )
        ),
        record,
    )
    return record


def execute_bounce_nonland(sink: Any, intent: BounceNonlandIntent) -> dict[str, Any]:
    """Execute the bounce step and evaluate Zombie control strictly *after* leaving play."""
    state = _resolve_state(sink)
    card = _card_by_ref(sink, intent.target_ref) if intent.target_ref else None
    if intent.fizzled or card is None or not is_nonland_permanent(sink, card):
        return _record_bounce_discard(
            sink,
            controller=intent.controller,
            source_ref=intent.source_ref,
            target_ref=intent.target_ref,
            owner_seat=intent.expected_owner,
            bounced=False,
            controls_zombie_after_bounce=False,
            discarded_ref=None,
            fizzled=True,
        )

    owner_seat = str(getattr(card, "owner", None) or intent.expected_owner or intent.controller)
    bounced_ref = str(getattr(card, "ref", "") or intent.target_ref)
    _move_card(sink, card, "hand", controller=owner_seat, tapped=False)

    # Ruling 2: Check whether you control a Zombie *after* the permanent returns to hand.
    has_zombie = controller_controls_zombie(sink, intent.controller)
    discarded_ref: str | None = None
    if has_zombie:
        if intent.discard_ref:
            candidate = _card_by_ref(sink, intent.discard_ref)
            if (
                candidate is not None
                and str(getattr(candidate, "zone", "") or "").lower() == "hand"
                and str(getattr(candidate, "owner", "") or "") == owner_seat
            ):
                _move_card_to_graveyard(sink, candidate, owner_seat)
                discarded_ref = str(getattr(candidate, "ref", "") or intent.discard_ref)
        else:
            hand_refs = legal_owner_hand_refs(sink, owner_seat)
            # Ruling 1: If the returned card is the only card in hand, it must be discarded.
            if len(hand_refs) == 1:
                sole_card = _card_by_oid_or_ref(state, hand_refs[0])
                if sole_card is not None:
                    _move_card_to_graveyard(sink, sole_card, owner_seat)
                    discarded_ref = str(getattr(sole_card, "ref", "") or hand_refs[0])

    return _record_bounce_discard(
        sink,
        controller=intent.controller,
        source_ref=intent.source_ref,
        target_ref=bounced_ref,
        owner_seat=owner_seat,
        bounced=True,
        controls_zombie_after_bounce=has_zombie,
        discarded_ref=discarded_ref,
        fizzled=False,
    )


def execute_owner_discard(sink: Any, intent: OwnerDiscardIntent) -> dict[str, Any]:
    """Execute the owner's discard choice after a bounce when controller controls a Zombie."""
    state = _resolve_state(sink)
    discarded_ref: str | None = None
    if intent.controls_zombie_after_bounce and intent.discard_ref:
        card = _card_by_oid_or_ref(state, intent.discard_ref)
        if (
            card is not None
            and str(getattr(card, "zone", "") or "").lower() == "hand"
            and str(getattr(card, "owner", "") or "") == intent.owner_seat
        ):
            _move_card_to_graveyard(sink, card, intent.owner_seat)
            discarded_ref = str(getattr(card, "ref", "") or intent.discard_ref)

    return _record_bounce_discard(
        sink,
        controller=intent.controller,
        source_ref=intent.source_ref,
        target_ref=intent.bounced_ref,
        owner_seat=intent.owner_seat,
        bounced=True,
        controls_zombie_after_bounce=intent.controls_zombie_after_bounce,
        discarded_ref=discarded_ref,
        fizzled=False,
    )


def execute_mill_x_drain(sink: Any, intent: MillXDrainCreatureCountIntent) -> dict[str, Any]:
    """Mill up to X cards from controller's library; target player loses 2 life per creature."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    target_pstate = players.get(intent.target_seat)
    ctrl_pstate = players.get(intent.controller)

    if (
        intent.fizzled
        or target_pstate is None
        or not bool(getattr(target_pstate, "in_game", True))
        or ctrl_pstate is None
    ):
        record = {
            "card_name": LILIANAS_INDIGNATION_NAME,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_seat": intent.target_seat,
            "x_value": max(0, int(intent.x_value)),
            "milled_refs": [],
            "creature_milled_refs": [],
            "life_lost": 0,
            "fizzled": True,
            "turn_sequence": _current_turn_sequence(state),
        }
        if ctrl_pstate is not None:
            _ensure_stats_list(ctrl_pstate, LILIANAS_INDIGNATION_STATS_KEY).append(record)
        _log_event(
            sink,
            intent.controller,
            LILIANAS_INDIGNATION_EVENT,
            f"{LILIANAS_INDIGNATION_NAME}: fizzled (illegal target player {intent.target_seat!r})",
            record,
        )
        return record

    zones = getattr(ctrl_pstate, "zones", None)
    lib = zones.get("library") if isinstance(zones, dict) else None
    x_val = max(0, int(intent.x_value))

    milled_refs: list[str] = []
    creature_milled_refs: list[str] = []
    if isinstance(lib, list) and lib and x_val > 0:
        # Ruling 1: Milling >= library size simply mills the remaining cards; no game loss.
        to_mill = min(x_val, len(lib))
        for _ in range(to_mill):
            top_oid = str(lib[-1])
            card = _card_by_oid_or_ref(state, top_oid)
            if card is None:
                lib.pop()
                continue
            ref = str(getattr(card, "ref", "") or top_oid)
            is_creature = is_creature_card(sink, card)
            _move_card_to_graveyard(sink, card, intent.controller)
            milled_refs.append(ref)
            if is_creature:
                creature_milled_refs.append(ref)

    life_lost = 2 * len(creature_milled_refs)
    if life_lost > 0:
        target_pstate.life = int(getattr(target_pstate, "life", 0)) - life_lost

    record = {
        "card_name": LILIANAS_INDIGNATION_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_seat": intent.target_seat,
        "x_value": x_val,
        "milled_refs": milled_refs,
        "creature_milled_refs": creature_milled_refs,
        "life_lost": life_lost,
        "fizzled": False,
        "turn_sequence": _current_turn_sequence(state),
    }
    _ensure_stats_list(ctrl_pstate, LILIANAS_INDIGNATION_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        LILIANAS_INDIGNATION_EVENT,
        (
            f"{LILIANAS_INDIGNATION_NAME}: milled {len(milled_refs)} card(s), "
            f"{len(creature_milled_refs)} creature(s); {intent.target_seat} loses {life_lost} life"
        ),
        record,
    )
    return record


def execute_bounce_discard_mill_drain_intent(sink: Any, intent: Any) -> dict[str, Any]:
    """Dispatch execution for bounce-discard and mill-drain intents."""
    if isinstance(intent, BounceNonlandIntent):
        return execute_bounce_nonland(sink, intent)
    if isinstance(intent, OwnerDiscardIntent):
        return execute_owner_discard(sink, intent)
    if isinstance(intent, MillXDrainCreatureCountIntent):
        return execute_mill_x_drain(sink, intent)
    raise SemanticNodeError(
        f"Unsupported bounce_discard_mill_drain intent: {type(intent).__name__}"
    )


__all__ = [
    "BOUNCE_DISCARD_MILL_DRAIN_INTENT_TYPES",
    "BOUNCE_DISCARD_MILL_DRAIN_OPS",
    "COMPELLING_DETERRENCE_CAPABILITY",
    "COMPELLING_DETERRENCE_DISCARD_HANDLER_ID",
    "COMPELLING_DETERRENCE_DISCARD_OP",
    "COMPELLING_DETERRENCE_EVENT",
    "COMPELLING_DETERRENCE_HANDLER_ID",
    "COMPELLING_DETERRENCE_NAME",
    "COMPELLING_DETERRENCE_OP",
    "COMPELLING_DETERRENCE_STATS_KEY",
    "COMPELLING_DETERRENCE_TEMPLATE_ID",
    "LILIANAS_INDIGNATION_CAPABILITY",
    "LILIANAS_INDIGNATION_EVENT",
    "LILIANAS_INDIGNATION_HANDLER_ID",
    "LILIANAS_INDIGNATION_NAME",
    "LILIANAS_INDIGNATION_OP",
    "LILIANAS_INDIGNATION_STATS_KEY",
    "LILIANAS_INDIGNATION_TEMPLATE_ID",
    "BounceNonlandIntent",
    "MillXDrainCreatureCountIntent",
    "OwnerDiscardIntent",
    "card_types_and_subtypes",
    "controller_controls_zombie",
    "execute_bounce_discard_mill_drain_intent",
    "execute_bounce_nonland",
    "execute_mill_x_drain",
    "execute_owner_discard",
    "extract_single_target_ref",
    "extract_target_player_seat",
    "extract_x_value",
    "is_creature_card",
    "is_nonland_permanent",
    "legal_nonland_permanent_refs",
    "legal_owner_hand_refs",
    "legal_target_player_seats",
]
