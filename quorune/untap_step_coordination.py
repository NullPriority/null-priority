from __future__ import annotations

"""Imperative CR 502 shell over the immutable participation planner."""

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence
from .characteristic_read_frames import invalidate_characteristic_reads
from .zone_trigger_processing import committed_trigger_source_reads, ordered_trigger_source_method

from .model import CardInstance, StackItem
from .day_night import apply_untap_day_night_transition
from .semantic_runtime.untap_steps import current_untap_step_plan
from .untap_step import UntapStepPlan
from .tap_state import (
    _commit_permitted_untap,
    _remaining_controller_untaps,
    consume_next_untap_prohibition,
    expire_exert_untap_restrictions,
    expire_next_player_untap,
    REASON_FIELD,
    TapStateError,
    tap_state_occurrence_context,
)
from .control_effects import synchronize_control_effects
from .trigger_processing import collect_trigger_items


class UntapStepCoordinationHost(Protocol):
    state: Any
    semantics: Any
    active_seats: list[str]

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _semantic_event_sources(
        self, *, zones: set[str] | None = None
    ) -> list[Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _pause_for_unsupported_semantic(
        self,
        *,
        event: str,
        source: CardInstance,
    ) -> None: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        message: str,
        details: Mapping[str, Any] | None = None,
        *,
        importance: int = 1,
        changed_objects: Sequence[str] = (),
        changed_players: Sequence[str] = (),
    ) -> Any: ...

    def _advance_step(
        self,
        *,
        held_triggers: Sequence[StackItem] = (),
    ) -> None: ...


def unsupported_phasing_source(
    host: UntapStepCoordinationHost,
    active_player: str,
) -> CardInstance | None:
    """Return a CR 502.1 source that the current state cannot phase safely."""

    for object_id in host.state.players[active_player].zones["battlefield"]:
        card = host.state.cards[object_id]
        if card.controller != active_player:
            continue
        keywords = {
            str(value).casefold()
            for value in host._effective_card_data(card).get("keywords", [])
        }
        if card.phased_out or "phasing" in keywords:
            return card
    return None


def coordinate_untap_step(
    host: UntapStepCoordinationHost,
    *,
    phase: str,
    step: str,
    active_player: str,
    held_triggers: Sequence[StackItem] = (),
    phasing_complete: bool = False,
) -> None:
    """Plan and commit one no-priority untap step through typed owners."""

    from .phasing import commit_untap_phasing, plan_untap_phasing
    from .phasing_model import phasing_lifecycle_version

    waiting = list(held_triggers)
    if phasing_lifecycle_version(getattr(host.state, "phasing_lifecycle_version", None)) is None:
        phasing_source = unsupported_phasing_source(host, active_player)
    elif phasing_complete:
        phasing_source = None
    else:
        phasing = plan_untap_phasing(host, active_player)
        phasing_source = host.state.cards[phasing.unsupported] if phasing.unsupported is not None else None
        if phasing_source is None:
            from .rules.phase_occurrence_events import collect_phase_in_triggers

            incoming = commit_untap_phasing(host, phasing)
            waiting.extend(collect_phase_in_triggers(host, incoming))
    if phasing_source is not None:
        host._pause_for_unsupported_semantic(
            event="untap.phasing",
            source=phasing_source,
        )
        return
    from .transform_order_model import TransformTimestampOrderRequired

    try:
        apply_untap_day_night_transition(host, trigger_batch=waiting)
    except TransformTimestampOrderRequired as needed:
        from .transform_timestamp_order import begin_transform_timestamp_order

        begin_transform_timestamp_order(
            host, needed.request, resume_kind="untap", held_triggers=waiting,
        )
        return
    plan = current_untap_step_plan(host, active_player)
    if plan.unsupported_source_object_id is not None:
        host._pause_for_unsupported_semantic(
            event="untap.selection_restriction",
            source=host.state.cards[plan.unsupported_source_object_id],
        )
        return

    untap_context = {
        "phase": phase,
        "step": step,
        "player": active_player,
    }
    waiting_triggers = collect_trigger_items(
        host,
        "step.begin",
        untap_context,
        held_triggers=waiting,
    )
    from .optional_untap import begin_optional_untap_choice
    if begin_optional_untap_choice(host, plan, waiting_triggers):
        return
    commit_untap_step(host, plan, waiting_triggers, selected_optional_ids=())


@dataclass(frozen=True, slots=True)
class _UntapCohort:
    seat: str
    object_ids: tuple[str, ...]


