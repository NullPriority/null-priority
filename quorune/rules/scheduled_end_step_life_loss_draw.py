"""Neutral owner for each-player end-step optional draw if another player lost life.

CR 109.5, 119.3, 119.4, 120.3a, 121.1, 513.1, 603.2, 603.3, 608.2h:
"At the beginning of each player's end step, that player may draw a card if a
player other than you lost life this turn."

Key rules invariants:
- NOT an intervening-if trigger: triggers at the beginning of each player's end
  step (including the source controller's) even if no player has lost life yet.
- Condition is checked only as the triggered ability resolves, using the
  authoritative ``player_lost_life`` turn-history journal for the current turn.
- Counts any player other than the ability's controller (including the active
  player whose turn it is) who lost life this turn — even if that player later
  gained life, later lost the game, or lost life before this permanent entered.
- At most one card may be drawn regardless of how much life was lost or how
  many players lost life.
- The scheduled end-step player (not necessarily the source controller) chooses
  whether to draw (optional). If that player has already left the game, nothing
  happens.
- Reuses strictly existing trusted capabilities across traditional,
  commander_duel, and commander_review (0 new capability IDs).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from .scheduled_player_shapes import (
    SCHEDULED_PLAYER_CAPABILITY,
    SCHEDULED_PLAYER_DEPARTURE_COVERAGE,
    SCHEDULED_PLAYER_MECHANIC,
)
from .turn_life_loss_recovery import current_turn_life_loss_by_player


TEMPLATE = "each-player-end-step-other-life-loss-may-draw-v1"
OPERATION = "scheduled_end_step_other_life_loss_may_draw"
EVENT = "step.begin"
ACTIVE_ZONE = "battlefield"
VARIANT = "each_player_end_step"
VERSION = 1
FIELD = "other_player_lost_life_may_draw_version"
DRAW_CHOICE_FIELD = "draw_card"
DECISION_DRAW = "draw"
DECISION_DECLINE = "decline"
VALID_DECISIONS: tuple[str, ...] = (DECISION_DRAW, DECISION_DECLINE)
BOUND_DECISION_FIELD = "draw_decision"

EACH_PLAYER_END_STEP_CONDITION_DICT = {
    "all": [{"field": "step", "op": "eq", "value": "end_step"}]
}
EACH_PLAYER_END_STEP_CONDITION: FrozenMap = FrozenMap(
    EACH_PLAYER_END_STEP_CONDITION_DICT
)

CORE_MECHANICS = (
    SCHEDULED_PLAYER_MECHANIC,
    "cr-603-handling-triggered-abilities",
    "cr-121-drawing-a-card",
)

DEPENDENCIES = (
    SCHEDULED_PLAYER_CAPABILITY,
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
)

_CONTINUATION_KEYS = frozenset(
    {
        "op",
        "player",
        "count",
        "private",
        "schema_version",
        FIELD,
        "_choice_actor",
        "_controller",
        "_reason",
    }
)


@dataclass(frozen=True, slots=True)
class EndStepLifeLossDrawResult:
    """Committed outcome of resolving one each-player end-step draw trigger."""

    controller: str
    event_player: str
    condition_met: bool
    accepted: bool
    drew_card: bool


def end_step_life_loss_draw_effect(player: str = "$context.player") -> dict[str, Any]:
    """Return the canonical effect dict for the each-player end-step optional draw."""
    return {
        "op": OPERATION,
        "player": player,
        "count": 1,
        "private": True,
        "schema_version": VERSION,
        FIELD: 1,
    }


def uses_end_step_life_loss_draw(effect: Any) -> bool:
    """Return True if ``effect`` is marked as this operation."""
    return isinstance(effect, Mapping) and (
        FIELD in effect or effect.get("op") == OPERATION
    )


def _matches_symbolic_effect(effect: Any) -> bool:
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    return (
        isinstance(raw, Mapping)
        and raw == end_step_life_loss_draw_effect("$context.player")
        and type(raw.get("count")) is int
        and type(raw.get("schema_version")) is int
        and type(raw.get(FIELD)) is int
        and raw.get("private") is True
    )


def end_step_life_loss_draw_node_capabilities(
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return required trusted capabilities iff the node matches the exact closed shape."""
    if len(effects) != 1 or target_schema is not None:
        return ()
    if not _matches_symbolic_effect(effects[0]):
        return ()
    if mechanic_ids and SCHEDULED_PLAYER_MECHANIC not in set(mechanic_ids):
        return ()
    return DEPENDENCIES


