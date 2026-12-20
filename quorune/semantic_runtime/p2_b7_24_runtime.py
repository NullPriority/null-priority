"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-324`` (``p2-b7-24``).

Cards covered:
1. Sweep Away (Instant, ``{2}{U}``)
   - ``Return target creature to its owner's hand. If that creature is attacking,
     you may put it on top of its owner's library instead.``

2. Elemental Uprising (Instant, ``{1}{G}``)
   - ``Target land you control becomes a 4/4 Elemental creature with haste until
     end of turn. It's still a land. It must be blocked this turn if able.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SWEEP_AWAY_NAME = "Sweep Away"
SWEEP_AWAY_TEMPLATE_ID = "p2-b7-24-sweep-away-v1"
SWEEP_AWAY_OP = "p2_b7_24_sweep_away"
SWEEP_AWAY_HANDLER_ID = "choice.p2_b7_24.sweep_away.v1"
SWEEP_AWAY_CAPABILITY = "spell.sweep_away.bounce_or_top_if_attacking"
SWEEP_AWAY_EVENT = "p2.b7_24.sweep_away.resolved"
SWEEP_AWAY_STATS_KEY = "p2_b7_24_sweep_away_records"
SWEEP_AWAY_DEST_HAND = "hand"
SWEEP_AWAY_DEST_LIBRARY_TOP = "library_top"
SWEEP_AWAY_DESTINATIONS: tuple[str, ...] = (
    SWEEP_AWAY_DEST_HAND,
    SWEEP_AWAY_DEST_LIBRARY_TOP,
)

ELEMENTAL_UPRISING_NAME = "Elemental Uprising"
ELEMENTAL_UPRISING_TEMPLATE_ID = "p2-b7-24-elemental-uprising-v1"
ELEMENTAL_UPRISING_OP = "p2_b7_24_elemental_uprising"
ELEMENTAL_UPRISING_HANDLER_ID = "choice.p2_b7_24.elemental_uprising.v1"
ELEMENTAL_UPRISING_CAPABILITY = "spell.elemental_uprising.animate_land_4_4_haste_must_block"
ELEMENTAL_UPRISING_EVENT = "p2.b7_24.elemental_uprising.resolved"
ELEMENTAL_UPRISING_STATS_KEY = "p2_b7_24_elemental_uprising_records"
ELEMENTAL_UPRISING_ANIMATION_KEY = "p2_b7_24_elemental_uprising"

