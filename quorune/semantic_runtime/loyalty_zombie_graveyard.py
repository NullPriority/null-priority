"""Semantic runtime for loyalty abilities centered on milling, subtype counting,
and turn-duration graveyard spell casting.

Mechanics implemented (generic, reusable, zero card-identity dispatch):
1. ``mill_cards_conditional_subtype_drain`` (CR 606, CR 701.17, CR 704.5b, CR 614.1a):
   - Mills up to ``mill_count`` cards from the top of the controller's library.
   - Respects optional mill-amount and move replacement hooks; a card only counts
     as "milled this way" when it actually enters the graveyard (CR 701.17c).
   - Never causes a game loss from milling an empty or short library (CR 704.5b).
   - If at least one card with ``subtype`` (including Changeling, CR 702.73a) is
     milled into the graveyard this way, each in-game opponent loses ``life_loss``
     life and the controller gains ``life_gain`` life (once, regardless of how many
     matching cards were milled or how many opponents are in the game).
   - Keeps unmilled library cards strictly private (never logged or returned).
2. ``loyalty_subtype_shrink_eot`` (CR 606, CR 608.2h, CR 611.2a, CR 613.4c):
   - Revalidates target creature on the battlefield; fizzles if illegal.
   - Counts permanents with ``subtype`` controlled by ``controller`` at resolution
     time (including tokens and noncreature subtype permanents; excluding opponents'
     permanents, phased-out permanents, and cards in non-battlefield zones).
   - Applies ``-X/-X`` until end of turn.
3. ``grant_turn_subtype_graveyard_cast_permission`` (CR 601.2, CR 601.3, CR 611.2a, CR 404.1):
   - Grants the controller permission to cast any number of spells with ``subtype``
     from their own graveyard until end of turn, including cards put into the
     graveyard later this turn and even if the source permanent leaves the battlefield.
   - Preserves normal timing rules (does not grant flash) and normal mana/additional
     costs (does not waive costs); does not allow playing lands from the graveyard.
   - Expires automatically when ``turn_sequence`` advances.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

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
    shared_move_card_to_graveyard_aed72672 as _move_card_to_graveyard,
)
from .semantic_runtime_helpers_03 import (
    shared_card_by_object_id_or_ref_457fd0d8 as _card_by_oid_or_ref,
    shared_log_event_1bf4bccd as _log_event,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MILL_ZOMBIE_DRAIN_OP = "mill_cards_conditional_subtype_drain"
MILL_ZOMBIE_DRAIN_HANDLER_ID = "choice.loyalty.mill_conditional_subtype_drain.v1"
MILL_ZOMBIE_DRAIN_CAPABILITY = "loyalty.mill_three.zombie_milled_drain"
MILL_ZOMBIE_DRAIN_TEMPLATE_ID = "loyalty-mill-zombie-drain-v1"
MILL_ZOMBIE_DRAIN_EVENT = "loyalty.mill_conditional_subtype_drain.resolved"
MILL_ZOMBIE_DRAIN_STATS_KEY = "loyalty_mill_subtype_drain_records"

LOYALTY_SUBTYPE_SHRINK_OP = "loyalty_subtype_shrink_eot"
LOYALTY_SUBTYPE_SHRINK_HANDLER_ID = "choice.loyalty.subtype_shrink_eot.v1"
LOYALTY_SUBTYPE_SHRINK_EVENT = "loyalty.subtype_shrink_eot.resolved"
LOYALTY_SUBTYPE_SHRINK_STATS_KEY = "loyalty_subtype_shrink_records"

TURN_SUBTYPE_GY_CAST_OP = "grant_turn_subtype_graveyard_cast_permission"
TURN_SUBTYPE_GY_CAST_HANDLER_ID = "choice.loyalty.turn_subtype_graveyard_cast.v1"
TURN_SUBTYPE_GY_CAST_CAPABILITY = "loyalty.graveyard_cast.subtype_spells_this_turn"
TURN_SUBTYPE_GY_CAST_TEMPLATE_ID = "loyalty-cast-subtype-graveyard-this-turn-v1"
TURN_SUBTYPE_GY_CAST_EVENT = "loyalty.turn_subtype_graveyard_cast.granted"
TURN_SUBTYPE_GY_CAST_STATS_KEY = "turn_subtype_graveyard_cast_grants"

LOYALTY_ACTIVATION_USAGE_KEY = "loyalty_activated_this_turn"
DEFAULT_SUBTYPE = "zombie"
DEFAULT_MILL_COUNT = 3
DEFAULT_DRAIN_LIFE_LOSS = 2
DEFAULT_DRAIN_LIFE_GAIN = 2

LOYALTY_SUBTYPE_GRAVEYARD_OPS: frozenset[str] = frozenset(
    {
        MILL_ZOMBIE_DRAIN_OP,
        LOYALTY_SUBTYPE_SHRINK_OP,
        TURN_SUBTYPE_GY_CAST_OP,
    }
)


# ---------------------------------------------------------------------------
# Characteristic & legality helpers
# ---------------------------------------------------------------------------


def card_types_and_subtypes(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str]]:
    """Return lowercased ``(card_types, subtypes)`` using CR 205 ``type_parts``."""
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


def _card_has_changeling(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has Changeling (CR 702.73a, functions in all zones)."""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("changeling")):
            return True
        kws = ann.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).strip().lower() == "changeling" for k in kws):
                return True
    kws_attr = getattr(card, "keywords", None)
    if isinstance(kws_attr, (list, tuple, set, frozenset)):
        if any(str(k).strip().lower() == "changeling" for k in kws_attr):
            return True
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            kws = data.get("keywords")
            if isinstance(kws, (list, tuple, set, frozenset)):
                if any(str(k).strip().lower() == "changeling" for k in kws):
                    return True
    return False


