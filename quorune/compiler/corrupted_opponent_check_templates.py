"""Neutral compiler template for corrupted per-opponent cast-time graveyard reanimation."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..rules.corrupted_opponent_check import (
    MECHANIC,
    SUPPORTED_CARD_TYPES,
    TEMPLATE,
    corrupted_opponent_reanimate_effect,
    corrupted_opponent_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


_SELF_LINE_RE = re.compile(
    r"Return up to one target (?P<card_type>[a-z]+) card from your graveyard "
    r"to the battlefield\.",
    re.IGNORECASE,
)

_CORRUPTED_OPPONENT_LINE_RE = re.compile(
    rf"Corrupted\s+[—-]\s+For each opponent who has (?P<threshold>{FIXED_COUNT_PATTERN}) "
    r"or more poison counters as you cast this spell, put up to one target "
    r"(?P<card_type>[a-z]+) card from that player's graveyard onto the battlefield "
    r"under your control\.",
    re.IGNORECASE,
)

_CORE_MECHANICS = (
    "cr-115-targets",
    "fixed-per-player-target-set",
    MECHANIC,
)


def _normalize_line(line: str) -> str:
    return " ".join(line.strip().replace("\u2019", "'").split())


def corrupted_opponent_check_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile a spell that reanimates up to one card from your graveyard plus, for each
    opponent with N+ poison counters as you cast it, up to one card from their graveyard.

    Strictly fails closed on non-spell sources (``source_is_permanent is not False``),
    missing ``as you cast this spell`` wording, missing ``up to one``, missing
    ``under your control``, mismatched or non-permanent card types, threshold < 1,
    tapped/counter qualifiers, or extra lines/clauses.
    """
    if type(text) is not str or source_is_permanent is not False:
        return None
    lines = [_normalize_line(line) for line in text.splitlines() if line.strip()]
    if len(lines) != 2:
        return None
    self_match = _SELF_LINE_RE.fullmatch(lines[0])
    opp_match = _CORRUPTED_OPPONENT_LINE_RE.fullmatch(lines[1])
    if self_match is None or opp_match is None:
        return None
    self_type = self_match["card_type"].casefold()
    opp_type = opp_match["card_type"].casefold()
    if self_type != opp_type or self_type not in SUPPORTED_CARD_TYPES:
        return None
    threshold = fixed_number(opp_match["threshold"])
    if threshold < 1:
        return None
    card_types = (self_type,)
    effect = corrupted_opponent_reanimate_effect(
        controller="$controller",
        card_types=card_types,
        poison_threshold=threshold,
        include_self_graveyard=True,
        tapped=False,
    )
    schema = corrupted_opponent_target_schema(
        card_types=card_types,
        poison_threshold=threshold,
        include_self_graveyard=True,
    )
    return (TEMPLATE, (effect,), schema, _CORE_MECHANICS)


def prepare_corrupted_opponent_check_spell_rows(rows):
    """Join a matching two-line corrupted spell so both paragraphs compile together."""
    from .ir_model import SourceSpan

    if len(rows) != 2:
        return rows
    joined_material = "\n".join(row[1] for row in rows)
    if corrupted_opponent_check_template(joined_material, source_is_permanent=False) is None:
        return rows
    first, second = rows
    return (
        (
            f"{first[0]}\n{second[0]}",
            joined_material,
            SourceSpan(first[2].start, second[2].end, first[2].line),
        ),
    )


def corrupted_opponent_check_spell_compiler(
    fallback: Callable[..., Any],
) -> Callable[..., Any]:
    """Wrap a spell compiler so matching text lowers through this neutral template."""
    def _compile(text: str, **context: Any) -> Any:
        if context.get("source_is_permanent", False) is False:
            compiled = corrupted_opponent_check_template(text, source_is_permanent=False)
            if compiled is not None:
                return compiled
        return fallback(text, **context)

    return _compile


__all__ = [
    "corrupted_opponent_check_spell_compiler",
    "corrupted_opponent_check_template",
    "prepare_corrupted_opponent_check_spell_rows",
]
