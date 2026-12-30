"""Neutral compiler template for opponent-turn hand spell suspend replacements.

Matches strictly on printed text (zero card-name, set, or Oracle ID dispatch):
``Whenever you cast an instant or sorcery spell from your hand during an
opponent's turn, exile that card with <N> time counters on it instead of putting
it into your graveyard as it resolves. Then if the exiled card doesn't have
suspend, it gains suspend.``
"""

from __future__ import annotations

from ..rules.opponent_turn_spell_suspend import (
    CORE_MECHANICS,
    TEMPLATE,
    opponent_turn_spell_suspend_effect,
)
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
_ABILITY_WORD_PREFIX = re.compile(r"^[A-Za-z0-9 .,!'’\-]+\s+\u2014\s+")

_PATTERN = re.compile(
    rf"Whenever you cast an instant or sorcery spell from your hand during an "
    rf"opponent's turn, exile that card with (?P<count>{_COUNT_CHOICES}) time counters? "
    rf"on it instead of putting it into your graveyard as it resolves\. "
    rf"Then if the exiled card doesn't have suspend, it gains suspend\.?",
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


def opponent_turn_spell_suspend_template(text: str) -> CompiledEffectTemplate | None:
    """Compile one printed opponent-turn hand spell suspend replacement line."""
    if type(text) is not str:
        return None
    normalized = _normalize_printed(text)
    if not normalized:
        return None
    match = _PATTERN.fullmatch(normalized)
    if match is None:
        return None
    count = _parse_positive_int(match.group("count"))
    if count is None:
        return None
    return (
        TEMPLATE,
        (opponent_turn_spell_suspend_effect(time_counters=count),),
        None,
        CORE_MECHANICS,
    )


def _strict_opponent_turn_hand_subject(subject: object) -> bool:
    if subject is None:
        return False
    return (
        getattr(getattr(subject, "controller", None), "value", None) == "source_controller"
        and getattr(getattr(subject, "quality", None), "value", None) == "instant_or_sorcery"
        and getattr(getattr(subject, "origin", None), "value", None) == "hand"
        and getattr(getattr(subject, "turn_relation", None), "value", None) == "opponent"
        and getattr(subject, "characteristic_query", None) is None
        and getattr(subject, "source_spell", False) is False
        and getattr(subject, "mana_value_minimum", None) is None
        and getattr(subject, "caster_spell_number", None) is None
        and getattr(subject, "caster_spell_number_minimum", None) is None
        and getattr(subject, "requires_kicked", False) is False
        and getattr(subject, "requires_x_cost", False) is False
        and getattr(subject, "requires_adventure", False) is False
        and getattr(subject, "requires_main_phase", False) is False
        and getattr(subject, "not_owned_by_controller", False) is False
        and getattr(subject, "targets_creature", False) is False
        and getattr(subject, "targets_controlled_creature", False) is False
        and getattr(subject, "qualified_spell_number", None) is None
        and getattr(subject, "mana_value_limit", None) is None
        and getattr(subject, "requires_no_mana_spent", False) is False
        and not (getattr(subject, "mana_value_choices", ()) or ())
        and getattr(subject, "x_cost_spell_number", None) is None
    )


def opponent_turn_spell_suspend_trigger_template(
    binding: object,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Match a trigger binding and its body against the opponent-turn spell-suspend form."""
    event = getattr(getattr(binding, "event", None), "value", None)
    active_zone = getattr(binding, "active_zone", None)
    if event != "spell.cast" or active_zone != "battlefield" or not isinstance(body, str):
        return None
    raw_text = getattr(binding, "raw_text", None)
    if isinstance(raw_text, str):
        full_text = _normalize_printed(raw_text)
    elif _strict_opponent_turn_hand_subject(getattr(binding, "spell_subject", None)):
        full_text = _normalize_printed(
            f"Whenever you cast an instant or sorcery spell from your hand during an opponent's turn, {body}"
        )
    else:
        return None
    tpl = opponent_turn_spell_suspend_template(full_text)
    if tpl is None:
        return None
    return tpl, False


__all__ = [
    "opponent_turn_spell_suspend_template",
    "opponent_turn_spell_suspend_trigger_template",
]
