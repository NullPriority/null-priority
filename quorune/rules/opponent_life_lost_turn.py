"""Neutral owner for controller end-step per-opponent actual turn life loss.

CR 101.4, 109.5, 119.2, 119.3, 119.4, 120.3a, 513.1, 603.2b, 603.3a, 608.2h:
"At the beginning of your end step, each opponent loses life equal to the life
they lost this turn. (Damage causes loss of life.)"

Reuses the existing ``life.loss.per_opponent_actual_turn_loss`` capability,
``PerPlayerQueryLifeLossSpec`` (schema version 4), authoritative
``player_lost_life`` turn-history journal, and canonical ``apply_life_changes``
replacement/commit pipeline. Zero new capability IDs are required.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..life_state import LifeChange, LifeTransition
from ..per_player_query_life_model import (
    BOUND_PER_PLAYER_QUERY_LIFE_KIND,
    OPPONENT_ACTUAL_TURN_LOSS_VERSION,
    PER_PLAYER_QUERY_LIFE_CAPABILITY,
    PER_PLAYER_QUERY_LIFE_KIND,
    PER_PLAYER_QUERY_LIFE_MECHANIC,
    PerPlayerQueryLifeLossSpec,
    PlayerLifeLossRelation,
    TurnLifeLossHistory,
    per_player_query_life_spec,
)
from ..replacement.immutable import FrozenMap, thaw_value
from ..team import TeamLedger
from .condition_schema_common import controller_step_condition
from .rdup_5_common import is_closed_typed_program
from .turn_life_loss_recovery import current_turn_life_loss_by_player


TEMPLATE = "your-end-step-opponent-actual-life-loss-v1"
EVENT = "step.begin"
ACTIVE_ZONE = "battlefield"
VARIANT = "your end step"
OPPONENT_ACTUAL_TURN_LOSS_CAPABILITY = "life.loss.per_opponent_actual_turn_loss"
CONTROLLER_END_STEP_CONDITION: FrozenMap = FrozenMap(
    controller_step_condition("end_step")
)

CORE_MECHANICS = (
    PER_PLAYER_QUERY_LIFE_MECHANIC,
    "cr-119-life",
    "cr-101-the-magic-golden-rules",
)

# Reuses existing trusted capabilities (supported on traditional,
# commander_duel, and commander_review). Zero new capability IDs required.
DEPENDENCIES = (
    "life.change.effect",
    OPPONENT_ACTUAL_TURN_LOSS_CAPABILITY,
    PER_PLAYER_QUERY_LIFE_CAPABILITY,
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)

_DISALLOWED_COVERAGE = frozenset(
    {"one_or_more_event_batch", "intervening_condition"}
)


@dataclass(frozen=True, slots=True)
class OpponentLifeLostTurnResult:
    """Committed outcome of resolving one per-opponent turn life-loss batch."""

    controller: str
    requested_changes: tuple[LifeChange, ...]
    transitions: tuple[LifeTransition, ...]
    records: tuple[Any, ...]
    changed_players: tuple[str, ...]

    @property
    def total_loss(self) -> int:
        return sum(
            record.amount
            for record in self.records
            if getattr(record, "direction", None) == "loss"
        )


def opponent_life_lost_turn_spec() -> PerPlayerQueryLifeLossSpec:
    """Return the canonical schema-v4 per-opponent actual turn loss spec."""
    return PerPlayerQueryLifeLossSpec(
        TurnLifeLossHistory.ACTUAL_CURRENT_TURN_LOSS,
        PlayerLifeLossRelation.OPPONENTS,
        schema_version=OPPONENT_ACTUAL_TURN_LOSS_VERSION,
    )


def opponent_life_lost_turn_effect() -> dict[str, Any]:
    """Return the canonical untargeted opponent turn life-loss effect dict."""
    return {
        "op": "lose_life_each_opponent",
        "amount": opponent_life_lost_turn_spec().to_dict(),
    }


def _matches_exact_effect(effect: Any) -> bool:
    if not isinstance(effect, Mapping):
        return False
    try:
        spec = per_player_query_life_spec(effect, runtime=False)
    except (TypeError, ValueError, KeyError):
        return False
    raw = thaw_value(effect)
    return (
        isinstance(raw, Mapping)
        and set(raw) == {"op", "amount"}
        and raw.get("op") == "lose_life_each_opponent"
        and spec == opponent_life_lost_turn_spec()
    )


def _matches_controller_end_step_condition(condition: Any) -> bool:
    if not isinstance(condition, Mapping):
        return False
    try:
        return FrozenMap(thaw_value(condition)) == CONTROLLER_END_STEP_CONDITION
    except (TypeError, ValueError):
        return False


def opponent_life_lost_turn_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused capability dependencies iff effect/schema match exactly."""
    del mechanic_ids
    if (
        target_schema is not None
        or cost_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not _matches_exact_effect(effects[0])
    ):
        return ()
    return DEPENDENCIES


