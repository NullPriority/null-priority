"""Neutral compiler template for combat land animation based on source power."""

from __future__ import annotations

from typing import Any

from ..creature_subtypes import canonical_creature_subtype
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORDS
from ..replacement.immutable import FrozenMap
from ..rules.animate_land_source_power import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EVENT,
    TEMPLATE,
    animate_land_source_power_effect,
    animate_land_source_power_target_schema,
    combat_begin_condition,
)
from ..rules.source_references import (
    matches_source_power_reference,
    source_self_permanent_type,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_PATTERN = re.compile(
    r"up to one target land you control becomes an? X/X (?P<subtypes>[A-Za-z][A-Za-z -]*?) creature"
    r"(?: with (?P<keywords>[A-Za-z][A-Za-z ,]*?))? until end of turn, "
    r"where X is (?P<source>.+?)'s power\. It's still a land\.",
    re.IGNORECASE,
)

_FULL_PATTERN = re.compile(
    r"at the beginning of combat on your turn, "
    r"(?P<body>up to one target land you control becomes an? X/X [A-Za-z][A-Za-z -]*? creature"
    r"(?: with [A-Za-z][A-Za-z ,]*?)? until end of turn, "
    r"where X is .+?'s power\. It's still a land\.)",
    re.IGNORECASE,
)

_KEYWORDS_BY_FOLD = {kw.casefold(): kw for kw in FIXED_CHARACTERISTIC_KEYWORDS}


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _parse_subtypes(raw: str) -> tuple[str, ...] | None:
    parts = raw.strip().split()
    if not (1 <= len(parts) <= 3):
        return None
    subtypes: list[str] = []
    for part in parts:
        canonical = canonical_creature_subtype(part)
        if canonical is None:
            return None
        titled = canonical.title()
        if titled in subtypes:
            return None
        subtypes.append(titled)
    return tuple(subtypes)


def _parse_keywords(raw: str | None) -> tuple[str, ...] | None:
    if raw is None:
        return ()
    text = raw.strip()
    if not text:
        return None
    # Strictly accept English lists of 1, 2, or 3 distinct canonical keywords:
    # "K1", "K1 and K2", or "K1, K2, and K3".
    if ", and " in text:
        head, tail = text.rsplit(", and ", 1)
        items = [part.strip() for part in head.split(",")] + [tail.strip()]
        if len(items) != 3 or any(not item for item in items):
            return None
    elif " and " in text:
        if "," in text:
            return None
        parts = text.split(" and ")
        if len(parts) != 2:
            return None
        items = [part.strip() for part in parts]
    else:
        if "," in text:
            return None
        items = [text]
    if not (1 <= len(items) <= 3):
        return None
    resolved: list[str] = []
    for item in items:
        canonical = _KEYWORDS_BY_FOLD.get(item.casefold())
        if canonical is None or canonical in resolved:
            return None
        resolved.append(canonical)
    return tuple(resolved)


def _source_matches(source_ref: str, card_name: str | None) -> bool:
    candidate = source_ref.strip()
    if not candidate:
        return False
    if card_name is not None:
        return matches_source_power_reference(candidate, card_name)
    return source_self_permanent_type(candidate) is not None


def animate_land_source_power_body(
    body: str,
    *,
    card_name: str | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body iff it matches the exact retaining X/X land animation clause."""
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    subtypes = _parse_subtypes(match.group("subtypes"))
    if subtypes is None:
        return None
    keywords = _parse_keywords(match.group("keywords"))
    if keywords is None:
        return None
    if not _source_matches(match.group("source"), card_name):
        return None
    effect = animate_land_source_power_effect(
        creature_subtypes=subtypes,
        keywords=keywords,
        up_to=1,
        retain_creature_subtypes=False,
    )
    target_schema = animate_land_source_power_target_schema(up_to=1)
    return (TEMPLATE, (effect,), target_schema, CORE_MECHANICS)


def animate_land_source_power_template(
    text: str,
    *,
    card_name: str | None = None,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'At the beginning of combat on your turn, up to one target land you control
    becomes an X/X <Subtypes> creature [with <keywords>] until end of turn,
    where X is <self>'s power. It's still a land.'

    Strictly validates subtypes, keywords, source self-reference, and fails closed
    on non-permanent sources (when ``source_is_permanent`` is False) or nearby wording.
    """
    if type(text) is not str:
        return None
    if source_is_permanent is False:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return animate_land_source_power_body(match.group("body"), card_name=card_name)


def animate_land_source_power_trigger_template(
    binding: Any,
    body: str,
    *,
    card_name: str | None = None,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``bound_trigger_result_templates.py``'s ``(compiled, requires_fragment)`` contract."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    if (
        (event_value, getattr(binding, "active_zone", None)) != (EVENT, ACTIVE_ZONE)
        or getattr(binding, "body", None) != body
    ):
        return None
    condition = getattr(binding, "event_condition", None)
    if FrozenMap(condition or {}) != FrozenMap(combat_begin_condition()):
        return None
    compiled = animate_land_source_power_body(body, card_name=card_name)
    if compiled is None:
        return None
    return compiled, True


__all__ = [
    "animate_land_source_power_body",
    "animate_land_source_power_template",
    "animate_land_source_power_trigger_template",
]
