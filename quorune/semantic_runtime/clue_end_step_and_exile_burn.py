"""Runtime handlers and intent executors for Briarbridge Patrol and Burn from Within.

Pure mechanic module covering:
1. Briarbridge Patrol — damage-to-creatures investigate trigger (once per combat
   damage step / damage batch) and end-step intervening-if Clue-sacrifice trigger
   (three or more Clues sacrificed anywhere during the turn, including non-token
   Clue artifacts and before Briarbridge Patrol entered the battlefield) that
   optionally puts a creature card from hand onto the battlefield.
2. Burn from Within — X damage to any target; if a creature is dealt damage > 0
   this way, it loses indestructible until end of turn and would be exiled
   instead of dying this turn (for any reason).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
    shared_current_turn_sequence_3606e6e2 as _current_turn_sequence,
)
from .semantic_runtime_helpers_03 import shared_log_event_1bf4bccd as _log_event

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BRIARBRIDGE_PATROL_NAME = "Briarbridge Patrol"
BRIARBRIDGE_PATROL_ORACLE_ID = "784f0ca3-efe1-4e22-aedd-57cba7996fa5"

BRIARBRIDGE_INVESTIGATE_TEMPLATE_ID = "briarbridge-patrol-damage-investigate-v1"
BRIARBRIDGE_INVESTIGATE_OP = "briarbridge_patrol_damage_investigate"
BRIARBRIDGE_INVESTIGATE_HANDLER_ID = "choice.briarbridge_patrol.damage_investigate.v1"
BRIARBRIDGE_INVESTIGATE_CAPABILITY = (
    "trigger.damage_dealt_to_creatures.briarbridge_patrol_investigate"
)
BRIARBRIDGE_INVESTIGATE_EVENT = "briarbridge_patrol.damage_investigate.resolved"
BRIARBRIDGE_INVESTIGATE_STATS_KEY = "briarbridge_patrol_investigate_records"
BRIARBRIDGE_INVESTIGATE_BATCH_KEY = "briarbridge_patrol_damage_batches"

BRIARBRIDGE_END_STEP_TEMPLATE_ID = "briarbridge-patrol-end-step-clue-cheating-v1"
BRIARBRIDGE_END_STEP_OP = "briarbridge_patrol_end_step_put_creature"
BRIARBRIDGE_END_STEP_HANDLER_ID = "choice.briarbridge_patrol.end_step_put_creature.v1"
BRIARBRIDGE_END_STEP_CAPABILITY = (
    "trigger.end_step.briarbridge_patrol_clues_sacrificed_put_creature"
)
BRIARBRIDGE_END_STEP_EVENT = "briarbridge_patrol.end_step_put_creature.resolved"
BRIARBRIDGE_END_STEP_STATS_KEY = "briarbridge_patrol_end_step_records"
CLUE_SACRIFICES_STATS_KEY = "clues_sacrificed_turn_records"
CLUE_SACRIFICE_THRESHOLD = 3

BURN_FROM_WITHIN_NAME = "Burn from Within"
BURN_FROM_WITHIN_ORACLE_ID = "8a1ccbdb-3d89-42fb-a731-6db4241acf24"
BURN_FROM_WITHIN_TEMPLATE_ID = "burn-from-within-exile-burn-v1"
BURN_FROM_WITHIN_OP = "burn_from_within"
BURN_FROM_WITHIN_HANDLER_ID = "choice.burn_from_within.exile_burn.v1"
BURN_FROM_WITHIN_CAPABILITY = (
    "spell.burn_from_within.x_damage_lose_indestructible_exile_on_death"
)
BURN_FROM_WITHIN_EVENT = "burn_from_within.resolved"
BURN_FROM_WITHIN_STATS_KEY = "burn_from_within_records"
INDESTRUCTIBLE_LOST_ANNOTATION_KEY = "lost_indestructible_turn_rider"
EXILE_ON_DEATH_ANNOTATION_KEY = "exile_if_would_die_turn_rider"

CLUE_CHEATING_AND_EXILE_BURN_OPS: frozenset[str] = frozenset(
    {
        BRIARBRIDGE_INVESTIGATE_OP,
        BRIARBRIDGE_END_STEP_OP,
        BURN_FROM_WITHIN_OP,
    }
)


# ---------------------------------------------------------------------------
# Typed intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BriarbridgeInvestigateIntent:
    """Create a Clue token when Briarbridge Patrol deals damage to one or more creatures."""

    controller: str
    source_ref: str
    damaged_creature_refs: tuple[str, ...] = ()
    batch_key: str = ""
    is_combat_damage: bool = True
    token_count: int = 1


@dataclass(frozen=True, slots=True)
class BriarbridgeEndStepPutCreatureIntent:
    """Optionally put a creature card from controller's hand onto the battlefield."""

    controller: str
    source_ref: str
    selected_card_ref: str = ""
    clues_sacrificed_count: int = 0
    turn_sequence: int | None = None


