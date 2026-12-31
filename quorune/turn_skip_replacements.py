from __future__ import annotations

"""Offer and resume CR 616 choices before an upcoming turn step begins."""

from dataclasses import dataclass, replace
from typing import Any, Mapping, Sequence

from .errors import GameRuleError
from .model import StackItem, TurnEntry
from .replacement.immutable import thaw_value
from .replacement_effects import (
    ReplaceableEvent,
    ReplacementClass,
    ReplacementContinuation,
    ReplacementEffect,
    ReplacementEventBatch,
    SetField,
    advance_replacement_batch,
    replacement_choice_payload,
)
from .semantic_runtime.untap_steps import EXTRA_TURN_SKIP_STEP, active_step_skip_sources, current_step_is_skipped
from .turn_skip_model import (
    TURN_BOUNDARY_SKIP_EVENT, TURN_BOUNDARY_SKIP_RESUME, TURN_START_SKIP_RESUME,
    ScheduledTurnSkip, TurnBoundary, TurnSkipScope, TurnSkipSpec, turn_skip_rider_id,
)


_STEP_BOUNDARIES = {
    "beginning_combat": TurnBoundary.COMBAT,
    "untap": TurnBoundary.UNTAP,
    "upkeep": TurnBoundary.UPKEEP,
    "draw": TurnBoundary.DRAW,
    "main": TurnBoundary.MAIN,
}


def _frame(host: Any) -> dict[str, Any]:
    state = host.state
    return {
        "active_player": state.active_player,
        "phase": state.phase,
        "step": state.step,
        "phase_index": state.phase_index,
        "turn_sequence": state.turn_sequence,
        "priority_player": state.priority_player,
        "stack_refs": [item.ref for item in state.stack],
    }


def _replacement(effect_id: str, source: str, label: str) -> ReplacementEffect:
    return ReplacementEffect(
        effect_id=effect_id, source_id=source, event_kind=TURN_BOUNDARY_SKIP_EVENT,
        replacement_class=ReplacementClass.OTHER, conditions={"skipped": False},
        operations=(SetField("skipped", True),), label=label,
    )


_FOLLOWUP = "turn.skip.then_lose_life"


@dataclass(frozen=True, slots=True)
class _SkipThenLoseLife:
    """Versioned scheduler annotation. Only the selected finite grant can arm it."""

    grant_id: str
    player: str
    amount: int
    due_turn: int | None = None

    @property
    def ready(self) -> bool:
        return self.due_turn is not None

    def __post_init__(self) -> None:
        if (
            type(self.grant_id) is not str or not self.grant_id
            or type(self.player) is not str or not self.player
            or type(self.amount) is not int or self.amount <= 0
            or self.due_turn is not None and (type(self.due_turn) is not int or self.due_turn < 0)
        ):
            raise GameRuleError("Malformed skip followup")

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": _FOLLOWUP, "schema_version": 1, "grant_id": self.grant_id,
            "player": self.player, "amount": self.amount, "due_turn": self.due_turn,
        }

    @classmethod
    def decode(cls, row: Mapping[str, Any]) -> _SkipThenLoseLife:
        if (
            set(row) != {"kind", "schema_version", "grant_id", "player", "amount", "due_turn"}
            or type(row["schema_version"]) is not int or row["schema_version"] != 1
            or row["kind"] != _FOLLOWUP
        ):
            raise GameRuleError("Unsupported skip followup annotation")
        return cls(row["grant_id"], row["player"], row["amount"], row["due_turn"])


def schedule_skip_then_lose_life(
    host: Any, player: str, boundary: TurnBoundary, amount: int,
) -> ScheduledTurnSkip:
    """Schedule one closed CR 614.10b instruction, without extending card admission."""
    spec = TurnSkipSpec(boundary)
    if type(amount) is not int or amount <= 0:
        raise GameRuleError("Skip followup requires a positive life loss")
    anchor = host.turn_steps.turn_anchor(player)
    actions = _followups(host)
    # Whole turns are recorded as one count per seat. One occurrence can
    # have a rider alongside any number of indistinguishable plain skips.
    if boundary is TurnBoundary.TURN and any(
        grant.player == anchor and grant.spec.boundary is boundary
        and any(not action.ready and action.grant_id == grant.grant_id for _, action in actions)
        for grant in host.state.scheduled_turn_skips
    ):
        raise GameRuleError("Cannot merge a turn skip with a distinct followup")
    grant = host.turn_steps.schedule_skip(player, spec)
    if grant is None:
        raise GameRuleError("A next-occurrence skip needs a live recipient")
    host.state.annotations.append(_SkipThenLoseLife(grant.grant_id, player, amount).to_dict())
    return grant