def end_step_life_loss_draw_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return dependencies for a full SemanticProgram."""
    from .effect_shape_walkers import nested_effects

    marked = tuple(
        effect
        for effect in nested_effects((program.effects, program.handlers))
        if uses_end_step_life_loss_draw(effect)
    )
    if not marked:
        return ()
    owned = end_step_life_loss_draw_node_capabilities(
        program.effects, program.target_schema, program.coverage
    )
    if (
        not owned
        or tuple(program.effects) != marked
        or program.event != EVENT
        or program.active_zone != ACTIVE_ZONE
        or thaw_value(program.event_condition) != EACH_PLAYER_END_STEP_CONDITION_DICT
        or SCHEDULED_PLAYER_DEPARTURE_COVERAGE not in program.coverage
        or "intervening_condition" in program.coverage
        or program.cost_schema is not None
        or program.trigger_limit is not None
        or program.handlers
    ):
        raise ValueError(
            "End-step life-loss optional draw requires the exact untargeted "
            "each-player end-step trigger without an intervening-if clause"
        )
    return owned


def bind_end_step_life_loss_draw(
    host: Any,
    item: Any,
    effect: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    """Seal the active end-step player from the original triggered stack item."""
    if not uses_end_step_life_loss_draw(effect):
        return effect
    if not _matches_symbolic_effect(effect):
        raise ValueError("End-step life-loss draw has malformed symbolic fields")
    seat = item.context.get("player")
    if (
        item.kind != "triggered_ability"
        or item.targets
        or item.context.get("event") != EVENT
        or item.context.get("step") != "end_step"
        or type(seat) is not str
        or seat not in host.state.players
    ):
        raise ValueError("End-step life-loss draw lost its original scheduled participant")
    if not host.state.players[seat].in_game:
        return None
    return {
        **dict(thaw_value(effect)),
        "player": seat,
    }


def decode_resolved_end_step_life_loss_draw(effect: Mapping[str, Any]) -> str:
    """Validate a resolved effect dict and return the sealed event player seat."""
    if not isinstance(effect, Mapping) or effect.get("op") != OPERATION:
        raise GameRuleError("Resolved end-step life-loss draw has wrong operation")
    player = effect.get("player")
    allowed_keys = {"op", "player", "count", "private", "schema_version", FIELD, BOUND_DECISION_FIELD, "_controller"}
    if (
        type(player) is not str
        or not player
        or player.startswith("$")
        or effect.get("count") != 1
        or type(effect.get("count")) is not int
        or effect.get("private") is not True
        or type(effect.get("schema_version")) is not int
        or effect.get("schema_version") != VERSION
        or type(effect.get(FIELD)) is not int
        or effect.get(FIELD) != 1
        or not set(effect).issubset(allowed_keys)
    ):
        raise GameRuleError("Resolved end-step life-loss draw has malformed fields")
    return player


def another_player_lost_life_this_turn(state: Any, controller: str) -> bool:
    """Return True iff any player other than ``controller`` lost life this turn.

    Reads the authoritative ``player_lost_life`` turn-history journal for the
    current ``turn_sequence``. Includes players who later gained life or later
    lost the game, and does not require the trigger source to have been on the
    battlefield when the life loss occurred.
    """
    if type(controller) is not str or not controller:
        raise GameRuleError("Life-loss check requires a controller seat")
    losses = current_turn_life_loss_by_player(state)
    return any(
        player_id != controller and amount > 0
        for player_id, amount in losses.items()
    )


def _coerce_draw_decision(decision: bool | str | Mapping[str, Any] | None) -> bool:
    if decision is None:
        return False
    if type(decision) is bool:
        return decision
    if type(decision) is str:
        if decision == DECISION_DRAW:
            return True
        if decision == DECISION_DECLINE:
            return False
    if isinstance(decision, Mapping) and set(decision) == {DRAW_CHOICE_FIELD}:
        return _coerce_draw_decision(decision[DRAW_CHOICE_FIELD])
    from ..semantic_choices.model import SemanticChoiceError

    raise SemanticChoiceError(
        f"Optional draw decision must be bool, {DECISION_DRAW!r}/{DECISION_DECLINE!r}, "
        f"or {{{DRAW_CHOICE_FIELD!r}: ...}}"
    )


def resolve_end_step_life_loss_draw(
    host: Any,
    effect: Mapping[str, Any],
    *,
    controller: str,
    decision: bool | str | Mapping[str, Any] | None = None,
) -> EndStepLifeLossDrawResult:
    """Resolve the each-player end-step optional draw instruction."""
    event_player = decode_resolved_end_step_life_loss_draw(effect)
    player_state = host.state.players.get(event_player)
    if player_state is None or not player_state.in_game:
        return EndStepLifeLossDrawResult(controller, event_player, False, False, False)
    condition_met = another_player_lost_life_loss_check(host.state, controller)
    if not condition_met:
        return EndStepLifeLossDrawResult(controller, event_player, False, False, False)
    effective_decision = decision if decision is not None else effect.get(BOUND_DECISION_FIELD)
    accepted = _coerce_draw_decision(effective_decision)
    if not accepted:
        return EndStepLifeLossDrawResult(controller, event_player, True, False, False)
    host.apply_effect(
        {"op": "draw", "player": event_player, "count": 1, "private": True},
        actor=event_player,
    )
    return EndStepLifeLossDrawResult(controller, event_player, True, True, True)


def another_player_lost_life_loss_check(state: Any, controller: str) -> bool:
    return another_player_lost_life_this_turn(state, controller)


def prepare_end_step_life_loss_draw(
    host: Any,
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Prepare the scheduled end-step player's optional draw choice."""
    from ..semantic_choices.model import (
        ScalarChoice,
        automatic_preparation,
        requested_preparation,
    )

    event_player = decode_resolved_end_step_life_loss_draw(effect)
    controller = (
        getattr(context, "stack_controller", None)
        or getattr(context, "controller", None)
        or getattr(context, "actor", None)
    )
    reason = str(getattr(context, "reason", None) or OPERATION)
    player_state = host.state.players.get(event_player)
    if player_state is None or not player_state.in_game:
        return automatic_preparation(reason="scheduled_player_departed")
    if not another_player_lost_life_this_turn(host.state, controller):
        return automatic_preparation(reason="no_other_player_lost_life_this_turn")
    continuation = FrozenMap(
        {
            "op": OPERATION,
            "player": event_player,
            "count": 1,
            "private": True,
            "schema_version": VERSION,
            FIELD: 1,
            "_choice_actor": event_player,
            "_controller": controller,
            "_reason": reason,
        }
    )
    return requested_preparation(
        prompt="A player other than the source's controller lost life this turn. Choose 'draw' or 'decline'.",
        choice=ScalarChoice(
            field_name=DRAW_CHOICE_FIELD,
            legal_values=VALID_DECISIONS,
        ),
        public_context=FrozenMap(
            {
                "operation": OPERATION,
                "player": event_player,
                "legal_decisions": list(VALID_DECISIONS),
            }
        ),
        continuation_effect=continuation,
    )


