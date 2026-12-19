"""Shared controller step-beginning hand-refill owner (end step and upkeep)."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
    FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
    FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec,
)
from ..replacement.immutable import FrozenMap, immutable_fingerprint
from .effect_shape_walkers import contains_nested_key


MAXIMUM_LIMIT = 20
_SCHEDULED_TEMPLATE = "fixed-typed-effect-step-trigger-v1"


@dataclass(frozen=True, slots=True)
class ControllerStepHandRefillProfile:
    step: str
    phase: str
    capability: str
    template: str
    field: str
    label: str
    rule_references: tuple[str, ...]

    @property
    def dependencies(self) -> tuple[str, ...]:
        return (
            self.capability,
            "trigger.condition.fixed_public_state",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        )

    def hand_condition(self, limit: int) -> FixedPublicStateConditionSpec:
        if type(limit) is not int or not 1 <= limit <= MAXIMUM_LIMIT:
            raise ValueError(f"{self.label} hand refill requires a bounded positive integer limit")
        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.CONTROLLER_HAND_COUNT_AT_MOST,
            amount=limit - 1,
        )

    def effect(self, limit: int) -> dict[str, object]:
        self.hand_condition(limit)
        return {"op": "draw", "player": "$controller", self.field: {"schema_version": 1, "limit": limit}}

    def effect_limit(self, raw: Mapping[str, object]) -> int:
        spec = raw.get(self.field)
        if not isinstance(spec, Mapping) or type(spec.get("schema_version")) is not int:
            raise ValueError(f"Invalid {self.label.lower()} hand refill descriptor")
        limit = spec.get("limit")
        if FrozenMap(raw) != FrozenMap(self.effect(limit)):
            raise ValueError(f"Invalid {self.label.lower()} hand refill instruction")
        return limit

    def event_condition(self, limit: int) -> dict[str, object]:
        return {"all": [
            {"all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "step", "op": "eq", "value": self.step},
            ]},
            {
                "field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
                "op": "truthy",
                "value": True,
                "condition": self.hand_condition(limit).to_dict(),
            },
        ]}

    def node_capabilities(self, *, effects, target_schema, mechanic_ids):
        if target_schema is not None or len(effects) != 1 or self.field not in effects[0]:
            return ()
        try:
            self.effect_limit(effects[0])
        except ValueError:
            return ()
        return self.dependencies

    def program_dependencies(self, program):
        if not (
            contains_nested_key((program.effects, program.handlers), self.field)
            or self.capability in program.capability_dependencies
        ):
            return ()
        if (
            program.event != "step.begin"
            or program.active_zone != "battlefield"
            or program.target_schema is not None
            or program.cost_schema is not None
            or program.handlers
            or program.destination is not None
            or program.trigger_limit is not None
            or program.requires_arbiter
            or program.provenance.get("template_id") != _SCHEDULED_TEMPLATE
            or not {"intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE} <= set(program.coverage)
            or len(program.effects) != 1
        ):
            raise ValueError(f"{self.label} hand refill requires one original untargeted trigger")
        limit = self.effect_limit(program.effects[0])
        if immutable_fingerprint(program.event_condition) != immutable_fingerprint(self.event_condition(limit)):
            raise ValueError(f"{self.label} hand refill must share its exact intervening threshold")
        return self.dependencies

    def bind_refill(self, host, item, raw):
        limit = self.effect_limit(raw)
        program = host.semantics.get(item.semantic_key) if item.semantic_key else None
        context = item.context
        controller = item.controller
        source = item.source_object_id
        logical = context.get("source_logical_object_id")
        prefix = f"{source}@"
        epoch = logical.removeprefix(prefix) if isinstance(logical, str) and logical.startswith(prefix) else ""
        if (
            program is None
            or not host.semantic_program_is_current_trusted(program)
            or self.capability not in program.capability_dependencies
            or not self.program_dependencies(program)
            or FrozenMap(program.effects[0]) != FrozenMap(raw)
            or item.kind != "triggered_ability"
            or "copied_from_stack" in context
            or item.targets
            or context.get("currently_resolving") is not True
            or (context.get("event"), context.get("phase"), context.get("step"), context.get("source_zone"))
            != ("step.begin", self.phase, self.step, "battlefield")
            or controller not in host.active_seats
            or context.get("player") != controller
            or context.get("intervening_condition_controller") != controller
            or not isinstance(source, str)
            or not source
            or not epoch.isascii()
            or not epoch.isdecimal()
            or immutable_fingerprint(context.get("intervening_condition"))
            != immutable_fingerprint(self.event_condition(limit))
        ):
            raise ValueError(f"{self.label} hand refill lost its original authenticated trigger")
        count = limit - len(host.state.players[controller].zones["hand"])
        return {"op": "draw", "player": controller, "count": count, "private": True} if count > 0 else None


END_STEP_HAND_REFILL = ControllerStepHandRefillProfile(
    step="end_step",
    phase="ending",
    capability="trigger.condition.controller_end_step_hand_refill",
    template="controller-end-step-hand-refill-v1",
    field="controller_end_step_hand_refill",
    label="End-step",
    rule_references=("121.1", "513.1a", "603.4", "603.8"),
)

UPKEEP_HAND_REFILL = ControllerStepHandRefillProfile(
    step="upkeep",
    phase="beginning",
    capability="trigger.condition.controller_upkeep_hand_refill",
    template="controller-upkeep-hand-refill-v1",
    field="controller_upkeep_hand_refill",
    label="Upkeep",
    rule_references=("121.1", "503.1a", "603.4", "603.8"),
)

PROFILES = (END_STEP_HAND_REFILL, UPKEEP_HAND_REFILL)
