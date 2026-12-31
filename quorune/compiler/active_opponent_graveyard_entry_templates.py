"""Neutral compiler template for active-opponent graveyard entry activated abilities."""

from __future__ import annotations

from ..rules.active_opponent_graveyard_entry import (
    MECHANIC,
    SUPPORTED_EXCLUDED_SUPERTYPES,
    SUPPORTED_PERMANENT_TYPES,
    TEMPLATE,
    active_opponent_graveyard_entry_effect,
    active_opponent_graveyard_entry_target_schema,
    canonical_excluded_supertypes,
    canonical_types_any,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_TEXT = (
    r"target opponent whose turn it is puts target "
    r"(?:non(?P<excluded>basic|legendary|snow) )?"
    r"(?P<types>[A-Za-z ,]+) card from your graveyard "
    r"onto the battlefield under their control\. "
    r"it gains haste\. "
    r"goad it\. "
    r"at the beginning of the next end step, exile it\.?"
)

_TRAILING_REMINDER_RE = re.compile(r"\s*\([^()]+\)\s*$")
_BODY_PATTERN = re.compile(_BODY_TEXT, re.IGNORECASE)
_ACTIVATED_PATTERN = re.compile(rf"\{{T\}}:\s*{_BODY_TEXT}", re.IGNORECASE)
_TYPE_PAIR = re.compile(r"^(?P<a>[a-z]+) or (?P<b>[a-z]+)$", re.IGNORECASE)
_TYPE_LIST = re.compile(
    r"^(?P<head>(?:[a-z]+,\s+)+)or (?P<last>[a-z]+)$",
    re.IGNORECASE,
)

_CORE_MECHANICS = (
    "cr-115-targets",
    "cr-603-handling-triggered-abilities",
    "fixed-goad",
    "fixed-target-reanimation",
    MECHANIC,
)


def _normalize_strip_reminder(text: str) -> str:
    collapsed = " ".join(text.strip().replace("\u2019", "'").split())
    if not collapsed:
        return ""
    stripped = _TRAILING_REMINDER_RE.sub("", collapsed).strip()
    if "(" in stripped or ")" in stripped:
        return ""
    return stripped


def parse_permanent_card_types_phrase(phrase: str) -> tuple[str, ...] | None:
    """Parse a closed permanent card-type list (e.g. ``'creature'``, ``'artifact or creature'``).

    Rejects non-permanent card types, duplicates, subtypes, qualifiers, and malformed lists.
    """
    if type(phrase) is not str:
        return None
    normalized = " ".join(phrase.strip().casefold().split())
    if not normalized:
        return None
    if normalized == "permanent":
        return tuple(sorted(SUPPORTED_PERMANENT_TYPES))
    if normalized in SUPPORTED_PERMANENT_TYPES:
        return (normalized,)
    pair = _TYPE_PAIR.fullmatch(normalized)
    if pair is not None:
        try:
            return canonical_types_any((pair["a"].casefold(), pair["b"].casefold()))
        except ValueError:
            return None
    listed = _TYPE_LIST.fullmatch(normalized)
    if listed is not None:
        head = [part.strip().casefold() for part in listed["head"].rstrip(", ").split(",")]
        try:
            return canonical_types_any((*head, listed["last"].casefold()))
        except ValueError:
            return None
    return None


def _compile_match(match) -> CompiledEffectTemplate | None:
    types_any = parse_permanent_card_types_phrase(match["types"])
    if types_any is None:
        return None
    excluded_raw = match["excluded"]
    if excluded_raw is not None:
        excluded_norm = excluded_raw.casefold()
        if excluded_norm not in SUPPORTED_EXCLUDED_SUPERTYPES:
            return None
        try:
            supertypes_none = canonical_excluded_supertypes((excluded_norm,))
        except ValueError:
            return None
    else:
        supertypes_none = ()
    return (
        TEMPLATE,
        (active_opponent_graveyard_entry_effect(),),
        active_opponent_graveyard_entry_target_schema(
            types_any=types_any,
            supertypes_none=supertypes_none,
        ),
        _CORE_MECHANICS,
    )


def active_opponent_graveyard_entry_body(
    body: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the exact effect body for active-opponent graveyard entry.

    Strictly fails closed unless ``source_is_permanent is True`` and the body matches
    the closed active-opponent targeting, owned graveyard card filter, indefinite
    haste grant, goad instruction, and next-end-step exile grammar.
    """
    if type(body) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize_strip_reminder(body)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def active_opponent_graveyard_entry_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile ``{T}: Target opponent whose turn it is puts target [non<supertype>]
    <permanent-type(s)> card from your graveyard onto the battlefield under their control.
    It gains haste. Goad it. At the beginning of the next end step, exile it.``

    Accepts a single trailing parenthetical reminder text block. Strictly fails closed
    on non-permanent sources, missing ``whose turn it is``, altered graveyard ownership
    or controller, tapped entry, temporary haste duration, missing goad, altered
    departure/timing, optionality, non-permanent card types, subtypes, or trailing clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize_strip_reminder(text)
    if not normalized:
        return None
    match = _ACTIVATED_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


__all__ = [
    "active_opponent_graveyard_entry_body",
    "active_opponent_graveyard_entry_template",
    "parse_permanent_card_types_phrase",
]
