from __future__ import annotations

"""Source-spanned nodes for ordinary fixed-mana Madness."""

from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..madness import (
    fixed_madness_spec,
    MADNESS_CAPABILITY_ID,
    MADNESS_CHOICE_OPERATION,
    MADNESS_DISCARD_CAPABILITY_ID,
    MADNESS_REPLACEMENT_EVENT,
    MADNESS_REPLACEMENT_TEMPLATE_ID,
    MADNESS_TRIGGER_EVENT,
    MADNESS_TRIGGER_TEMPLATE_ID,
    madness_replacement_handler_descriptor,
    madness_trigger_handler_descriptor,
)
from ..rules.capabilities import CapabilityRegistry
from .gated_node import build_gated_keyword_node, build_gated_triggered_node
from .ir_model import OracleNode, OracleResidual, SourceSpan, append_residual


def _madness_dependencies(spec):
    replacement_dependencies = (
        MADNESS_CAPABILITY_ID,
        MADNESS_DISCARD_CAPABILITY_ID,
        "zone.change.destination_replacement",
    )
    trigger_dependencies = (
        MADNESS_CAPABILITY_ID,
        *(("casting.additional_cost.fixed_life_payment",) if spec.additional_costs else ()),
        MADNESS_DISCARD_CAPABILITY_ID,
        "trigger.event.normalized_zone_change",
        "trigger.placement.apnap",
        "zone.change.destination_replacement",
    )
    return replacement_dependencies, trigger_dependencies


def madness_keyword_nodes(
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
) -> tuple[OracleNode, ...] | None:
    """Lower one Madness line into its replacement and cast trigger."""

    if mechanics != ("madness",):
        return None
    spec = fixed_madness_spec(
        material_line=material_line,
        oracle_line=line,
        line_index=span.line - 1,
    )
    if spec is None:
        residual_id = append_residual(
            residuals,
            kind="keyword_grammar",
            text=line,
            span=span,
            reason="Madness is outside the ordinary fixed-mana grammar",
            blockers=(
                "fixed ordinary mana without X, hybrid, Phyrexian, snow, life, or nonmana payment",
                "ordinary reminder text or a reminderless declaration",
            ),
        )
        residual = OracleNode(
            node_id=node_id,
            kind="keyword_ability",
            text=line,
            span=span,
            active_zone="all",
            event=MADNESS_REPLACEMENT_EVENT,
            lowerable=False,
            exact=False,
            template_id="madness-fixed-mana-residual-v1",
            mechanics=mechanics,
            residual_ids=(residual_id,),
        )
        return (residual,)

    replacement_dependencies, trigger_dependencies = _madness_dependencies(spec)

    replacement = build_gated_keyword_node(
        node_id=f"{node_id}:replacement",
        line=line,
        span=span,
        dependencies=replacement_dependencies,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        reason="Madness discard replacement lacks trusted capability closure",
        event=MADNESS_REPLACEMENT_EVENT,
        template_id=MADNESS_REPLACEMENT_TEMPLATE_ID,
        handlers=(madness_replacement_handler_descriptor(spec),),
        runtime_coverage=(
            "typed_discard_cause",
            "replacement_aware_madness_exile",
            CURRENT_ABILITY_FRAGMENT_COVERAGE,
        ),
        mechanics=("madness", "typed-discard-cause"),
        closure_is_not_none=True,
    )
    trigger = build_gated_triggered_node(
        node_id=f"{node_id}:trigger",
        line=line,
        span=span,
        dependencies=trigger_dependencies,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        active_zone="exile",
        event=MADNESS_TRIGGER_EVENT,
        reason="Madness cast trigger lacks trusted capability closure",
        template_id=MADNESS_TRIGGER_TEMPLATE_ID,
        effects=({"op": MADNESS_CHOICE_OPERATION, "madness": spec.to_dict()},),
        handlers=(madness_trigger_handler_descriptor(spec),),
        runtime_coverage=(
            "typed_discard_cause",
            "replacement_aware_madness_exile",
            "identity_pinned_exile_cast_choice",
        ),
        mechanics=(
            "madness",
            "typed-discard-cause",
            "trigger-event-normalized-zone-change",
            "cr-603-handling-triggered-abilities",
        ),
        closure_is_not_none=True,
    )
    return replacement, trigger


__all__ = ["madness_keyword_nodes"]
