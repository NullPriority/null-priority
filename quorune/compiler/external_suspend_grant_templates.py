"""Neutral compiler templates for triggered external Suspend grants.

Matches strictly on printed text (zero card-name, set, or Oracle ID dispatch):
- ``When you cast this spell from anywhere other than exile, exile it with <N>
  time counters on it. It gains suspend. Then investigate.``
- ``When this creature dies, you may exile it and put <N> time counters on it.
  If you do, exile up to one target creature and put <N> time counters on it.
  Each card exiled this way that doesn't have suspend gains suspend.``
- ``Whenever <self> deals combat damage to a player, you may exile a card from
  your hand with a number of time counters on it equal to its mana value. If it
  doesn't have suspend, it gains suspend.``

Optional ability-word prefixes (``<words> — ``) and parenthetical reminder text
are stripped before matching.
"""

from __future__ import annotations

from ..rules.external_suspend_grant import (
    CORE_MECHANICS_COMMON,
    TEMPLATE_COMBAT_HAND_MV,
    TEMPLATE_DIES_SELF_AND_TARGET,
    TEMPLATE_SELF_CAST,
    VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV,
    VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET,
    VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE,
    external_suspend_grant_effect,
    up_to_one_creature_target_schema,
    variant_metadata,
)
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .oracle_source_text import without_parenthetical_reminder


_WORD_NUMBERS = {
    "a": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}

_COUNT_CHOICES = r"a|one|two|three|four|five|six|seven|eight|nine|ten|\d+"
_COUNT = rf"(?P<count>{_COUNT_CHOICES})"

_ABILITY_WORD_PREFIX = re.compile(r"^[A-Za-z0-9 .,!'’\-]+\s+\u2014\s+")

_SELF_CAST_RE = re.compile(
    rf"When you cast this spell from anywhere other than exile, "
    rf"exile it with {_COUNT} time counters? on it\. "
    rf"It gains suspend\. Then investigate\.?",
    re.IGNORECASE,
)

_DIES_SELF_AND_TARGET_RE = re.compile(
    rf"When this creature dies, you may exile it and put (?P<c1>{_COUNT_CHOICES}) time counters? on it\. "
    rf"If you do, exile up to one target creature and put (?P<c2>{_COUNT_CHOICES}) time counters? on it\. "
    rf"Each card exiled this way that doesn't have suspend gains suspend\.?",
    re.IGNORECASE,
)

_COMBAT_HAND_MV_RE = re.compile(
    r"Whenever (?P<source>.+?) deals combat damage to a player, "
    r"you may exile a card from your hand with a number of time counters on it "
    r"equal to its mana value\. If it doesn't have suspend, it gains suspend\.?",
    re.IGNORECASE,
)


def _normalize_printed(text: str) -> str:
    cleaned = without_parenthetical_reminder(text).replace("\u2019", "'")
    collapsed = " ".join(cleaned.strip().split())
    return _ABILITY_WORD_PREFIX.sub("", collapsed)


def _parse_positive_int(token: str) -> int | None:
    lowered = token.casefold()
    value = _WORD_NUMBERS.get(lowered)
    if value is None:
        value = int(lowered)
    return value if value > 0 else None


def external_suspend_grant_template(
    text: str,
    *,
    card_name: str | None = None,
) -> CompiledEffectTemplate | None:
    """Compile one printed triggered external-suspend-grant line."""
    if type(text) is not str:
        return None
    normalized = _normalize_printed(text)
    if not normalized:
        return None

    m_cast = _SELF_CAST_RE.fullmatch(normalized)
    if m_cast is not None:
        count = _parse_positive_int(m_cast.group("count"))
        if count is None:
            return None
        return (
            TEMPLATE_SELF_CAST,
            (
                external_suspend_grant_effect(
                    VARIANT_SELF_CAST_NOT_EXILE_INVESTIGATE,
                    time_counters=count,
                ),
            ),
            None,
            (*CORE_MECHANICS_COMMON, "cr-701-16-investigate"),
        )

    m_dies = _DIES_SELF_AND_TARGET_RE.fullmatch(normalized)
    if m_dies is not None:
        c1 = _parse_positive_int(m_dies.group("c1"))
        c2 = _parse_positive_int(m_dies.group("c2"))
        if c1 is None or c2 is None or c1 != c2:
            return None
        return (
            TEMPLATE_DIES_SELF_AND_TARGET,
            (
                external_suspend_grant_effect(
                    VARIANT_DIES_MAY_EXILE_SELF_AND_TARGET,
                    time_counters=c1,
                ),
            ),
            up_to_one_creature_target_schema(),
            (*CORE_MECHANICS_COMMON, "cr-115-targets"),
        )

    m_combat = _COMBAT_HAND_MV_RE.fullmatch(normalized)
    if m_combat is not None:
        source_text = m_combat.group("source").strip()
        lowered_src = source_text.casefold()
        if lowered_src not in {"this creature", "this permanent"}:
            if not card_name or not SourceReferenceSpec(card_name).matches(source_text):
                return None
        return (
            TEMPLATE_COMBAT_HAND_MV,
            (
                external_suspend_grant_effect(
                    VARIANT_COMBAT_DAMAGE_MAY_EXILE_HAND_MV,
                ),
            ),
            None,
            CORE_MECHANICS_COMMON,
        )

    return None


def external_suspend_grant_trigger_template(
    binding: object,
    body: str,
    *,
    card_name: str | None = None,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Match a trigger binding and its body against the neutral external-suspend-grant forms."""
    event = getattr(getattr(binding, "event", None), "value", None)
    active_zone = getattr(binding, "active_zone", None)
    if not isinstance(body, str) or not event or not active_zone:
        return None
    full_text = _normalize_printed(getattr(binding, "raw_text", None) or body)
    tpl = external_suspend_grant_template(full_text, card_name=card_name)
    if tpl is None:
        return None
    variant = tpl[1][0]["variant"]
    expected_event, expected_zone, _, _ = variant_metadata(variant)
    if event != expected_event or active_zone != expected_zone:
        return None
    return tpl, True


__all__ = [
    "external_suspend_grant_template",
    "external_suspend_grant_trigger_template",
]
