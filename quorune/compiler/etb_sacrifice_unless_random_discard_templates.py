"""Neutral compiler templates for ETB sacrifice-unless-random-discard triggers."""

from __future__ import annotations

from ..random_discard import RANDOM_DISCARD_MECHANIC
from ..rules.etb_sacrifice_unless_random_discard import (
    MECHANIC,
    TEMPLATE,
    etb_sacrifice_unless_random_discard_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_WORD_COUNTS = {
    "a": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
}

_BODY_TEXT = (
    r"sacrifice it unless you discard (?P<count>a|one|two|three|four|[1-4]) "
    r"(?P<noun>cards?) at random\.?"
)

_BODY_PATTERN = re.compile(_BODY_TEXT, re.IGNORECASE)
_FULL_PATTERN = re.compile(rf"When this creature enters, {_BODY_TEXT}", re.IGNORECASE)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _compile_match(match) -> CompiledEffectTemplate | None:
    raw_count = match["count"].casefold()
    count = _WORD_COUNTS.get(raw_count)
    if count is None:
        count = int(raw_count)
    noun = match["noun"].casefold()
    if (count == 1 and noun != "card") or (count > 1 and noun != "cards"):
        return None
    try:
        effect = etb_sacrifice_unless_random_discard_effect(
            controller="$controller",
            discard_count=count,
        )
    except ValueError:
        return None
    return (
        TEMPLATE,
        (effect,),
        None,
        (
            "cr-402-hand",
            "cr-603-handling-triggered-abilities",
            "cr-608-resolving-spells-and-abilities",
            RANDOM_DISCARD_MECHANIC,
            "sacrifice",
            MECHANIC,
        ),
    )


def etb_sacrifice_unless_random_discard_body_template(
    body: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body:
    'sacrifice it unless you discard <a|one|two|three|four|1-4> card(s) at random.'

    Strictly fails closed on non-permanent sources (when ``source_is_permanent`` is not True),
    non-random discard, mismatched singular/plural noun, counts outside 1..4, dynamic counts,
    other subjects or actions, optional wording, or trailing clauses.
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


def etb_sacrifice_unless_random_discard_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'When this creature enters, sacrifice it unless you discard <N> card(s) at random.'"""
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def etb_sacrifice_unless_random_discard_trigger_template(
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
    return etb_sacrifice_unless_random_discard_body_template(body, source_is_permanent=True)


__all__ = [
    "etb_sacrifice_unless_random_discard_body_template",
    "etb_sacrifice_unless_random_discard_template",
    "etb_sacrifice_unless_random_discard_trigger_template",
]
