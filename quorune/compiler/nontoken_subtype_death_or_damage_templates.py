"""Neutral compiler template for source-or-other nontoken subtype death or combat-damage triggers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..creature_subtypes import canonical_creature_subtype
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.nontoken_subtype_death_or_damage import (
    CORE_MECHANICS,
    COVERAGE,
    DEPENDENCIES,
    PRIMARY_EVENT,
    TEMPLATE,
    extract_nontoken_subtype_from_condition,
    is_fixed_token_result_effect,
    nontoken_subtype_death_or_damage_condition,
)
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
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
    r"^Whenever (?P<subject>.+?) or another nontoken "
    r"(?P<subtype>[A-Za-z][A-Za-z'\- ]*?) you control "
    r"dies or deals combat damage to a player, "
    r"(?P<body>create [^.]+\.)$",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _matches_source_subject(subject: str, *, card_name: str | None) -> bool:
    if source_self_permanent_type(subject) is not None:
        return True
    if not card_name:
        return False
    return SourceReferenceSpec(card_name).matches(subject)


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
        or not is_fixed_token_result_effect(compiled.effect)
    ):
        return None
    mechanics = tuple(dict.fromkeys((*CORE_MECHANICS, *compiled.mechanics)))
    return (
        TEMPLATE,
        (dict(compiled.effect),),
        None,
        mechanics,
    )


def parse_nontoken_subtype_death_or_damage_text(
    text: str,
    *,
    card_name: str | None = None,
    source_is_permanent: bool | None = None,
) -> tuple[str, CompiledEffectTemplate] | None:
    """Parse exact wording into ``(canonical_subtype, compiled_effect_template)``.

    Strictly fails closed on non-permanent sources, non-matching source subjects,
    non-canonical or plural subtypes, missing ``nontoken`` / ``you control`` /
    ``combat`` / ``to a player`` qualifiers, ``one or more`` batch phrasing,
    intervening-if clauses, trigger limits, dynamic/copy/targeted token bodies,
    and trailing clauses.
    """
    if type(text) is not str or source_is_permanent is False:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    if not _matches_source_subject(match["subject"], card_name=card_name):
        return None
    subtype = canonical_creature_subtype(match["subtype"])
    if subtype is None:
        return None
    compiled = _compile_token_body(match["body"])
    if compiled is None:
        return None
    return subtype, compiled


def nontoken_subtype_death_or_damage_template(
    text: str,
    *,
    card_name: str | None = None,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the fixed-token effect template for this neutral multi-event trigger."""
    parsed = parse_nontoken_subtype_death_or_damage_text(
        text,
        card_name=card_name,
        source_is_permanent=source_is_permanent,
    )
    if parsed is None:
        return None
    return parsed[1]


def nontoken_subtype_death_or_damage_result(
    binding: Any,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``trigger_result_templates.py``'s ``(compiled, requires_current)`` contract."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    if (
        (event_value, getattr(binding, "active_zone", None)) != (PRIMARY_EVENT, "battlefield")
        or getattr(binding, "public_state_condition", None) is not None
        or getattr(binding, "body", None) != body
    ):
        return None
    event_condition = getattr(binding, "event_condition", None)
    if not isinstance(event_condition, Mapping):
        return None
    subtype = extract_nontoken_subtype_from_condition(event_condition)
    if subtype is None:
        return None
    try:
        if FrozenMap(thaw_value(event_condition)) != FrozenMap(
            nontoken_subtype_death_or_damage_condition(subtype)
        ):
            return None
    except (TypeError, ValueError):
        return None
    compiled = _compile_token_body(body)
    if compiled is None:
        return None
    return compiled, False


def nontoken_subtype_death_or_damage_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    card_name: str | None = None,
    capability_registry: Any,
    capability_profile: str,
    residuals: list[Any],
    trusted_mechanics: frozenset[str] = frozenset(),
    source_is_permanent: bool | None = None,
) -> OracleNode | None:
    """Build a gated ``OracleNode`` for a source-or-other nontoken subtype death/damage trigger."""
    parsed = parse_nontoken_subtype_death_or_damage_text(
        material_line,
        card_name=card_name,
        source_is_permanent=source_is_permanent,
    )
    if parsed is None:
        return None
    subtype, (template_id, effects, target_schema, mechanics) = parsed
    gate = dependency_gate(
        mechanics=mechanics,
        effects=effects,
        target_schema=target_schema,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        explicit_capabilities=DEPENDENCIES,
    )
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        gate=gate,
        residuals=residuals,
        event=PRIMARY_EVENT,
        event_condition=nontoken_subtype_death_or_damage_condition(subtype),
        effects=effects,
        target_schema=target_schema,
        reason=(
            "Nontoken subtype death-or-combat-damage token creation requires "
            "multi-event subscription, normalized zone-change and damage events, "
            "sealed source_is_creature_token, and fixed token creation authority"
        ),
        template_id=template_id,
        runtime_coverage=COVERAGE,
        mechanics=mechanics,
        exact_uses_blockers=True,
    )


__all__ = [
    "nontoken_subtype_death_or_damage_node",
    "nontoken_subtype_death_or_damage_result",
    "nontoken_subtype_death_or_damage_template",
    "parse_nontoken_subtype_death_or_damage_text",
]