P2_B7_24_OPS: frozenset[str] = frozenset(
    {
        SWEEP_AWAY_OP,
        ELEMENTAL_UPRISING_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

from .p2_runtime_helpers_1 import shared_resolve_state_87928090 as _resolve_state


from .p2_runtime_helpers_2 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence


from .p2_runtime_helpers_2 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .p2_runtime_helpers_1 import shared_card_record_for_1d70c5ca as _card_record_for


from .p2_runtime_helpers_2 import shared_card_type_line_e0a3a392 as _card_type_line


from .p2_runtime_helpers_3 import shared_card_types_and_subtypes_4639e64a as _card_types_and_subtypes


from .p2_runtime_helpers_1 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list


from .p2_runtime_helpers_3 import shared_log_event_1bf4bccd as _log_event


from .p2_runtime_helpers_1 import shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones


from .p2_runtime_helpers_1 import shared_extract_target_ref_8673c423 as _extract_target_ref


# ---------------------------------------------------------------------------
# Sweep Away helpers
# ---------------------------------------------------------------------------

def is_target_creature(host_or_query: Any, card: Any | None) -> bool:
    """Return True iff ``card`` is currently a creature on the battlefield."""
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def is_creature_attacking(
    host_or_query: Any,
    card: Any | None,
    *,
    explicit_attacking: bool | None = None,
) -> bool:
    """Return True iff ``card`` is currently attacking (CR 508.1)."""
    if explicit_attacking is not None:
        return bool(explicit_attacking)
    if card is None:
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("attacking"):
        return True
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    identifiers = {v for v in (oid, ref) if v}
    if not identifiers:
        return False
    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, Mapping) and (set(str(k) for k in attackers.keys()) & identifiers):
            return True
        if isinstance(attackers, (list, tuple, set, frozenset)):
            for entry in attackers:
                if str(entry) in identifiers:
                    return True
                entry_ref = getattr(entry, "attacker_ref", None) or getattr(entry, "ref", None)
                entry_oid = getattr(entry, "attacker_object_id", None) or getattr(entry, "object_id", None)
                if (entry_ref and str(entry_ref) in identifiers) or (entry_oid and str(entry_oid) in identifiers):
                    return True
    state_attackers = getattr(state, "attackers", None)
    if isinstance(state_attackers, Mapping) and (set(str(k) for k in state_attackers.keys()) & identifiers):
        return True
    if isinstance(state_attackers, (list, tuple, set, frozenset)):
        if any(str(entry) in identifiers for entry in state_attackers):
            return True
    return False


# ---------------------------------------------------------------------------
# Elemental Uprising helpers
# ---------------------------------------------------------------------------

def is_land_controlled_by(
    host_or_query: Any,
    card: Any | None,
    controller: str,
) -> bool:
    """Return True iff ``card`` is a land on the battlefield controlled by ``controller``."""
    if card is None or not controller:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if str(getattr(card, "controller", "") or "") != controller:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "land" in types


def elemental_uprising_active(
    host_or_query: Any,
    target_ref: str,
    *,
    turn_sequence: int | None = None,
) -> dict[str, Any] | None:
    """Return the active Elemental Uprising rider dict for ``target_ref`` this turn, or None."""
    card = _card_by_ref(host_or_query, target_ref)
    if card is None or getattr(card, "zone", None) != "battlefield":
        return None
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return None
    rider = ann.get(ELEMENTAL_UPRISING_ANIMATION_KEY)
    if not isinstance(rider, Mapping):
        return None
    tseq = _current_turn_sequence(host_or_query) if turn_sequence is None else int(turn_sequence)
    if int(rider.get("turn_sequence", -1)) != tseq:
        return None
    return dict(rider)


def elemental_uprising_must_be_blocked(
    host_or_query: Any,
    target_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff ``target_ref`` must be blocked this turn due to Elemental Uprising."""
    rider = elemental_uprising_active(host_or_query, target_ref, turn_sequence=turn_sequence)
    return bool(rider and rider.get("must_be_blocked_this_turn"))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SweepAwayIntent:
    controller: str
    source_ref: str
    target_ref: str
    destination: str = SWEEP_AWAY_DEST_HAND
    was_attacking: bool = False
    capability: str = SWEEP_AWAY_CAPABILITY

    def __post_init__(self) -> None:
        if self.destination not in SWEEP_AWAY_DESTINATIONS:
            raise SemanticNodeError(
                f"{SWEEP_AWAY_NAME} destination must be one of {SWEEP_AWAY_DESTINATIONS}, "
                f"got {self.destination!r}"
            )


@dataclass(frozen=True)
class ElementalUprisingIntent:
    controller: str
    source_ref: str
    target_ref: str
    capability: str = ELEMENTAL_UPRISING_CAPABILITY


P2_B7_24_INTENT_TYPES = (
    SweepAwayIntent,
    ElementalUprisingIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_sweep_away(
    sink: Any,
    intent: SweepAwayIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    target_card = _card_by_ref(sink, intent.target_ref)
    moved = False
    owner = ""
    actual_destination = intent.destination
    reason = ""

    if target_card is None or not is_target_creature(sink, target_card):
        reason = "illegal_or_missing_target"
    else:
        oid = str(target_card.object_id)
        owner = str(getattr(target_card, "owner", "") or "")
        owner_state = (getattr(state, "players", None) or {}).get(owner)
        if owner_state is None:
            reason = "missing_owner_state"
        else:
            # Non-attacking creatures can only go to owner's hand.
            if not intent.was_attacking and actual_destination == SWEEP_AWAY_DEST_LIBRARY_TOP:
                actual_destination = SWEEP_AWAY_DEST_HAND

            if actual_destination == SWEEP_AWAY_DEST_LIBRARY_TOP:
                if callable(getattr(sink, "active_seats", None)):
                    from ..zone_transitions import ZoneTransitionOwner

                    ZoneTransitionOwner(sink).move_card(oid, "library", position="top")
                else:
                    _remove_from_all_zones(state, oid)
                    owner_state.zones.setdefault("library", []).append(oid)
                    target_card.zone = "library"
                    target_card.controller = owner
                    if isinstance(getattr(target_card, "annotations", None), dict):
                        target_card.annotations.pop("attacking", None)
                moved = True
                reason = "returned_to_owner_library_top"
            else:
                if callable(getattr(sink, "active_seats", None)):
                    from ..zone_transitions import ZoneTransitionOwner

                    ZoneTransitionOwner(sink).move_card(oid, "hand")
                else:
                    _remove_from_all_zones(state, oid)
                    owner_state.zones.setdefault("hand", []).append(oid)
                    target_card.zone = "hand"
                    target_card.controller = owner
                    if isinstance(getattr(target_card, "annotations", None), dict):
                        target_card.annotations.pop("attacking", None)
                moved = True
                reason = "returned_to_owner_hand"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "owner": owner,
        "was_attacking": bool(intent.was_attacking),
        "destination": actual_destination,
        "moved": moved,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, SWEEP_AWAY_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        SWEEP_AWAY_EVENT,
        f"{SWEEP_AWAY_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_elemental_uprising(
    sink: Any,
    intent: ElementalUprisingIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tseq = _current_turn_sequence(state)
    target_card = _card_by_ref(sink, intent.target_ref)
    applied = False
    reason = ""

    if target_card is None or not is_land_controlled_by(sink, target_card, intent.controller):
        reason = "illegal_or_missing_target"
    else:
        ann = getattr(target_card, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            setattr(target_card, "annotations", ann)

        # Preserve existing types (still a land, CR 205.1b / 305.7), add creature & Elemental.
        added_types = list(ann.get("added_types") or [])
        for t in ("land", "creature"):
            if t not in [x.lower() for x in added_types]:
                added_types.append(t)
        ann["added_types"] = added_types

        added_subtypes = list(ann.get("added_subtypes") or [])
        if "elemental" not in [x.lower() for x in added_subtypes]:
            added_subtypes.append("elemental")
        ann["added_subtypes"] = added_subtypes

        granted_keywords = list(ann.get("granted_keywords") or [])
        if "haste" not in [x.lower() for x in granted_keywords]:
            granted_keywords.append("haste")
        ann["granted_keywords"] = granted_keywords

        ann["base_power"] = 4
        ann["base_toughness"] = 4
        ann["must_be_blocked_this_turn"] = True
        ann["must_be_blocked_turn_sequence"] = tseq

        rider = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "turn_sequence": tseq,
            "until_end_of_turn": True,
            "still_a_land": True,
            "added_types": ("creature",),
            "added_subtypes": ("elemental",),
            "base_power": 4,
            "base_toughness": 4,
            "granted_keywords": ("haste",),
            "must_be_blocked_this_turn": True,
        }
        ann[ELEMENTAL_UPRISING_ANIMATION_KEY] = rider
        applied = True
        reason = "animated_4_4_elemental_haste_must_block"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "turn_sequence": tseq,
        "applied": applied,
        "still_a_land": applied,
        "base_power": 4 if applied else None,
        "base_toughness": 4 if applied else None,
        "granted_keywords": ["haste"] if applied else [],
        "must_be_blocked_this_turn": applied,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, ELEMENTAL_UPRISING_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        ELEMENTAL_UPRISING_EVENT,
        f"{ELEMENTAL_UPRISING_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_24_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SweepAwayIntent):
        return _execute_sweep_away(sink, intent)
    if isinstance(intent, ElementalUprisingIntent):
        return _execute_elemental_uprising(sink, intent)
    raise TypeError(f"Unsupported p2_b7_24 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_24_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_24_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    target_ref = _extract_target_ref(item, bound)
    if target_ref:
        bound["target_ref"] = target_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping) and op == SWEEP_AWAY_OP:
        for key in ("is_attacking", "destination"):
            if key not in bound and key in item_ctx:
                bound[key] = item_ctx[key]

    return bound
