"""Neutral compiler template for tap-permanents instant-timing permissions.

Matches closed wordings of the form:
    You may cast this spell as though it had flash by tapping <count> untapped
    [color] [subtype] <permanent-type(s)> you control [with <keywords>]
    [in addition to paying its other costs].

Generalizes over fixed positive counts, permanent types, optional creature
subtypes, optional single/multiple colors, and optional keywords. Never grants
the real Flash keyword; emits a face-bound ``cast.permission`` descriptor that
must be paid through the runtime tap-flash owner.
"""

from __future__ import annotations

from typing import Any

from ..cast_timing import CAST_PERMISSION_ACTIVE_ZONE, CAST_PERMISSION_EVENT
from ..creature_subtypes import canonical_creature_subtype
from ..rules.tap_creatures_flash_cost import (
    SUPPORTED_KEYWORDS,
    SUPPORTED_PERMANENT_TYPES,
    TAP_FLASH_FULL_DEPENDENCIES,
    TAP_FLASH_HANDLER,
    TAP_FLASH_OPTION_FIELD,
    TAP_FLASH_TEMPLATE,
    TapPermanentsFlashError,
    TapPermanentsFlashPermissionHandler,
    TapPermanentsFlashSpec,
)
from . import regex_working_set as re
from .descriptor_template_common import descriptor_envelope
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .static_runtime_nodes import runtime_handler_node


_COLOR_WORDS: dict[str, str] = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}

_SINGULAR_TYPE_MAP: dict[str, tuple[str, ...]] = {
    "artifact": ("artifact",),
    "battle": ("battle",),
    "creature": ("creature",),
    "enchantment": ("enchantment",),
    "land": ("land",),
    "planeswalker": ("planeswalker",),
    "permanent": tuple(sorted(SUPPORTED_PERMANENT_TYPES)),
}

_PLURAL_TYPE_MAP: dict[str, tuple[str, ...]] = {
    "artifacts": ("artifact",),
    "battles": ("battle",),
    "creatures": ("creature",),
    "enchantments": ("enchantment",),
    "lands": ("land",),
    "planeswalkers": ("planeswalker",),
    "permanents": tuple(sorted(SUPPORTED_PERMANENT_TYPES)),
}

_ALL_TYPE_NOUNS = sorted({*_SINGULAR_TYPE_MAP, *_PLURAL_TYPE_MAP}, key=len, reverse=True)
_TYPE_NOUN_PATTERN = "|".join(_ALL_TYPE_NOUNS)
_KEYWORD_PATTERN = "|".join(sorted(SUPPORTED_KEYWORDS, key=len, reverse=True))
_COLOR_PATTERN = "|".join(sorted(_COLOR_WORDS))

_TAP_FLASH_RE = re.compile(
    rf"You may cast this spell as though it had flash by tapping "
    rf"(?P<count>an|a|{FIXED_COUNT_PATTERN}) untapped "
    rf"(?:(?P<color>{_COLOR_PATTERN})\s+)?"
    rf"(?:(?P<subtype>[A-Za-z][A-Za-z'-]*)\s+)?"
    rf"(?P<types>(?:{_TYPE_NOUN_PATTERN})(?:\s+or\s+(?:{_TYPE_NOUN_PATTERN}))?) "
    rf"you control"
    rf"(?: with (?P<keywords>(?:{_KEYWORD_PATTERN})(?: and (?:{_KEYWORD_PATTERN}))*))?"
    rf"(?: in addition to paying its other costs)?",
    re.IGNORECASE,
)


def _strip_reminder_and_period(material_line: str) -> str:
    text = " ".join(material_line.strip().replace("\u2019", "'").split())
    text = re.sub(r"\s+\([^()]*\)\.?$", "", text)
    return text.rstrip(".")


def _parse_count(raw_count: str) -> int | None:
    lowered = raw_count.casefold()
    if lowered in {"a", "an"}:
        return 1
    try:
        value = fixed_number(lowered)
    except (KeyError, ValueError):
        return None
    if type(value) is not int or value < 1:
        return None
    return value