def your_end_step_opponent_turn_life_loss_program_dependencies(
    program: Any,
) -> tuple[str, ...]:
    """Validate and return capability dependencies for a controller-end-step loss trigger."""
    if program is None:
        return ()
    provenance = getattr(program, "provenance", None) or {}
    template_id = provenance.get("template_id")
    effects = getattr(program, "effects", ())
    matches_effect = len(effects) == 1 and _matches_exact_effect(effects[0])
    matches_condition = _matches_controller_end_step_condition(
        getattr(program, "event_condition", None)
    )
    if template_id != TEMPLATE and not (matches_effect and matches_condition):
        return ()

    ability_id = str(getattr(program, "ability_id", "") or "")
    coverage = set(getattr(program, "coverage", ()))
    valid = (
        getattr(program, "event", None) == EVENT
        and getattr(program, "active_zone", None) == ACTIVE_ZONE
        and ability_id.startswith("trigger:")
        and matches_condition
        and getattr(program, "target_schema", None) is None
        and getattr(program, "cost_schema", None) is None
        and not getattr(program, "handlers", ())
        and getattr(program, "trigger_limit", None) is None
        and getattr(program, "destination", None) is None
        and not _DISALLOWED_COVERAGE.intersection(coverage)
        and matches_effect
    )
    if not valid:
        raise ValueError(
            "Controller end-step actual turn life loss requires an untargeted "
            "your-end-step battlefield trigger with schema-v4 opponent turn loss"
        )
    return DEPENDENCIES


def is_your_end_step_opponent_turn_life_loss_program(program: Any) -> bool:
    """True iff ``program`` matches this closed controller-end-step trigger."""
    if program is None:
        return False
    provenance = getattr(program, "provenance", None) or {}
    if provenance.get("template_id") != TEMPLATE:
        effects = getattr(program, "effects", ())
        if not (
            len(effects) == 1
            and _matches_exact_effect(effects[0])
            and _matches_controller_end_step_condition(
                getattr(program, "event_condition", None)
            )
        ):
            return False
    try:
        return bool(your_end_step_opponent_turn_life_loss_program_dependencies(program))
    except ValueError:
        return False


def is_closed_opponent_life_lost_turn_program(program: Any) -> bool:
    """True iff ``program`` carries every required capability dependency."""
    return is_closed_typed_program(
        your_end_step_opponent_turn_life_loss_program_dependencies,
        program,
    )


def life_lost_this_turn_by_player(state: Any) -> dict[str, int]:
    """Return actual current-turn life loss per player from ``turn_history``.

    Delegates directly to ``current_turn_life_loss_by_player``. Both damage
    and pay-life/direct life loss are recorded under ``player_lost_life``;
    life gain never cancels prior loss; missing or corrupt history fails closed.
    """
    return dict(current_turn_life_loss_by_player(state))


def opponent_life_lost_turn_changes(
    host: Any,
    controller: str,
) -> tuple[LifeChange, ...]:
    """Compute simultaneous negative ``LifeChange`` entries for active opponents."""
    active = tuple(host.active_seats)
    if type(controller) is not str or controller not in active:
        raise GameRuleError("Per-opponent turn life loss requires an active controller")
    order = tuple(host.apnap_order())
    ledger = TeamLedger.read(host.state)
    losses = current_turn_life_loss_by_player(host.state)
    changes: list[LifeChange] = []
    for seat in order:
        if seat in active and ledger.are_opponents(controller, seat):
            lost = losses.get(seat, 0)
            if lost > 0:
                changes.append(LifeChange(seat, -lost))
    return tuple(changes)