def _designate_untaps(
    host: UntapStepCoordinationHost,
    plan: UntapStepPlan,
    selected_optional_ids: Sequence[str],
    selected_limit_ids: Sequence[str],
) -> tuple[_UntapCohort, ...]:
    """Freeze CR 502.3 permissions for every seat before the first tap change."""
    from .rules.untap_permissions import untap_is_permitted

    active = plan.active_player
    if not host.state.config.auto_untap:
        expire_exert_untap_restrictions(host, active)
        return ()

    excluded = set(plan.prohibited_object_ids)
    excluded.update(set(plan.optional_object_ids).difference(selected_optional_ids))
    limited = {oid for limit in plan.selection_limits for oid in limit.object_ids}
    excluded.update(limited.difference(selected_limit_ids))
    additional = set(plan.additional_object_ids)
    seats = (active, *(seat for seat in host.active_seats if seat != active))
    durations: list[CardInstance] = []
    cohorts: list[_UntapCohort] = []
    for seat in seats:
        members: list[str] = []
        for oid in host.state.players[seat].zones["battlefield"]:
            card = host.state.cards[oid]
            if card.controller != seat or card.phased_out:
                continue
            if seat == active:
                # Even independently prohibited objects consume their duration.
                durations.append(card)
                if _remaining_controller_untaps(card):
                    continue
            elif oid not in additional:
                continue
            if oid in excluded:
                continue
            if type(card.tapped) is not bool:
                raise TapStateError("Permanent tap state must be boolean")
            if card.tapped and untap_is_permitted(host, card):
                members.append(oid)
        if members:
            cohorts.append(_UntapCohort(seat, tuple(members)))

    exerted = expire_exert_untap_restrictions(host, active)
    for card in durations:
        consume_next_untap_prohibition(card)
    if not exerted:
        return tuple(cohorts)
    return tuple(
        _UntapCohort(group.seat, tuple(oid for oid in group.object_ids if oid not in exerted))
        for group in cohorts
    )


@ordered_trigger_source_method
def commit_untap_step(
    host: UntapStepCoordinationHost, plan: UntapStepPlan, waiting_triggers: Sequence[StackItem],
    *, selected_optional_ids: Sequence[str], selected_limit_ids: Sequence[str] = (),
) -> None:
    """Commit one retained CR 502.3 selection without replaying earlier work."""
    active_player = plan.active_player
    phase, step = host.state.phase, host.state.step
    waiting_triggers = list(waiting_triggers)
    untapped_object_ids: list[str] = []
    for group in _designate_untaps(host, plan, selected_optional_ids, selected_limit_ids):
        seat = group.seat
        own_step = seat == active_player
        reason = "untap step" if own_step else "static untap-step ability"
        changed = [
            oid for oid in group.object_ids
            if _commit_permitted_untap(host, host.state.cards[oid], actor=seat, reason=reason)
        ]
        if not changed:
            continue
        untapped_object_ids.extend(changed)
        details: dict[str, Any] = {"objects": [host.state.cards[oid].ref for oid in changed]}
        message = f"{seat} untapped {len(changed)} permanent(s)"
        if not own_step:
            details[REASON_FIELD] = reason
            details["sources"] = list(plan.supporting_source_refs)
            message += " during another player's untap step"
        host._log(
            seat, "permanent.untap", message + ".", details,
            importance=0 if own_step else 1,
            changed_objects=changed, changed_players=[seat],
        )

    synchronize_control_effects(host, reason="simultaneous untap-step source durations ended")
    with committed_trigger_source_reads(host):
        for object_id in untapped_object_ids:
            card = host.state.cards[object_id]
            if host.state.tap_state_event_version is None:
                context = {
                    "card": card.ref, "player": active_player, "controller": card.controller,
                    "phase": phase, "step": step, REASON_FIELD: "untap step",
                }
            else:
                context = tap_state_occurrence_context(host, card, reason="untap step")
            preceding_count = len(waiting_triggers)
            waiting_triggers = collect_trigger_items(
                host, "permanent.untap", context,
                held_triggers=waiting_triggers,
            )
            if len(waiting_triggers) != preceding_count:
                # A delayed trigger can also change live state after semantic dispatch returns.
                invalidate_characteristic_reads(host)
    expire_next_player_untap(host, active_player)
    host._advance_step(held_triggers=waiting_triggers)


__all__ = [
    "coordinate_untap_step",
    "unsupported_phasing_source",
    "UntapStepCoordinationHost",
]
