"""Neutral compiler templates for upkeep verse-counter sacrifice enchantments."""

from __future__ import annotations

from ..rules.verse_counter_upkeep_enchantment import (
    ACTIVE_ZONE,
    EVENT,
    MODE_DESTROY_ARTIFACTS_OR_ENCHANTMENTS,
    MODE_DESTROY_LANDS,
    MODE_DESTROY_NONBLACK_NO_REGEN,
    MODE_LOOK_HAND_DISCARD_UP_TO,
    MODE_MECHANICS,
    MODE_PREVENT_DIVIDED_DAMAGE,
    MODE_TEMPLATES,
    UPKEEP_MECHANIC,
    UPKEEP_TEMPLATE,
    verse_counter_sacrifice_effect,
    verse_counter_upkeep_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_UPKEEP_BODY_TAIL = (
    r"you may put a verse counter on (?:this enchantment|this permanent|~)\.?"
)
_UPKEEP_BODY_PATTERN = re.compile(_UPKEEP_BODY_TAIL, re.IGNORECASE)
_UPKEEP_FULL_PATTERN = re.compile(
    rf"At the beginning of your upkeep, {_UPKEEP_BODY_TAIL}",
    re.IGNORECASE,
)

_MODE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        MODE_PREVENT_DIVIDED_DAMAGE,
        re.compile(
            r"Sacrifice (?:this enchantment|this permanent|~): "
            r"Prevent the next X damage that would be dealt this turn to any number of targets, "
            r"divided as you choose, where X is the number of verse counters on "
            r"(?:this enchantment|this permanent|~)\.?",
            re.IGNORECASE,
        ),
    ),
    (
        MODE_DESTROY_NONBLACK_NO_REGEN,
        re.compile(
            r"\{1\}\{B\}, Sacrifice (?:this enchantment|this permanent|~): "
            r"Destroy up to X target nonblack creatures, where X is the number of verse counters on "
            r"(?:this enchantment|this permanent|~)\. They can't be regenerated\.?",
            re.IGNORECASE,
        ),
    ),
    (
        MODE_LOOK_HAND_DISCARD_UP_TO,
        re.compile(
            r"\{B\}, Sacrifice (?:this enchantment|this permanent|~): "
            r"Look at target opponent's hand and choose up to X cards from it, "
            r"where X is the number of verse counters on "
            r"(?:this enchantment|this permanent|~)\. That player discards those cards\.?",
            re.IGNORECASE,
        ),
    ),
    (
        MODE_DESTROY_ARTIFACTS_OR_ENCHANTMENTS,
        re.compile(
            r"\{W\}, Sacrifice (?:this enchantment|this permanent|~): "
            r"Destroy up to X target artifacts and/or enchantments, "
            r"where X is the number of verse counters on "
            r"(?:this enchantment|this permanent|~)\.?",
            re.IGNORECASE,
        ),
    ),
    (
        MODE_DESTROY_LANDS,
        re.compile(
            r"\{R\}, Sacrifice (?:this enchantment|this permanent|~): "
            r"Destroy up to X target lands, "
            r"where X is the number of verse counters on "
            r"(?:this enchantment|this permanent|~)\.?",
            re.IGNORECASE,
        ),
    ),
)

_UPKEEP_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    "cr-122-counters",
    UPKEEP_MECHANIC,
)