def _parse_types(raw_types: str, *, count: int) -> tuple[str, ...] | None:
    parts = [part.strip().casefold() for part in re.split(r"\s+or\s+", raw_types, flags=re.I)]
    if not parts:
        return None
    collected: set[str] = set()
    for part in parts:
        if count == 1:
            mapped = _SINGULAR_TYPE_MAP.get(part)
        else:
            mapped = _PLURAL_TYPE_MAP.get(part)
        if mapped is None:
            return None
        collected.update(mapped)
    return tuple(sorted(collected))


def _parse_keywords(raw_keywords: str | None) -> tuple[str, ...] | None:
    if not raw_keywords:
        return ()
    parts = [part.strip().casefold() for part in re.split(r"\s+and\s+", raw_keywords, flags=re.I)]
    if not parts or any(part not in SUPPORTED_KEYWORDS for part in parts):
        return None
    if len(set(parts)) != len(parts):
        return None
    return tuple(sorted(parts))


def parse_tap_permanents_flash_spec(material_line: str) -> TapPermanentsFlashSpec | None:
    """Parse one closed tap-permanents instant-timing clause, or return None.

    Fails closed on:
    - variable, zero, or negative counts (e.g. X, any number of, zero)
    - missing ``untapped`` requirement or ``tapped`` wording
    - singular/plural noun mismatch
    - non-controller subjects (e.g. an opponent controls)
    - unknown creature subtypes, colors, or keywords
    - unsupported qualifiers or trailing extra riders
    """
    if type(material_line) is not str:
        return None
    text = _strip_reminder_and_period(material_line)
    if not text:
        return None
    match = _TAP_FLASH_RE.fullmatch(text)
    if match is None:
        return None
    count = _parse_count(match.group("count"))
    if count is None:
        return None
    permanent_types = _parse_types(match.group("types"), count=count)
    if permanent_types is None:
        return None
    keywords_all = _parse_keywords(match.group("keywords"))
    if keywords_all is None:
        return None

    colors_all: tuple[str, ...] = ()
    raw_color = match.group("color")
    if raw_color is not None:
        code = _COLOR_WORDS.get(raw_color.casefold())
        if code is None:
            return None
        colors_all = (code,)

    subtypes_all: tuple[str, ...] = ()
    raw_subtype = match.group("subtype")
    if raw_subtype is not None:
        # Handle words like "color" or "untapped" that are never valid subtypes
        # and ensure subtype qualifiers apply exclusively to creatures.
        if permanent_types != ("creature",):
            return None
        canonical = canonical_creature_subtype(raw_subtype)
        if canonical is None:
            return None
        subtypes_all = (canonical,)

    try:
        return TapPermanentsFlashSpec(
            count=count,
            permanent_types=permanent_types,
            subtypes_all=subtypes_all,
            colors_all=colors_all,
            keywords_all=keywords_all,
        )
    except (TapPermanentsFlashError, TypeError, ValueError):
        return None


def tap_permanents_flash_descriptor(material_line: str) -> dict[str, Any] | None:
    """Build and validate a closed ``cast.permission`` descriptor for the line."""
    spec = parse_tap_permanents_flash_spec(material_line)
    if spec is None:
        return None
    descriptor = descriptor_envelope(
        TAP_FLASH_HANDLER,
        CAST_PERMISSION_EVENT,
        tap_cost=spec.to_dict(),
    )
    try:
        TapPermanentsFlashPermissionHandler().validate(descriptor)
    except (TapPermanentsFlashError, TypeError, ValueError):
        return None
    return descriptor


def tap_permanents_flash_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: Any,
    capability_registry: Any,
    capability_profile: str,
    residuals: list[Any],
) -> Any | None:
    """Lower one closed tap-permanents instant-timing clause to an ``OracleNode``."""
    descriptor = tap_permanents_flash_descriptor(material_line)
    if descriptor is None:
        return None
    return runtime_handler_node(
        node_id=node_id,
        line=line,
        span=span,
        compiled=(TAP_FLASH_TEMPLATE, descriptor, TAP_FLASH_FULL_DEPENDENCIES),
        kind="static_ability",
        event=CAST_PERMISSION_EVENT,
        active_zone=CAST_PERMISSION_ACTIVE_ZONE,
        runtime_coverage=(TAP_FLASH_OPTION_FIELD,),
        dependency_reason=(
            "Instant timing requires its exact face-bound tap-permanents cost payment."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )


__all__ = [
    "parse_tap_permanents_flash_spec",
    "tap_permanents_flash_descriptor",
    "tap_permanents_flash_node",
]