def complete_end_step_life_loss_draw(
    host: Any,
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the scheduled player's optional draw choice and emit a DomainEffectIntent."""
    from ..semantic_choices.model import SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    del host
    if not isinstance(response, Mapping):
        raise SemanticChoiceError("End-step life-loss draw response must be a mapping")
    eff = continuation.effect if hasattr(continuation, "effect") else continuation
    if set(eff) != _CONTINUATION_KEYS:
        raise SemanticChoiceError("End-step life-loss draw continuation is malformed")
    actor = eff["_choice_actor"]
    active_seats = getattr(query, "active_seats", None)
    if active_seats is not None and actor not in active_seats:
        raise SemanticChoiceError("End-step life-loss draw actor is no longer active")
    if set(response) - {"action_id", "action", "choice_schema"} != {DRAW_CHOICE_FIELD}:
        raise SemanticChoiceError(f"Response must contain only {DRAW_CHOICE_FIELD!r}")
    chosen = response[DRAW_CHOICE_FIELD]
    if type(chosen) is not str or chosen not in VALID_DECISIONS:
        raise SemanticChoiceError(f"Optional draw decision must be one of {VALID_DECISIONS!r}")
    domain_effect = {
        "op": OPERATION,
        "player": eff["player"],
        "count": 1,
        "private": True,
        "schema_version": VERSION,
        FIELD: 1,
        BOUND_DECISION_FIELD: chosen,
        "_controller": eff["_controller"],
    }
    return intent_completion(
        DomainEffectIntent(
            operation=OPERATION,
            actor=actor,
            effect=FrozenMap(domain_effect),
            reason=eff["_reason"],
        )
    )


@dataclass(frozen=True, slots=True)
class EndStepLifeLossDrawChoiceHandler:
    """Semantic choice handler implementing the full protocol for optional end-step draw."""

    operation: str = OPERATION
    handler_id: str = "choice.trigger.scheduled-end-step-other-life-loss-may-draw.v1"
    schema_version: int = VERSION
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = (
        "CR 109.5",
        "CR 119.3",
        "CR 119.4",
        "CR 120.3a",
        "CR 121.1",
        "CR 513.1",
        "CR 603.2",
        "CR 603.3",
        "CR 608.2h",
    )
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = tuple(sorted(_CONTINUATION_KEYS))
    private_data: tuple[str, ...] = ("drawn_card",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema",
        "operation",
        "player",
        "legal_decisions",
    )
    mutation_path: tuple[str, ...] = (
        "DomainEffectIntent",
        "resolve_end_step_life_loss_draw",
    )
    replay_fixture: str = "scheduled-end-step-other-life-loss-may-draw"
    test_modules: tuple[str, ...] = ("tests.test_scheduled_upkeep_and_end_step_triggers_e2e",)

    def prepare_with_host(
        self, host: Any, effect: Mapping[str, Any], context: Any
    ) -> Any:
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return prepare_end_step_life_loss_draw(host, clean, context)

    def complete_with_host(
        self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any
    ) -> Any:
        return complete_end_step_life_loss_draw(host, continuation, response, query)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.context import shared_host_from_context_29cd3880
        from ..semantic_choices.model import SemanticChoiceError

        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError(
                "End-step life-loss draw choice requires a live host context"
            )
        return self.prepare_with_host(host, effect, context)

    def complete(
        self, continuation: Any, response: Mapping[str, Any], query: Any
    ) -> Any:
        from ..semantic_choices.model import SemanticChoiceError

        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError(
                "End-step life-loss draw choice requires a live host context"
            )
        return self.complete_with_host(host, continuation, response, query)


OPS: frozenset[str] = frozenset({OPERATION})
INTENT_TYPES: tuple[type, ...] = ()
CHOICE_HANDLERS: tuple[Any, ...] = (EndStepLifeLossDrawChoiceHandler(),)


def bind_end_step_life_loss_draw_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Adapter matching ``semantic_runtime.dispatch_extensions._BINDERS``."""
    bound = bind_end_step_life_loss_draw(host, item, raw_effect)
    return dict(bound) if bound is not None else None


def execute_end_step_life_loss_draw_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    """Unused placeholder: handler emits ``DomainEffectIntent`` routed to ``damage_life_and_turns``."""
    raise TypeError(
        f"Unexpected extension intent for {OPERATION!r}: {type(intent).__name__}"
    )


__all__ = [
    "ACTIVE_ZONE",
    "BOUND_DECISION_FIELD",
    "CHOICE_HANDLERS",
    "CORE_MECHANICS",
    "DECISION_DECLINE",
    "DECISION_DRAW",
    "DEPENDENCIES",
    "DRAW_CHOICE_FIELD",
    "EACH_PLAYER_END_STEP_CONDITION",
    "EACH_PLAYER_END_STEP_CONDITION_DICT",
    "EVENT",
    "FIELD",
    "INTENT_TYPES",
    "OPERATION",
    "OPS",
    "TEMPLATE",
    "VALID_DECISIONS",
    "VARIANT",
    "VERSION",
    "EndStepLifeLossDrawChoiceHandler",
    "EndStepLifeLossDrawResult",
    "another_player_lost_life_this_turn",
    "bind_end_step_life_loss_draw",
    "bind_end_step_life_loss_draw_effect",
    "complete_end_step_life_loss_draw",
    "decode_resolved_end_step_life_loss_draw",
    "end_step_life_loss_draw_effect",
    "end_step_life_loss_draw_node_capabilities",
    "end_step_life_loss_draw_program_dependencies",
    "execute_end_step_life_loss_draw_intent",
    "prepare_end_step_life_loss_draw",
    "resolve_end_step_life_loss_draw",
    "uses_end_step_life_loss_draw",
]
