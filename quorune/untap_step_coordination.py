from __future__ import annotations

"""Imperative CR 502 shell over the immutable participation planner."""

from typing import Any, Mapping, Protocol, Sequence
from .characteristic_read_frames import invalidate_characteristic_reads
from .zone_trigger_processing import committed_trigger_source_reads, ordered_trigger_source_method

from .model import CardInstance, StackItem
from .day_night import apply_untap_day_night_transition
from .semantic_runtime.untap_steps import current_untap_step_plan
from .tap_state import (
    consume_next_untap_prohibition,
    expire_exert_untap_restrictions,
    expire_next_player_untap,
    REASON_FIELD,
    untap_permanent,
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
    day_night_triggers = waiting
    from .transform_order_model import TransformTimestampOrderRequired
    try:apply_untap_day_night_transition(host,trigger_batch=day_night_triggers)
    except TransformTimestampOrderRequired as needed:
        from .transform_timestamp_order import begin_transform_timestamp_order
        begin_transform_timestamp_order(host,needed.request,resume_kind='untap',held_triggers=day_night_triggers)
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
        held_triggers=day_night_triggers,
    )
    from .optional_untap import begin_optional_untap_choice
    if begin_optional_untap_choice(host, plan, waiting_triggers):
        return
    commit_untap_step(host, plan, waiting_triggers, selected_optional_ids=())


@ordered_trigger_source_method
def commit_untap_step(
    host: UntapStepCoordinationHost, plan: Any, waiting_triggers: Sequence[StackItem],
    *, selected_optional_ids: Sequence[str], selected_limit_ids: Sequence[str] = (),
) -> None:
    """Commit one retained CR 502.3 selection without replaying earlier work."""
    active_player = plan.active_player
    phase, step = host.state.phase, host.state.step
    waiting_triggers = list(waiting_triggers)
    optional = set(plan.optional_object_ids)
    selected = set(selected_optional_ids)
    limited = {v for limit in plan.selection_limits for v in limit.object_ids}
    untapped_object_ids: list[str] = []
    exert_prohibited = expire_exert_untap_restrictions(host, active_player)
    if host.state.config.auto_untap:
        prohibited = set(plan.prohibited_object_ids)
        changed: list[str] = []
        for object_id in list(
            host.state.players[active_player].zones["battlefield"]
        ):
            card = host.state.cards[object_id]
            if card.controller != active_player or card.phased_out:
                continue
            # A next-untap prohibition expires at this physical untap step
            # even when another prohibition independently keeps it tapped.
            next_untap_prohibited = consume_next_untap_prohibition(card)
            if next_untap_prohibited or object_id in exert_prohibited:
                continue
            if object_id in prohibited:
                continue
            if object_id in optional and object_id not in selected:
                continue
            if object_id in limited and object_id not in selected_limit_ids:
                continue
            if untap_permanent(
                host,
                card,
                actor=active_player,
                reason="untap step",
            ):
                changed.append(object_id)
                untapped_object_ids.append(object_id)
        if changed:
            host._log(
                active_player,
                "permanent.untap",
                f"{active_player} untapped {len(changed)} permanent(s).",
                {
                    "objects": [
                        host.state.cards[object_id].ref
                        for object_id in changed
                    ]
                },
                importance=0,
                changed_objects=changed,
                changed_players=[active_player],
            )

        additional = set(plan.additional_object_ids)
        for seat in host.active_seats:
            if seat == active_player:
                continue
            extra_changed: list[str] = []
            for object_id in list(
                host.state.players[seat].zones["battlefield"]
            ):
                if object_id not in additional:
                    continue
                if object_id in exert_prohibited:
                    continue
                card = host.state.cards[object_id]
                if (
                    card.controller == seat
                    and not card.phased_out
                    and untap_permanent(
                        host,
                        card,
                        actor=seat,
                        reason="static untap-step ability",
                    )
                ):
                    extra_changed.append(object_id)
                    untapped_object_ids.append(object_id)
            if extra_changed:
                host._log(
                    seat,
                    "permanent.untap",
                    (
                        f"{seat} untapped {len(extra_changed)} "
                        "permanent(s) during another player's untap step."
                    ),
                    {
                        "objects": [
                            host.state.cards[object_id].ref
                            for object_id in extra_changed
                        ],
                        REASON_FIELD: "static untap-step ability",
                        "sources": list(plan.supporting_source_refs),
                    },
                    importance=1,
                    changed_objects=extra_changed,
                    changed_players=[seat],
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
