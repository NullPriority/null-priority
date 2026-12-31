"""Neutral compiler template for equipped-creature attack power bite triggers."""

from __future__ import annotations

from typing import Any

from ..rules.equipped_attack_bite import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EQUIPPED_ATTACK_CONDITION,
    EVENT,
    TEMPLATE,
    VARIANT,
    equipped_attack_bite_effect,
    equipped_attack_bite_target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_PATTERN = re.compile(
    r"it deals damage equal to its power to target creature defending player controls\.",
    re.IGNORECASE,
)

_FULL_PATTERN = re.compile(
    r"whenever equipped creature attacks, "
    r"it deals damage equal to its power to target creature defending player controls\.",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("’", "'").split())


def equipped_attack_bite_body(body: str) -> CompiledEffectTemplate | None:
    """Compile the trigger body iff it matches the exact defending-creature bite clause."""
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized or _BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return (
        TEMPLATE,
        (equipped_attack_bite_effect(),),
        equipped_attack_bite_target_schema(),
        CORE_MECHANICS,
    )


def equipped_attack_bite_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'Whenever equipped creature attacks, it deals damage equal to its power
    to target creature defending player controls.'

    Strictly validates exact wording and fails closed on altered pronouns,
    target domains, optionality, multipliers, or trailing clauses.
    """
    del source_is_permanent
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized or _FULL_PATTERN.fullmatch(normalized) is None:
        return None
    return (
        TEMPLATE,
        (equipped_attack_bite_effect(),),
        equipped_attack_bite_target_schema(),
        CORE_MECHANICS,
    )


def equipped_attack_bite_result(
    binding: Any,
    body: str,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``attack_event_results.py``'s ``(compiled, requires_fragment)`` contract."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    if (
        (event_value, getattr(binding, "active_zone", None), getattr(binding, "variant", None))
        != (EVENT, ACTIVE_ZONE, VARIANT)
        or getattr(binding, "event_condition", None) != EQUIPPED_ATTACK_CONDITION
        or getattr(binding, "body", None) != body
    ):
        return None
    compiled = equipped_attack_bite_body(body)
    if compiled is None:
        return None
    return compiled, True


__all__ = [
    "equipped_attack_bite_body",
    "equipped_attack_bite_result",
    "equipped_attack_bite_template",
]
