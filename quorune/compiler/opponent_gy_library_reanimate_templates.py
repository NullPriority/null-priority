"""Neutral compiler template for end-step opponent-graveyard library reanimation."""

from __future__ import annotations

from typing import Any

from ..rules.opponent_gy_library_reanimate import (
    MECHANIC,
    SUPPORTED_PERMANENT_TYPES,
    TEMPLATE,
    canonical_types_any,
    opponent_gy_library_reanimate_effect,
    opponent_gy_library_reanimate_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_PATTERN = re.compile(
    r"choose target (?P<types>[A-Za-z ,]+) card in an opponent's graveyard "
    r"that was put there from their library this turn\. "
    r"put it onto the battlefield under your control\.?",
    re.IGNORECASE,
)

_FULL_PATTERN = re.compile(
    r"at the beginning of your end step, "
    r"choose target (?P<types>[A-Za-z ,]+) card in an opponent's graveyard "
    r"that was put there from their library this turn\. "
    r"put it onto the battlefield under your control\.?",
    re.IGNORECASE,
)

_TYPE_PAIR = re.compile(r"^(?P<a>[a-z]+) or (?P<b>[a-z]+)$", re.IGNORECASE)
_TYPE_LIST = re.compile(
    r"^(?P<head>(?:[a-z]+,\s+)+)or (?P<last>[a-z]+)$",
    re.IGNORECASE,
)

_CORE_MECHANICS = (
    "cr-115-targets",
    "cr-400-zones",
    "cr-608-resolving-spells-and-abilities",
    "fixed-target-reanimation",
    MECHANIC,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def parse_permanent_card_types_phrase(phrase: str) -> tuple[str, ...] | None:
    """Parse a closed permanent card-type list (e.g. ``'artifact or creature'``, ``'permanent'``).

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
        raw_types = (pair["a"].casefold(), pair["b"].casefold())
        try:
            return canonical_types_any(raw_types)
        except ValueError:
            return None
    listed = _TYPE_LIST.fullmatch(normalized)
    if listed is not None:
        head = [part.strip().casefold() for part in listed["head"].rstrip(", ").split(",")]
        raw_types = (*head, listed["last"].casefold())
        try:
            return canonical_types_any(raw_types)
        except ValueError:
            return None
    return None


def _build_compiled(types_any: tuple[str, ...]) -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (opponent_gy_library_reanimate_effect(controller="$controller", card="$target.0", tapped=False),),
        opponent_gy_library_reanimate_target_schema(
            types_any=types_any,
            owner_relation="opponent",
        ),
        _CORE_MECHANICS,
    )


def opponent_gy_library_reanimate_body(
    body: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the exact end-step trigger body for opponent-graveyard library reanimation.

    Strictly fails closed unless ``source_is_permanent is True`` and the body matches
    the closed permanent-card-type targeting and controller-entry grammar.
    """
    if type(body) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    types_any = parse_permanent_card_types_phrase(match["types"])
    if types_any is None:
        return None
    return _build_compiled(types_any)


def opponent_gy_library_reanimate_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'At the beginning of your end step, choose target <permanent type(s)> card
    in an opponent's graveyard that was put there from their library this turn.
    Put it onto the battlefield under your control.'

    Strictly fails closed on non-permanent sources, non-permanent card types,
    wrong graveyard owner, non-library origins, missing 'this turn', tapped entry,
    owner-control entry, optionality, or trailing clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    types_any = parse_permanent_card_types_phrase(match["types"])
    if types_any is None:
        return None
    return _build_compiled(types_any)


def opponent_gy_library_reanimate_trigger_template(
    binding: Any,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield ``step.begin`` end-step trigger whose body matches this template."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    active_zone = getattr(binding, "active_zone", None)
    variant = getattr(binding, "variant", None)
    if (event_value, active_zone) != ("step.begin", "battlefield"):
        return None
    if variant is not None and variant != "your end step":
        return None
    return opponent_gy_library_reanimate_body(body, source_is_permanent=True)


__all__ = [
    "opponent_gy_library_reanimate_body",
    "opponent_gy_library_reanimate_template",
    "opponent_gy_library_reanimate_trigger_template",
    "parse_permanent_card_types_phrase",
]
