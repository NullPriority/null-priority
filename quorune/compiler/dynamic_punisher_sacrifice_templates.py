"""Neutral compiler template for combat-damage dynamic punisher sacrifice triggers."""

from __future__ import annotations

from ..rules.dynamic_punisher_sacrifice import (
    MECHANIC,
    TEMPLATE,
    dynamic_punisher_sacrifice_effect,
)
from ..rules.event_player_targets import is_source_combat_damage_player_binding
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_PLURAL_TO_SINGULAR_AND_ARTICLE: dict[str, tuple[str, str]] = {
    "creatures": ("creature", "a"),
    "artifacts": ("artifact", "an"),
    "enchantments": ("enchantment", "an"),
    "lands": ("land", "a"),
    "permanents": ("permanent", "a"),
    "planeswalkers": ("planeswalker", "a"),
}

_BODY_TAIL = (
    r"that player loses life equal to the number of "
    r"(?P<plural>creatures|artifacts|enchantments|lands|permanents|planeswalkers) "
    r"they control unless they sacrifice "
    r"(?P<article>a|an) "
    r"(?P<singular>creature|artifact|enchantment|land|permanent|planeswalker)"
    r"(?: of their choice)?\.?"
)

_BODY_PATTERN = re.compile(_BODY_TAIL, re.IGNORECASE)
_FULL_PATTERN = re.compile(
    rf"(?:Whenever|When) this (?:creature|permanent) deals combat damage to a player, {_BODY_TAIL}",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _compile_match(match) -> CompiledEffectTemplate | None:
    plural = match["plural"].casefold()
    article = match["article"].casefold()
    singular = match["singular"].casefold()
    expected = _PLURAL_TO_SINGULAR_AND_ARTICLE.get(plural)
    if expected is None or (singular, article) != expected:
        return None
    effect = dynamic_punisher_sacrifice_effect(
        controller="$controller",
        affected_player="$context.target",
        permanent_type=singular,
    )
    return (
        TEMPLATE,
        (effect,),
        None,
        (
            "cr-118-costs",
            "cr-119-life",
            "cr-608-resolving-spells-and-abilities",
            "fixed-affected-player-sacrifice",
            "sacrifice",
            MECHANIC,
        ),
    )


def dynamic_punisher_sacrifice_body_template(
    body: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body after a source combat-damage-to-player trigger prefix."""
    if type(body) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(body)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return _compile_match(match)


def dynamic_punisher_sacrifice_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'Whenever this creature deals combat damage to a player, that player loses
    life equal to the number of <type>s they control unless they sacrifice a(n) <type> of
    their choice.'

    Strictly fails closed on non-permanent sources (when ``source_is_permanent`` is not True),
    non-combat damage, non-player targets, mismatched plural/singular types, wrong articles,
    fixed numeric life loss, attacker-chosen or random sacrifices, exclusions ('another',
    'nontoken'), replacement ('instead'), or trailing clauses.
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


def dynamic_punisher_sacrifice_trigger_template(binding, body: str) -> CompiledEffectTemplate | None:
    """Compile a battlefield source-combat-damage-to-player trigger matching this closed template."""
    if (
        binding is None
        or (
            getattr(getattr(binding, "event", None), "value", None),
            getattr(binding, "variant", None),
            getattr(binding, "active_zone", None),
        )
        != ("damage.dealt.self", "source_combat_damage_player", "battlefield")
        or body != getattr(binding, "body", None)
    ):
        return None
    event_condition = getattr(binding, "event_condition", None)
    if event_condition is not None and not is_source_combat_damage_player_binding(
        binding.event.value,
        event_condition,
    ):
        return None
    return dynamic_punisher_sacrifice_body_template(body, source_is_permanent=True)


__all__ = [
    "dynamic_punisher_sacrifice_body_template",
    "dynamic_punisher_sacrifice_template",
    "dynamic_punisher_sacrifice_trigger_template",
]
