from dataclasses import dataclass

from ..suspect_model import SUSPECT_CAPABILITY, SUSPECT_OPERATION, SuspectIntent, suspect_instruction
from ..permanent_designations import HARNESS_CAPABILITY, HARNESS_OPERATION, HarnessIntent
from .context import SemanticNodeError
from .intents import IntentPlan


@dataclass(frozen=True, slots=True)
class SuspectHandler:
    operation: str = SUSPECT_OPERATION
    handler_id: str = "generic.suspect-permanent.v1"
    schema_version: int = 1
    family: str = SUSPECT_CAPABILITY
    rule_references: tuple[str, ...] = ("701.60a", "701.60b", "701.60c", "701.60d")
    capability_dependencies: tuple[str, ...] = (SUSPECT_CAPABILITY,)

    def lower(self, effect, context):
        if context.source is None:
            raise SemanticNodeError("Suspect requires a resolving source")
        try:
            clear_creatures, card_ref = suspect_instruction(effect)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        actor = context.query.require_active_seat(context.actor)
        return IntentPlan(self.operation, self.handler_id, (SuspectIntent(actor, card_ref, clear_creatures),))


@dataclass(frozen=True, slots=True)
class HarnessHandler:
    operation: str = HARNESS_OPERATION
    handler_id: str = "generic.harness-source-permanent.v1"
    schema_version: int = 1
    family: str = HARNESS_CAPABILITY
    rule_references: tuple[str, ...] = ("400.7", "608.2c", "701.64a", "701.64b")
    capability_dependencies: tuple[str, ...] = (HARNESS_CAPABILITY,)

    def lower(self, effect, context):
        source = context.source
        if source is None or set(effect) - {"op", "card", "reason", "_runtime_source"} or "card" not in effect:
            raise SemanticNodeError("Harness requires the exact resolving source operand")
        subject = effect["card"]
        if subject is None:
            return IntentPlan(self.operation, self.handler_id, (), result_shape="by_player")
        if subject != source.card_ref or source.object_id is None or source.logical_object_id is None:
            raise SemanticNodeError("Harness requires the original permanent incarnation")
        actor = context.query.require_active_seat(context.actor)
        intent = HarnessIntent(actor, source.object_id, subject, source.logical_object_id, context.default_reason)
        return IntentPlan(self.operation, self.handler_id, (intent,))