def _followups(host: Any) -> list[tuple[dict[str, Any], _SkipThenLoseLife]]:
    rows = []
    seen = set()
    for row in host.state.annotations:
        if row.get("kind") != _FOLLOWUP:
            continue
        action = _SkipThenLoseLife.decode(row)
        if action.grant_id in seen or action.player not in host.state.players:
            raise GameRuleError("Duplicate or unknown skip followup")
        seen.add(action.grant_id)
        grant = next((g for g in host.state.scheduled_turn_skips if g.grant_id == action.grant_id), None)
        if action.ready:
            # During turn selection the next actual turn has not started yet.
            turn = host.state.turn_sequence
            if grant is not None or action.due_turn not in (turn, turn + 1):
                raise GameRuleError("Skip followup conflicts with the current boundary")
        elif action.player in host.active_seats and (
            grant is None or grant.player != host.turn_steps.turn_anchor(action.player)
            or grant.spec.scope is not TurnSkipScope.NEXT
        ):
            raise GameRuleError("Skip followup has lost its scheduled grant")
        rows.append((row, action))
    return rows


def _consume(host: Any, grant: ScheduledTurnSkip, effect_id: str) -> None:
    actions = _followups(host)
    host.turn_steps.consume_skip(grant)
    for row, action in actions:
        if action.grant_id != grant.grant_id or action.ready:
            continue
        # A split grant's original identity denotes its plain occurrences.
        # Retire only the selected occurrence, never the remaining count.
        if grant.spec.count == 1 or effect_id == turn_skip_rider_id(grant.grant_id):
            # Keep ready actions in actual skip order, independent of the
            # order in which the corresponding grants were scheduled.
            host.state.annotations.remove(row)
            due = host.state.turn_sequence + int(grant.spec.boundary is TurnBoundary.TURN)
            host.state.annotations.append(replace(action, grant_id=effect_id, due_turn=due).to_dict())


def drain_skip_followups(host: Any) -> None:
    """Called once after step.begin, before turn-based actions or triggers."""
    if not host.state.annotations:
        return
    from .replacement.ordering import ReplacementChoiceRequired
    from .semantic_runtime.intents import LifeChangeIntent

    actions = _followups(host)
    if any(action.ready and action.due_turn != host.state.turn_sequence for _, action in actions):
        raise GameRuleError("Skip followup would run in the wrong turn")
    for row, action in actions:
        if action.player in host.active_seats:
            if not action.ready:
                continue
            try:
                host.apply_life_change_intent(LifeChangeIntent(
                    actor=action.player, player=action.player, amount=-action.amount, reason=_FOLLOWUP,
                ))
            except ReplacementChoiceRequired as exc:
                raise GameRuleError("Nested skip followup replacement choices are unsupported") from exc
        host.state.annotations.remove(row)


