"""Neutral compiler template for opponent-chooses-lone-blocker spells."""

from __future__ import annotations

from ..rules.opponent_choose_lone_blocker import (
    CORE_MECHANICS,
    TEMPLATE,
    opponent_choose_lone_blocker_effect,
    opponent_choose_lone_blocker_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_FULL_PATTERN = re.compile(
    r"Target opponent chooses a creature they control\. "
    r"Other creatures they control can't block this turn\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def opponent_choose_lone_blocker_template(
    text: str,
) -> CompiledEffectTemplate | None:
    """Compile 'Target opponent chooses a creature they control. Other
    creatures they control can't block this turn.'

    Strictly fails closed on altered actors, targeting, creature counts,
    prohibition kinds, durations, optionality, or trailing clauses.
    """
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized or _FULL_PATTERN.fullmatch(normalized) is None:
        return None
    return (
        TEMPLATE,
        (opponent_choose_lone_blocker_effect(),),
        opponent_choose_lone_blocker_target_schema(),
        CORE_MECHANICS,
    )


__all__ = ["opponent_choose_lone_blocker_template"]
