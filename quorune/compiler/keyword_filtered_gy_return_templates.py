"""Neutral compiler template for keyword-filtered own-graveyard return to hand."""

from __future__ import annotations

from typing import Any

from ..replacement.immutable import FrozenMap
from ..rules.event_player_targets import is_source_combat_damage_player_binding
from ..rules.keyword_filtered_gy_return import (
    ACTIVE_ZONE,
    COMBAT_DAMAGE_EVENT,
    COMBAT_DAMAGE_VARIANT,
    CORE_MECHANICS,
    KeywordFilteredGraveyardReturnSpec,
    SUPPORTED_CARD_TYPE_PHRASES,
    SUPPORTED_GRAVEYARD_KEYWORDS,
    TEMPLATE,
    keyword_filtered_gy_return_effect,
    keyword_filtered_gy_return_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_PATTERN = re.compile(
    r"return target (?P<type_phrase>[a-z]+(?: [a-z]+)* )?card "
    r"with (?P<keyword>[a-z]+(?: [a-z]+)?) "
    r"from your graveyard to your hand\.?",
    re.IGNORECASE,
)

_FULL_TRIGGER_PATTERN = re.compile(
    r"whenever this creature deals combat damage to a player, "
    r"(?P<body>return target (?:[a-z]+(?: [a-z]+)* )?card "
    r"with [a-z]+(?: [a-z]+)? "
    r"from your graveyard to your hand\.?)",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def parse_keyword_filtered_gy_return_body(
    body: str,
) -> KeywordFilteredGraveyardReturnSpec | None:
    """Parse ``return target [<type>] card with <keyword> from your graveyard to your hand``.

    Fails closed (returns ``None``) on optionality ('you may', 'up to one'),
    opponent graveyards, non-hand destinations, compound keyword lists,
    mana-value/numeric clauses, extra trailing clauses, or unsupported types
    or keywords.
    """
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    raw_type = (match.group("type_phrase") or "").strip().casefold()
    type_pair = SUPPORTED_CARD_TYPE_PHRASES.get(raw_type)
    if type_pair is None:
        return None
    keyword = match.group("keyword").strip().casefold()
    if keyword not in SUPPORTED_GRAVEYARD_KEYWORDS:
        return None
    types_any, types_none = type_pair
    try:
        return KeywordFilteredGraveyardReturnSpec(
            keyword=keyword,
            types_any=types_any,
            types_none=types_none,
        )
    except ValueError:
        return None


def _compiled_from_spec(spec: KeywordFilteredGraveyardReturnSpec) -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (keyword_filtered_gy_return_effect(),),
        keyword_filtered_gy_return_target_schema(spec),
        CORE_MECHANICS,
    )


def keyword_filtered_gy_return_effect_template(
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile the standalone effect body into a closed template tuple."""
    spec = parse_keyword_filtered_gy_return_body(body)
    if spec is None:
        return None
    return _compiled_from_spec(spec)


def keyword_filtered_gy_return_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile ``Whenever this creature deals combat damage to a player,
    return target [<type>] card with <keyword> from your graveyard to your hand.``

    Strictly fails closed on non-combat damage, opponent-only clauses,
    non-permanent sources (when ``source_is_permanent is False``),
    optional wording, opponent graveyards, or trailing clauses.
    """
    if source_is_permanent is False or type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_TRIGGER_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    spec = parse_keyword_filtered_gy_return_body(match.group("body"))
    if spec is None:
        return None
    return _compiled_from_spec(spec)


def keyword_filtered_gy_return_result(
    binding: Any,
    body: str,
) -> CompiledEffectTemplate | None:
    """Adapter matching ``source_combat_trigger_results.py``'s return contract."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    if (
        (event_value, getattr(binding, "variant", None), getattr(binding, "active_zone", None))
        != (COMBAT_DAMAGE_EVENT, COMBAT_DAMAGE_VARIANT, ACTIVE_ZONE)
        or getattr(binding, "body", None) != body
    ):
        return None
    condition = getattr(binding, "event_condition", None)
    if condition is None or not is_source_combat_damage_player_binding(
        event_value,
        condition if isinstance(condition, FrozenMap) else FrozenMap(condition),
    ):
        return None
    return keyword_filtered_gy_return_effect_template(body)


__all__ = [
    "keyword_filtered_gy_return_effect_template",
    "keyword_filtered_gy_return_result",
    "keyword_filtered_gy_return_template",
    "parse_keyword_filtered_gy_return_body",
]
