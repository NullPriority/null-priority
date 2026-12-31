"""Shared helpers for capability-gated node replacement and activation gates."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from .dependency_gate import DependencyGate, explicit_capabilities_gate
from .ir_model import OracleNode, OracleResidual, append_residual


def gate_if_closed(
    capabilities: Iterable[str] | None,
    *,
    fallback_blocker: str,
    capability_registry: Any,
    capability_profile: str,
    allowed: bool = True,
) -> DependencyGate:
    """Return an explicit capability gate, or a single-blocker fail-closed gate."""
    if not allowed or not capabilities:
        return DependencyGate(blockers=(fallback_blocker,))
    return explicit_capabilities_gate(
        capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def mechanic_activation_gate(
    scope: Mapping[str, Any],
    *,
    mechanic: str,
    capability_fn: Callable[..., Iterable[str] | None],
    fallback_capability: str,
) -> DependencyGate | None:
    """Gate an activated-ability scope keyed by ``mechanic`` using ``capability_fn``."""
    if mechanic not in scope["mechanics"]:
        return None
    required = capability_fn(
        effects=scope["effects"],
        target_schema=scope["target_schema"],
        mechanics=scope["mechanics"],
        active_zone=scope["active_zone"],
        cost_schema=scope["cost_schema"],
    )
    return gate_if_closed(
        required,
        fallback_blocker=f"capability:{fallback_capability}",
        capability_registry=scope["capability_registry"],
        capability_profile=scope["capability_profile"],
    )


def replace_with_trusted_gate(
    node: OracleNode,
    gate: DependencyGate,
    *,
    merge_runtime_coverage: bool = True,
    extra_coverage: Sequence[str] = (),
    **changes: Any,
) -> OracleNode:
    """Return ``node`` updated as exact and lowerable under a trusted ``gate``."""
    if merge_runtime_coverage:
        coverage = tuple(
            dict.fromkeys((*node.runtime_coverage, CURRENT_ABILITY_FRAGMENT_COVERAGE, *extra_coverage))
        )
    else:
        coverage = (CURRENT_ABILITY_FRAGMENT_COVERAGE, *extra_coverage)
    return replace(
        node,
        lowerable=True,
        exact=True,
        residual_ids=(),
        **gate.node_capabilities(closure_is_not_none=True),
        runtime_coverage=coverage,
        **changes,
    )


def replace_with_gate(
    node: OracleNode,
    gate: DependencyGate,
    residuals: list[OracleResidual],
    *,
    reason: str,
    kind: str = "dependency_contract",
    drop_existing_residuals: bool = True,
    clear_closure_on_block: bool = True,
    merge_runtime_coverage: bool = True,
    **changes: Any,
) -> OracleNode:
    """Replace ``node`` using ``gate``, recording a residual when blocked."""
    if drop_existing_residuals:
        residuals[:] = [r for r in residuals if r.residual_id not in node.residual_ids]
    is_blocked = bool(gate.blockers) or (clear_closure_on_block and gate.closure is None)
    if is_blocked:
        if gate.blockers:
            residual_ids = gate.blocked_residuals(
                residuals, text=node.text, span=node.span, reason=reason, kind=kind,
            )
        else:
            # Preserve residual emission when closure is None even with empty blockers.
            residual_ids = (
                append_residual(
                    residuals,
                    kind=kind,
                    text=node.text,
                    span=node.span,
                    reason=reason,
                    blockers=gate.blockers,
                ),
            )
        capability_fields = (
            {
                "capability_dependencies": gate.capabilities,
                "capability_closure": (),
                "capability_profile": None,
                "capability_fingerprint": None,
            }
            if clear_closure_on_block
            else gate.node_capabilities()
        )
        coverage = (
            tuple(dict.fromkeys((*node.runtime_coverage, CURRENT_ABILITY_FRAGMENT_COVERAGE)))
            if merge_runtime_coverage
            else (CURRENT_ABILITY_FRAGMENT_COVERAGE,)
        )
        return replace(
            node,
            exact=False,
            lowerable=True,
            residual_ids=residual_ids,
            **capability_fields,
            runtime_coverage=coverage,
            **changes,
        )
    return replace_with_trusted_gate(
        node,
        gate,
        merge_runtime_coverage=merge_runtime_coverage,
        **changes,
    )


__all__ = [
    "gate_if_closed",
    "mechanic_activation_gate",
    "replace_with_gate",
    "replace_with_trusted_gate",
]
