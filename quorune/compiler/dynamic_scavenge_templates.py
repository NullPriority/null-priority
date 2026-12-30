"""Neutral compiler template for dynamic CDA-power Scavenge abilities.

Matches strictly on:
- single-face card (multi-face cards remain residual per boundary tests)
- ``printed_power == "*"``
- ordinary fixed mana ``Scavenge {cost}`` (rejects X, hybrid, Phyrexian, snow,
  and nonmana costs)
- presence of a closed all-zone ``query_power_toughness_definition`` static
  ability on the same card defining power (reuses the canonical
  ``query_power_toughness_definition_handler`` compiler directly).

Zero card-name, set, collector-number, or Oracle-ID dispatch.
"""

from __future__ import annotations

from typing import Any

from ..replacement.immutable import FrozenMap
from ..rules.capabilities import CapabilityRegistry
from ..rules.dynamic_scavenge import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    DEPENDENCIES,
    SCAVENGE_TARGET_SCHEMA,
    TEMPLATE_ID,
    DynamicScavengeSpec,
    dynamic_scavenge_effect,
    match_scavenge_cost,
)
from ..semantic_runtime.activated_abilities import activated_ability_catalog_descriptor
from .activated_costs import activated_ability_cost
from .gated_node import build_gated_activated_node
from .ir_model import OracleNode, OracleResidual, SourceSpan
from .query_characteristic_templates import query_power_toughness_definition_handler


_QUERY_PT_HANDLER_ID = "ability.static.query-power-toughness-definition.v1"


def has_power_defining_query_cda(record: Any) -> bool:
    """Return True iff single-face ``record`` carries a closed power-defining query CDA."""
    if getattr(record, "faces", ()):
        return False
    source_name = getattr(record, "name", "")
    oracle_text = getattr(record, "oracle_text", "")
    if type(source_name) is not str or not source_name or type(oracle_text) is not str:
        return False
    for raw_line in oracle_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        compiled = query_power_toughness_definition_handler(line, source_name=source_name)
        if compiled is None:
            continue
        _template_id, descriptor, _caps = compiled
        if not isinstance(descriptor, dict):
            continue
        if descriptor.get("handler_id") != _QUERY_PT_HANDLER_ID:
            continue
        fragment = descriptor.get("fragment")
        if not isinstance(fragment, dict) or fragment.get("kind") != "query_power_toughness_definition":
            continue
        value = fragment.get("value")
        if isinstance(value, dict) and value.get("define_power") is True:
            return True
    return False


def parse_dynamic_scavenge_spec(
    *,
    record: Any,
    material_line: str,
    oracle_line: str,
    line_index: int,
    printed_power: str | None,
) -> DynamicScavengeSpec | None:
    """Compile one dynamic ``*``-power Scavenge activation or return ``None``."""
    if getattr(record, "faces", ()):
        return None
    if str(printed_power or "").strip() != "*":
        return None
    parsed = match_scavenge_cost(material_line)
    if parsed is None:
        return None
    if not has_power_defining_query_cda(record):
        return None
    cost_text, mana_cost = parsed
    return DynamicScavengeSpec(
        ability_id=f"ab{line_index + 1}",
        line_index=line_index,
        oracle_line=oracle_line,
        cost_text=cost_text,
        mana_cost=FrozenMap(mana_cost),
    )


def dynamic_scavenge_keyword_node(
    *,
    record: Any,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    mechanics: tuple[str, ...],
    printed_power: str | None,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
) -> OracleNode | None:
    """Return a capability-gated activated node for dynamic CDA Scavenge, else ``None``."""
    if mechanics != ("scavenge",):
        return None
    spec = parse_dynamic_scavenge_spec(
        record=record,
        material_line=material_line,
        oracle_line=line,
        line_index=span.line - 1,
        printed_power=printed_power,
    )
    if spec is None:
        return None
    ability = spec.to_activated_ability()
    return build_gated_activated_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        reason="dynamic Scavenge activation lacks a trusted capability closure",
        active_zone=ACTIVE_ZONE,
        template_id=TEMPLATE_ID,
        cost=activated_ability_cost(ability),
        effects=(dynamic_scavenge_effect(),),
        handlers=(activated_ability_catalog_descriptor(ability),),
        target_schema=dict(SCAVENGE_TARGET_SCHEMA),
        mechanics=CORE_MECHANICS,
        closure_is_not_none=True,
    )


__all__ = [
    "dynamic_scavenge_keyword_node",
    "has_power_defining_query_cda",
    "parse_dynamic_scavenge_spec",
]
