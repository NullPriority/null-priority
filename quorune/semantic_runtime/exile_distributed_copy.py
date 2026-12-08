"""Lower the owned continuation without exposing mutable game state."""
from dataclasses import dataclass
from typing import Any, Mapping
from ..replacement.immutable import FrozenMap
from ..rules.exile_distributed_copy import COPY_OPERATION, DistributedExileCopiesIntent, followup_effect
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan


@dataclass(frozen=True, slots=True)
class DistributedExileCopiesHandler:
    handler_id: str = 'generic.create-distributed-exile-copies.v1'
    schema_version: int = 1
    family: str = 'effect.token-creation'
    operation: str = COPY_OPERATION
    rule_references: tuple[str, ...] = ('111.2', '608.2h', '707.2')
    capability_dependencies: tuple[str, ...] = ('token.creation.fixed_copy', 'token.creation.fixed_distributed')

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        raw = dict(effect)
        selections = raw.pop('_replacement_selections', ())
        if (context.source is None or raw != followup_effect(context.actor)
                or type(raw.get('schema_version')) is not int or not isinstance(selections, (tuple, list))):
            raise SemanticNodeError('Distributed exile copies require the closed resolving continuation')
        intent = DistributedExileCopiesIntent(context.actor, (), FrozenMap({'name': '', 'quantity': 1, 'characteristics': {}}),
            context.source.stack_ref, context.source.instruction_pointer, context.default_reason, tuple(selections))
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))
