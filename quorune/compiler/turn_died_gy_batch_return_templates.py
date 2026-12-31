"""Neutral compiler template for combat-damage turn-died graveyard batch return."""

from __future__ import annotations

from ..rules.turn_died_gy_batch_return import (
    MECHANIC,
    TEMPLATE,
    turn_died_gy_batch_return_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_PATTERNS = (
    re.compile(
        r"(?P<optional>you may )?return to your hand all (?P<card_type>creature) cards "
        r"that were put into your graveyard from the battlefield this turn\.?",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?P<optional>you may )?return all (?P<card_type>creature) cards "
        r"that were put into your graveyard from the battlefield this turn to your hand\.?",
        re.IGNORECASE,
    ),
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def turn_died_gy_batch_return_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile '[You may] return to your hand all creature cards that were put into your
    graveyard from the battlefield this turn.' (or equivalent 'return all ... to your hand.').

    Strictly fails closed on non-permanent sources (when ``source_is_permanent`` is not True),
    targeted wording, opponent graveyards, non-battlefield origins, non-creature or permanent
    broadening, prior turns, battlefield returns, extra clauses, or intervening conditions.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = None
    for pattern in _PATTERNS:
        match = pattern.fullmatch(normalized)
        if match is not None:
            break
    if match is None:
        return None
    optional = match["optional"] is not None
    card_type = match["card_type"].casefold()
    effect = turn_died_gy_batch_return_effect(
        controller="$controller",
        optional=optional,
        card_types=(card_type,),
        origin="battlefield",
    )
    return (
        TEMPLATE,
        (effect,),
        None,
        (
            "cr-400-zones",
            "cr-404-graveyard",
            "cr-603-handling-triggered-abilities",
            "cr-608-resolving-spells-and-abilities",
            MECHANIC,
        ),
    )


def turn_died_gy_batch_return_trigger_template(
    binding,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield source-combat-damage-to-player trigger matching this template."""
    if binding is None or type(body) is not str:
        return None
    event_value = getattr(getattr(binding, "event", None), "value", None)
    if (
        (event_value, getattr(binding, "variant", None), getattr(binding, "active_zone", None))
        != ("damage.dealt.self", "source_combat_damage_player", "battlefield")
        or getattr(binding, "public_state_condition", None) is not None
        or getattr(binding, "body", None) != body
    ):
        return None
    return turn_died_gy_batch_return_template(body, source_is_permanent=True)


__all__ = [
    "turn_died_gy_batch_return_template",
    "turn_died_gy_batch_return_trigger_template",
]
