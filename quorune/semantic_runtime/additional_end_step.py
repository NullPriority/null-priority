"""Lower a typed additional-end-step instruction to the turn scheduler."""

from dataclasses import dataclass

from ..additional_end_step_model import (
    ADDITIONAL_END_STEP_CAPABILITY,
    ADDITIONAL_END_STEP_OPERATION,
    ScheduleAdditionalEndStepIntent,
    current_end_step,
)
from ..errors import GameRuleError
from ..rules.additional_end_step import additional_end_step_instruction, is_closed_additional_end_step_program
from .context import SemanticNodeError
from .intents import IntentPlan


@dataclass(frozen=True, slots=True)
class ScheduleAdditionalEndStepHandler:
    operation: str = ADDITIONAL_END_STEP_OPERATION
    handler_id: str = "generic.additional-end-after-current.v1"
    schema_version: int = 1
    family: str = ADDITIONAL_END_STEP_CAPABILITY
    rule_references: tuple[str, ...] = ("500.6", "500.9", "513.1", "514.2")
    capability_dependencies: tuple[str, ...] = (ADDITIONAL_END_STEP_CAPABILITY,)

    def lower(self, effect, context):
        if dict(effect) != additional_end_step_instruction() or type(effect.get("schema_version")) is not int:
            raise SemanticNodeError("An additional end step needs the exact versioned instruction")
        if context.source is None:
            raise SemanticNodeError("An additional end step needs a resolving stack source")
        intent = ScheduleAdditionalEndStepIntent(
            context.query.require_active_seat(context.actor), context.source.stack_ref,
        )
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))

def commit_additional_end_step(host, intent):
    item = next((entry for entry in host.state.stack if entry.ref == intent.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (
        item is None or item.kind not in ("triggered_ability", "triggered_ability_copy")
        or item.controller != intent.actor or item.context.get("currently_resolving") is not True
        or item.context.get("targets_revalidated") is not True or item.context.get("event") != "step.begin"
        or program is None or not host.semantic_program_is_current_trusted(program)
        or not is_closed_additional_end_step_program(program)
    ):
        raise GameRuleError("An additional end step requires its original resolving targeted trigger")
    step = current_end_step(host.state)
    if step is not None and step.ordinal == 1:
        host.turn_steps.schedule_additional_end_step(intent.actor, source_ref=item.ref)
