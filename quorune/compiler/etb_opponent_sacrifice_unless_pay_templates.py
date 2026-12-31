"""Neutral compiler template for ETB each-opponent sacrifice-unless-pay triggers."""

from __future__ import annotations

from ..rules.etb_opponent_sacrifice_unless_pay import (
    ACTIVE_ZONE,
    EVENT,
    MECHANIC,
    TEMPLATE,
    VARIANT,
    etb_opponent_sacrifice_unless_pay_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .optional_payment_templates import FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC


_EXPECTED_ARTICLE: dict[str, str] = {
    "permanent": "a",
    "creature": "a",
    "artifact": "an",
    "enchantment": "an",
    "land": "a",
    "planeswalker": "a",
}

_BODY_TAIL = (
    r"each opponent sacrifices "
    r"(?P<article>a|an) "
    r"(?P<permanent_type>permanent|creature|artifact|enchantment|land|planeswalker)"
    r"(?: of their choice)? "
    r"unless (?:they|that player) pays? \{(?P<cost>[1-9][0-9]*)\}\.?"
)

_BODY_PATTERN = re.compile(_BODY_TAIL, re.IGNORECASE)
_FULL_PATTERN = re.compile(
    rf"When (?:this (?:creature|permanent)|~) enters(?: the battlefield)?, {_BODY_TAIL}",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _compile_match(match) -> CompiledEffectTemplate | None:
    permanent_type = match["permanent_type"].casefold()
    article = match["article"].casefold()
    if _EXPECTED_ARTICLE.get(permanent_type) != article:
        return None
    cost = int(match["cost"])
    if cost < 1:
        return None
    effect = etb_opponent_sacrifice_unless_pay_effect(
        controller="$controller",
        generic_mana_cost=cost,
        permanent_type=permanent_type,
    )
    return (
        TEMPLATE,
        (effect,),
        None,
        (
            "cr-118-costs",
            "cr-603-handling-triggered-abilities",
            "cr-608-resolving-spells-and-abilities",
            "fixed-affected-player-sacrifice",
            FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC,
            "sacrifice",
            MECHANIC,
        ),
    )


def etb_opponent_sacrifice_unless_pay_body_template(
    body: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body after a self-ETB trigger prefix."""
    if type(body) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def etb_opponent_sacrifice_unless_pay_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'When this creature enters[ the battlefield], each opponent sacrifices
    a(n) <type>[ of their choice] unless they pay {N}.'

    Fails closed on non-permanent sources, zero/X/colored mana costs, non-opponent
    scopes, exclusions ('another', 'nonland', 'nontoken'), replacements ('instead'),
    wrong articles, multi-permanent counts, and trailing clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def etb_opponent_sacrifice_unless_pay_trigger_template(binding, body: str) -> CompiledEffectTemplate | None:
    """Compile a battlefield self-ETB trigger binding matching this closed template."""
    if (
        binding is None
        or getattr(getattr(binding, "event", None), "value", None) not in {EVENT, "permanent.enter"}
        or getattr(binding, "active_zone", None) != ACTIVE_ZONE
    ):
        return None
    if hasattr(binding, "variant") and binding.variant is not None and binding.variant != VARIANT:
        return None
    if hasattr(binding, "body") and binding.body is not None and body != binding.body:
        return None
    return etb_opponent_sacrifice_unless_pay_body_template(body, source_is_permanent=True)


__all__ = [
    "etb_opponent_sacrifice_unless_pay_body_template",
    "etb_opponent_sacrifice_unless_pay_template",
    "etb_opponent_sacrifice_unless_pay_trigger_template",
]
