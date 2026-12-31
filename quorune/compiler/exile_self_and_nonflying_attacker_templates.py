"""Neutral compiler template for activated self-exile and nonflying-attacker exile."""

from __future__ import annotations

from ..rules.exile_self_and_nonflying_attacker import (
    CORE_MECHANICS,
    TEMPLATE,
    exile_self_and_nonflying_attacker_effect,
    nonflying_attacker_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_PATTERN = re.compile(
    r"exile this creature and target creature without flying that's attacking you\.",
    re.IGNORECASE,
)

_FULL_ACTIVATED_PATTERN = re.compile(
    r"(?P<cost>(?:\{[^}]+\}\s*)+,\s*\{T\})\s*:\s*"
    r"exile this creature and target creature without flying that's attacking you\.",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return (
        " ".join(text.strip().split())
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )


def _compiled() -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (exile_self_and_nonflying_attacker_effect(),),
        nonflying_attacker_target_schema(),
        CORE_MECHANICS,
    )


def exile_self_and_nonflying_attacker_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the activated effect body iff it matches the exact closed wording."""
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized or _BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


def exile_self_and_nonflying_attacker_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile '<mana>, {T}: Exile this creature and target creature without flying
    that's attacking you.'

    Strictly fails closed on non-permanent sources, missing tap cost, altered
    subject/restriction ('with flying', missing 'without flying', missing
    'that's attacking you', 'or a planeswalker'), optionality, or trailing text.
    """
    if type(text) is not str or source_is_permanent is False:
        return None
    normalized = _normalize(text)
    if not normalized or _FULL_ACTIVATED_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


__all__ = [
    "exile_self_and_nonflying_attacker_body",
    "exile_self_and_nonflying_attacker_template",
]
