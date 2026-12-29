"""Neutral compiler template for ETB any-player optional land-sacrifice triggers."""

from __future__ import annotations

from ..rules.etb_any_player_sac_land_top_library import (
    ACTIVE_ZONE,
    EVENT,
    MECHANIC,
    TEMPLATE,
    VARIANT,
    etb_any_player_sac_land_top_library_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_TAIL = (
    r"any player may sacrifice a (?P<permanent_type>land)(?: of their choice)?\. "
    r"If (?:a player|someone) does, put (?:this (?:creature|permanent)|~|it) "
    r"on top of its owner's library\.?"
)

_BODY_PATTERN = re.compile(_BODY_TAIL, re.IGNORECASE)
_FULL_PATTERN = re.compile(
    rf"When (?:this (?:creature|permanent)|~) enters(?: the battlefield)?, {_BODY_TAIL}",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _compile_match(match) -> CompiledEffectTemplate | None:
    permanent_type = match["permanent_type"].casefold()
    if permanent_type != "land":
        return None
    effect = etb_any_player_sac_land_top_library_effect(
        controller="$controller",
        permanent_type=permanent_type,
    )
    return (
        TEMPLATE,
        (effect,),
        None,
        (
            "cr-101-the-magic-golden-rules",
            "cr-603-handling-triggered-abilities",
            "cr-608-resolving-spells-and-abilities",
            "fixed-affected-player-sacrifice",
            "sacrifice",
            MECHANIC,
        ),
    )


def etb_any_player_sac_land_top_library_body_template(
    body: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body after a self-ETB trigger prefix."""
    if type(body) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def etb_any_player_sac_land_top_library_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'When this creature enters[ the battlefield], any player may sacrifice
    a land[ of their choice]. If a player does, put this creature on top of its owner's library.'

    Fails closed on non-permanent sources, non-land types, restricted player scopes
    ('each opponent', 'target player'), non-optional phrasing, bottom-of-library or
    hand/exile destinations, shuffle clauses, and trailing clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def etb_any_player_sac_land_top_library_trigger_template(binding, body: str) -> CompiledEffectTemplate | None:
    """Compile a battlefield self-ETB trigger binding matching this closed template."""
    if (
        binding is None
        or getattr(getattr(binding, "event", None), "value", None) not in {EVENT, "permanent.enter"}
        or getattr(binding, "active_zone", None) != ACTIVE_ZONE
        or getattr(binding, "variant", None) != VARIANT
        or body != getattr(binding, "body", None)
    ):
        return None
    return etb_any_player_sac_land_top_library_body_template(body, source_is_permanent=True)


__all__ = [
    "etb_any_player_sac_land_top_library_body_template",
    "etb_any_player_sac_land_top_library_template",
    "etb_any_player_sac_land_top_library_trigger_template",
]
