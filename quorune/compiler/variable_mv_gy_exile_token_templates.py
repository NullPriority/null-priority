"""Neutral compiler template for '{X}, {T}: Exile target creature card with MV X ...'."""

from __future__ import annotations

from typing import Any

from ..rules.variable_mv_gy_exile_token import (
    MECHANIC,
    SUPPORTED_COUNTER_KIND,
    TEMPLATE,
    variable_mv_gy_exile_target_schema,
    variable_mv_gy_exile_token_effect,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .token_templates import fixed_token_creation_effect_template


_GRAVEYARD_OWNER_RELATIONS = {
    "a": "any",
    "your": "you",
    "an opponent's": "opponent",
}

_BODY_PATTERN = re.compile(
    r"exile target creature card with mana value X from "
    r"(?P<gy_owner>a|your|an opponent's) graveyard\. "
    r"(?P<token>create .+?\.) "
    r"put X \+1/\+1 counters on it\."
    r"(?:\s+(?P<timing>activate only as a sorcery\.))?",
    re.IGNORECASE,
)

_FULL_LINE_PATTERN = re.compile(
    r"(?P<cost>\{X\}(?:\{(?:\d+|[WUBRGC])\})*, \{T\}): "
    r"(?P<body>.+)",
    re.IGNORECASE,
)

_CORE_MECHANICS = (
    MECHANIC,
    "exile",
    "fixed-public-zone-move",
    "cr-115-targets",
    "cr-122-counters",
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _is_single_creature_token(token_result: Any) -> bool:
    if token_result is None or token_result.target_schema is not None:
        return False
    effect = token_result.effect
    if effect.get("op") != "create_token" or effect.get("quantity") != 1:
        return False
    characteristics = effect.get("characteristics")
    if not isinstance(characteristics, dict):
        return False
    type_line = str(characteristics.get("type_line") or "").split(" — ", 1)[0]
    return "Creature" in type_line.split()


def variable_mv_gy_exile_token_effect_template(
    text: str,
    *,
    require_sorcery_clause: bool = False,
) -> CompiledEffectTemplate | None:
    """Compile the exact effect body for MV-X graveyard exile -> creature token -> X +1/+1 counters.

    Strictly fails closed on:
    - conditional clauses ('if you do', 'when you do', 'if a creature card is exiled')
    - non-exact MV phrasing ('X or less', 'X or greater', 'where X')
    - non-creature targets or multi/up-to targets
    - non-creature tokens, quantity != 1, or tokens requiring targets
    - non-X or non-'+1/+1' counter clauses
    - extra trailing clauses after the counter placement / sorcery restriction
    """
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    if require_sorcery_clause and match["timing"] is None:
        return None
    owner_relation = _GRAVEYARD_OWNER_RELATIONS.get(match["gy_owner"].casefold())
    if owner_relation is None:
        return None
    token_result = fixed_token_creation_effect_template(match["token"])
    if not _is_single_creature_token(token_result):
        return None
    try:
        effect = variable_mv_gy_exile_token_effect(
            token_effect=token_result.effect,
            token_mechanics=token_result.mechanics,
            counter=SUPPORTED_COUNTER_KIND,
        )
        target_schema = variable_mv_gy_exile_target_schema(owner_relation=owner_relation)
    except (TypeError, ValueError, KeyError):
        return None
    mechanics = tuple(dict.fromkeys((*_CORE_MECHANICS, *token_result.mechanics)))
    return (TEMPLATE, (effect,), target_schema, mechanics)


def variable_mv_gy_exile_token_template(
    ability: Any,
    text: str,
) -> CompiledEffectTemplate | None:
    """Compile an announced-X ``ActivatedAbility`` matching the sorcery-speed ``{X}, {T}`` contract.

    Intended to be called from ``quorune/compiler/activation_x_costs.py`` inside
    ``announced_x_activation_effect``.
    """
    if ability is None or type(text) is not str:
        return None
    if (
        getattr(ability, "zones", None) != ("battlefield",)
        or getattr(ability, "sorcery_speed", False) is not True
        or getattr(ability, "tap_source", False) is not True
        or getattr(ability, "announced_x_symbols", None) != 1
        or getattr(ability, "announced_x_minimum", 0) != 0
        or getattr(ability, "mana_ability", False)
        or getattr(ability, "untap_source", False)
        or getattr(ability, "discard_source", False)
        or getattr(ability, "sacrifice_source", False)
        or getattr(ability, "exile_source", False)
        or getattr(ability, "life_payment", 0)
        or getattr(ability, "energy_payment", 0)
        or getattr(ability, "random_discard_payment", 0)
        or getattr(ability, "loyalty_delta", None) is not None
        or getattr(ability, "source_counter_removal_cost", None) is not None
        or getattr(ability, "choices", ())
        or getattr(ability, "complex_symbols", ())
        or getattr(ability, "uncompiled_costs", ())
        or getattr(ability, "mana_cost_options", ())
        or getattr(ability, "activation_conditions", ())
        or getattr(ability, "activation_limit", None) is not None
    ):
        return None
    return variable_mv_gy_exile_token_effect_template(text, require_sorcery_clause=False)


def variable_mv_gy_exile_token_full_text_template(text: str) -> CompiledEffectTemplate | None:
    """Compile a complete printed ``{X}, {T}: ... Activate only as a sorcery.`` ability line."""
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    match = _FULL_LINE_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return variable_mv_gy_exile_token_effect_template(
        match["body"],
        require_sorcery_clause=True,
    )


__all__ = [
    "variable_mv_gy_exile_token_effect_template",
    "variable_mv_gy_exile_token_full_text_template",
    "variable_mv_gy_exile_token_template",
]
