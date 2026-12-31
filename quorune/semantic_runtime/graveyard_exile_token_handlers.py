"""Lower revalidated graveyard targets and their typed token result."""

from dataclasses import dataclass
from typing import Any, Mapping

from ..graveyard_exile_token_model import (
    GraveyardExileCopyTokenSpec, GRAVEYARD_EXILE_TOKEN_BASE_DEPENDENCIES,
    GRAVEYARD_EXILE_TOKEN_OPERATION,
    graveyard_exile_token_result,
)
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .direct_target_fields import validate_direct_target_effect
from .graveyard_exile_token_intent import GraveyardExileTokenIntent
from .intents import IntentPlan


@dataclass(frozen=True, slots=True)
class GraveyardExileTokenHandler:
    handler_id: str = 'generic.exile-public-graveyard-card-for-token.v1'
    schema_version: int = 1
    family: str = 'effect.public-zone-move'
    operation: str = GRAVEYARD_EXILE_TOKEN_OPERATION
    rule_references: tuple[str, ...] = ('111.3', '111.4', '400.7j', '608.2b', '608.2c', '608.2h', '701.13a')
    capability_dependencies: tuple[str, ...] = GRAVEYARD_EXILE_TOKEN_BASE_DEPENDENCIES

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        try:
            result = graveyard_exile_token_result(effect['result'])
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if isinstance(result, GraveyardExileCopyTokenSpec) and result.announced_set:
            refs = effect.get("cards")
            selections = effect.get("_replacement_selections", ())
            if (set(effect) - {"op", "cards", "result", "reason", "_replacement_selections", "create_from_receipt"}
                    or effect.get("op") != self.operation or context.source is None
                    or not isinstance(refs, (tuple, list)) or not isinstance(selections, (tuple, list))
                    or ("create_from_receipt" in effect and effect["create_from_receipt"] is not True)):
                raise SemanticNodeError("Graveyard copy set needs its original targets and resolving stack source")
            try:
                intent = GraveyardExileTokenIntent(
                    actor=context.actor, object_ref=context.source.stack_ref, reason=effect.get("reason", context.default_reason),
                    replacement_selections=tuple(selections), result=result, stack_ref=context.source.stack_ref,
                    announced_refs=tuple(refs), create_from_receipt=effect.get("create_from_receipt", False),
                )
            except (TypeError, ValueError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))
        if (isinstance(result, GraveyardExileCopyTokenSpec) and result.requires_committed_exile
                and set(effect) <= {"op", "card", "result", "reason"} and effect["op"] == self.operation
                and "card" in effect and effect["card"] is None):
            return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=())
        fields = validate_direct_target_effect(effect, context, operation=self.operation, reference_field='card',
            family_label='Graveyard exile token', allow_replacement_selections=True,
            additional_allowed_fields=('result',))
        try:
            intent = GraveyardExileTokenIntent(
                actor=context.actor, object_ref=fields.object_ref, reason=fields.reason,
                replacement_selections=fields.replacement_selections, result=result,
            )
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))
