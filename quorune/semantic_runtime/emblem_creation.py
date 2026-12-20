from __future__ import annotations

from dataclasses import dataclass

from ..emblem_program_model import (
    CompiledEmblemSpec, EMBLEM_PROGRAM_CAPABILITY,
    each_opponent_upkeep_damage_emblem_spec, uses_each_opponent_upkeep_damage_emblem,
    opponent_draw_loss_emblem_spec, uses_opponent_draw_loss_emblem,
)
from .context import SemanticNodeError
from .intents import IntentPlan
from .creation_intents import CreateCompiledEmblemIntent


@dataclass(frozen=True, slots=True)
class CreateCompiledEmblemHandler:
    handler_id: str = 'generic.create-compiled-emblem.v1'
    operation: str = 'create_compiled_emblem'
    family: str = 'effect.emblem-creation'
    schema_version: int = 1
    rule_references: tuple[str, ...] = ('114.1', '114.2', '114.3', '114.4', '114.5')
    capability_dependencies: tuple[str, ...] = ('object.emblem.creation', EMBLEM_PROGRAM_CAPABILITY)

    def lower(self, effect, context):
        if uses_each_opponent_upkeep_damage_emblem(effect):
            try:
                spec = each_opponent_upkeep_damage_emblem_spec(effect, materialized=True)
            except (TypeError, ValueError, KeyError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            intents = []
            for opponent in effect["recipients"]:
                if opponent == context.actor:
                    raise SemanticNodeError("The each-opponent emblem cannot target its controller")
                context.query.require_active_seat(opponent)
                intents.append(CreateCompiledEmblemIntent(opponent, spec, context.default_reason))
            return IntentPlan(
                operation=self.operation,
                handler_id=self.handler_id,
                intents=tuple(intents),
                result_shape="by_player",
            )
        if uses_opponent_draw_loss_emblem(effect):
            try:
                spec = opponent_draw_loss_emblem_spec(effect, materialized=True)
            except (TypeError, ValueError, KeyError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            opponent = effect["controller"]
            if opponent == context.actor:
                raise SemanticNodeError("The targeted emblem requires a different active player")
            context.query.require_active_seat(opponent)
            return IntentPlan(operation=self.operation, handler_id=self.handler_id,
                intents=(CreateCompiledEmblemIntent(opponent, spec, context.default_reason),))
        if (set(effect) != {'op', 'controller', 'emblem'} or effect.get('op') != self.operation
                or effect.get('controller') not in {'$controller', context.actor}):
            raise SemanticNodeError('Compiled emblem creation has a closed controller-bound schema')
        try:
            spec = CompiledEmblemSpec.from_dict(effect['emblem'])
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        context.query.require_active_seat(context.actor)
        return IntentPlan(operation=self.operation, handler_id=self.handler_id,
            intents=(CreateCompiledEmblemIntent(context.actor, spec, context.default_reason),))
