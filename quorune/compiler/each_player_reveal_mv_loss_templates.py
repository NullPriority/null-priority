"""Neutral compiler template for APNAP reveal-top mana-value life loss to hand."""

from __future__ import annotations

from ..rules.each_player_reveal_mv_loss import (
    MECHANIC,
    TEMPLATE,
    each_player_reveal_mv_loss_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_TEXT = (
    r"each player reveals the top card of their library, "
    r"loses life equal to that card's mana value, "
    r"then puts it into their hand\.?"
)
_BODY_PATTERN = re.compile(_BODY_TEXT, re.IGNORECASE)
_FULL_PATTERN = re.compile(
    rf"at the beginning of your upkeep, {_BODY_TEXT}",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _compiled() -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (each_player_reveal_mv_loss_effect(controller="$controller"),),
        None,
        (
            "cr-101-the-golden-rules",
            "cr-119-life",
            "cr-608-resolving-spells-and-abilities",
            "cr-701-keyword-actions",
            MECHANIC,
        ),
    )


def each_player_reveal_mv_loss_body_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'each player reveals the top card of their library, loses life equal
    to that card's mana value, then puts it into their hand.'

    Strictly fails closed on non-permanent or unknown sources and any altered wording.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized or _BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


def each_player_reveal_mv_loss_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'At the beginning of your upkeep, each player reveals the top card of
    their library, loses life equal to that card's mana value, then puts it into their hand.'

    Strictly fails closed on non-permanent or unknown sources, non-upkeep timing,
    altered players, altered stats, draw wording, or trailing extra clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized or _FULL_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


def each_player_reveal_mv_loss_trigger_template(
    binding,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield upkeep trigger whose body matches this closed template."""
    if (binding.event.value, binding.active_zone) != ("step.begin", "battlefield"):
        return None
    variant = getattr(binding, "variant", None)
    if variant is not None and str(variant).casefold() != "your upkeep":
        return None
    return each_player_reveal_mv_loss_body_template(body, source_is_permanent=True)


__all__ = [
    "each_player_reveal_mv_loss_body_template",
    "each_player_reveal_mv_loss_template",
    "each_player_reveal_mv_loss_trigger_template",
]