_ACTIVATED_MECHANICS: dict[str, tuple[str, ...]] = {
    MODE_PREVENT_DIVIDED_DAMAGE: (
        "cr-615-prevention-effects",
        MODE_MECHANICS[MODE_PREVENT_DIVIDED_DAMAGE],
    ),
    MODE_DESTROY_NONBLACK_NO_REGEN: (
        "destroy",
        "destroy-fixed-set",
        "regeneration-prohibition",
        MODE_MECHANICS[MODE_DESTROY_NONBLACK_NO_REGEN],
    ),
    MODE_LOOK_HAND_DISCARD_UP_TO: (
        MODE_MECHANICS[MODE_LOOK_HAND_DISCARD_UP_TO],
    ),
    MODE_DESTROY_ARTIFACTS_OR_ENCHANTMENTS: (
        "destroy",
        "destroy-fixed-set",
        MODE_MECHANICS[MODE_DESTROY_ARTIFACTS_OR_ENCHANTMENTS],
    ),
    MODE_DESTROY_LANDS: (
        "destroy",
        "destroy-fixed-set",
        MODE_MECHANICS[MODE_DESTROY_LANDS],
    ),
}


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def verse_counter_upkeep_body_template(
    body: str,
    *,
    source_is_enchantment: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body after an ``At the beginning of your upkeep,`` prefix."""
    if type(body) is not str or source_is_enchantment is not True:
        return None
    normalized = _normalize(body)
    if not normalized or _UPKEEP_BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return (
        UPKEEP_TEMPLATE,
        (verse_counter_upkeep_effect(),),
        None,
        _UPKEEP_MECHANICS,
    )


def verse_counter_upkeep_template(
    text: str,
    *,
    source_is_enchantment: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the full optional upkeep verse-counter trigger line."""
    if type(text) is not str or source_is_enchantment is not True:
        return None
    normalized = _normalize(text)
    if not normalized or _UPKEEP_FULL_PATTERN.fullmatch(normalized) is None:
        return None
    return (
        UPKEEP_TEMPLATE,
        (verse_counter_upkeep_effect(),),
        None,
        _UPKEEP_MECHANICS,
    )


def verse_counter_upkeep_trigger_template(
    binding,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield controller-upkeep trigger binding matching this template."""
    if (
        binding is None
        or getattr(getattr(binding, "event", None), "value", None) != EVENT
        or getattr(binding, "active_zone", None) != ACTIVE_ZONE
        or getattr(binding, "variant", None) != "controller_upkeep"
        or body != getattr(binding, "body", None)
    ):
        return None
    return verse_counter_upkeep_body_template(body, source_is_enchantment=True)


_MODE_BODY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        MODE_PREVENT_DIVIDED_DAMAGE,
        re.compile(
            r"Prevent the next X damage that would be dealt this turn to any number of targets, "
            r"divided as you choose, where X is the number of verse counters on "
            r"(?:this enchantment|this permanent|~)\.?",
            re.IGNORECASE,
        ),
    ),
    (
        MODE_DESTROY_NONBLACK_NO_REGEN,
        re.compile(
            r"Destroy up to X target nonblack creatures, where X is the number of verse counters on "
            r"(?:this enchantment|this permanent|~)\. They can't be regenerated\.?",
            re.IGNORECASE,
        ),
    ),
    (
        MODE_LOOK_HAND_DISCARD_UP_TO,
        re.compile(
            r"Look at target opponent's hand and choose up to X cards from it, "
            r"where X is the number of verse counters on "
            r"(?:this enchantment|this permanent|~)\. That player discards those cards\.?",
            re.IGNORECASE,
        ),
    ),
    (
        MODE_DESTROY_ARTIFACTS_OR_ENCHANTMENTS,
        re.compile(
            r"Destroy up to X target artifacts and/or enchantments, "
            r"where X is the number of verse counters on "
            r"(?:this enchantment|this permanent|~)\.?",
            re.IGNORECASE,
        ),
    ),
    (
        MODE_DESTROY_LANDS,
        re.compile(
            r"Destroy up to X target lands, "
            r"where X is the number of verse counters on "
            r"(?:this enchantment|this permanent|~)\.?",
            re.IGNORECASE,
        ),
    ),
)

_MODE_TARGET_SCHEMAS: dict[str, dict | None] = {
    MODE_PREVENT_DIVIDED_DAMAGE: None,
    MODE_DESTROY_NONBLACK_NO_REGEN: {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "colors_none": ["B"],
        "count_parameter": {"schema_version": 1, "parameter": "x", "selection": "up_to"},
    },
    MODE_LOOK_HAND_DISCARD_UP_TO: {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": "opponent",
        "count": 1,
    },
    MODE_DESTROY_ARTIFACTS_OR_ENCHANTMENTS: {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["artifact", "enchantment"],
        "count_parameter": {"schema_version": 1, "parameter": "x", "selection": "up_to"},
    },
    MODE_DESTROY_LANDS: {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["land"],
        "count_parameter": {"schema_version": 1, "parameter": "x", "selection": "up_to"},
    },
}


def verse_counter_sacrifice_activated_template(
    text: str,
    *,
    source_is_enchantment: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile one activated verse-counter sacrifice line or effect body."""
    if type(text) is not str or source_is_enchantment is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    for mode, pattern in _MODE_PATTERNS:
        if pattern.fullmatch(normalized) is not None:
            return (
                MODE_TEMPLATES[mode],
                (verse_counter_sacrifice_effect(mode),),
                _MODE_TARGET_SCHEMAS[mode],
                _ACTIVATED_MECHANICS[mode],
            )
    if ":" not in normalized:
        for mode, pattern in _MODE_BODY_PATTERNS:
            if pattern.fullmatch(normalized) is not None:
                return (
                    MODE_TEMPLATES[mode],
                    (verse_counter_sacrifice_effect(mode),),
                    _MODE_TARGET_SCHEMAS[mode],
                    _ACTIVATED_MECHANICS[mode],
                )
    return None


def verse_counter_upkeep_enchantment_template(
    text: str,
    *,
    source_is_enchantment: bool | None = None,
) -> tuple[CompiledEffectTemplate, CompiledEffectTemplate] | None:
    """Compile both lines of a verse-counter upkeep sacrifice enchantment."""
    if type(text) is not str or source_is_enchantment is not True:
        return None
    lines = [_normalize(line) for line in text.splitlines() if line.strip()]
    if len(lines) != 2:
        return None
    upkeep = verse_counter_upkeep_template(lines[0], source_is_enchantment=True)
    activated = verse_counter_sacrifice_activated_template(
        lines[1],
        source_is_enchantment=True,
    )
    if upkeep is None or activated is None:
        return None
    return upkeep, activated


__all__ = [
    "verse_counter_sacrifice_activated_template",
    "verse_counter_upkeep_body_template",
    "verse_counter_upkeep_enchantment_template",
    "verse_counter_upkeep_template",
    "verse_counter_upkeep_trigger_template",
]
