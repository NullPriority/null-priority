"""Verify explicit and empty auto-passed windows in a witnessed priority round."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING

from .shortcut_priority import (
    ObservedPriorityScope, WitnessedActivationContinuation, WitnessedAnnouncementPass, WitnessedPassRound,
    observed_stack_targets, priority_order_from,
)


if TYPE_CHECKING:
    from .loop_shortcut import _ObservedStep
    from .model import Event, GameState
    from .turn_priority_model import PriorityWindowHolds


_CERTIFICATION_HOLDS: ContextVar[Mapping[str, PriorityWindowHolds] | None] = ContextVar(
    "loop_certification_holds", default=None,
)


@contextmanager
def loop_certification_holds(holds: Mapping[str, PriorityWindowHolds]):
    token = _CERTIFICATION_HOLDS.set(holds)
    try:
        yield
    finally:
        _CERTIFICATION_HOLDS.reset(token)


def certification_holds() -> Mapping[str, PriorityWindowHolds]:
    return _CERTIFICATION_HOLDS.get() or {}


def _plain_pass(row: Mapping) -> bool:
    if row["kind"] != "priority" or row["action"] != "pass" or row["action_id"] != "pass":
        return False
    context = row["decision_context"]
    actions = (context.get("legal") or {}).get("actions") or context.get("legal_actions") or ()
    offer = next((action for action in actions if action.get("id") == "pass" and action.get("action") == "pass"), None)
    if offer is None:
        return not row["payload"]
    fields = {key: value for key, value in offer.items() if key not in {"id", "action", "search_cards"}}
    return row["payload"] == fields


def observed_explicit_passes(
    events: Sequence["Event"], opportunities: Sequence[Mapping], *, start: int, end: int,
) -> tuple[str, ...]:
    """Return priority.pass actors, ignoring Rust unspent-mana notices for auto-passed seats."""
    explicit_seats = {row["seat"] for row in opportunities if row["outcome"] == "pilot_task_issued"}
    auto_seats = {row["seat"] for row in opportunities if row["outcome"] == "pass_only_auto_pass"}
    return tuple(
        event.actor for event in events
        if event.code == "priority.pass" and start <= event.event_id < end
        and not (
            event.actor in auto_seats
            and event.actor not in explicit_seats
            and event.importance == 1
            and " Unspent mana: " in event.summary
            and not event.details
        )
    )


def witnessed_pass_round(
    state: "GameState", order: tuple[str, ...], events: Sequence["Event"], commands: Sequence[Mapping],
    *, start: int, end: int,
) -> bool:
    opportunities = [row for row in state.action_opportunities[-100:] if start <= row["event_sequence"] < end]
    if (tuple(row["seat"] for row in opportunities) != order
            or len({row["priority_epoch"] for row in opportunities}) != 1
            or any((row["turn_sequence"], row["phase"], row["step"]) != (state.turn_sequence, state.phase, state.step)
                   for row in opportunities)):
        return False
    explicit = []
    for row in opportunities:
        if row["outcome"] == "pilot_task_issued":
            explicit.append((row.get("decision_id"), row["seat"]))
        elif row["outcome"] != "pass_only_auto_pass" or row["meaningful_actions_exist"]:
            return False
    return (
        all(_plain_pass(row) for row in commands)
        and explicit == [(row["decision_id"], row["actor"]) for row in commands]
        and observed_explicit_passes(events, opportunities, start=start, end=end)
        == tuple(actor for _, actor in explicit)
    )


def witnessed_step_scope(
    state: GameState, steps: tuple[_ObservedStep, ...], index: int,
    offer: Mapping, batch_announcements: bool,
) -> WitnessedPassRound | WitnessedAnnouncementPass | ObservedPriorityScope | None:
    if offer.get("action") == "pass":
        return _witnessed_pass_round(state, steps, index)
    if steps[index].kind == "semantic.target":
        return _witnessed_trigger_target_pass(state, steps, index)
    return _witnessed_announcement_pass(state, steps, index) if batch_announcements else None


def _witnessed_announcement_pass(
    state: GameState, steps: tuple[_ObservedStep, ...], index: int,
) -> WitnessedAnnouncementPass | None:
    step = steps[index]
    action = step.offer.get("action")
    if step.kind != "priority" or action not in ("cast", "activate") or step.offer.get("mana_ability"):
        return None
    source = step.offer.get("card" if action == "cast" else "source")
    ability = step.offer.get("ability") if action == "activate" else None
    if type(source) is not str or not source or (action == "activate" and (type(ability) is not str or not ability)):
        return None
    order = _witnessed_pass_prefix(state, steps, index, step.seat)
    targets = observed_stack_targets(step.choices.get("targets"))
    if not order or targets is None:
        return None
    return WitnessedAnnouncementPass(
        order, action, source, ability, (state.turn_sequence, state.phase, state.step),
        state.priority_epoch, state.event_sequence, tuple(item.ref for item in state.stack), targets,
    )


def _witnessed_trigger_target_pass(
    state: GameState, steps: tuple[_ObservedStep, ...], index: int,
) -> ObservedPriorityScope | None:
    step = steps[index]
    if step.action_id != "choose" or not state.stack:
        return None
    item = state.stack[-1]
    if not item.source_object_id or not item.semantic_key or item.source_object_id not in state.cards:
        return None
    order = _witnessed_pass_prefix(state, steps, index, state.active_player)
    targets = observed_stack_targets(step.choices.get("targets"))
    if not order or targets is None:
        return None
    scope = ObservedPriorityScope(
        step.seat, order, state.turn_sequence, state.phase, state.step,
        tuple(entry.ref for entry in state.stack[:-1]), item.source_object_id,
        item.semantic_key, state.event_sequence, targets=targets, trigger_ref=item.ref, trigger_pass_prefix=True,
    )
    return scope if scope.matches_trigger_choice(state, step.seat, "choose", step.choices) else None


def _witnessed_pass_prefix(
    state: GameState, steps: tuple[_ObservedStep, ...], index: int, first_seat: str | None,
) -> tuple[str, ...]:
    natural_order = priority_order_from(state, first_seat)
    step = steps[index]
    order = []
    for seat, entry in zip(natural_order, steps[index + 1:]):
        if (entry.seat != seat or entry.action_id != "pass" or entry.kind != "priority" or entry.choices
                or entry.automatic or entry.turn_clock != step.turn_clock or entry.combat_step != step.combat_step):
            break
        order.append(seat)
    return tuple(order)


def _witnessed_pass_round(
    state: GameState, steps: tuple[_ObservedStep, ...], index: int,
) -> WitnessedPassRound | None:
    prior = tuple(state.priority_passes)
    remaining = len(state.active_seats()) - len(prior)
    following = steps[index:index + remaining]
    if remaining < 2 or len(following) != remaining:
        return None
    first = following[0]
    if any(step.kind != "priority" or step.action_id != "pass" or step.choices or step.automatic
           or step.turn_clock != first.turn_clock or step.combat_step != first.combat_step
           for step in following):
        return None
    order = (*prior, *(step.seat for step in following))
    if set(order) != set(state.active_seats()):
        return None
    return WitnessedPassRound(order, (state.turn_sequence, state.phase, state.step),
                              state.priority_epoch, tuple(item.ref for item in state.stack))

def witnessed_automatic_pass_round(state: GameState, step: _ObservedStep) -> WitnessedPassRound | None:
    """Apply the previously witnessed empty grants within this approved stack round."""
    if not state.stack or state.priority_player != step.seat:
        return None
    remaining = priority_order_from(state, step.seat)[:len(state.active_seats()) - len(state.priority_passes)]
    if remaining != (step.seat, *step.automatic_passes_after):
        return None
    order = (*state.priority_passes, *remaining)
    if len(set(order)) != len(state.active_seats()):
        return None
    return WitnessedPassRound(
        order, (state.turn_sequence, state.phase, state.step), state.priority_epoch,
        tuple(item.ref for item in state.stack),
    )

def witnessed_activation_continuation(
    state: GameState, step: _ObservedStep, following: _ObservedStep,
) -> WitnessedActivationContinuation | None:
    if (following.kind != "priority" or following.offer.get("action") != "activate"
            or following.seat != step.seat or following.turn_clock != step.turn_clock
            or following.combat_step != step.combat_step or step.automatic_passes_after
            or step.kind != "priority" or step.offer.get("action") not in {"activate", "cast"}
            or step.offer.get("mana_ability") or state.priority_passes):
        return None

    action = step.offer["action"]
    source = step.offer.get("card" if action == "cast" else "source")
    ability = step.offer.get("ability") if action == "activate" else None
    next_ability = following.offer.get("ability")
    targets = observed_stack_targets(step.choices.get("targets"))
    next_card = next((card for card in state.cards.values()
                      if card.zone == "battlefield" and card.controller == step.seat
                      and card.ref == following.offer.get("source")), None)
    if (type(source) is not str or not source or targets is None or next_card is None
            or type(next_ability) is not str or not next_ability
            or (action == "activate" and (type(ability) is not str or not ability))):
        return None
    return WitnessedActivationContinuation(
        (step.seat,), action, source, ability, (state.turn_sequence, state.phase, state.step),
        state.priority_epoch, state.event_sequence, tuple(item.ref for item in state.stack),
        targets, next_card.object_id, next_ability,
    )

def legacy_priority_witness(state, steps, index, *, accelerate, continuing, leading_triggers, mana_followups):
    if not accelerate:
        return None
    from .loop_shortcut import (
        _observed_mana_followup, _observed_pass_round, _observed_trigger_pass_round, _observed_untap_trigger_round,
    )

    step = steps[index]
    if leading_triggers and step.action_id == "pass":
        return _observed_trigger_pass_round(state, steps, index)
    if leading_triggers and step.kind == "semantic.choice":
        return _observed_untap_trigger_round(state, steps, index)
    if mana_followups and step.offer.get("mana_ability"):
        return _observed_mana_followup(state, steps, index)
    return _observed_pass_round(state, steps, index, continue_repeat=continuing)


def replay_priority_witness(scope, state, steps, index, offer, batch_pass_rounds, batch_announcements, interval):
    """Prefer the native scope, then narrow only a witnessed interval decision."""
    if scope is None and batch_pass_rounds:
        scope = witnessed_step_scope(state, steps, index, offer, batch_announcements)
    if scope is not None or not interval:
        return scope, 0
    step = steps[index]
    if offer.get("action") == "pass" and not step.choices and step.automatic_passes_after:
        scope = witnessed_automatic_pass_round(state, step)
        if scope is not None:
            return scope, len(step.automatic_passes_after)
    if index + 1 < len(steps):
        scope = witnessed_activation_continuation(state, step, steps[index + 1])
    return scope, 0
