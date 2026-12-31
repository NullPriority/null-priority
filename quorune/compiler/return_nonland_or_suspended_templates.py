"""Neutral compiler template for returning a target nonland permanent or suspended card to its owner's hand.

Matches strictly on printed text (zero card-name, set, or Oracle ID dispatch):
- "Return target nonland permanent or suspended card to its owner's hand."
"""

from __future__ import annotations

from ..rules.return_nonland_or_suspended import (
    CORE_MECHANICS,
    TEMPLATE_ID,
    return_nonland_or_suspended_effect,
    return_nonland_or_suspended_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_SPELL_PATTERN = re.compile(
    r"Return target nonland permanent or suspended card to its owner's hand\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def return_nonland_or_suspended_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the exact spell sentence returning a nonland permanent or suspended card."""
    if type(text) is not str or source_is_permanent is True:
        return None
    normalized = _normalize(text)
    if not normalized or _SPELL_PATTERN.fullmatch(normalized) is None:
        return None
    return (
        TEMPLATE_ID,
        (return_nonland_or_suspended_effect(),),
        return_nonland_or_suspended_target_schema(),
        CORE_MECHANICS,
    )


__all__ = ["return_nonland_or_suspended_template"]
