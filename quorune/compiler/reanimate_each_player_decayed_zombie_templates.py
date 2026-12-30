"""Neutral compiler template for simultaneous per-player graveyard reanimation as black decayed Zombies."""

from __future__ import annotations

from ..rules.reanimate_each_player_decayed_zombie import (
    DEPENDENCIES,
    MECHANIC,
    OPERATION,
    SCHEMA_VERSION,
    TEMPLATE_ID,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_PATTERN = re.compile(
    r"^For each player, choose a creature card in that player's graveyard\. "
    r"Put those cards onto the battlefield under your control\. "
    r"They're black Zombies in addition to their other colors and types and they gain decayed\.$",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def parse_reanimate_each_player_decayed_zombie_text(
    text: str,
    *,
    source_is_spell: bool | None = None,
) -> bool:
    """Return True if ``text`` matches exact per-player graveyard decayed-Zombie reanimation wording."""
    if type(text) is not str or source_is_spell is False:
        return False
    normalized = _normalize(text)
    if not normalized:
        return False
    return _PATTERN.fullmatch(normalized) is not None


def reanimate_each_player_decayed_zombie_template(
    text: str,
    *,
    source_is_spell: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile exact per-player graveyard reanimation spell text."""
    if not parse_reanimate_each_player_decayed_zombie_text(text, source_is_spell=source_is_spell):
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
    "parse_reanimate_each_player_decayed_zombie_text",
    "reanimate_each_player_decayed_zombie_template",
]