@dataclass(frozen=True, slots=True)
class _SkipPlan:
    """One boundary consumes at most one finite grant, including after resume."""

    batch: ReplacementEventBatch
    effects: tuple[ReplacementEffect, ...]
    grants: Mapping[str, ScheduledTurnSkip]

    @classmethod
    def build(
        cls, host: Any, active: str, boundary: TurnBoundary, *, step: str | None = None,
        entry: TurnEntry | None = None,
    ) -> _SkipPlan | None:
        if active not in host.active_seats:
            return None
        state = host.state
        grants = {}
        seen = set()
        for grant in state.scheduled_turn_skips:
            if type(grant) is not ScheduledTurnSkip or grant.grant_id in seen:
                raise GameRuleError("Invalid or duplicate scheduled skip")
            seen.add(grant.grant_id)
            if grant.applies(active, boundary, state.turn_sequence):
                grants[grant.grant_id] = grant
        # Static-only step omissions have no scheduled grant to choose and
        # historically use current_step_is_skipped without a journal event.
        if not grants and entry is None:
            return None
        if entry is not None:
            step = EXTRA_TURN_SKIP_STEP if entry.extra else None
        sources = tuple(active_step_skip_sources(host, active, step)) if step else ()
        if not grants and not sources:
            return None
        actions = {action.grant_id: action for _, action in _followups(host) if not action.ready}
        effects = []
        offers = dict(grants)
        for grant in grants.values():
            label = (
                "Scheduled next-turn skip" if entry is not None
                else f"Scheduled {boundary.value} skip ({grant.spec.scope.value})"
            )
            identity = grant.grant_id
            if action := actions.get(identity):
                if grant.spec.count > 1:
                    plain = f"{label} ({grant.spec.count - 1} without followup)"
                    effects.append(_replacement(identity, identity, plain))
                    identity = turn_skip_rider_id(identity)
                    if identity in offers:
                        raise GameRuleError("Ambiguous scheduled skip identity")
                    offers[identity] = grant
                label += f", then lose {action.amount} life"
            effects.append(_replacement(identity, grant.grant_id, label))
        subject = "extra-turn" if entry is not None else boundary.value
        effects.extend(
            _replacement(f"static-skip:{source.logical_object_id}:{key}:{index}", source.ref,
                         f"{source.ref} — static {subject} skip")
            for source, key, index in sources
        )
        payload = {"skipped": False, "boundary": boundary.value}
        if entry is None:
            identity = f"turn-boundary:{state.turn_sequence}:{state.phase_index}"
            if any(grant.spec.scope is TurnSkipScope.ALL_OF_THIS_TURN for grant in grants.values()):
                # Insertions can propose the same index and offers twice in a row.
                # Distinguish those lineages without changing historical identities.
                last_skip = next((event.event_id for event in reversed(state.events)
                                  if event.turn_sequence == state.turn_sequence
                                  and event.code == "turn.skip.applied"), 0)
                identity += f":after:{last_skip}"
        else:
            identity = f"turn-start:{entry.turn_id}"
            payload["turn_id"] = entry.turn_id
        event = ReplaceableEvent(identity, TURN_BOUNDARY_SKIP_EVENT, active, payload)
        batch = ReplacementEventBatch(identity, (event,), tuple(host.apnap_order()))
        return cls(batch, tuple(effects), offers)

    def resolve(
        self, host: Any, selection: str | None, *,
        entry: TurnEntry | None = None, held_triggers: Sequence[StackItem] = (),
    ) -> str | None:
        progress = advance_replacement_batch(
            self.batch, self.effects, selections=() if selection is None else (selection,),
        )
        pending = progress.pending
        if pending is not None:
            chooser = pending.choice.chooser
            held = (
                {"held_turn_entry": entry.to_dict()} if entry is not None
                else {"held_triggers": [item.to_dict() for item in held_triggers]}
            )
            host.permissions.issue(
                kind="replacement.order", role="pilot", actors=[chooser], allowed_actions=["choose"],
                payload_by_actor={chooser: replacement_choice_payload(pending, self.effects)},
                continuation={
                    "replacement_resume_kind": (
                        TURN_START_SKIP_RESUME if entry is not None else TURN_BOUNDARY_SKIP_RESUME
                    ),
                    "turn_action_actor": chooser,
                    "turn_action_frame": _frame(host),
                    **held,
                    "replacement_batch": self.batch.to_dict(),
                    "replacement_effects": [effect.to_dict() for effect in self.effects],
                },
            )
            return None
        event, = progress.batch.events
        effect_id, = event.applied_effects
        grant = self.grants.get(effect_id)
        if grant is not None:
            _consume(host, grant, effect_id)
        return effect_id

    def matches(self, restored: ReplacementContinuation) -> bool:
        return (
            self.batch.events[0].affected_player == restored.turn_action_actor
            and self.batch == restored.batch
            and self.effects == restored.effects
        )


def _plan(host: Any, active: str, step: str) -> _SkipPlan | None:
    boundary = _STEP_BOUNDARIES.get(step)
    return None if boundary is None else _SkipPlan.build(host, active, boundary, step=step)


def omit_opening_draw(state: Any, *, inserted: bool) -> bool:
    """CR 103.8a-c. Extra phases and inserted steps have independent draws."""
    extra = state.additional_beginning_phases
    return (state.turn_sequence == 1 and not inserted
            and not (extra is not None and extra.active)
            and not state.config.effective_first_player_draws(len(state.turn_order)))


