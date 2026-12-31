from __future__ import annotations

from typing import Any

from ..flashback import (
    compile_fixed_mana_flashback,
    compile_fixed_sacrifice_flashback,
    compile_fixed_tap_flashback,
    FixedSacrificeFlashbackSpec,
    FixedTapFlashbackSpec,
    SACRIFICE_FLASHBACK_CAPABILITY_ID,
    TAP_FLASHBACK_CAPABILITIES,
    flashback_handler_descriptor,
    FLASHBACK_CAPABILITY_ID,
    COMMANDER_FLASHBACK_CAPABILITY_ID,
    COMMANDER_FLASHBACK_TEMPLATE_ID,
    FLASHBACK_MECHANIC_ID,
    FLASHBACK_RUNTIME_EVENT,
)
from ..rules.capabilities import CapabilityRegistry
from .gated_node import build_gated_keyword_node
from .ir_model import OracleNode, OracleResidual, SourceSpan, append_residual


FLASHBACK_TEMPLATE_ID = "ordinary-fixed-mana-flashback-v1"


def ordinary_fixed_mana_flashback_keyword_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    mechanics: tuple[str, ...],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    **_unused: Any,
) -> OracleNode | None:
    """Lower one ordinary fixed Flashback ability or fail closed."""

    if mechanics != (FLASHBACK_MECHANIC_ID,):
        return None
    spec = compile_fixed_mana_flashback(
        material_line=material_line,
        oracle_line=line,
        line_index=span.line - 1,
    )
    if spec is None:
        spec = compile_fixed_sacrifice_flashback(
            material_line=material_line, oracle_line=line, line_index=span.line - 1,
        )
    if spec is None:
        spec = compile_fixed_tap_flashback(
            material_line=material_line, oracle_line=line, line_index=span.line - 1,
        )
    if spec is None:
        residual_id = append_residual(
            residuals,
            kind="keyword_grammar",
            text=line,
            span=span,
            reason="Flashback cost is outside the fixed grammar",
            blockers=(
                "fixed ordinary-mana, fixed-mana-plus-life, or three-creature Flashback",
                "variable, hybrid, Phyrexian, snow, wider nonmana, and modified Flashback costs",
            ),
        )
        return OracleNode(
            node_id=node_id,
            kind="keyword_ability",
            text=line,
            span=span,
            active_zone="all",
            event=FLASHBACK_RUNTIME_EVENT,
            lowerable=False,
            exact=False,
            template_id="ordinary-flashback-residual-v1",
            mechanics=mechanics,
            residual_ids=(residual_id,),
        )
    if isinstance(spec, FixedSacrificeFlashbackSpec):
        capabilities = (SACRIFICE_FLASHBACK_CAPABILITY_ID,)
        template_id = "fixed-creature-sacrifice-flashback-v1"
        cost_coverage = ("fixed_creature_sacrifice_alternate_cost",)
    elif isinstance(spec, FixedTapFlashbackSpec):
        capabilities = TAP_FLASHBACK_CAPABILITIES
        template_id = "fixed-white-creature-tap-flashback-v1"
        cost_coverage = ("fixed_white_creature_tap_alternate_cost",)
    elif spec.owned_commander_reduction:
        capabilities = (COMMANDER_FLASHBACK_CAPABILITY_ID,)
        template_id = COMMANDER_FLASHBACK_TEMPLATE_ID
        cost_coverage = ("fixed_mana_alternate_cost", "greatest_owned_commander_mana_value_reduction")
    else:
        capabilities = (FLASHBACK_CAPABILITY_ID,)
        template_id = FLASHBACK_TEMPLATE_ID
        cost_coverage = ("fixed_mana_alternate_cost",)
        if spec.life_payment is not None:
            capabilities += ("casting.additional_cost.fixed_life_payment",)
            cost_coverage += ("fixed_life_payment",)
    return build_gated_keyword_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        reason="fixed Flashback lacks trusted capability closure",
        event=FLASHBACK_RUNTIME_EVENT,
        template_id=template_id,
        handlers=(flashback_handler_descriptor(spec),),
        runtime_coverage=(
            "owner_graveyard_cast_permission",
            *cost_coverage,
            "flashback_stack_leave_replacement",
        ),
        mechanics=mechanics,
        closure_is_not_none=True,
    )


__all__ = [
    "FLASHBACK_TEMPLATE_ID",
    "ordinary_fixed_mana_flashback_keyword_node",
]
