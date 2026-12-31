"""Neutral runtime and capability owner for end-step self-counter intervening-if triggers.

CR 122.1, 603.2, 603.3a, 603.4, 608.2a, 614.1:
"At the beginning of each end step, if this creature dealt damage to an opponent
this turn, put a +1/+1 counter on it."

The intervening-if predicate checks the canonical current-turn ``player_damaged``
journal for positive committed damage dealt by the source's exact logical object
incarnation to a current opponent of its controller. Both combat and noncombat
damage qualify unless ``require_combat`` is set. Counter placement is routed
through ``place_counters_on_refs`` so quantity replacements and static
prohibitions apply normally.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
    FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
)
from ..counter_names import normalized_counter_name
from ..counter_placement import place_counters_on_refs
from ..damage_turn_history import COMBAT_DAMAGE_HISTORY_MARKER
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..team import TeamLedger
from ..turn_history import current_turn_history_events
from .dependency_validators import validate_effect_field_trigger_program
from .effect_shape_walkers import nested_effects
from .rdup_4_common import validate_bound_trigger_program


FIELD = "end_step_damaged_opponent_counter_version"
VERSION = 1
SPEC_FIELD = "end_step_damaged_opponent_counter"
OPERATION = "put_self_counter_if_damaged_opponent_this_turn"
CONDITION_KIND = "source_dealt_damage_to_opponent_this_turn"
TEMPLATE = "end-step-damaged-opponent-counter-v1"
MECHANIC = "end-step-damaged-opponent-counter"

EVENT = "step.begin"
ACTIVE_ZONE = "battlefield"
VARIANT = "each end step"
DEFAULT_COUNTER_NAME = "+1/+1"
DEFAULT_COUNTER_AMOUNT = 1

DEPENDENCIES: tuple[str, ...] = (
    "trigger.condition.fixed_public_state",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "counter.producer.fixed_effect",
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-122-counters",
    "cr-603-handling-triggered-abilities",
    MECHANIC,
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "counter_name", "amount", "require_combat"})
_ALLOWED_CONDITION_KEYS = frozenset({"schema_version", "kind", "require_combat"})


def _validate_positive_int(value: Any, label: str) -> int:
    if type(value) is not int or value < 1:
        raise ValueError(f"{label} must be a positive integer")
    return value


def _validate_counter_name(value: Any) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError("Counter name must be a nonempty string")
    if value != value.strip() or value.startswith("$"):
        raise ValueError(f"Counter name must be canonical and literal: {value!r}")
    normalized = normalized_counter_name(value)
    if normalized != value:
        raise ValueError(f"Counter name must already be normalized: {value!r}")
    return normalized


@dataclass(frozen=True, slots=True)
class EndStepDamagedOpponentCounterSpec:
    """Closed specification for placing counters on self at end step if it damaged an opponent."""

    controller: str = "$controller"
    counter_name: str = DEFAULT_COUNTER_NAME
    amount: int = DEFAULT_COUNTER_AMOUNT
    require_combat: bool = False

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("controller must be a nonempty string")
        object.__setattr__(self, "counter_name", _validate_counter_name(self.counter_name))
        _validate_positive_int(self.amount, "amount")
        if type(self.require_combat) is not bool:
            raise ValueError("require_combat must be a bool")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "counter_name": self.counter_name,
            "amount": self.amount,
            "require_combat": self.require_combat,
        }

    @classmethod
    def from_mapping(cls, raw: Any) -> "EndStepDamagedOpponentCounterSpec":
        if not isinstance(raw, Mapping):
            raise ValueError("end_step_damaged_opponent_counter spec must be a mapping")
        keys = set(raw.keys())
        if keys != _ALLOWED_SPEC_KEYS:
            raise ValueError(
                f"end_step_damaged_opponent_counter spec keys must be {sorted(_ALLOWED_SPEC_KEYS)}, got {sorted(keys)}"
            )
        return cls(
            controller=raw["controller"],
            counter_name=raw["counter_name"],
            amount=raw["amount"],
            require_combat=raw["require_combat"],
        )


def condition_spec(*, require_combat: bool = False) -> dict[str, Any]:
    """Build the closed intervening-if condition payload."""
    if type(require_combat) is not bool:
        raise ValueError("require_combat must be a bool")
    return {
        "schema_version": VERSION,
        "kind": CONDITION_KIND,
        "require_combat": require_combat,
    }


def is_damaged_opponent_condition(value: Any) -> bool:
    return isinstance(value, Mapping) and value.get("kind") == CONDITION_KIND


def validate_condition_spec(value: Any) -> bool:
    """Validate and return ``require_combat`` from a closed condition mapping."""
    if not is_damaged_opponent_condition(value):
        raise ValueError("Expected a source_dealt_damage_to_opponent_this_turn condition")
    if set(value.keys()) != _ALLOWED_CONDITION_KEYS:
        raise ValueError("source_dealt_damage_to_opponent_this_turn condition has unexpected keys")
    if type(value.get("schema_version")) is not int or value["schema_version"] != VERSION:
        raise ValueError("Unsupported source_dealt_damage_to_opponent_this_turn schema_version")
    require_combat = value.get("require_combat")
    if thaw_value(FrozenMap(value)) != condition_spec(require_combat=require_combat):
        raise ValueError("source_dealt_damage_to_opponent_this_turn condition is malformed")
    return require_combat


def event_condition(*, require_combat: bool = False) -> dict[str, Any]:
    """Build the trigger event condition for each end step with the intervening-if check."""
    return {
        "all": [
            {"field": "step", "op": "eq", "value": "end_step"},
            {
                "field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
                "op": "truthy",
                "value": True,
                "condition": condition_spec(require_combat=require_combat),
            },
        ]
    }


def end_step_damaged_opponent_counter_effect(
    *,
    controller: str = "$controller",
    counter_name: str = DEFAULT_COUNTER_NAME,
    amount: int = DEFAULT_COUNTER_AMOUNT,
    require_combat: bool = False,
) -> dict[str, Any]:
    """Build the canonical neutral effect dictionary."""
    spec = EndStepDamagedOpponentCounterSpec(
        controller=controller,
        counter_name=counter_name,
        amount=amount,
        require_combat=require_combat,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def validate_effect_dict(effect: Any) -> EndStepDamagedOpponentCounterSpec:
    """Validate one effect dictionary and return its typed spec."""
    if not isinstance(effect, Mapping):
        raise ValueError("end_step_damaged_opponent_counter effect must be a mapping")
    keys = set(effect.keys())
    if keys != _ALLOWED_EFFECT_KEYS:
        raise ValueError(
            f"end_step_damaged_opponent_counter effect keys must be {sorted(_ALLOWED_EFFECT_KEYS)}, got {sorted(keys)}"
        )
    if effect.get("op") != OPERATION or effect.get(FIELD) != VERSION:
        raise ValueError("end_step_damaged_opponent_counter effect header mismatch")
    return EndStepDamagedOpponentCounterSpec.from_mapping(effect[SPEC_FIELD])


def damaged_opponents_by_source_this_turn(
    state: Any,
    *,
    source_incarnation: str,
    controller: str,
    require_combat: bool = False,
) -> tuple[str, ...]:
    """Return sorted distinct opponent seats dealt positive damage by ``source_incarnation`` this turn.

    Uses the canonical current-turn ``player_damaged`` journal only:
    - Creature damage (``permanent_damaged``) is ignored.
    - Prevented damage (``amount <= 0``) is ignored.
    - Self and teammate damage is excluded via ``TeamLedger.are_opponents``.
    - Missing or stale turn history fails closed as empty.
    """
    if type(source_incarnation) is not str or not source_incarnation:
        return ()
    if type(controller) is not str or controller not in state.players:
        return ()
    history = getattr(state, "turn_history", None)
    if (
        history is None
        or getattr(history, "schema_version", None) != 1
        or getattr(history, "turn_sequence", None) != state.turn_sequence
    ):
        return ()
    ledger = TeamLedger.read(state)
    events = current_turn_history_events(
        history,
        turn_sequence=state.turn_sequence,
        kind="player_damaged",
    )
    return tuple(sorted({
        event.target
        for event in events
        if event.object_incarnation == source_incarnation
        and event.target_kind == "player"
        and event.target in state.players
        and event.amount > 0
        and ledger.are_opponents(controller, event.target)
        and (not require_combat or COMBAT_DAMAGE_HISTORY_MARKER in event.types)
    }))


def source_dealt_damage_to_opponent_this_turn(
    host: Any,
    source: Any,
    raw_condition: Any = None,
) -> bool:
    """Evaluate the CR 603.4 intervening-if predicate at trigger or resolution time."""
    require_combat = (
        False if raw_condition is None else validate_condition_spec(raw_condition)
    )
    if source is None:
        return False
    if getattr(source, "zone", None) != ACTIVE_ZONE:
        return False
    controller = getattr(source, "controller", None)
    if type(controller) is not str or controller not in host.state.players:
        return False
    source_incarnation = getattr(source, "logical_object_id", None)
    return bool(
        damaged_opponents_by_source_this_turn(
            host.state,
            source_incarnation=source_incarnation,
            controller=controller,
            require_combat=require_combat,
        )
    )


def resolve_end_step_damaged_opponent_counter(
    host: Any,
    *,
    source: Any,
    controller: str,
    spec: EndStepDamagedOpponentCounterSpec | Mapping[str, Any],
    selections: Sequence[str | None | Mapping[str, Any]] = (),
    reason: str = "end_step_damaged_opponent_counter",
) -> dict[str, Any]:
    """Re-check the intervening-if condition (CR 603.4) and place counters on ``source``."""
    parsed = (
        spec
        if isinstance(spec, EndStepDamagedOpponentCounterSpec)
        else EndStepDamagedOpponentCounterSpec.from_mapping(spec)
    )
    if source is None or getattr(source, "zone", None) != ACTIVE_ZONE:
        return {
            "resolved": False,
            "reason": "source_left_battlefield",
            "placed": 0,
            "counter_name": parsed.counter_name,
            "amount_requested": parsed.amount,
            "damaged_opponents": (),
            "source_ref": None,
            "source_incarnation": None,
            "results": (),
        }
    current_controller = getattr(source, "controller", None)
    if current_controller != controller or controller not in host.state.players:
        return {
            "resolved": False,
            "reason": "controller_mismatch",
            "placed": 0,
            "counter_name": parsed.counter_name,
            "amount_requested": parsed.amount,
            "damaged_opponents": (),
            "source_ref": getattr(source, "ref", None),
            "source_incarnation": getattr(source, "logical_object_id", None),
            "results": (),
        }
    source_incarnation = getattr(source, "logical_object_id", None)
    opponents = damaged_opponents_by_source_this_turn(
        host.state,
        source_incarnation=source_incarnation,
        controller=controller,
        require_combat=parsed.require_combat,
    )
    if not opponents:
        return {
            "resolved": False,
            "reason": "intervening_if_not_met",
            "placed": 0,
            "counter_name": parsed.counter_name,
            "amount_requested": parsed.amount,
            "damaged_opponents": (),
            "source_ref": getattr(source, "ref", None),
            "source_incarnation": source_incarnation,
            "results": (),
        }
    results = place_counters_on_refs(
        host,
        actor=controller,
        object_refs=(source.ref,),
        counter_name=parsed.counter_name,
        amount=parsed.amount,
        selections=selections,
        reason=reason,
        source_ref=source.ref,
        effect_generated=True,
    )
    placed = sum(int(result.placed) for result in results)
    return {
        "resolved": True,
        "reason": "ok",
        "placed": placed,
        "counter_name": parsed.counter_name,
        "amount_requested": parsed.amount,
        "damaged_opponents": opponents,
        "source_ref": source.ref,
        "source_incarnation": source_incarnation,
        "results": results,
    }


def program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled trigger program using this mechanic and return its dependencies."""
    effects = getattr(program, "effects", ())
    if len(effects) != 1 or FIELD not in effects[0]:
        raise ValueError("Expected exactly one end_step_damaged_opponent_counter effect")
    spec = validate_effect_dict(effects[0])
    return validate_effect_field_trigger_program(
        program,
        field=FIELD,
        event=EVENT,
        event_condition=event_condition(require_combat=spec.require_combat),
        expected_effects=(effects[0],),
        dependencies=DEPENDENCIES,
        error_message="End-step damaged-opponent counter trigger requires its exact intervening-if shape",
        require_int_field=True,
        required_coverage=("intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE),
    )


def register_end_step_damaged_opponent_counter_capabilities(program: Any) -> tuple[str, ...]:
    """Return existing capability dependencies when ``program`` uses this mechanic."""
    effects = getattr(program, "effects", ())
    if not any(isinstance(effect, Mapping) and FIELD in effect for effect in nested_effects(effects)):
        return ()
    return program_dependencies(program)


def bind_end_step_damaged_opponent_counter(host: Any, item: Any, effects: Sequence[Mapping[str, Any]]):
    """Hub hook: validate and resolve a bound end-step damaged-opponent counter trigger item."""
    if not any(isinstance(effect, Mapping) and FIELD in effect for effect in nested_effects(effects)):
        return None
    error_message = "End-step damaged-opponent counter trigger lost its original end-step context"
    spec = validate_effect_dict(effects[0])
    validate_bound_trigger_program(
        host,
        item,
        effects,
        program_dependencies_fn=program_dependencies,
        expected_effects=(end_step_damaged_opponent_counter_effect(**spec.to_dict()),),
        error_message=error_message,
    )
    try:
        if (
            item.targets
            or item.context.get("event") != EVENT
            or item.context.get("step") != "end_step"
            or item.controller not in host.active_seats
        ):
            raise ValueError(error_message)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    source = host.state.cards.get(item.source_object_id) if getattr(item, "source_object_id", None) else None
    if source is not None and source.logical_object_id != getattr(item, "source_logical_object_id", source.logical_object_id):
        source = None
    return resolve_end_step_damaged_opponent_counter(
        host,
        source=source,
        controller=item.controller,
        spec=spec,
        reason=TEMPLATE,
    )


__all__ = [
    "ACTIVE_ZONE",
    "CONDITION_KIND",
    "CORE_MECHANICS",
    "DEFAULT_COUNTER_AMOUNT",
    "DEFAULT_COUNTER_NAME",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "TEMPLATE",
    "VARIANT",
    "VERSION",
    "EndStepDamagedOpponentCounterSpec",
    "bind_end_step_damaged_opponent_counter",
    "condition_spec",
    "damaged_opponents_by_source_this_turn",
    "end_step_damaged_opponent_counter_effect",
    "event_condition",
    "is_damaged_opponent_condition",
    "program_dependencies",
    "register_end_step_damaged_opponent_counter_capabilities",
    "resolve_end_step_damaged_opponent_counter",
    "source_dealt_damage_to_opponent_this_turn",
    "validate_condition_spec",
    "validate_effect_dict",
]
