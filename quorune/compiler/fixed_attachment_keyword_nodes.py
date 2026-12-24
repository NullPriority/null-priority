from __future__ import annotations

"""Closed fixed-token Equipment attachment keyword triggers."""

from ..rules.attachment_actions import (
    CREATED_TOKEN_ATTACHMENT_DEPENDENCIES,
    FOR_MIRRODIN_CAPABILITY,
    LIVING_WEAPON_CAPABILITY,
    JOB_SELECT_CAPABILITY,
)
from .dependency_gate import explicit_capabilities_gate
from .fixed_attachment_templates import created_token_attachment_effect
from .ir_model import OracleNode, OracleResidual, SourceSpan, append_residual
from ..rules.capabilities import CapabilityRegistry


_SPECS = {
    "living weapon": (
        LIVING_WEAPON_CAPABILITY,
        "Create a 0/0 black Phyrexian Germ creature token.",
    ),
    "for mirrodin!": (
        FOR_MIRRODIN_CAPABILITY,
        "Create a 2/2 red Rebel creature token.",
    ),
    "job select": (
        JOB_SELECT_CAPABILITY,
        "Create a 1/1 colorless Hero creature token.",
    ),
}


def fixed_attachment_keyword_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    mechanics: tuple[str, ...],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
) -> OracleNode | None:
    """Lower one exact token-then-source-attachment keyword trigger."""

    normalized = material_line.strip().rstrip(".").casefold()
    spec = _SPECS.get(normalized)
    if spec is None or mechanics != (normalized,):
        return None
    capability_id, token_text = spec
    effect = created_token_attachment_effect(token_text)
    if effect is None:
        raise ValueError("Fixed attachment keyword token profile is unavailable")
    gate = explicit_capabilities_gate(
        (capability_id, *CREATED_TOKEN_ATTACHMENT_DEPENDENCIES),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    residual_ids = (
        gate.blocked_residuals(
            residuals,
            text=line,
            span=span,
            reason="attachment keyword depends on blocked typed capabilities",
        )
    )
    closure = gate.closure
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event="permanent.enter.self",
        lowerable=True,
        exact=not residual_ids,
        template_id="create-attached-equipment-token-v2",
        effects=(effect,),
        mechanics=(normalized, "cr-701-3-attach"),
        residual_ids=residual_ids,
        **gate.node_capabilities(closure_is_not_none=True),
    )


__all__ = ["fixed_attachment_keyword_node"]