def resolve_opponent_life_lost_turn(
    host: Any,
    value: Mapping[str, Any],
    item: Any,
) -> dict[str, Any]:
    """Bind per-opponent turn life loss via the canonical query resolver."""
    from ..semantic_runtime.per_player_query_life import resolve_per_player_query_life

    if not isinstance(value, Mapping):
        raise ValueError("Per-opponent turn life loss value must be a mapping")
    kind = value.get("kind")
    if kind == PER_PLAYER_QUERY_LIFE_KIND:
        spec = PerPlayerQueryLifeLossSpec.from_dict(value)
        if spec != opponent_life_lost_turn_spec():
            raise ValueError(
                "Expected schema-v4 actual current-turn opponent life loss spec"
            )
    elif kind != BOUND_PER_PLAYER_QUERY_LIFE_KIND:
        raise ValueError(f"Unsupported per-opponent turn life loss kind: {kind!r}")
    return resolve_per_player_query_life(host, value, item)


def apply_opponent_life_lost_turn(
    host: Any,
    *,
    actor: str,
    source_ref: str | None = None,
    reason: str = "opponent_life_lost_turn",
    replacement_selections: Sequence[Any] = (),
    event_prefix: str | None = None,
) -> OpponentLifeLostTurnResult:
    """Resolve and commit each opponent's current-turn life loss simultaneously.

    Routes the batch through ``prepare_life_effect_changes`` and
    ``commit_prepared_life_effect_changes`` (which calls
    ``commit_life_change_batch`` -> ``apply_life_changes``), preserving all
    active life-loss replacements, multipliers, and prohibitions.
    """
    from ..effect_runtime.life_effects import (
        commit_prepared_life_effect_changes,
        prepare_life_effect_changes,
        summarize_life_change_batch,
    )

    changes = opponent_life_lost_turn_changes(host, actor)
    if not changes:
        return OpponentLifeLostTurnResult(
            controller=actor,
            requested_changes=(),
            transitions=(),
            records=(),
            changed_players=(),
        )
    effect_payload: dict[str, Any] = {
        "op": "lose_life_each_opponent",
        "source": source_ref,
        "cause": reason,
    }
    if replacement_selections:
        effect_payload["_replacement_selections"] = tuple(replacement_selections)
    prepared = prepare_life_effect_changes(
        host,
        changes,
        effect=effect_payload,
        actor=actor,
        reason=reason,
        event_prefix=event_prefix,
    )
    committed = commit_prepared_life_effect_changes(host, prepared)
    result = summarize_life_change_batch(committed)
    logger = getattr(host, "_log", None)
    if callable(logger):
        logger(
            actor,
            "effect.life",
            "Per-player simultaneous life loss resolved.",
            {
                "players": [change.player for change in changes],
                "requested_deltas": {change.player: change.amount for change in changes},
                **result.to_dict(),
            },
            importance=2,
            changed_players=list(result.changed_players),
        )
    return OpponentLifeLostTurnResult(
        controller=actor,
        requested_changes=changes,
        transitions=committed.plan.transitions,
        records=committed.records,
        changed_players=result.changed_players,
    )


__all__ = [
    "ACTIVE_ZONE",
    "CONTROLLER_END_STEP_CONDITION",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT",
    "OPPONENT_ACTUAL_TURN_LOSS_CAPABILITY",
    "OpponentLifeLostTurnResult",
    "TEMPLATE",
    "VARIANT",
    "apply_opponent_life_lost_turn",
    "is_closed_opponent_life_lost_turn_program",
    "is_your_end_step_opponent_turn_life_loss_program",
    "life_lost_this_turn_by_player",
    "opponent_life_lost_turn_changes",
    "opponent_life_lost_turn_effect",
    "opponent_life_lost_turn_node_capabilities",
    "opponent_life_lost_turn_spec",
    "resolve_opponent_life_lost_turn",
    "your_end_step_opponent_turn_life_loss_program_dependencies",
]
