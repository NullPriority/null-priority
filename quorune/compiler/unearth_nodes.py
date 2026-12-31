from __future__ import annotations

from typing import Any

from ..rules.capabilities import CapabilityRegistry
from ..unearth import (
    ENERGY_UNEARTH_DEPENDENCIES, ENERGY_UNEARTH_MATERIAL, ENERGY_UNEARTH_PRICE,
    ENERGY_UNEARTH_TEMPLATE, EnergyUnearthAbilitySpec, UnearthError,
    compile_ordinary_unearth_ability,
    ordinary_unearth_handler_descriptor,
    UNEARTH_CAPABILITY_ID,
    UNEARTH_EFFECT_OPERATION,
    UNEARTH_MECHANIC_ID,
)
from .activated_costs import activated_ability_cost
from .dependency_gate import explicit_capabilities_gate
from .ir_model import append_residual, OracleNode, OracleResidual, SourceSpan


def ordinary_unearth_keyword_node(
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
    """Lower one exact printed Unearth price or fail closed."""

    if mechanics != (UNEARTH_MECHANIC_ID,):
        return None
    if material_line == ENERGY_UNEARTH_MATERIAL:
        try:
            spec = EnergyUnearthAbilitySpec(
                ability_id=f"ab{span.line}", line_index=span.line - 1, oracle_line=line,
                cost_text=ENERGY_UNEARTH_PRICE, energy_payment=8,
            )
        except UnearthError:
            spec = None
    else:
        spec = compile_ordinary_unearth_ability(
            material_line=material_line,
            oracle_line=line,
            line_index=span.line - 1,
        )
    if spec is None:
        residual_id = append_residual(
            residuals,
            kind="unsupported_unearth_cost",
            text=line,
            span=span,
            reason="Unearth requires a supported fixed mana or energy price",
            blockers=(
                "variable, hybrid, Phyrexian, snow, and unsupported nonmana Unearth costs",
                "copied, granted, modified, and multiple Unearth instances",
            ),
        )
        return OracleNode(
            node_id=node_id,
            kind="activated_ability",
            text=line,
            span=span,
            active_zone="graveyard",
            event="activate",
            lowerable=False,
            exact=False,
            template_id="ordinary-unearth-residual-v1",
            mechanics=mechanics,
            residual_ids=(residual_id,),
        )
    energy = isinstance(spec, EnergyUnearthAbilitySpec)
    gate = explicit_capabilities_gate(
        ENERGY_UNEARTH_DEPENDENCIES if energy else (UNEARTH_CAPABILITY_ID,),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    residual_ids = (
        gate.blocked_residuals(
            residuals,
            text=line,
            span=span,
            reason="Unearth lacks a trusted price and lifecycle capability closure",
        )
    )
    return OracleNode(
        node_id=node_id,
        kind="activated_ability",
        text=line,
        span=span,
        active_zone="graveyard",
        event="activate",
        lowerable=True,
        exact=not residual_ids,
        template_id=ENERGY_UNEARTH_TEMPLATE if energy else "ordinary-fixed-mana-unearth-v1",
        cost=activated_ability_cost(spec.to_activated_ability()),
        effects=({"op": UNEARTH_EFFECT_OPERATION, "action": "return"},),
        handlers=(ordinary_unearth_handler_descriptor(spec),),
        runtime_coverage=(
            "graveyard_activation",
            "zone_object_haste",
            "unearth_leave_replacement",
            "delayed_end_step_exile",
        ),
        mechanics=mechanics,
        residual_ids=residual_ids,
        **gate.node_capabilities(closure_is_not_none=True),
    )


__all__ = ["ordinary_unearth_keyword_node"]
