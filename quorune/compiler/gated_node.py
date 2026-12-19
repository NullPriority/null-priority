"""Shared builders for capability-gated triggered ability nodes and single-row spell faces."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


def build_gated_triggered_node(
    *,
    node_id: str,
    line: str,
    span: SourceSpan,
    dependencies: Sequence[str],
    capability_registry: Any,
    capability_profile: str | None,
    residuals: list[Any],
    event: str,
    reason: str,
    template_id: str,
    effects: tuple[Mapping[str, Any], ...],
    event_condition: Mapping[str, Any] | None = None,
    target_schema: Mapping[str, Any] | None = None,
    mechanics: tuple[str, ...] = (),
    runtime_coverage: tuple[str, ...] = (CURRENT_ABILITY_FRAGMENT_COVERAGE,),
) -> OracleNode:
    """Build a battlefield triggered-ability node gated on explicit capabilities."""
    gate = explicit_capabilities_gate(
        dependencies,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blocked = (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=line,
            span=span,
            reason=reason,
            blockers=gate.blockers,
        ),
    ) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event=event,
        event_condition=event_condition,
        target_schema=target_schema,
        effects=effects,
        lowerable=True,
        exact=not blocked,
        template_id=template_id,
        runtime_coverage=runtime_coverage,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def build_gated_spell_face(
    *,
    face_id: str,
    face_name: str,
    oracle_text: str,
    material_rows: Sequence[Any],
    pattern: Any,
    dependencies: Sequence[str],
    capability_registry: Any,
    capability_profile: str | None,
    residuals: list[Any],
    reason: str,
    template_id: str,
    effects_fn: Callable[[Any], tuple[Mapping[str, Any], ...]],
    mechanics: tuple[str, ...],
    target_schema: Mapping[str, Any] | None = None,
    match_validator: Callable[[Any], bool] | None = None,
) -> OracleFaceIR | None:
    """Build a single-material-row spell face IR gated on explicit capabilities."""
    if len(material_rows) != 1:
        return None
    normalized = " ".join(material_rows[0][1].split())
    match = pattern.fullmatch(normalized)
    if match is None or (match_validator is not None and not match_validator(match)):
        return None
    span = SourceSpan(material_rows[0][2].start, material_rows[0][2].end, material_rows[0][2].line)
    text = oracle_text[span.start:span.end]
    gate = explicit_capabilities_gate(
        dependencies,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blocked = (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=text,
            span=span,
            reason=reason,
            blockers=gate.blockers,
        ),
    ) if gate.blockers else ()
    closure = gate.closure
    node = OracleNode(
        node_id=f"{face_id}:n1",
        kind="spell_ability",
        text=text,
        span=span,
        active_zone="stack",
        event="resolve",
        target_schema=target_schema,
        lowerable=True,
        exact=not blocked,
        template_id=template_id,
        effects=effects_fn(match),
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
    return OracleFaceIR(
        face_id=face_id,
        face_name=face_name,
        oracle_text=oracle_text,
        nodes=(node,),
        residuals=tuple(residuals) if blocked else (),
    )
