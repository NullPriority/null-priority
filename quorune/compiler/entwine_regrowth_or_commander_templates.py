"""Neutral compiler template for modal Entwine regrowth / commander-return spells."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..entwine_model import ENTWINE_FIXED_MECHANIC
from ..rules.entwine_regrowth_or_commander import (
    CORE_MECHANICS,
    TEMPLATE_ID,
    entwine_cost_for_mana,
    modal_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_HEADER_TEXT = "choose one —"
_MODE_GRAVEYARD_TEXT = (
    "• return target permanent card from your graveyard to your hand."
)
_MODE_COMMANDER_TEXT = (
    "• put your commander into your hand from the command zone."
)
_ENTWINE_PATTERN = re.compile(
    r"^Entwine (?P<cost>(?:\{(?:[0-9]+|[WUBRGC])\})+)\.?$",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    cleaned = text.strip().replace("\u2019", "'")
    cleaned = re.sub(r"\([^)]*\)", "", cleaned)
    return " ".join(cleaned.split())


def entwine_regrowth_or_commander_template(
    lines: Sequence[str],
    *,
    source_is_spell: bool | None = None,
) -> tuple[CompiledEffectTemplate, dict[str, Any]] | None:
    """Compile the exact 4-line modal Entwine regrowth-or-commander spell shape.

    Returns ``(compiled_template, cost_schema)`` on an exact match, or ``None``.
    """
    if source_is_spell is False or len(lines) != 4:
        return None
    if any(type(line) is not str for line in lines):
        return None
    norm = tuple(_normalize(line) for line in lines)
    if norm[0].casefold() != _HEADER_TEXT:
        return None
    if norm[1].casefold() != _MODE_GRAVEYARD_TEXT:
        return None
    if norm[2].casefold() != _MODE_COMMANDER_TEXT:
        return None
    match = _ENTWINE_PATTERN.fullmatch(norm[3])
    if match is None:
        return None
    try:
        price = entwine_cost_for_mana(match.group("cost").upper())
    except ValueError:
        return None
    schema = modal_target_schema()
    price.validate_schema(schema)
    cost_schema = {"entwine": price.to_dict()}
    compiled: CompiledEffectTemplate = (
        TEMPLATE_ID,
        (),
        schema,
        CORE_MECHANICS,
    )
    return compiled, cost_schema


__all__ = [
    "ENTWINE_FIXED_MECHANIC",
    "entwine_regrowth_or_commander_template",
]
