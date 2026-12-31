from __future__ import annotations

from . import regex_working_set as re
from typing import Any, Mapping
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
from .descriptor_template_common import descriptor_envelope


def opponent_keyword_prohibition_handler(text: str) -> tuple[str, Mapping[str, Any], tuple[str, ...]] | None:
    match = re.fullmatch(r"Creatures your opponents control lose (?P<keyword>[a-z ]+) and can't have or gain (?P=keyword)\.?",
        text.strip(), re.IGNORECASE)
    if match is None:
        return None
    keyword = match['keyword'].casefold()
    capabilities = FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES.get(keyword.title())
    if capabilities is None:
        return None
    return ('opponent-keyword-prohibition-v1',
        descriptor_envelope(
            'continuous.ability.opponent-keyword-prohibition.v1',
            'characteristics.evaluate',
            keyword=keyword,
        ),
        ('continuous.ability.opponent_keyword_prohibition', *capabilities))
