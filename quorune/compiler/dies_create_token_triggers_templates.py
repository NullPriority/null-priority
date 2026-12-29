"""Neutral compiler node lowering for dies-create-token trigger shapes.

Covers:
1. Self-death fixed token batch (2-3 tokens) with optional non-targeting Aura
   entry from hand and/or graveyard for each created token.
2. Self-death single token with an upkeep trigger to sacrifice itself and return
   target card named ``$source.card_name`` from the controller's graveyard to
   the battlefield with haste until end of turn.
"""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.dies_create_token_triggers import (
    EVENT,
    MULTI_TOKEN_AURA_DEPENDENCIES,
    TOKEN_UPKEEP_RETURN_NAMED_DEPENDENCIES,
    compile_dies_multi_token_aura_trigger,
    compile_dies_token_upkeep_return_named_trigger,
)
from .gated_node import build_gated_triggered_node


def dies_create_token_triggers_node(
    *,
    node_id,
    line,
    material_line,
    span,
    capability_registry,
    capability_profile,
    residuals,
    card_name: str | None = None,
    source_is_permanent: bool | None = True,
):
    """Lower a matching self-death token-creation trigger into a gated IR node."""
    is_perm = source_is_permanent is True
    multi = compile_dies_multi_token_aura_trigger(
        material_line,
        source_is_permanent=is_perm,
    )
    if multi is not None:
        template_id, effects, target_schema, mechanics = multi
        return build_gated_triggered_node(
            node_id=node_id,
            line=line,
            span=span,
            dependencies=MULTI_TOKEN_AURA_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            event=EVENT,
            reason=(
                "Dies multi-token Aura attachment trigger requires token creation "
                "batch and non-targeting Aura battlefield entry"
            ),
            template_id=template_id,
            effects=effects,
            target_schema=target_schema,
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            mechanics=mechanics,
        )

    if card_name:
        upkeep = compile_dies_token_upkeep_return_named_trigger(
            material_line,
            source_card_name=card_name,
            source_is_permanent=is_perm,
        )
        if upkeep is not None:
            template_id, effects, target_schema, mechanics = upkeep
            return build_gated_triggered_node(
                node_id=node_id,
                line=line,
                span=span,
                dependencies=TOKEN_UPKEEP_RETURN_NAMED_DEPENDENCIES,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
                residuals=residuals,
                event=EVENT,
                reason=(
                    "Dies token upkeep return-named trigger requires copiable source "
                    "name binding, upkeep target revalidation, and Layer 6 haste EOT"
                ),
                template_id=template_id,
                effects=effects,
                target_schema=target_schema,
                runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
                mechanics=mechanics,
            )

    return None


__all__ = ["dies_create_token_triggers_node"]
