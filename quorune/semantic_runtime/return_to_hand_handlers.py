from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..rules.graveyard_card_targets import GraveyardReturnScope, PUBLIC_GRAVEYARD_RETURN_VERSION
from ..rules.return_controlled_draw import FIELD as CONTROLLED_RETURN_DRAW_FIELD
from ..rules.combat_return_search import FIELD as SEARCH_FIELD
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .direct_target_fields import validate_direct_target_effect
from .intents import (
    IntentPlan,
    ReturnGraveyardCardToOwnerHandIntent,
    ReturnPermanentToOwnerHandIntent,
)


@dataclass(frozen=True, slots=True)
class ReturnPermanentToOwnerHandHandler:
    handler_id: str = "generic.return-permanent-to-owner-hand.v1"
    schema_version: int = 1
    family: str = "effect.permanent-return"
    operation: str = "bounce"
    rule_references: tuple[str, ...] = (
        "108.3",
        "110.2",
        "400.2",
        "400.3",
        "400.6",
        "400.7",
        "608.2c",
    )
    capability_dependencies: tuple[str, ...] = (
        "permanent.return.owner_hand",
    )

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        from ..rules.entry_return_capability_shapes import ARTIFACT_RETURN_VERSION_FIELD

        if ARTIFACT_RETURN_VERSION_FIELD in effect:
            from .domain_intent import DomainEffectIntent

            if (type(effect[ARTIFACT_RETURN_VERSION_FIELD]) is not int
                    or effect[ARTIFACT_RETURN_VERSION_FIELD] != 1 or context.source is None):
                raise SemanticNodeError("Artifact return needs its bound source and exact version")
            if effect.get("card") is None:
                if set(effect) != {"op", "card", ARTIFACT_RETURN_VERSION_FIELD} or effect["op"] != self.operation:
                    raise SemanticNodeError("Untargeted return cannot carry a replacement or rider")
                ref, reason, selections = None, context.default_reason, ()
            else:
                fields = validate_direct_target_effect(
                    effect, context, operation=self.operation, reference_field="card",
                    family_label="Artifact return", allow_replacement_selections=True,
                    additional_allowed_fields=(ARTIFACT_RETURN_VERSION_FIELD,),
                )
                ref, reason, selections = fields.object_ref, fields.reason, fields.replacement_selections
            bound = {"op": self.operation, "card": ref, ARTIFACT_RETURN_VERSION_FIELD: 1,
                     "stack_ref": context.source.stack_ref, "_replacement_selections": selections}
            return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(
                DomainEffectIntent(actor=context.actor, operation=self.operation, effect=bound, reason=reason),
            ))
        if CONTROLLED_RETURN_DRAW_FIELD in effect and (
            type(effect[CONTROLLED_RETURN_DRAW_FIELD]) is not int or effect[CONTROLLED_RETURN_DRAW_FIELD] != 1
        ):
            raise SemanticNodeError("The original controlled-return draw version is unsupported")
        if SEARCH_FIELD in effect and (type(effect[SEARCH_FIELD]) is not int or effect[SEARCH_FIELD] != 1
                                       or CONTROLLED_RETURN_DRAW_FIELD in effect):
            raise SemanticNodeError("Invalid source return search version")
        fields = validate_direct_target_effect(
            effect,
            context,
            operation=self.operation,
            reference_field="card",
            family_label="Return-to-hand",
            allow_replacement_selections=True,
            additional_allowed_fields=(CONTROLLED_RETURN_DRAW_FIELD, SEARCH_FIELD),
        )
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(
                ReturnPermanentToOwnerHandIntent(
                    actor=context.actor,
                    object_ref=fields.object_ref,
                    reason=fields.reason,
                    replacement_selections=fields.replacement_selections,
                    draw_if_previously_controlled=CONTROLLED_RETURN_DRAW_FIELD in effect,
                    offer_plains_search=SEARCH_FIELD in effect,
                ),
            ),
        )


