"""Neutral compiler template for activated target-creature regeneration prohibition."""

from __future__ import annotations

from typing import Any

from ..rules.activated_cant_be_regenerated import (
    CORE_MECHANICS,
    DEPENDENCIES,
    TEMPLATE,
    activated_cant_be_regenerated_effect,
    activated_cant_be_regenerated_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_PATTERN = re.compile(
    r"target creature can't be regenerated this turn\.?",
    re.IGNORECASE,
)

_ACTIVATED_LINE_PATTERN = re.compile(
    r"(?P<cost>[^:]+?):\s*(?P<body>target creature can't be regenerated this turn\.)",
    re.IGNORECASE,
)


def _normalize_text(text: str) -> str:
    return (
        " ".join(text.strip().split())
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )


def _compiled() -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (activated_cant_be_regenerated_effect(),),
        activated_cant_be_regenerated_target_schema(),
        CORE_MECHANICS,
    )


def activated_cant_be_regenerated_effect_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'Target creature can't be regenerated this turn.'

    Strictly fails closed on non-permanent sources, altered targets/scopes
    (permanent, controlled-only, all, another), altered durations (next turn),
    compound destruction clauses, optionality, or trailing text.
    """
    if type(text) is not str or source_is_permanent is False:
        return None
    normalized = _normalize_text(text)
    if not normalized or _BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


def activated_cant_be_regenerated_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Alias matching hub dispatch naming for effect-body template lookup."""
    return activated_cant_be_regenerated_effect_template(
        text,
        source_is_permanent=source_is_permanent,
    )


def activated_cant_be_regenerated_binding(
    material_line: str,
) -> dict[str, Any] | None:
    """Return a binding spec dict for '<cost>: Target creature can't be regenerated this turn.'"""
    if type(material_line) is not str:
        return None
    normalized = _normalize_text(material_line)
    if not normalized:
        return None
    match = _ACTIVATED_LINE_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    cost_text = match.group("cost").strip()
    body = match.group("body").strip()
    if not cost_text or not body:
        return None
    return {
        "cost_text": cost_text,
        "body": body,
        "template_id": TEMPLATE,
        "active_zone": "battlefield",
        "effects": (activated_cant_be_regenerated_effect(),),
        "target_schema": activated_cant_be_regenerated_target_schema(),
        "mechanics": CORE_MECHANICS,
        "capabilities": DEPENDENCIES,
    }


__all__ = [
    "activated_cant_be_regenerated_binding",
    "activated_cant_be_regenerated_effect_template",
    "activated_cant_be_regenerated_template",
]
