"""Neutral compiler template for optional self-death return at the controller's next upkeep.

Covers the quoted ability granted by paired-creature statics as well as standalone
occurrences of the exact wording:
'When this creature dies, you may return it to the battlefield under its owner's control
at the beginning of your next upkeep.'
"""

from __future__ import annotations

from ..rules.soulbond_death_return import (
    CORE_MECHANICS,
    TEMPLATE,
    self_death_next_upkeep_return_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .soulbond_templates import paired_quoted_text


_BODY_PATTERN = re.compile(
    r"you may return (?:it|this card) to the battlefield under its owner's control "
    r"at the beginning of your next upkeep\.?",
    re.IGNORECASE,
)

_FULL_PATTERN = re.compile(
    r"When this creature dies, "
    r"you may return it to the battlefield under its owner's control "
    r"at the beginning of your next upkeep\.",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return (
        " ".join(text.strip().split())
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )


def self_death_next_upkeep_return_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the exact trigger body after 'When this creature dies, '.

    Fails closed on mandatory wording, altered destination, altered controller policy,
    altered timing (end step, owner's upkeep, immediate return), or trailing clauses.
    """
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized or _BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return (
        TEMPLATE,
        (self_death_next_upkeep_return_effect(player="$controller"),),
        None,
        CORE_MECHANICS,
    )


def self_death_next_upkeep_return_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the full standalone or quoted self-death optional next-upkeep return trigger."""
    if source_is_permanent is False or type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized or _FULL_PATTERN.fullmatch(normalized) is None:
        return None
    return (
        TEMPLATE,
        (self_death_next_upkeep_return_effect(player="$controller"),),
        None,
        CORE_MECHANICS,
    )


def paired_death_return_quoted_text(
    text: str,
    *,
    source_name: str,
) -> str | None:
    """Extract and validate the quoted self-death next-upkeep return from a paired grant line.

    Delegates outer paired-shell parsing to ``soulbond_templates.paired_quoted_text``
    without duplicating its relation or subject matching.
    """
    if type(text) is not str or type(source_name) is not str or not source_name.strip():
        return None
    quoted = paired_quoted_text(_normalize(text), source_name=source_name)
    if quoted is None:
        return None
    if self_death_next_upkeep_return_template(quoted) is None:
        return None
    return quoted


__all__ = [
    "paired_death_return_quoted_text",
    "self_death_next_upkeep_return_body",
    "self_death_next_upkeep_return_template",
]
