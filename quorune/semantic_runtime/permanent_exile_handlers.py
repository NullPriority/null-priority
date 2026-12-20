from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..linked_exile_activation_model import LINKED_SELF_ACTIVATION_RECEIPT
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .direct_target_fields import validate_direct_target_effect
from .intents import ExilePermanentIntent, IntentPlan


@dataclass(frozen=True, slots=True)
class ExilePermanentHandler:
    handler_id: str = "generic.exile-permanent.v1"
    schema_version: int = 1
    family: str = "effect.permanent-exile"
    operation: str = "exile_permanent"
    rule_references: tuple[str, ...] = (
        "400.2",
        "400.7",
        "406.1",
        "406.2",
        "608.2c",
        "701.13a",
    )
    capability_dependencies: tuple[str, ...] = (
        "permanent.exile.effect",
    )

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        intent_type = ExilePermanentIntent
        options = {}
        if LINKED_SELF_ACTIVATION_RECEIPT in effect:
            from ..rules.linked_exile_activations import self_link_for_exile_intent
            from .linked_exile_activations import SelfLinkedPermanentExileIntent

            try:
                source, pair = self_link_for_exile_intent(effect, context.source)
            except (KeyError, TypeError, ValueError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            intent_type = SelfLinkedPermanentExileIntent
            options = {"linked_source": source, "linked_pair": pair}
        from ..rules.exile_distributed_copy import MARKER, ExileDistributedCopyIntent
        from ..rules.exile_unless_subtype_life import (
            FIELD as SUBTYPE_LIFE_FIELD,
            ExileUnlessSubtypeLifeIntent,
            validate_exile_unless_subtype_life,
        )
        additional_fields: tuple[str, ...] = ()
        if MARKER in effect:
            if options or type(effect[MARKER]) is not int or effect[MARKER] != 1 or context.source is None:
                raise SemanticNodeError('Exile copies require their original resolving spell')
            intent_type = ExileDistributedCopyIntent
            options = {'stack_ref': context.source.stack_ref}
            additional_fields = (MARKER,)
        elif SUBTYPE_LIFE_FIELD in effect:
            if options:
                raise SemanticNodeError('Exile subtype life loss cannot combine with other exile modes')
            try:
                subtype = validate_exile_unless_subtype_life(effect, materialized=True)
            except (TypeError, ValueError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            intent_type = ExileUnlessSubtypeLifeIntent
            options = {
                'subtype': subtype,
                'stack_ref': context.source.stack_ref if context.source is not None else None,
            }
            additional_fields = (SUBTYPE_LIFE_FIELD,)
        elif options:
            additional_fields = (LINKED_SELF_ACTIVATION_RECEIPT,)
        fields = validate_direct_target_effect(
            effect,
            context,
            operation=self.operation,
            reference_field="card",
            family_label="Permanent-exile",
            allow_replacement_selections=True,
            additional_allowed_fields=additional_fields,
        )
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(
                intent_type(
                    actor=context.actor,
                    object_ref=fields.object_ref,
                    reason=fields.reason,
                    replacement_selections=fields.replacement_selections,
                    **options,
                ),
            ),
        )


PERMANENT_EXILE_HANDLERS = (ExilePermanentHandler(),)


__all__ = ["ExilePermanentHandler", "PERMANENT_EXILE_HANDLERS"]
