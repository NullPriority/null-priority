"""Neutral compiler templates for permanent/suspended-card counter add/remove choice.

Matches strictly (using printed text, zero card-name/ID dispatch):
- Spell form:
  "Choose a counter on target permanent or suspended card. Remove that counter
  from that permanent or card or put another of those counters on it."
- Activated body form (after cost colon):
  "Choose target permanent you control or suspended card you own. If that
  permanent or card has a time counter on it, you may remove a time counter from
  it or put another time counter on it."
"""

from __future__ import annotations

from ..rules.adjust_time_counter_choice import (
    ACTIVATED_TEMPLATE_ID,
    CORE_MECHANICS,
    SPELL_TEMPLATE_ID,
    TARGET_SCOPE_ANY,
    TARGET_SCOPE_OWN,
    adjust_time_counter_choice_effect,
    adjust_time_counter_choice_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_SPELL_PATTERN = re.compile(
    r"Choose a counter on target permanent or suspended card\. "
    r"Remove that counter from that permanent or card or put another of those counters on it\.?",
    re.IGNORECASE,
)

_ACTIVATED_BODY_PATTERN = re.compile(
    r"Choose target permanent you control or suspended card you own\. "
    r"If that permanent or card has a (?P<counter>time) counter on it, "
    r"you may remove a (?P=counter) counter from it or put another (?P=counter) counter on it\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def adjust_time_counter_choice_spell_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the exact mandatory any-counter permanent-or-suspended spell clause."""
    if type(text) is not str or source_is_permanent is True:
        return None
    normalized = _normalize(text)
    if not normalized or _SPELL_PATTERN.fullmatch(normalized) is None:
        return None
    return (
        SPELL_TEMPLATE_ID,
        (
            adjust_time_counter_choice_effect(
                target_scope=TARGET_SCOPE_ANY,
                counter_kind=None,
                optional=False,
            ),
        ),
        adjust_time_counter_choice_target_schema(TARGET_SCOPE_ANY),
        CORE_MECHANICS,
    )


def adjust_time_counter_choice_activated_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the exact optional time-counter controlled-permanent-or-owned-suspended body."""
    if type(text) is not str or source_is_permanent is False:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _ACTIVATED_BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    counter_kind = match.group("counter").casefold()
    return (
        ACTIVATED_TEMPLATE_ID,
        (
            adjust_time_counter_choice_effect(
                target_scope=TARGET_SCOPE_OWN,
                counter_kind=counter_kind,
                optional=True,
            ),
        ),
        adjust_time_counter_choice_target_schema(TARGET_SCOPE_OWN),
        CORE_MECHANICS,
    )


def adjust_time_counter_choice_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Dispatch spell or activated-body counter add/remove choice templates."""
    return adjust_time_counter_choice_spell_template(
        text, source_is_permanent=source_is_permanent
    ) or adjust_time_counter_choice_activated_template(
        text, source_is_permanent=source_is_permanent
    )


__all__ = [
    "adjust_time_counter_choice_activated_template",
    "adjust_time_counter_choice_spell_template",
    "adjust_time_counter_choice_template",
]