@dataclass(frozen=True, slots=True)
class BurnFromWithinIntent:
    """Deal X damage to any target; creatures dealt >0 damage lose indestructible and exile on death."""

    controller: str
    source_ref: str
    target_kind: str  # "creature" | "player" | "planeswalker" | "battle" | ""
    target_ref: str = ""
    target_seat: str = ""
    amount: int = 0
    prevented_amount: int = 0


# ---------------------------------------------------------------------------
# Type & Clue helpers
# ---------------------------------------------------------------------------


def _card_types_and_subtypes(
    host_or_query: Any, card: Any
) -> tuple[frozenset[str], frozenset[str]]:
    if card is None:
        return frozenset(), frozenset()
    tl = _card_type_line(host_or_query, card)
    if not tl:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            tl = str(getattr(rec, "type_line", "") or "")
    types: set[str] = set()
    subtypes: set[str] = set()
    for face_line in (tl or "").split("//"):
        left, _, right = face_line.partition("\u2014")
        t_parts, _, _ = type_parts(left)
        types.update(str(t).strip().lower() for t in t_parts if t)
        if right:
            for tok in right.replace("-", " ").split():
                clean = tok.strip().lower()
                if clean:
                    subtypes.add(clean)
    return frozenset(types), frozenset(subtypes)


def is_clue_artifact(host_or_query: Any, card: Any | None) -> bool:
    """Return True iff ``card`` is a Clue artifact (token or non-token, CR 205.3g).

    Per Briarbridge Patrol's rulings (37925, 37926): Clue is strictly an artifact
    subtype, and effects referring to a Clue match any Clue artifact, not just
    Clue artifact tokens.
    """
    if card is None:
        return False
    types, subtypes = _card_types_and_subtypes(host_or_query, card)
    if "artifact" in types and "clue" in subtypes:
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        raw_subtypes = ann.get("subtypes")
        if isinstance(raw_subtypes, (list, tuple, set, frozenset)):
            norm_sub = {str(s).strip().lower() for s in raw_subtypes}
            if "clue" in norm_sub:
                raw_types = ann.get("types")
                if isinstance(raw_types, (list, tuple, set, frozenset)):
                    norm_types = {str(t).strip().lower() for t in raw_types}
                    return "artifact" in norm_types
                return "artifact" in types
    return False


def is_creature_card(host_or_query: Any, card: Any | None) -> bool:
    """Return True iff ``card`` has card type creature."""
    if card is None:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def is_planeswalker_card(host_or_query: Any, card: Any | None) -> bool:
    if card is None:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "planeswalker" in types


def is_battle_card(host_or_query: Any, card: Any | None) -> bool:
    if card is None:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "battle" in types


def is_creature_permanent(host_or_query: Any, card: Any | None) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    return is_creature_card(host_or_query, card)


# ---------------------------------------------------------------------------
# Briarbridge Patrol helpers
# ---------------------------------------------------------------------------


def record_clue_sacrifice(
    state_or_sink: Any,
    controller: str,
    *,
    object_id: str,
    card_ref: str = "",
    reason: str = "generic_sacrifice",
    is_token: bool = True,
    turn_sequence: int | None = None,
) -> bool:
    """Record a Clue artifact sacrifice for ``controller`` during the current turn.

    Deduplicates by ``object_id`` per turn so a single Clue cannot be counted
    toward multiple sacrifices/costs (ruling 37923). Tracks sacrifices for any
    reason and regardless of whether Briarbridge Patrol is currently on the
    battlefield (ruling 37924), including non-token Clue artifacts (ruling 37926).
    """
    state = _resolve_state(state_or_sink)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None or not object_id:
        return False
    tseq = (
        _current_turn_sequence(state)
        if turn_sequence is None
        else int(turn_sequence)
    )
    records = _ensure_stats_list(pstate, CLUE_SACRIFICES_STATS_KEY)
    for entry in records:
        if (
            isinstance(entry, Mapping)
            and int(entry.get("turn_sequence", -1)) == tseq
            and str(entry.get("object_id", "")) == str(object_id)
        ):
            return False
    records.append(
        {
            "object_id": str(object_id),
            "card_ref": str(card_ref),
            "reason": str(reason or "generic_sacrifice"),
            "is_token": bool(is_token),
            "turn_sequence": tseq,
        }
    )
    return True


