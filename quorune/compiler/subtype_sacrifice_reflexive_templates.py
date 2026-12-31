"""Neutral compiler template for optional up-to-N subtype sacrifice reflexive triggers."""

from __future__ import annotations

from ..creature_subtypes import canonical_creature_subtype_surface
from ..rules.subtype_sacrifice_reflexive import (
    MECHANIC,
    TEMPLATE,
    subtype_sacrifice_reflexive_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


_BODY_TEXT = (
    rf"you may sacrifice up to (?P<count>{FIXED_COUNT_PATTERN}) "
    r"(?P<other>other )?(?P<subtype>[A-Za-z][A-Za-z' -]*?)\. "
    r"When you sacrifice one or more (?P<subtype_echo>[A-Za-z][A-Za-z' -]*?) this way, "
    r"each opponent sacrifices that many creatures of their choice\.?"
)

_BODY_PATTERN = re.compile(_BODY_TEXT, re.IGNORECASE)
_FULL_PATTERN = re.compile(rf"When this creature enters, {_BODY_TEXT}", re.IGNORECASE)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _compile_match(match) -> CompiledEffectTemplate | None:
    try:
        max_count = fixed_number(match["count"])
    except (KeyError, ValueError):
        return None
    if type(max_count) is not int or max_count < 1:
        return None
    subtype = canonical_creature_subtype_surface(match["subtype"].strip())
    subtype_echo = canonical_creature_subtype_surface(match["subtype_echo"].strip())
    if subtype is None or subtype_echo is None or subtype != subtype_echo:
        return None
    exclude_source = match["other"] is not None
    try:
        effect = subtype_sacrifice_reflexive_effect(
            controller="$controller",
            subtype=subtype,
            max_count=max_count,
            exclude_source=exclude_source,
            opponent_types=("creature",),
        )
    except ValueError:
        return None
    return (
        TEMPLATE,
        (effect,),
        None,
        (
            "cr-107-numbers-and-symbols",
            "cr-603-handling-triggered-abilities",
            "cr-608-resolving-spells-and-abilities",
            "fixed-action-reflexive-trigger",
            "fixed-affected-player-sacrifice",
            "sacrifice",
            MECHANIC,
        ),
    )


def subtype_sacrifice_reflexive_body_template(
    body: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body:
    'you may sacrifice up to <N> [other] <subtype>. When you sacrifice one or more
    <subtype> this way, each opponent sacrifices that many creatures of their choice.'

    Strictly fails closed on non-permanent sources (when ``source_is_permanent`` is not True),
    non-positive or dynamic counts, non-creature/unknown/mismatched subtypes, 'if you do'
    wording, non-opponent subjects, altered opponent sacrifice types, or trailing clauses.
    """
    if type(body) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def subtype_sacrifice_reflexive_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'When this creature enters, you may sacrifice up to <N> [other] <subtype>.
    When you sacrifice one or more <subtype> this way, each opponent sacrifices that many
    creatures of their choice.'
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


def subtype_sacrifice_reflexive_trigger_template(
    binding,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile an unconditional battlefield self-entry trigger matching this closed template."""
    if (
        binding is None
        or (
            getattr(getattr(binding, "event", None), "value", None),
            getattr(binding, "active_zone", None),
        )
        != ("permanent.enter.self", "battlefield")
        or getattr(binding, "event_condition", None) is not None
    ):
        return None
    return subtype_sacrifice_reflexive_body_template(body, source_is_permanent=True)


__all__ = [
    "subtype_sacrifice_reflexive_body_template",
    "subtype_sacrifice_reflexive_template",
    "subtype_sacrifice_reflexive_trigger_template",
]