@dataclass(frozen=True, slots=True)
class ReturnGraveyardCardToOwnerHandHandler:
    handler_id: str = "generic.return-graveyard-card-to-owner-hand.v1"
    schema_version: int = 1
    family: str = "effect.graveyard-card-return"
    operation: str = "return_graveyard_card_to_owner_hand"
    rule_references: tuple[str, ...] = (
        "108.3",
        "400.2",
        "400.3",
        "400.7",
        "608.2b",
        "608.2c",
    )
    capability_dependencies: tuple[str, ...] = (
        "card.return.own_graveyard_to_owner_hand",
    )

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if effect.get('schema_version') == 2:
            from ..event_card_return import event_card_return_intent
            try:
                intent = event_card_return_intent(effect, actor=context.actor, reason=context.default_reason)
            except (ValueError, TypeError, KeyError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))
        from ..rules.graveyard_return_subtype_draw import (
            FIELD as SUBTYPE_DRAW_FIELD,
            ReturnGraveyardCardSubtypeDrawIntent,
            validate_graveyard_return_subtype_draw,
        )
        if SUBTYPE_DRAW_FIELD in effect:
            # The resolver attaches the announced identity after compilation.
            # The intent validates and freezes it separately from the printed effect.
            descriptor = dict(effect)
            snapshot = descriptor.pop("target_snapshot", None)
            if "target_snapshot" in effect and snapshot is None:
                raise SemanticNodeError("Graveyard-return target identity snapshot is malformed")
            try:
                subtype = validate_graveyard_return_subtype_draw(descriptor, materialized=True)
            except (ValueError, TypeError, KeyError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            fields = validate_direct_target_effect(
                descriptor,
                context,
                operation=self.operation,
                reference_field="card",
                family_label="Graveyard-card return",
                allow_replacement_selections=True,
                additional_allowed_fields=(SUBTYPE_DRAW_FIELD,),
            )
            try:
                intent = ReturnGraveyardCardSubtypeDrawIntent(
                    actor=context.actor,
                    object_ref=fields.object_ref,
                    reason=fields.reason,
                    replacement_selections=fields.replacement_selections,
                    target_snapshot=snapshot,
                    draw_if_subtype=subtype,
                )
            except ValueError as exc:
                raise SemanticNodeError(str(exc)) from exc
            return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))
        from ..rules.subtype_gy_return_power_life import (
            FIELD as SUBTYPE_POWER_LIFE_FIELD,
            ReturnGraveyardCardSubtypePowerLifeIntent,
            validate_subtype_gy_return_power_life,
        )
        if SUBTYPE_POWER_LIFE_FIELD in effect:
            descriptor = dict(effect)
            snapshot = descriptor.pop("target_snapshot", None)
            if "target_snapshot" in effect and snapshot is None:
                raise SemanticNodeError("Graveyard-return target identity snapshot is malformed")
            try:
                subtype = validate_subtype_gy_return_power_life(descriptor, materialized=True)
            except (ValueError, TypeError, KeyError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            fields = validate_direct_target_effect(
                descriptor,
                context,
                operation=self.operation,
                reference_field="card",
                family_label="Graveyard-card return",
                allow_replacement_selections=True,
                additional_allowed_fields=(SUBTYPE_POWER_LIFE_FIELD,),
            )
            try:
                intent = ReturnGraveyardCardSubtypePowerLifeIntent(
                    actor=context.actor,
                    object_ref=fields.object_ref,
                    reason=fields.reason,
                    replacement_selections=fields.replacement_selections,
                    target_snapshot=snapshot,
                    subtype=subtype,
                )
            except ValueError as exc:
                raise SemanticNodeError(str(exc)) from exc
            return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))
        scope = GraveyardReturnScope.OWN
        if effect.get("schema_version") == PUBLIC_GRAVEYARD_RETURN_VERSION:
            if type(effect["schema_version"]) is not int:
                raise SemanticNodeError("Public graveyard return version must be an integer")
            scope = GraveyardReturnScope.PUBLIC
            effect = {key: value for key, value in effect.items() if key != "schema_version"}
        fields = validate_direct_target_effect(
            effect,
            context,
            operation=self.operation,
            reference_field="card",
            family_label="Graveyard-card return",
            allow_replacement_selections=True,
            additional_allowed_fields=('target_snapshot',),
        )
        try:
            intent=ReturnGraveyardCardToOwnerHandIntent(actor=context.actor,object_ref=fields.object_ref,
                reason=fields.reason,replacement_selections=fields.replacement_selections,
                target_snapshot=effect.get('target_snapshot'), scope=scope)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(
                intent,
            ),
        )


RETURN_TO_HAND_HANDLERS = (
    ReturnPermanentToOwnerHandHandler(),
    ReturnGraveyardCardToOwnerHandHandler(),
)


__all__ = [
    "RETURN_TO_HAND_HANDLERS",
    "ReturnGraveyardCardToOwnerHandHandler",
    "ReturnPermanentToOwnerHandHandler",
]
