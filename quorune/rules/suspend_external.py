from __future__ import annotations

"""Typed runtime helpers for external Suspend grantors and time-counter manipulators (CR 702.62a/b/d/e).

Covers the 20 Commander-legal external exile-card time-counter manipulators /
suspend grantors (note: Kang Prime and Doom's Time Platform are already exact
via ``p2_wire_sa_23.py`` and ``p2_wire_sa_20.py`` and are not re-registered):
- Time-counter manipulators / suspended-card targeting:
  Clockspinning, Fury Charm, Dust of Moments, Timecrafting, Timebender,
  Rift Elemental, Amy Pond, Jhoira's Timebug, Venser's Diffusion
- External Suspend grantors / Suspend-cost casters / Alaundo exile trigger:
  Jhoira of the Ghitu, The Tenth Doctor, The Face of Boe, Rory Williams,
  Sinister Concierge, Gandalf of the Secret Fire, Alaundo the Seer,
  The Eleventh Doctor, Sibylline Soothsayer
"""

from typing import Any

from ..counter_placement import (
    CounterPlacementError,
    CounterPlacementRequest,
    commit_prepared_counter_placements,
    prepare_counter_placements,
)
from ..counter_removal import (
    CounterRemoval,
    CounterRemovalError,
    commit_counter_removal_effect,
    plan_counter_removal_effect,
)
from ..errors import GameRuleError
from .cast_spell_suspend import CastSuspendedExile, EXILE_MARKER, current_cast_suspended_exile


CAP_SUSPEND_TIME_COUNTER_MANIPULATION = "counter.time.external_suspend_manipulation"
CAP_SUSPEND_EXTERNAL_GRANT = "casting.suspend.external_grant"

SUSPEND_EXT_TIME_DEPS: tuple[str, ...] = (
    CAP_SUSPEND_TIME_COUNTER_MANIPULATION,
    "counter.placement.quantity_replacement",
    "counter.producer.fixed_effect",
    "zone.change.destination_replacement",
    "zone.move.fixed_public_set",
)

SUSPEND_EXT_GRANT_DEPS: tuple[str, ...] = (
    CAP_SUSPEND_EXTERNAL_GRANT,
    "casting.lifecycle.fixed_public",
    "casting.lifecycle.fixed_zone_cast",
    "counter.placement.quantity_replacement",
    "zone.change.destination_replacement",
    "trigger.placement.apnap",
)

ALAUNDO_EXILE_MARKER = "alaundo_time_counter_cast_trigger"


def is_suspended_card(host: Any, card: Any) -> bool:
    """CR 702.62b: exiled face-up card with >= 1 time counter and Suspend."""
    from ..suspend import suspended_card_spec

    return suspended_card_spec(host, card) is not None


def can_target_suspended_or_permanent(
    host: Any,
    card: Any,
    *,
    require_time_counter: bool = False,
    owner: str | None = None,
    controller: str | None = None,
    nonland_permanent_only: bool = False,
) -> bool:
    """Validate target eligibility for 'target permanent or suspended card' clauses."""
    if card.object_kind != "card":
        return False
    if card.zone == "exile":
        if owner is not None and card.owner != owner:
            return False
        if not is_suspended_card(host, card):
            return False
        return True
    if card.zone == "battlefield":
        if card.phased_out:
            return False
        if controller is not None and card.controller != controller:
            return False
        if nonland_permanent_only:
            card_types, _, _ = host._type_parts(
                str(host._effective_card_data(card).get("type_line") or "")
            )
            if "land" in card_types:
                return False
        if require_time_counter:
            return int(card.counters.get("time", 0)) > 0
        return True
    return False


def grant_exiled_suspend(
    host: Any,
    card: Any,
    *,
    time_counters: int,
    placing_player: str,
    source_ref: str,
    reason: str = "Grant suspend with time counters",
) -> int:
    """Place time counters on an exiled card and grant Suspend if it lacks printed Suspend.

    Per CR 702.62a and card rulings, if the exiled card already has printed
    Suspend, it does NOT gain a redundant second instance of Suspend.
    """
    from ..suspend import _suspend_spec

    if card.zone != "exile" or card.object_kind != "card" or card.face_down:
        raise GameRuleError("External Suspend grant requires a face-up exiled card")
    if type(time_counters) is not int or time_counters < 0:
        raise GameRuleError("Suspend time counter amount must be a nonnegative integer")
    placed = 0
    if time_counters > 0:
        try:
            prepared = prepare_counter_placements(
                host,
                (
                    CounterPlacementRequest(
                        subject_kind="permanent",
                        subject_id=card.object_id,
                        counter_name="time",
                        amount=time_counters,
                        placing_player=placing_player,
                        source_ref=source_ref,
                        effect_generated=True,
                    ),
                ),
            )
            results = commit_prepared_counter_placements(host, prepared, reason=reason)
        except CounterPlacementError as exc:
            raise GameRuleError(str(exc)) from exc
        placed = sum(r.placed for r in results)
    has_printed_suspend = _suspend_spec(host, card) is not None
    if not has_printed_suspend and current_cast_suspended_exile(card) is None:
        marker = CastSuspendedExile(card.logical_object_id, grants_suspend=True)
        card.annotations[EXILE_MARKER] = marker.to_dict()
    return placed


