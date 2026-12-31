"""Neutral compiler template for once-per-turn controlled artifact departure token triggers."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.artifact_leave_turn_trigger import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    COVERAGE,
    DEPENDENCIES,
    EVENT,
    TEMPLATE,
    artifact_leave_turn_condition,
    artifact_leave_turn_trigger_limit,
    is_fixed_token_result_effect,
    token_effect_capabilities,
)
from . import regex_working_set as re
from .dependency_gate import dependency_gate
from .effect_template_result import CompiledEffectTemplate
from .gated_node import build_gated_triggered_node
from .ir_model import OracleNode, SourceSpan
from .token_templates import fixed_token_creation_effect_template


_BODY_PATTERN = re.compile(
    r"^create (?P<rest>[^.]+)\.$",
    re.IGNORECASE,
)

_FULL_PATTERN = re.compile(
    r"^Whenever one or more artifacts you control leave the battlefield during your turn, "
    r"(?P<body>create [^.]+\.) This ability triggers only once each turn\.$",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _compile_token_body(body: str) -> CompiledEffectTemplate | None:
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized or _BODY_PATTERN.fullmatch(normalized) is None:
        return None
    compiled = fixed_token_creation_effect_template(normalized)
    if (
        compiled is None
        or compiled.target_schema is not None
        or not is_fixed_token_result_effect(compiled.effect, compiled.mechanics)
    ):
        return None
    mechanics = tuple(dict.fromkeys((*CORE_MECHANICS, *compiled.mechanics)))
    return (
        TEMPLATE,
        (dict(compiled.effect),),
        None,
        mechanics,
    )


def artifact_leave_turn_trigger_body(body: str) -> CompiledEffectTemplate | None:
    """Compile one fixed-definition token creation body for an artifact departure trigger."""
    return _compile_token_body(body)


def artifact_leave_turn_trigger_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile:
    'Whenever one or more artifacts you control leave the battlefield during your turn,
    create <fixed token>. This ability triggers only once each turn.'

    Strictly fails closed on non-permanent sources, missing once-per-turn clause,
    action-dependent 'Do this only once each turn.', missing or altered turn restriction,
    singular/other/nontoken/opponent filters, restricted destination zones (graveyard,
    exile, hand, sacrifice, dies), intervening-if clauses, optionality, dynamic/copy/batch
    token instructions, and trailing clauses.
    """
    if type(text) is not str or source_is_permanent is False:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_token_body(match["body"])


def artifact_leave_turn_trigger_result(
    binding: Any,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``trigger_result_templates.py``'s ``(compiled, requires_current)`` contract."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    if (
        (event_value, getattr(binding, "active_zone", None)) != (EVENT, ACTIVE_ZONE)
        or getattr(binding, "public_state_condition", None) is not None
        or getattr(binding, "body", None) != body
    ):
        return None
    event_condition = getattr(binding, "event_condition", None)
    if not isinstance(event_condition, Mapping):
        return None
    try:
        if FrozenMap(thaw_value(event_condition)) != FrozenMap(artifact_leave_turn_condition()):
            return None
    except (TypeError, ValueError):
        return None
    compiled = _compile_token_body(body)
    if compiled is None:
        return None
    return compiled, False


def artifact_leave_turn_trigger_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    capability_registry: Any,
    capability_profile: str,
    residuals: list[Any],
    trusted_mechanics: frozenset[str] = frozenset(),
    source_is_permanent: bool | None = None,
) -> OracleNode | None:
    """Build a gated ``OracleNode`` matching ``trigger_limit_nodes.py``'s contract."""
    compiled = artifact_leave_turn_trigger_template(
        material_line,
        source_is_permanent=source_is_permanent,
    )
    if compiled is None:
        return None
    template_id, effects, target_schema, mechanics = compiled
    limit = artifact_leave_turn_trigger_limit()
    explicit_capabilities = tuple(
        dict.fromkeys((*DEPENDENCIES, *token_effect_capabilities(effects[0], mechanics)))
    )
    gate = dependency_gate(
        mechanics=mechanics,
        effects=effects,
        target_schema=target_schema,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        explicit_capabilities=explicit_capabilities,
    )
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        gate=gate,
        residuals=residuals,
        event=EVENT,
        event_condition=artifact_leave_turn_condition(),
        effects=effects,
        target_schema=target_schema,
        trigger_limit=limit,
        reason=(
            "Controlled artifact departure token creation requires normalized zone changes, "
            "event-incarnation once-per-turn usage, and fixed token creation authority"
        ),
        template_id=template_id,
        runtime_coverage=COVERAGE,
        mechanics=mechanics,
        exact_uses_blockers=True,
    )


__all__ = [
    "artifact_leave_turn_trigger_body",
    "artifact_leave_turn_trigger_node",
    "artifact_leave_turn_trigger_result",
    "artifact_leave_turn_trigger_template",
]