def card_has_subtype_all_zones(
    host_or_query: Any,
    card: Any | None,
    subtype: str = DEFAULT_SUBTYPE,
) -> bool:
    """Return True iff ``card`` has ``subtype`` (or Changeling when creature/kindred)."""
    if card is None:
        return False
    norm = str(subtype or "").strip().lower()
    if not norm:
        return False
    types, subtypes = card_types_and_subtypes(host_or_query, card)
    if norm in subtypes:
        return True
    if ("creature" in types or "kindred" in types or "tribal" in types) and _card_has_changeling(
        host_or_query, card
    ):
        return True
    return False


def card_has_flash(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has intrinsic flash timing (CR 702.8)."""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("flash")):
            return True
        kws = ann.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).strip().lower() == "flash" for k in kws):
                return True
    kws_attr = getattr(card, "keywords", None)
    if isinstance(kws_attr, (list, tuple, set, frozenset)):
        if any(str(k).strip().lower() == "flash" for k in kws_attr):
            return True
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            kws = data.get("keywords")
            if isinstance(kws, (list, tuple, set, frozenset)):
                if any(str(k).strip().lower() == "flash" for k in kws):
                    return True
    return False


def count_controlled_subtype_permanents(
    host_or_query: Any,
    controller: str,
    subtype: str = DEFAULT_SUBTYPE,
) -> int:
    """Count non-phased-out battlefield permanents with ``subtype`` controlled by ``controller``."""
    if not controller:
        return 0
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    total = 0
    for card in cards.values():
        if str(getattr(card, "zone", "") or "").lower() != "battlefield":
            continue
        if bool(getattr(card, "phased_out", False)):
            continue
        ctrl = str(getattr(card, "controller", None) or getattr(card, "owner", "") or "")
        if ctrl != controller:
            continue
        if card_has_subtype_all_zones(host_or_query, card, subtype):
            total += 1
    return total


def legal_battlefield_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of non-phased-out creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if str(getattr(card, "zone", "") or "").lower() != "battlefield":
            continue
        if bool(getattr(card, "phased_out", False)):
            continue
        types, _ = card_types_and_subtypes(host_or_query, card)
        if "creature" not in types:
            continue
        ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")
        if ref:
            refs.append(ref)
    return tuple(sorted(set(refs)))


def _active_grants_for(
    state: Any,
    seat: str,
    subtype: str | None = None,
) -> tuple[dict[str, Any], ...]:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None or not bool(getattr(pstate, "in_game", True)):
        return ()
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return ()
    raw = stats.get(TURN_SUBTYPE_GY_CAST_STATS_KEY)
    if not isinstance(raw, list):
        return ()
    cur_turn = _current_turn_sequence(state)
    norm = str(subtype).strip().lower() if subtype is not None else None
    active: list[dict[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, Mapping):
            continue
        if str(entry.get("controller") or "") != seat:
            continue
        grant_turn = entry.get("turn_sequence")
        if type(grant_turn) is not int or grant_turn != cur_turn:
            continue
        grant_sub = str(entry.get("subtype") or "").strip().lower()
        if not grant_sub:
            continue
        if norm is not None and grant_sub != norm:
            continue
        active.append(dict(entry))
    return tuple(active)


def has_active_turn_subtype_graveyard_cast_grant(
    state: Any,
    seat: str,
    subtype: str = DEFAULT_SUBTYPE,
) -> bool:
    """Return True iff ``seat`` has an active graveyard cast grant for ``subtype`` this turn."""
    return bool(_active_grants_for(state, seat, subtype))


def current_turn_subtype_graveyard_cast_permission(
    state: Any,
    seat: str,
    card: Any,
    *,
    host_or_query: Any = None,
) -> dict[str, Any] | None:
    """Return an impulse-compatible cast permission if an active turn grant covers ``card``.

    Enforces CR 404.1 (only ``seat``'s own graveyard), CR 305.1 (never lands),
    CR 601.2f (normal mana/additional costs still paid), and CR 601.3 (normal timing).
    """
    if card is None:
        return None
    if str(getattr(card, "zone", "") or "").lower() != "graveyard":
        return None
    if str(getattr(card, "owner", "") or "") != seat:
        return None
    if bool(getattr(card, "face_down", False)):
        return None
    if not bool(getattr(card, "is_card_object", True)):
        return None
    active = _active_grants_for(state, seat)
    if not active:
        return None
    query = host_or_query if host_or_query is not None else state
    types, _ = card_types_and_subtypes(query, card)
    # Lands are played, not cast as spells (CR 305.1).
    if "land" in types:
        return None
    for grant in active:
        grant_sub = str(grant.get("subtype") or "").strip().lower()
        if card_has_subtype_all_zones(query, card, grant_sub):
            return {
                "player": seat,
                "zone": "graveyard",
                "without_mana_cost": False,
                "allow_land": False,
                "allow_spell": True,
                "requires_normal_timing": True,
                "turn_sequence": int(grant["turn_sequence"]),
                "source": str(grant.get("source") or ""),
                "subtype": grant_sub,
            }
    return None


def can_cast_subtype_spell_from_graveyard_now(
    host_or_query: Any,
    card: Any,
    seat: str,
    subtype: str = DEFAULT_SUBTYPE,
    *,
    is_main_phase: bool,
    stack_empty: bool,
    has_priority: bool,
    mana_available: int | None = None,
    mana_cost: int | None = None,
    has_flash_permission: bool = False,
) -> tuple[bool, str]:
    """Validate whether ``seat`` may cast ``card`` from graveyard right now under CR 601.2/601.3.

    Returns ``(allowed, reason_code)``.
    """
    state = _resolve_state(host_or_query)
    if not has_priority:
        return False, "no_priority"
    if str(getattr(card, "zone", "") or "").lower() != "graveyard":
        return False, "not_in_graveyard"
    if str(getattr(card, "owner", "") or "") != seat:
        return False, "not_your_graveyard"
    if bool(getattr(card, "face_down", False)):
        return False, "face_down"
    if not bool(getattr(card, "is_card_object", True)):
        return False, "not_a_card"
    types, _ = card_types_and_subtypes(host_or_query, card)
    if "land" in types:
        return False, "land_cannot_be_cast"
    if not card_has_subtype_all_zones(host_or_query, card, subtype):
        return False, "missing_subtype"
    if not has_active_turn_subtype_graveyard_cast_grant(state, seat, subtype):
        return False, "no_active_permission"
    instant_speed = (
        "instant" in types
        or bool(has_flash_permission)
        or card_has_flash(host_or_query, card)
    )
    if not instant_speed:
        if state_active := getattr(state, "active_player", None):
            if str(state_active) != seat:
                return False, "not_active_player_for_sorcery_timing"
        if not is_main_phase:
            return False, "not_main_phase"
        if not stack_empty:
            return False, "stack_not_empty"
    if mana_available is not None and mana_cost is not None:
        if int(mana_available) < int(mana_cost):
            return False, "insufficient_mana"
    return True, "ok"


def pay_loyalty_cost(
    sink: Any,
    source: Any,
    loyalty_delta: int,
) -> tuple[bool, str]:
    """Pay a planeswalker loyalty cost (CR 606.3, 606.4, 704.5i).

    Enforces:
    - source is on the battlefield
    - source has not already had a loyalty ability activated this turn
    - if ``loyalty_delta < 0``, source has at least ``abs(loyalty_delta)`` loyalty counters
    - if loyalty drops to 0, moves source to its owner's graveyard (SBA CR 704.5i)
    """
    state = _resolve_state(sink)
    if source is None:
        return False, "missing_source"
    if str(getattr(source, "zone", "") or "").lower() != "battlefield":
        return False, "source_not_on_battlefield"
    ctrl = str(getattr(source, "controller", None) or getattr(source, "owner", "") or "")
    players = getattr(state, "players", None) or {}
    pstate = players.get(ctrl)
    if pstate is None:
        return False, "missing_controller"
    cur_turn = _current_turn_sequence(state)
    oid = str(getattr(source, "object_id", None) or getattr(source, "ref", "") or "")
    used = _ensure_stats_list(pstate, LOYALTY_ACTIVATION_USAGE_KEY)
    if any(
        isinstance(e, Mapping)
        and str(e.get("object_id") or "") == oid
        and e.get("turn_sequence") == cur_turn
        for e in used
    ):
        return False, "already_activated_this_turn"

    counters = getattr(source, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        setattr(source, "counters", counters)
    current_loyalty = int(counters.get("loyalty", 0) or 0)
    new_loyalty = current_loyalty + int(loyalty_delta)
    if new_loyalty < 0:
        return False, "insufficient_loyalty"
    counters["loyalty"] = new_loyalty
    used.append({"object_id": oid, "turn_sequence": cur_turn, "delta": int(loyalty_delta)})

    # State-based action: planeswalker with 0 loyalty goes to owner's graveyard (CR 704.5i).
    if new_loyalty == 0:
        owner = str(getattr(source, "owner", None) or ctrl)
        _move_card_to_graveyard(sink, source, owner)
    return True, "ok"


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MillConditionalSubtypeDrainIntent:
    """Mill up to ``mill_count`` cards; if >= 1 matches ``subtype``, drain opponents."""

    controller: str
    source_ref: str
    mill_count: int = DEFAULT_MILL_COUNT
    subtype: str = DEFAULT_SUBTYPE
    life_loss: int = DEFAULT_DRAIN_LIFE_LOSS
    life_gain: int = DEFAULT_DRAIN_LIFE_GAIN
    loyalty_delta: int = 1


@dataclass(frozen=True)
class LoyaltySubtypeShrinkIntent:
    """Target creature gets -X/-X until end of turn, where X is controlled ``subtype`` count."""

    controller: str
    source_ref: str
    target_ref: str
    subtype: str = DEFAULT_SUBTYPE
    loyalty_delta: int = -2
    fizzled: bool = False


@dataclass(frozen=True)
class GrantTurnSubtypeGraveyardCastIntent:
    """Grant ``controller`` permission to cast ``subtype`` spells from their graveyard this turn."""

    controller: str
    source_ref: str
    subtype: str = DEFAULT_SUBTYPE
    loyalty_delta: int = -3


LOYALTY_SUBTYPE_GRAVEYARD_INTENT_TYPES: tuple[type[Any], ...] = (
    MillConditionalSubtypeDrainIntent,
    LoyaltySubtypeShrinkIntent,
    GrantTurnSubtypeGraveyardCastIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def _apply_life_change(sink: Any, pstate: Any, seat: str, delta: int, source_ref: str) -> None:
    if delta == 0:
        return
    if delta < 0:
        hook = getattr(sink, "apply_life_loss", None)
        if callable(hook):
            hook(seat, -delta, source_ref=source_ref)
            return
    else:
        hook = getattr(sink, "apply_life_gain", None)
        if callable(hook):
            hook(seat, delta, source_ref=source_ref)
            return
    pstate.life = int(getattr(pstate, "life", 0)) + delta


def execute_mill_conditional_subtype_drain(
    sink: Any,
    intent: MillConditionalSubtypeDrainIntent,
) -> dict[str, Any]:
    """Execute mill-N plus conditional drain if at least one ``subtype`` card is milled."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    ctrl_pstate = players.get(intent.controller)
    subtype = str(intent.subtype or DEFAULT_SUBTYPE).strip().lower()
    requested = max(0, int(intent.mill_count))

    if ctrl_pstate is None:
        return {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "subtype": subtype,
            "mill_requested": requested,
            "mill_effective": 0,
            "milled_refs": [],
            "replaced_refs": [],
            "matching_milled_refs": [],
            "drain_triggered": False,
            "life_lost_per_opponent": 0,
            "opponents_affected": [],
            "life_gained": 0,
            "turn_sequence": _current_turn_sequence(state),
        }

    # Optional CR 614.1a mill-amount replacement hook.
    effective_count = requested
    amount_hook = getattr(sink, "mill_amount_replacement", None)
    if callable(amount_hook):
        effective_count = max(0, int(amount_hook(intent.controller, requested)))

    zones = getattr(ctrl_pstate, "zones", None)
    lib = zones.get("library") if isinstance(zones, dict) else None
    milled_refs: list[str] = []
    replaced_refs: list[str] = []
    matching_milled_refs: list[str] = []

    if isinstance(lib, list) and lib and effective_count > 0:
        to_mill = min(effective_count, len(lib))
        mill_hook = getattr(sink, "mill_card_to_graveyard", None)
        for _ in range(to_mill):
            top_oid = str(lib[-1])
            card = _card_by_oid_or_ref(state, top_oid)
            if card is None:
                lib.pop()
                continue
            ref = str(getattr(card, "ref", "") or top_oid)
            matches_subtype = card_has_subtype_all_zones(sink, card, subtype)
            if callable(mill_hook):
                mill_hook(card, intent.controller)
            else:
                _move_card_to_graveyard(sink, card, intent.controller)
            # CR 701.17c: only cards that actually enter the graveyard count as milled.
            actual_zone = str(getattr(card, "zone", "") or "").lower()
            if actual_zone == "graveyard":
                milled_refs.append(ref)
                if matches_subtype:
                    matching_milled_refs.append(ref)
            else:
                replaced_refs.append(ref)

    drain_triggered = bool(matching_milled_refs)
    opponents_affected: list[str] = []
    life_lost_each = 0
    life_gained = 0

    if drain_triggered:
        life_lost_each = max(0, int(intent.life_loss))
        life_gained = max(0, int(intent.life_gain))
        turn_order = list(getattr(state, "turn_order", None) or players.keys())
        seen_seats: set[str] = set()
        for seat in turn_order:
            if seat in seen_seats or seat == intent.controller:
                continue
            seen_seats.add(seat)
            opp = players.get(seat)
            if opp is None or not bool(getattr(opp, "in_game", True)):
                continue
            _apply_life_change(sink, opp, seat, -life_lost_each, intent.source_ref)
            opponents_affected.append(seat)
        _apply_life_change(sink, ctrl_pstate, intent.controller, life_gained, intent.source_ref)

    # Privacy invariant: only publicly moved refs are recorded; unmilled library cards are never exposed.
    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "subtype": subtype,
        "mill_requested": requested,
        "mill_effective": effective_count,
        "milled_refs": milled_refs,
        "replaced_refs": replaced_refs,
        "matching_milled_refs": matching_milled_refs,
        "drain_triggered": drain_triggered,
        "life_lost_per_opponent": life_lost_each,
        "opponents_affected": opponents_affected,
        "life_gained": life_gained,
        "turn_sequence": _current_turn_sequence(state),
    }
    _ensure_stats_list(ctrl_pstate, MILL_ZOMBIE_DRAIN_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        MILL_ZOMBIE_DRAIN_EVENT,
        (
            f"Milled {len(milled_refs)} card(s) ({len(replaced_refs)} replaced); "
            f"matching {subtype}: {len(matching_milled_refs)}; drain={drain_triggered}"
        ),
        record,
    )
    return record


def execute_loyalty_subtype_shrink(
    sink: Any,
    intent: LoyaltySubtypeShrinkIntent,
) -> dict[str, Any]:
    """Apply -X/-X until end of turn where X is controlled ``subtype`` permanents."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    ctrl_pstate = players.get(intent.controller)
    subtype = str(intent.subtype or DEFAULT_SUBTYPE).strip().lower()
    target = _card_by_ref(state, intent.target_ref) if intent.target_ref else None
    cur_turn = _current_turn_sequence(state)

    target_valid = (
        not intent.fizzled
        and target is not None
        and str(getattr(target, "zone", "") or "").lower() == "battlefield"
        and not bool(getattr(target, "phased_out", False))
        and "creature" in card_types_and_subtypes(sink, target)[0]
    )

    if not target_valid or ctrl_pstate is None:
        record = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "subtype": subtype,
            "x_value": 0,
            "power_delta": 0,
            "toughness_delta": 0,
            "fizzled": True,
            "turn_sequence": cur_turn,
        }
        if ctrl_pstate is not None:
            _ensure_stats_list(ctrl_pstate, LOYALTY_SUBTYPE_SHRINK_STATS_KEY).append(record)
        _log_event(
            sink,
            intent.controller,
            LOYALTY_SUBTYPE_SHRINK_EVENT,
            f"Loyalty subtype shrink fizzled for target {intent.target_ref!r}",
            record,
        )
        return record

    x_value = count_controlled_subtype_permanents(sink, intent.controller, subtype)
    ann = getattr(target, "annotations", None)
    if not isinstance(ann, dict):
        ann = {}
        setattr(target, "annotations", ann)
    eot_mods = ann.get("eot_stat_mods")
    if not isinstance(eot_mods, list):
        eot_mods = []
        ann["eot_stat_mods"] = eot_mods
    eot_mods.append(
        {
            "source_ref": intent.source_ref,
            "power": -x_value,
            "toughness": -x_value,
            "turn_sequence": cur_turn,
        }
    )

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "subtype": subtype,
        "x_value": x_value,
        "power_delta": -x_value,
        "toughness_delta": -x_value,
        "fizzled": False,
        "turn_sequence": cur_turn,
    }
    _ensure_stats_list(ctrl_pstate, LOYALTY_SUBTYPE_SHRINK_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        LOYALTY_SUBTYPE_SHRINK_EVENT,
        f"Target {intent.target_ref} gets -{x_value}/-{x_value} until end of turn ({subtype} count={x_value})",
        record,
    )
    return record


def execute_grant_turn_subtype_graveyard_cast(
    sink: Any,
    intent: GrantTurnSubtypeGraveyardCastIntent,
) -> dict[str, Any]:
    """Grant ``controller`` turn-duration permission to cast ``subtype`` spells from graveyard."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    ctrl_pstate = players.get(intent.controller)
    subtype = str(intent.subtype or DEFAULT_SUBTYPE).strip().lower()
    cur_turn = _current_turn_sequence(state)
    grant = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source": f"turn-subtype-gy-cast:{intent.source_ref}:{cur_turn}",
        "subtype": subtype,
        "turn_sequence": cur_turn,
        "allow_land": False,
        "without_mana_cost": False,
        "requires_normal_timing": True,
    }
    if ctrl_pstate is not None:
        _ensure_stats_list(ctrl_pstate, TURN_SUBTYPE_GY_CAST_STATS_KEY).append(grant)
    _log_event(
        sink,
        intent.controller,
        TURN_SUBTYPE_GY_CAST_EVENT,
        f"{intent.controller} may cast {subtype} spells from their graveyard this turn (turn {cur_turn})",
        grant,
    )
    return grant