def apply_step_skip_replacement(host, active, step, held_triggers, *, selection=None, inserted=False) -> bool | None:
    """Return whether the boundary was skipped, or suspend at an issued choice."""

    # CR 103.8a-b removes the step itself. Do this before spending a scheduled
    # skip or creating any step-begin triggers. Older records only omit the draw.
    state = host.state
    if step == "draw" and state.turn_sequence == 1:
        version = state.config.opening_draw_step_version
        if version is not None and (type(version) is not int or version != 1):
            raise GameRuleError("Unsupported opening draw step version")
        if version == 1 and omit_opening_draw(state, inserted=inserted):
            if selection is not None:
                raise GameRuleError("No replacement choice applies to the omitted opening draw step")
            return True

    plan = _plan(host, active, step) if host.state.scheduled_turn_skips else None
    if plan is None:
        if selection is not None:
            raise GameRuleError("Scheduled skip choice is no longer applicable")
        return current_step_is_skipped(host, active, step)
    effect_id = plan.resolve(host, selection, held_triggers=held_triggers)
    if effect_id is None:
        return None
    boundary = plan.batch.events[0].payload["boundary"]
    host._log(
        active, "turn.skip.applied", f"{active} skipped {boundary}.",
        {"boundary": boundary, "effect": effect_id}, importance=2, changed_players=[active],
    )
    return True


def _turn_start_plan(host: Any, entry: TurnEntry) -> _SkipPlan | None:
    return _SkipPlan.build(host, entry.player, TurnBoundary.TURN, entry=entry)


def apply_turn_start_skip_replacement(host, entry, *, selection=None) -> bool | None:
    """Apply one live skip before a turn begins, pausing for CR 616 when needed."""
    plan = _turn_start_plan(host, entry)
    if plan is None:
        if selection is not None:
            raise GameRuleError("Extra-turn replacement is no longer applicable")
        return False
    effect_id = plan.resolve(host, selection, entry=entry)
    if effect_id is None:
        return None
    # Preserve the existing rotation and journal order for scheduled-only
    # normal and extra turns. Mixed/static offers have a distinct wire shape.
    if len(plan.effects) == len(plan.grants):
        host.turn_steps._advance_normal_rotation(entry)
        host._log(
            entry.player, "turn.skip.applied", f"{entry.player} skipped a turn.",
            {"grant": effect_id, "turn": entry.turn_id, "extra": entry.extra},
            importance=2, changed_players=[entry.player],
        )
        return True
    host._log(
        entry.player, "turn.skip.applied", f"{entry.player} skipped an extra turn.",
        {"effect": effect_id, "turn": entry.turn_id, "extra": True},
        importance=2, changed_players=[entry.player],
    )
    return True


def resume_turn_start_skip(host, restored, selection, *, error_type):
    if type(selection) is not str or thaw_value(restored.turn_action_frame) != _frame(host):
        raise error_type("Extra-turn replacement continuation is stale or malformed")
    entry = TurnEntry.from_dict(thaw_value(restored.held_turn_entry))
    if not entry.extra and (
        entry.player != host.turn_steps.next_normal_player()
        or entry.turn_id != f"N{host.state.ref_counters.get('N')}"
        or host.state.extra_turns or entry.source is not None
        or entry.created_sequence != host.state.turn_sequence
    ):
        raise error_type("Scheduled normal turn no longer matches the live rotation")
    plan = _turn_start_plan(host, entry)
    if plan is None or not plan.matches(restored):
        raise error_type("Extra-turn replacement offers no longer match the live boundary")
    host.turn_steps.begin_turn(entry, boundary_replacement=selection)


def resume_turn_boundary_skip(host, restored, selection, *, error_type):
    if type(selection) is not str or thaw_value(restored.turn_action_frame) != _frame(host):
        raise error_type("Scheduled skip continuation is stale or malformed")
    from .turn_step_owner import TURN_STEPS

    index = host.state.phase_index
    if not 0 <= index < len(TURN_STEPS):
        raise error_type("Scheduled skip boundary is invalid")
    _phase, step = TURN_STEPS[index]
    plan = _plan(host, restored.turn_action_actor, step)
    if plan is None or not plan.matches(restored):
        raise error_type("Scheduled skip offers no longer match the live boundary")
    host.turn_steps.enter_step(
        held_triggers=tuple(StackItem.from_dict(thaw_value(item.payload)) for item in restored.held_triggers),
        boundary_replacement=selection,
    )
