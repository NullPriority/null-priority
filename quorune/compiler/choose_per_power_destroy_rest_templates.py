"""Neutral compiler template for choosing one creature per distinct power and destroying the rest."""

from __future__ import annotations

from ..rules.choose_per_power_destroy_rest import (
    DEPENDENCIES,
    MECHANIC,
    OPERATION,
    SCHEMA_VERSION,
    TEMPLATE_ID,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_PATTERN = re.compile(
    r"^For each different power among creatures on the battlefield, "
    r"choose a creature with that power\. Destroy each creature not chosen this way\.$",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def parse_choose_per_power_destroy_text(
    text: str,
    *,
    source_is_spell: bool | None = None,
) -> bool:
    """Return True if ``text`` matches exact non-targeting choose-per-power sweep wording."""
    if type(text) is not str or source_is_spell is False:
        return False
    normalized = _normalize(text)
    if not normalized:
        return False
    return _PATTERN.fullmatch(normalized) is not None


def choose_per_power_destroy_template(
    text: str,
    *,
    source_is_spell: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile exact choose-one-per-power destroy-the-rest spell text."""
    if not parse_choose_per_power_destroy_text(text, source_is_spell=source_is_spell):
        return None
    effect = {
        "op": OPERATION,
        "version": SCHEMA_VERSION,
        "player": "$controller",
    }
    return (
        TEMPLATE_ID,
        (effect,),
        None,
        (MECHANIC,),
    )


__all__ = [
    "choose_per_power_destroy_template",
    "parse_choose_per_power_destroy_text",
]