def clues_sacrificed_this_turn(
    host_or_query: Any,
    controller: str,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Count distinct Clue artifacts sacrificed by ``controller`` this turn."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return 0
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return 0
    records = stats.get(CLUE_SACRIFICES_STATS_KEY)
    if not isinstance(records, list):
        return 0
    tseq = (
        _current_turn_sequence(state)
        if turn_sequence is None
        else int(turn_sequence)
    )
    seen: set[str] = set()
    for entry in records:
        if not isinstance(entry, Mapping):
            continue
        if int(entry.get("turn_sequence", -1)) != tseq:
            continue
        oid = str(entry.get("object_id", "") or "")
        if oid:
            seen.add(oid)
    return len(seen)


def briarbridge_end_step_condition_met(
    host_or_query: Any,
    controller: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Intervening-if check (CR 603.4): sacrificed 3+ Clues this turn."""
    return (
        clues_sacrificed_this_turn(
            host_or_query, controller, turn_sequence=turn_sequence
        )
        >= CLUE_SACRIFICE_THRESHOLD
    )


def should_trigger_briarbridge_damage_once(
    state_or_sink: Any,
    source_ref: str,
    damaged_creature_refs: tuple[str, ...] | list[str],
    *,
    batch_key: str = "",
    is_combat_damage: bool = True,
) -> bool:
    """Return True once per damage batch when at least one creature was damaged.

    Per ruling 37927, Briarbridge Patrol's first ability only triggers once per
    combat damage step regardless of how many creatures it deals damage to.
    """
    if not damaged_creature_refs:
        return False
    state = _resolve_state(state_or_sink)
    tseq = _current_turn_sequence(state)
    effective_batch = str(batch_key or "")
    if not effective_batch:
        step = str(getattr(state, "step", "") or "combat_damage")
        phase = str(getattr(state, "phase", "") or "combat")
        kind = "combat" if is_combat_damage else "noncombat"
        effective_batch = f"{tseq}:{phase}:{step}:{kind}:{source_ref}"

    card = _card_by_ref(state_or_sink, source_ref)
    if card is None:
        return True
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = {}
        setattr(card, "annotations", ann)
    seen = ann.setdefault(BRIARBRIDGE_INVESTIGATE_BATCH_KEY, [])
    if not isinstance(seen, list):
        seen = []
        ann[BRIARBRIDGE_INVESTIGATE_BATCH_KEY] = seen
    if effective_batch in seen:
        return False
    seen.append(effective_batch)
    return True


def legal_hand_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of creature cards in ``controller``'s hand."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    hand_ids = set((getattr(pstate, "zones", None) or {}).get("hand") or ())
    refs: list[str] = []
    for card in (getattr(state, "cards", None) or {}).values():
        oid = str(getattr(card, "object_id", "") or "")
        zone = str(getattr(card, "zone", "") or "")
        owner = str(getattr(card, "owner", "") or "")
        in_hand = (oid in hand_ids) or (zone == "hand" and owner == controller)
        if not in_hand:
            continue
        if not is_creature_card(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Burn from Within helpers
# ---------------------------------------------------------------------------


def legal_burn_from_within_targets(
    host_or_query: Any,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return ``(object_refs, player_seats)`` legal for 'any target'."""
    state = _resolve_state(host_or_query)
    obj_refs: list[str] = []
    for card in (getattr(state, "cards", None) or {}).values():
        if str(getattr(card, "zone", "") or "") != "battlefield":
            continue
        if (
            is_creature_card(host_or_query, card)
            or is_planeswalker_card(host_or_query, card)
            or is_battle_card(host_or_query, card)
        ):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                obj_refs.append(ref)
    seats: list[str] = []
    for seat, pstate in (getattr(state, "players", None) or {}).items():
        if getattr(pstate, "in_game", True):
            seats.append(str(seat))
    return tuple(sorted(set(obj_refs))), tuple(sorted(set(seats)))


def has_lost_indestructible_this_turn(
    host_or_query: Any,
    target_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff ``target_ref`` lost indestructible until end of turn."""
    card = _card_by_ref(host_or_query, target_ref)
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return False
    rider = ann.get(INDESTRUCTIBLE_LOST_ANNOTATION_KEY)
    if not isinstance(rider, Mapping):
        return False
    tseq = (
        _current_turn_sequence(host_or_query)
        if turn_sequence is None
        else int(turn_sequence)
    )
    return int(rider.get("turn_sequence", -1)) == tseq and bool(rider.get("active", False))


def should_exile_on_death_this_turn(
    host_or_query: Any,
    target_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff ``target_ref`` must be exiled instead of dying this turn."""
    card = _card_by_ref(host_or_query, target_ref)
    if card is None:
        return False
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return False
    rider = ann.get(EXILE_ON_DEATH_ANNOTATION_KEY)
    if not isinstance(rider, Mapping):
        return False
    tseq = (
        _current_turn_sequence(host_or_query)
        if turn_sequence is None
        else int(turn_sequence)
    )
    return int(rider.get("turn_sequence", -1)) == tseq and bool(rider.get("active", False))


def resolve_death_destination(
    host_or_query: Any,
    card_ref: str,
    *,
    default_destination: str = "graveyard",
    turn_sequence: int | None = None,
) -> str:
    """Apply Burn from Within's replacement effect when a creature would die."""
    if default_destination != "graveyard":
        return default_destination
    if should_exile_on_death_this_turn(
        host_or_query, card_ref, turn_sequence=turn_sequence
    ):
        return "exile"
    return default_destination


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _create_clue_token(sink: Any, state: Any, controller: str, source_ref: str) -> str:
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ""
    seq = len(getattr(state, "cards", {}) or {}) + 1
    oid = f"token-clue-{controller}-{seq}"
    ref = f"ref-clue-{controller}-{seq}"
    while oid in (getattr(state, "cards", None) or {}):
        seq += 1
        oid = f"token-clue-{controller}-{seq}"
        ref = f"ref-clue-{controller}-{seq}"
    from ..entity_models import CardInstance

    clue = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id="token-clue",
        printed_name="Clue",
        marked_damage=0,
        annotations={
            "is_token": True,
            "type_line": "Artifact \u2014 Clue",
            "types": ["artifact"],
            "subtypes": ["clue"],
            "created_by_ref": source_ref,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    state.cards[oid] = clue
    pstate.zones.setdefault("battlefield", []).append(oid)
    return ref


def _execute_briarbridge_investigate(
    sink: Any,
    intent: BriarbridgeInvestigateIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    triggered = should_trigger_briarbridge_damage_once(
        sink,
        intent.source_ref,
        intent.damaged_creature_refs,
        batch_key=intent.batch_key,
        is_combat_damage=intent.is_combat_damage,
    )
    created_refs: list[str] = []
    if triggered:
        for _ in range(max(0, int(intent.token_count))):
            ref = _create_clue_token(sink, state, intent.controller, intent.source_ref)
            if ref:
                created_refs.append(ref)
        reason = "investigated"
    else:
        reason = (
            "no_creatures_damaged"
            if not intent.damaged_creature_refs
            else "already_triggered_this_batch"
        )

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "damaged_creature_refs": list(intent.damaged_creature_refs),
        "batch_key": intent.batch_key,
        "is_combat_damage": bool(intent.is_combat_damage),
        "triggered": triggered,
        "created_clue_refs": created_refs,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, BRIARBRIDGE_INVESTIGATE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BRIARBRIDGE_INVESTIGATE_EVENT,
        f"{BRIARBRIDGE_PATROL_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_briarbridge_end_step(
    sink: Any,
    intent: BriarbridgeEndStepPutCreatureIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tseq = (
        _current_turn_sequence(state)
        if intent.turn_sequence is None
        else int(intent.turn_sequence)
    )
    clues_count = clues_sacrificed_this_turn(
        sink, intent.controller, turn_sequence=tseq
    )
    moved_ref = ""
    if clues_count < CLUE_SACRIFICE_THRESHOLD:
        reason = "intervening_if_not_met"
    elif not intent.selected_card_ref:
        reason = "declined"
    else:
        card = _card_by_ref(sink, intent.selected_card_ref)
        legal = set(legal_hand_creature_refs(sink, intent.controller))
        if card is None or intent.selected_card_ref not in legal:
            reason = "illegal_card_selection"
        else:
            oid = str(getattr(card, "object_id", "") or "")
            pstate = (getattr(state, "players", None) or {}).get(intent.controller)
            if callable(getattr(sink, "active_seats", None)):
                from ..zone_transitions import ZoneTransitionOwner

                ZoneTransitionOwner(sink).move_card(oid, "battlefield")
            else:
                _remove_from_all_zones(state, oid)
                card.zone = "battlefield"
                card.controller = intent.controller
                if pstate is not None:
                    pstate.zones.setdefault("battlefield", []).append(oid)
            moved_ref = intent.selected_card_ref
            reason = "put_creature_onto_battlefield"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "clues_sacrificed_count": clues_count,
        "threshold": CLUE_SACRIFICE_THRESHOLD,
        "selected_card_ref": intent.selected_card_ref,
        "moved_ref": moved_ref,
        "turn_sequence": tseq,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, BRIARBRIDGE_END_STEP_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BRIARBRIDGE_END_STEP_EVENT,
        f"{BRIARBRIDGE_PATROL_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_burn_from_within(
    sink: Any,
    intent: BurnFromWithinIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tseq = _current_turn_sequence(state)
    raw_amount = max(0, int(intent.amount))
    prevented = max(0, int(intent.prevented_amount))
    actual_damage = max(0, raw_amount - prevented)

    lost_indestructible = False
    exile_on_death = False
    reason = "no_damage_dealt"

    if intent.target_kind == "player":
        pstate = (getattr(state, "players", None) or {}).get(intent.target_seat)
        if pstate is None:
            reason = "missing_target_player"
        elif actual_damage > 0:
            pstate.life = int(getattr(pstate, "life", 40)) - actual_damage
            reason = "dealt_damage_to_player"
        else:
            reason = "damage_zero_or_prevented"
    elif intent.target_kind in {"creature", "planeswalker", "battle"}:
        card = _card_by_ref(sink, intent.target_ref)
        if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
            reason = "missing_target_permanent"
        elif actual_damage > 0:
            is_creature = intent.target_kind == "creature" or is_creature_permanent(
                sink, card
            )
            if is_creature:
                card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + actual_damage
                ann = getattr(card, "annotations", None)
                if not isinstance(ann, dict):
                    ann = {}
                    setattr(card, "annotations", ann)
                ann[INDESTRUCTIBLE_LOST_ANNOTATION_KEY] = {
                    "source_ref": intent.source_ref,
                    "controller": intent.controller,
                    "turn_sequence": tseq,
                    "active": True,
                    "until_end_of_turn": True,
                }
                ann[EXILE_ON_DEATH_ANNOTATION_KEY] = {
                    "source_ref": intent.source_ref,
                    "controller": intent.controller,
                    "turn_sequence": tseq,
                    "active": True,
                    "until_end_of_turn": True,
                }
                lost_indestructible = True
                exile_on_death = True
                reason = "dealt_damage_to_creature_with_exile_rider"
            elif intent.target_kind == "planeswalker":
                loyalty = getattr(card, "loyalty", None)
                if loyalty is not None:
                    card.loyalty = max(0, int(loyalty) - actual_damage)
                else:
                    card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + actual_damage
                reason = "dealt_damage_to_planeswalker"
            else:
                card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + actual_damage
                reason = "dealt_damage_to_battle"
        else:
            # Ruling 43566: if no damage is dealt (X is 0 or damage prevented),
            # neither loses indestructible nor exile-on-death applies.
            reason = "damage_zero_or_prevented"
    else:
        reason = "invalid_target_kind"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_kind": intent.target_kind,
        "target_ref": intent.target_ref,
        "target_seat": intent.target_seat,
        "amount": raw_amount,
        "prevented_amount": prevented,
        "actual_damage": actual_damage,
        "lost_indestructible": lost_indestructible,
        "exile_on_death": exile_on_death,
        "turn_sequence": tseq,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, BURN_FROM_WITHIN_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BURN_FROM_WITHIN_EVENT,
        f"{BURN_FROM_WITHIN_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_clue_end_step_and_exile_burn_intent(
    sink: Any, intent: Any
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BriarbridgeInvestigateIntent):
        return _execute_briarbridge_investigate(sink, intent)
    if isinstance(intent, BriarbridgeEndStepPutCreatureIntent):
        return _execute_briarbridge_end_step(sink, intent)
    if isinstance(intent, BurnFromWithinIntent):
        return _execute_burn_from_within(sink, intent)
    raise TypeError(
        f"Unsupported clue_end_step_and_exile_burn intent: {type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_clue_end_step_and_exile_burn_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in CLUE_CHEATING_AND_EXILE_BURN_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == BRIARBRIDGE_INVESTIGATE_OP:
            for key in ("damaged_creature_refs", "batch_key", "is_combat_damage"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == BRIARBRIDGE_END_STEP_OP:
            if "selected_card_ref" not in bound and "selected_card_ref" in item_ctx:
                bound["selected_card_ref"] = item_ctx["selected_card_ref"]
        elif op == BURN_FROM_WITHIN_OP:
            for key in (
                "target_ref",
                "target_seat",
                "target_kind",
                "amount",
                "x_value",
                "prevented_amount",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    return bound
