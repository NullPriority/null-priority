from __future__ import annotations

"""Source-spanned Umbra armor; gameplay trust requires its destruction owner."""

from ..ability_fragments import ability_fragment_to_dict
from ..umbra_armor_model import (
    UmbraArmorSpec, UMBRA_ARMOR_CAPABILITY, UMBRA_ARMOR_FRAGMENT_CAPABILITY, UMBRA_ARMOR_HANDLER,
)
from ..rules.capabilities import CapabilityRegistry
from .gated_node import build_gated_static_node
from .ir_model import OracleNode, OracleResidual, SourceSpan
from .descriptor_template_common import descriptor_envelope


def umbra_armor_keyword_node(
    *, node_id: str, line: str, material_line: str, span: SourceSpan,
    mechanics: tuple[str, ...], capability_registry: CapabilityRegistry | None,
    capability_profile: str, residuals: list[OracleResidual],
) -> OracleNode | None:
    if mechanics != ("umbra armor",) or material_line.strip().rstrip(".").casefold() != "umbra armor":
        return None
    return build_gated_static_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=(UMBRA_ARMOR_CAPABILITY, UMBRA_ARMOR_FRAGMENT_CAPABILITY),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        reason="Umbra armor requires closed coupled destruction and affected-controller replacement choices",
        event="characteristics.evaluate",
        template_id="umbra-armor-source-fragment-v1",
        handlers=(descriptor_envelope(
            UMBRA_ARMOR_HANDLER,
            "characteristics.evaluate",
            fragment=ability_fragment_to_dict(UmbraArmorSpec()),
        ),),
        mechanics=mechanics,
        runtime_coverage=("umbra_armor_source_fragment",),
        closure_is_not_none=True,
    )