def execute_loyalty_subtype_graveyard_intent(sink: Any, intent: Any) -> dict[str, Any]:
    """Dispatch execution for loyalty mill-drain, subtype-shrink, and graveyard-cast intents."""
    if isinstance(intent, MillConditionalSubtypeDrainIntent):
        return execute_mill_conditional_subtype_drain(sink, intent)
    if isinstance(intent, LoyaltySubtypeShrinkIntent):
        return execute_loyalty_subtype_shrink(sink, intent)
    if isinstance(intent, GrantTurnSubtypeGraveyardCastIntent):
        return execute_grant_turn_subtype_graveyard_cast(sink, intent)
    raise SemanticNodeError(
        f"Unsupported loyalty_zombie_graveyard intent: {type(intent).__name__}"
    )


__all__ = [
    "DEFAULT_DRAIN_LIFE_GAIN",
    "DEFAULT_DRAIN_LIFE_LOSS",
    "DEFAULT_MILL_COUNT",
    "DEFAULT_SUBTYPE",
    "LOYALTY_ACTIVATION_USAGE_KEY",
    "LOYALTY_SUBTYPE_GRAVEYARD_INTENT_TYPES",
    "LOYALTY_SUBTYPE_GRAVEYARD_OPS",
    "LOYALTY_SUBTYPE_SHRINK_EVENT",
    "LOYALTY_SUBTYPE_SHRINK_HANDLER_ID",
    "LOYALTY_SUBTYPE_SHRINK_OP",
    "LOYALTY_SUBTYPE_SHRINK_STATS_KEY",
    "MILL_ZOMBIE_DRAIN_CAPABILITY",
    "MILL_ZOMBIE_DRAIN_EVENT",
    "MILL_ZOMBIE_DRAIN_HANDLER_ID",
    "MILL_ZOMBIE_DRAIN_OP",
    "MILL_ZOMBIE_DRAIN_STATS_KEY",
    "MILL_ZOMBIE_DRAIN_TEMPLATE_ID",
    "TURN_SUBTYPE_GY_CAST_CAPABILITY",
    "TURN_SUBTYPE_GY_CAST_EVENT",
    "TURN_SUBTYPE_GY_CAST_HANDLER_ID",
    "TURN_SUBTYPE_GY_CAST_OP",
    "TURN_SUBTYPE_GY_CAST_STATS_KEY",
    "TURN_SUBTYPE_GY_CAST_TEMPLATE_ID",
    "GrantTurnSubtypeGraveyardCastIntent",
    "LoyaltySubtypeShrinkIntent",
    "MillConditionalSubtypeDrainIntent",
    "can_cast_subtype_spell_from_graveyard_now",
    "card_has_flash",
    "card_has_subtype_all_zones",
    "card_types_and_subtypes",
    "count_controlled_subtype_permanents",
    "current_turn_subtype_graveyard_cast_permission",
    "execute_grant_turn_subtype_graveyard_cast",
    "execute_loyalty_subtype_graveyard_intent",
    "execute_loyalty_subtype_shrink",
    "execute_mill_conditional_subtype_drain",
    "has_active_turn_subtype_graveyard_cast_grant",
    "legal_battlefield_creature_refs",
    "pay_loyalty_cost",
]
