"""Shared builders for capability-gated ability nodes and single-row spell faces."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from .dependency_gate import DependencyGate, explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


def build_residual_keyword_node(
    *,
    node_id: str,
    line: str,
    span: SourceSpan,
    residuals: list[Any],
    reason: str,
    blockers: tuple[str, ...],
) -> OracleNode:
    """Append a keyword_grammar residual and return its unresolved keyword node."""
    rid = append_residual(
        residuals, kind="keyword_grammar", text=line, span=span,
        reason=reason, blockers=blockers,
    )
    return OracleNode(
        node_id=node_id, kind="keyword_ability", text=line, span=span,
        active_zone="all", event="unresolved", lowerable=False, exact=False,
        residual_ids=(rid,),
    )


def _build_gated_node(
    *,
    kind: str,
    node_id: str,
    line: str,
    span: SourceSpan,
    residuals: list[Any],
    event: str | None,
    reason: str,
    template_id: str | None,
    active_zone: str,
    dependencies: Sequence[str] = (),
    capability_registry: Any = None,
    capability_profile: str | None = None,
    lowerable: bool = True,
    cost: Mapping[str, Any] | None = None,
    effects: tuple[Mapping[str, Any], ...] = (),
    handlers: tuple[Mapping[str, Any], ...] = (),
    target_schema: Mapping[str, Any] | None = None,
    event_condition: Mapping[str, Any] | None = None,
    trigger_limit: Mapping[str, Any] | None = None,
    mechanics: tuple[str, ...] = (),
    runtime_coverage: tuple[str, ...] = (),
    closure_is_not_none: bool = False,
    exact_uses_blockers: bool = False,
    gate: DependencyGate | None = None,
) -> OracleNode:
    resolved_gate = (
        gate
        if gate is not None
        else explicit_capabilities_gate(
            dependencies,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
    )
    blocked = resolved_gate.blocked_residuals(
        residuals, text=line, span=span, reason=reason,
    )
    return OracleNode(
        node_id=node_id, kind=kind, text=line, span=span,
        active_zone=active_zone, event=event, event_condition=event_condition,
        trigger_limit=trigger_limit,
        target_schema=target_schema, cost=cost, effects=effects, handlers=handlers,
        lowerable=lowerable,
        exact=not resolved_gate.blockers if exact_uses_blockers else not blocked,
        template_id=template_id, runtime_coverage=runtime_coverage,
        mechanics=mechanics, residual_ids=blocked,
        **resolved_gate.node_capabilities(closure_is_not_none=closure_is_not_none),
    )


def build_gated_static_node(
    *, node_id: str, line: str, span: SourceSpan, residuals: list[Any], reason: str, template_id: str,
    dependencies: Sequence[str] = (), capability_registry: Any = None, capability_profile: str | None = None,
    active_zone: str = "battlefield", event: str = "continuous", lowerable: bool = True,
    cost: Mapping[str, Any] | None = None, handlers: tuple[Mapping[str, Any], ...] = (),
    mechanics: tuple[str, ...] = (), runtime_coverage: tuple[str, ...] = (),
    closure_is_not_none: bool = False, exact_uses_blockers: bool = False, gate: DependencyGate | None = None,
) -> OracleNode:
    """Build a static-ability node gated on explicit capabilities."""
    return _build_gated_node(
        kind="static_ability", node_id=node_id, line=line, span=span, residuals=residuals,
        reason=reason, template_id=template_id, dependencies=dependencies,
        capability_registry=capability_registry, capability_profile=capability_profile,
        active_zone=active_zone, event=event, lowerable=lowerable, cost=cost, handlers=handlers,
        mechanics=mechanics, runtime_coverage=runtime_coverage,
        closure_is_not_none=closure_is_not_none, exact_uses_blockers=exact_uses_blockers, gate=gate,
    )


def build_gated_activated_node(
    *, node_id: str, line: str, span: SourceSpan, residuals: list[Any], reason: str, template_id: str,
    dependencies: Sequence[str] = (), capability_registry: Any = None, capability_profile: str | None = None,
    active_zone: str = "battlefield", event: str | None = "activate", lowerable: bool = True,
    cost: Mapping[str, Any] | None = None, effects: tuple[Mapping[str, Any], ...] = (),
    handlers: tuple[Mapping[str, Any], ...] = (), target_schema: Mapping[str, Any] | None = None,
    event_condition: Mapping[str, Any] | None = None, mechanics: tuple[str, ...] = (),
    runtime_coverage: tuple[str, ...] = (), closure_is_not_none: bool = False,
    exact_uses_blockers: bool = False, gate: DependencyGate | None = None,
) -> OracleNode:
    """Build an activated-ability node gated on explicit capabilities."""
    return _build_gated_node(
        kind="activated_ability", node_id=node_id, line=line, span=span, residuals=residuals,
        reason=reason, template_id=template_id, dependencies=dependencies,
        capability_registry=capability_registry, capability_profile=capability_profile,
        active_zone=active_zone, event=event, lowerable=lowerable, cost=cost, effects=effects,
        handlers=handlers, target_schema=target_schema, event_condition=event_condition,
        mechanics=mechanics, runtime_coverage=runtime_coverage,
        closure_is_not_none=closure_is_not_none, exact_uses_blockers=exact_uses_blockers, gate=gate,
    )


def build_gated_mana_node(
    *, node_id: str, line: str, span: SourceSpan, residuals: list[Any], reason: str, template_id: str,
    dependencies: Sequence[str] = (), capability_registry: Any = None, capability_profile: str | None = None,
    active_zone: str = "battlefield", event: str | None = "activate", lowerable: bool = True,
    cost: Mapping[str, Any] | None = None, effects: tuple[Mapping[str, Any], ...] = (),
    handlers: tuple[Mapping[str, Any], ...] = (), mechanics: tuple[str, ...] = (),
    runtime_coverage: tuple[str, ...] = (), closure_is_not_none: bool = False,
    exact_uses_blockers: bool = False, gate: DependencyGate | None = None,
) -> OracleNode:
    """Build a mana-ability node gated on explicit capabilities."""
    return _build_gated_node(
        kind="mana_ability", node_id=node_id, line=line, span=span, residuals=residuals,
        reason=reason, template_id=template_id, dependencies=dependencies,
        capability_registry=capability_registry, capability_profile=capability_profile,
        active_zone=active_zone, event=event, lowerable=lowerable, cost=cost, effects=effects,
        handlers=handlers, mechanics=mechanics, runtime_coverage=runtime_coverage,
        closure_is_not_none=closure_is_not_none, exact_uses_blockers=exact_uses_blockers, gate=gate,
    )


def build_gated_keyword_node(
    *, node_id: str, line: str, span: SourceSpan, residuals: list[Any], reason: str, template_id: str,
    dependencies: Sequence[str] = (), capability_registry: Any = None, capability_profile: str | None = None,
    active_zone: str = "all", event: str = "cast.cost", lowerable: bool = True,
    handlers: tuple[Mapping[str, Any], ...] = (), mechanics: tuple[str, ...] = (),
    runtime_coverage: tuple[str, ...] = (), closure_is_not_none: bool = False,
    exact_uses_blockers: bool = False, gate: DependencyGate | None = None,
) -> OracleNode:
    """Build a keyword-ability node gated on explicit capabilities."""
    return _build_gated_node(
        kind="keyword_ability", node_id=node_id, line=line, span=span, residuals=residuals,
        reason=reason, template_id=template_id, dependencies=dependencies,
        capability_registry=capability_registry, capability_profile=capability_profile,
        active_zone=active_zone, event=event, lowerable=lowerable, handlers=handlers,
        mechanics=mechanics, runtime_coverage=runtime_coverage,
        closure_is_not_none=closure_is_not_none, exact_uses_blockers=exact_uses_blockers, gate=gate,
    )


def build_gated_spell_node(
    *, node_id: str, line: str, span: SourceSpan, residuals: list[Any], reason: str, template_id: str,
    dependencies: Sequence[str] = (), capability_registry: Any = None, capability_profile: str | None = None,
    active_zone: str = "stack", event: str = "resolve", lowerable: bool = True,
    cost: Mapping[str, Any] | None = None, effects: tuple[Mapping[str, Any], ...] = (),
    handlers: tuple[Mapping[str, Any], ...] = (), target_schema: Mapping[str, Any] | None = None,
    mechanics: tuple[str, ...] = (), runtime_coverage: tuple[str, ...] = (),
    closure_is_not_none: bool = False, exact_uses_blockers: bool = False, gate: DependencyGate | None = None,
) -> OracleNode:
    """Build a spell-ability node gated on explicit capabilities."""
    return _build_gated_node(
        kind="spell_ability", node_id=node_id, line=line, span=span, residuals=residuals,
        reason=reason, template_id=template_id, dependencies=dependencies,
        capability_registry=capability_registry, capability_profile=capability_profile,
        active_zone=active_zone, event=event, lowerable=lowerable, cost=cost, effects=effects,
        handlers=handlers, target_schema=target_schema, mechanics=mechanics,
        runtime_coverage=runtime_coverage, closure_is_not_none=closure_is_not_none,
        exact_uses_blockers=exact_uses_blockers, gate=gate,
    )


def build_gated_triggered_node(
    *,
    node_id: str,
    line: str,
    span: SourceSpan,
    residuals: list[Any],
    event: str,
    reason: str,
    template_id: str,
    dependencies: Sequence[str] = (),
    capability_registry: Any = None,
    capability_profile: str | None = None,
    effects: tuple[Mapping[str, Any], ...] = (),
    active_zone: str = "battlefield",
    event_condition: Mapping[str, Any] | None = None,
    target_schema: Mapping[str, Any] | None = None,
    trigger_limit: Mapping[str, Any] | None = None,
    handlers: tuple[Mapping[str, Any], ...] = (),
    lowerable: bool = True,
    mechanics: tuple[str, ...] = (),
    runtime_coverage: tuple[str, ...] = (CURRENT_ABILITY_FRAGMENT_COVERAGE,),
    closure_is_not_none: bool = False,
    exact_uses_blockers: bool = False,
    gate: DependencyGate | None = None,
) -> OracleNode:
    """Build a triggered-ability node gated on explicit capabilities."""
    return _build_gated_node(
        kind="triggered_ability",
        node_id=node_id,
        line=line,
        span=span,
        residuals=residuals,
        event=event,
        reason=reason,
        template_id=template_id,
        dependencies=dependencies,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        active_zone=active_zone,
        lowerable=lowerable,
        event_condition=event_condition,
        target_schema=target_schema,
        trigger_limit=trigger_limit,
        effects=effects,
        handlers=handlers,
        mechanics=mechanics,
        runtime_coverage=runtime_coverage,
        closure_is_not_none=closure_is_not_none,
        exact_uses_blockers=exact_uses_blockers,
        gate=gate,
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
    blocked = gate.blocked_residuals(
        residuals,
        text=text,
        span=span,
        reason=reason,
    )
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
        **gate.node_capabilities(),
    )
    return OracleFaceIR(
        face_id=face_id,
        face_name=face_name,
        oracle_text=oracle_text,
        nodes=(node,),
        residuals=tuple(residuals) if blocked else (),
    )
