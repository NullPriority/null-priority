"""Neutral compiler template for two-step untargeted dual-opponent spells."""

from __future__ import annotations

from ..fixed_token_production import FIXED_DISTRIBUTED_TOKEN_MECHANIC_ID
from ..rules.dual_opponent_offering import (
    KIND_MUTUAL_CREATE_TOKENS,
    KIND_MUTUAL_DRAW,
    KIND_MUTUAL_LIFE_PER_CREATURE,
    KIND_MUTUAL_SACRIFICE_CREATURE_DRAW,
    KIND_MUTUAL_UNTAP_NONLANDS,
    KIND_SEQUENTIAL_GRAVEYARD_RETURN,
    MECHANIC,
    SUPPORTED_PAIRINGS,
    TEMPLATE,
    dual_opponent_node_capabilities,
    dual_opponent_step_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_NUMBER_WORDS: dict[str, int] = {
    "a": 1,
    "an": 1,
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
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
}

_COUNT_TOKEN = (
    r"(?:a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|[1-9][0-9]*)"
)

_PARAGRAPH_PREFIX = r"Choose an opponent\.\s+"

_MUTUAL_DRAW_RE = re.compile(
    rf"{_PARAGRAPH_PREFIX}You and that player each draw (?P<count>{_COUNT_TOKEN}) cards?\.",
    re.IGNORECASE,
)

_MUTUAL_UNTAP_NONLANDS_RE = re.compile(
    rf"{_PARAGRAPH_PREFIX}Untap all nonland permanents you control and all nonland permanents that player controls\.",
    re.IGNORECASE,
)

_MUTUAL_CREATE_TOKENS_RE = re.compile(
    rf"{_PARAGRAPH_PREFIX}You and that player each create (?P<body>[^.]+ creature tokens?(?: with [^.]+)?)\.",
    re.IGNORECASE,
)

_MUTUAL_LIFE_PER_CREATURE_RE = re.compile(
    rf"{_PARAGRAPH_PREFIX}You gain (?P<amount>{_COUNT_TOKEN}) life for each creature you control "
    r"and that player gains (?P<amount2>" + _COUNT_TOKEN + r") life for each creature they control\.",
    re.IGNORECASE,
)

_MUTUAL_SACRIFICE_DRAW_RE = re.compile(
    rf"{_PARAGRAPH_PREFIX}You and that player each sacrifice a creature\. "
    rf"Each player who sacrificed a creature this way draws (?P<count>{_COUNT_TOKEN}) cards?\.",
    re.IGNORECASE,
)

_SEQUENTIAL_GRAVEYARD_RETURN_RE = re.compile(
    rf"{_PARAGRAPH_PREFIX}Return a creature card from your graveyard to the battlefield, "
    r"then that player returns a creature card from their graveyard to the battlefield\.",
    re.IGNORECASE,
)

_TWO_PARAGRAPHS_RE = re.compile(
    r"^(?P<first>Choose an opponent\..+?)\s+(?P<second>Choose an opponent\..+)$",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _parse_positive_count(token: str) -> int | None:
    lowered = token.strip().casefold()
    if lowered in _NUMBER_WORDS:
        return _NUMBER_WORDS[lowered]
    if lowered.isdigit():
        value = int(lowered)
        return value if value >= 1 else None
    return None


def _compile_step(
    paragraph: str,
    step_index: int,
) -> tuple[dict[str, object], tuple[str, ...]] | None:
    match = _MUTUAL_DRAW_RE.fullmatch(paragraph)
    if match is not None:
        count = _parse_positive_count(match["count"])
        if count is None:
            return None
        return (
            dual_opponent_step_effect(step_index, KIND_MUTUAL_DRAW, {"count": count}),
            ("cr-121-drawing-a-card",),
        )

    if _MUTUAL_UNTAP_NONLANDS_RE.fullmatch(paragraph) is not None:
        return (
            dual_opponent_step_effect(step_index, KIND_MUTUAL_UNTAP_NONLANDS),
            ("permanent-untap",),
        )

    match = _MUTUAL_CREATE_TOKENS_RE.fullmatch(paragraph)
    if match is not None:
        from .token_templates import fixed_token_creation_effect_template

        token_template = fixed_token_creation_effect_template(f"Create {match['body']}.")
        if token_template is None or token_template.target_schema is not None:
            return None
        try:
            effect = dual_opponent_step_effect(
                step_index,
                KIND_MUTUAL_CREATE_TOKENS,
                {"token": dict(token_template.effect)},
            )
        except ValueError:
            return None
        return effect, (*token_template.mechanics, FIXED_DISTRIBUTED_TOKEN_MECHANIC_ID)

    match = _MUTUAL_LIFE_PER_CREATURE_RE.fullmatch(paragraph)
    if match is not None:
        first_amount = _parse_positive_count(match["amount"])
        second_amount = _parse_positive_count(match["amount2"])
        if first_amount is None or first_amount != second_amount:
            return None
        return (
            dual_opponent_step_effect(
                step_index,
                KIND_MUTUAL_LIFE_PER_CREATURE,
                {"life_per_creature": first_amount},
            ),
            ("life-gain",),
        )

    match = _MUTUAL_SACRIFICE_DRAW_RE.fullmatch(paragraph)
    if match is not None:
        count = _parse_positive_count(match["count"])
        if count is None:
            return None
        return (
            dual_opponent_step_effect(
                step_index,
                KIND_MUTUAL_SACRIFICE_CREATURE_DRAW,
                {"draw_count": count},
            ),
            ("cr-701-sacrifice", "cr-121-drawing-a-card"),
        )

    if _SEQUENTIAL_GRAVEYARD_RETURN_RE.fullmatch(paragraph) is not None:
        return (
            dual_opponent_step_effect(step_index, KIND_SEQUENTIAL_GRAVEYARD_RETURN),
            ("fixed-target-reanimation",),
        )

    return None


def dual_opponent_offering_template(text: str) -> CompiledEffectTemplate | None:
    """Compile a two-paragraph untargeted dual-opponent spell text.

    Strictly fails closed on single paragraphs, targeted wording, optional wording,
    mismatched amounts, unsupported token definitions, unsupported step pairings,
    or trailing extra clauses.
    """
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    split = _TWO_PARAGRAPHS_RE.fullmatch(normalized)
    if split is None:
        return None
    first = _compile_step(split["first"], 1)
    second = _compile_step(split["second"], 2)
    if first is None or second is None:
        return None
    first_effect, first_mechanics = first
    second_effect, second_mechanics = second
    if (first_effect["kind"], second_effect["kind"]) not in SUPPORTED_PAIRINGS:
        return None
    effects = (first_effect, second_effect)
    if not dual_opponent_node_capabilities(effects, None, None):
        return None
    mechanics = tuple(
        dict.fromkeys(
            (
                "cr-115-no-targets",
                "cr-608-resolving-spells-and-abilities",
                "cr-704-3-sba-timing",
                MECHANIC,
                *first_mechanics,
                *second_mechanics,
            )
        )
    )
    return (TEMPLATE, effects, None, mechanics)


def dual_opponent_offering_spell_compiler(compile_effect):
    """Wrap an effect compiler to match closed two-paragraph dual-opponent spells."""

    def compile_dual_opponent(text, **context):
        compiled = dual_opponent_offering_template(text)
        if compiled is not None:
            return compiled
        return compile_effect(text, **context)

    return compile_dual_opponent


__all__ = [
    "dual_opponent_offering_spell_compiler",
    "dual_opponent_offering_template",
]