def adjust_time_counters(
    host: Any,
    card: Any,
    *,
    delta: int,
    actor: str,
    source_ref: str,
    reason: str = "External time counter manipulation",
) -> int:
    """Add (``delta > 0``) or remove (``delta < 0``) time counters via canonical owners.

    Returns the signed net change actually applied.
    """
    if type(delta) is not int:
        raise GameRuleError("Time counter delta must be an integer")
    if delta == 0:
        return 0
    if delta > 0:
        try:
            prepared = prepare_counter_placements(
                host,
                (
                    CounterPlacementRequest(
                        subject_kind="permanent",
                        subject_id=card.object_id,
                        counter_name="time",
                        amount=delta,
                        placing_player=actor,
                        source_ref=source_ref,
                        effect_generated=True,
                    ),
                ),
            )
            results = commit_prepared_counter_placements(host, prepared, reason=reason)
        except CounterPlacementError as exc:
            raise GameRuleError(str(exc)) from exc
        return sum(r.placed for r in results)
    try:
        plan = plan_counter_removal_effect(
            host,
            CounterRemoval(
                object_id=card.object_id,
                counter_name="time",
                amount=-delta,
                expected_zone=card.zone,
                expected_logical_object_id=card.logical_object_id,
            ),
        )
        result = commit_counter_removal_effect(host, plan, actor=actor)
    except CounterRemovalError as exc:
        raise GameRuleError(str(exc)) from exc
    return -result.removed


def add_or_remove_counter_choice(
    host: Any,
    card: Any,
    *,
    counter_name: str,
    add: bool,
    actor: str,
    source_ref: str,
    reason: str = "Add or remove counter",
) -> int:
    """Clockspinning / Jhoira's Timebug: add or remove one existing counter kind."""
    if not isinstance(counter_name, str) or not counter_name:
        raise GameRuleError("Counter kind must be a nonempty string")
    if int(card.counters.get(counter_name, 0)) <= 0:
        raise GameRuleError(f"Target does not have any {counter_name!r} counters")
    if add:
        try:
            prepared = prepare_counter_placements(
                host,
                (
                    CounterPlacementRequest(
                        subject_kind="permanent",
                        subject_id=card.object_id,
                        counter_name=counter_name,
                        amount=1,
                        placing_player=actor,
                        source_ref=source_ref,
                        effect_generated=True,
                    ),
                ),
            )
            results = commit_prepared_counter_placements(host, prepared, reason=reason)
        except CounterPlacementError as exc:
            raise GameRuleError(str(exc)) from exc
        return sum(r.placed for r in results)
    try:
        plan = plan_counter_removal_effect(
            host,
            CounterRemoval(
                object_id=card.object_id,
                counter_name=counter_name,
                amount=1,
                expected_zone=card.zone,
                expected_logical_object_id=card.logical_object_id,
            ),
        )
        result = commit_counter_removal_effect(host, plan, actor=actor)
    except CounterRemovalError as exc:
        raise GameRuleError(str(exc)) from exc
    return -result.removed


def return_suspended_or_nonland_permanent(
    host: Any,
    card: Any,
    *,
    actor: str,
    reason: str = "Venser's Diffusion",
) -> bool:
    """Return target nonland permanent or suspended card to its owner's hand."""
    del actor
    if not can_target_suspended_or_permanent(host, card, nonland_permanent_only=True):
        raise GameRuleError("Target must be a nonland permanent or a suspended card")
    host.move_card(card.object_id, "hand", reason=reason, semantic_events=True)
    return card.zone == "hand"


def record_alaundo_exile_card(card: Any, *, source_ref: str) -> None:
    """Alaundo the Seer ruling: grants a last-counter cast+haste trigger, NOT keyword suspend."""
    if card.zone != "exile" or card.object_kind != "card":
        raise GameRuleError("Alaundo marker requires an exiled card")
    card.annotations[ALAUNDO_EXILE_MARKER] = {
        "logical_object_id": card.logical_object_id,
        "source_ref": source_ref,
        "grants_keyword_suspend": False,
        "casts_on_last_time_counter": True,
        "creature_gains_haste": True,
    }


def alaundo_exile_trigger_marker(card: Any) -> dict[str, Any] | None:
    raw = card.annotations.get(ALAUNDO_EXILE_MARKER)
    if (
        not isinstance(raw, dict)
        or raw.get("logical_object_id") != card.logical_object_id
        or raw.get("grants_keyword_suspend") is not False
    ):
        return None
    return dict(raw)


def face_of_boe_suspend_cast_eligible(host: Any, card: Any, *, actor: str) -> bool:
    """The Face of Boe: card in hand with printed fixed or variable Suspend cost."""
    from ..suspend import _suspend_spec
    from .variable_suspend import compile_variable_suspend

    if card.zone != "hand" or card.owner != actor or card.object_kind != "card":
        return False
    if _suspend_spec(host, card) is not None:
        return True
    record = host.card_record(card)
    if record is None:
        return False
    for idx, line in enumerate((record.oracle_text or "").splitlines()):
        if compile_variable_suspend(material_line=line, oracle_line=line, line_index=idx) is not None:
            return True
    return False


__all__ = [
    "ALAUNDO_EXILE_MARKER",
    "CAP_SUSPEND_EXTERNAL_GRANT",
    "CAP_SUSPEND_TIME_COUNTER_MANIPULATION",
    "SUSPEND_EXT_GRANT_DEPS",
    "SUSPEND_EXT_TIME_DEPS",
    "add_or_remove_counter_choice",
    "adjust_time_counters",
    "alaundo_exile_trigger_marker",
    "can_target_suspended_or_permanent",
    "face_of_boe_suspend_cast_eligible",
    "grant_exiled_suspend",
    "is_suspended_card",
    "record_alaundo_exile_card",
    "return_suspended_or_nonland_permanent",
]
