"""Neutral compiler templates for ETB Will of the council voting abilities.

Matches exact trigger bodies passed into ``source_self_effect_templates.compile_source_self_zone_effect``
(with ``event_phrase == "enters"``) as well as full printed lines with or without
the ``Will of the council — `` ability word prefix. Fails closed on altered
options, altered tiebreakers, altered graveyard card types, extra clauses, or
optionality.
"""

from __future__ import annotations

from ..rules.will_of_the_council_etb import (
    GRACE_OR_CONDEMN_CORE_MECHANICS,
    GRACE_OR_CONDEMN_TEMPLATE_ID,
    GY_VOTE_RETURN_CORE_MECHANICS,
    GY_VOTE_RETURN_TEMPLATE_ID,
    build_grace_or_condemnation_effect,
    build_graveyard_vote_return_effect,
)
from . import regex_working_set as re
from .draw_templates import trigger_ability_word_material_line
from .effect_template_result import CompiledEffectTemplate


_GRACE_OR_CONDEMN_BODY = re.compile(
    r"starting with you, each player votes for grace or condemnation\. "
    r"if grace gets more votes, each player returns each creature card from their "
    r"graveyard to the battlefield\. "
    r"if condemnation gets more votes or the vote is tied, destroy all creatures "
    r"other than this creature\.",
    re.IGNORECASE,
)

_GY_VOTE_RETURN_BODY = re.compile(
    r"starting with you, each player votes for an artifact, creature, or enchantment "
    r"card in your graveyard\. "
    r"return each card with the most votes or tied for most votes to your hand\.",
    re.IGNORECASE,
)

_SELF_ETB_PREFIX = re.compile(
    r"^when this creature enters,\s*(?P<body>.+)$",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().split()).replace("\u2019", "'")


def will_of_the_council_etb_body_result(
    body: str,
    *,
    event_phrase: str = "enters",
) -> tuple[str, tuple[dict, ...], None, tuple[str, ...], None] | None:
    """Compile a self-ETB trigger body for ``source_self_effect_templates``."""
    if type(body) is not str or event_phrase != "enters":
        return None
    normalized = _normalize(body)
    if not normalized or "(" in normalized or ")" in normalized:
        return None
    if _GRACE_OR_CONDEMN_BODY.fullmatch(normalized) is not None:
        return (
            GRACE_OR_CONDEMN_TEMPLATE_ID,
            (build_grace_or_condemnation_effect(),),
            None,
            GRACE_OR_CONDEMN_CORE_MECHANICS,
            None,
        )
    if _GY_VOTE_RETURN_BODY.fullmatch(normalized) is not None:
        return (
            GY_VOTE_RETURN_TEMPLATE_ID,
            (build_graveyard_vote_return_effect(),),
            None,
            GY_VOTE_RETURN_CORE_MECHANICS,
            None,
        )
    return None


def will_of_the_council_etb_template(text: str) -> CompiledEffectTemplate | None:
    """Compile a full Will of the council self-ETB ability line."""
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized or "(" in normalized or ")" in normalized:
        return None
    stripped = trigger_ability_word_material_line(normalized)
    match = _SELF_ETB_PREFIX.fullmatch(stripped)
    if match is None:
        return None
    result = will_of_the_council_etb_body_result(match.group("body"), event_phrase="enters")
    if result is None:
        return None
    template_id, effects, target_schema, mechanics, _condition = result
    return (template_id, effects, target_schema, mechanics)


__all__ = [
    "will_of_the_council_etb_body_result",
    "will_of_the_council_etb_template",
]
