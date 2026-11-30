"""Compose one fixed token instruction and its ordinary reflexive target result."""

from . import regex_working_set as re
from ..reflexive_trigger_model import (
    BOUND_REFLEXIVE_PROGRAM_VERSION, TOKEN_CREATION_REFLEXIVE_FIELD,
    REFLEXIVE_PAYMENT_MECHANIC, ReflexiveTriggerProgram,
)
from ..rules.token_creation_reflexive import token_creation_reflexive_node_capabilities
from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate


_REFLEXIVE_CREATION = re.compile(r"(Create [^.]+\.) When you do, ([^.]+\.)", re.I)


def optional_upkeep_treasure_reflexive_template(binding, body):
    if ((binding.event.value, binding.variant, binding.active_zone) != ("step.begin", "your upkeep", "battlefield")
            or body != binding.body
            or body.casefold() != "you may create a treasure token. when you do, target opponent creates a tapped treasure token."):
        return None
    from .token_templates import fixed_token_creation_effect_template

    def stock_token(text):
        stock = fixed_token_creation_effect_template(text)
        return stock.compiled() if stock is not None else (None, (), None, ())

    result = token_creation_reflexive_template(body[8:], compile_effect=stock_token)
    if result is None:
        return None
    template, effects, schema, mechanics = result
    return FixedOptionalEffectTemplate(
        template, effects, schema, (FIXED_OPTIONAL_EFFECT_MECHANIC, *mechanics),
    ).compiled()


def token_creation_reflexive_template(text, *, compile_effect):
    match = _REFLEXIVE_CREATION.fullmatch(text.strip())
    if match is None:
        return None
    parent, effects, targets, mechanics = compile_effect(match[1])
    if parent is None or len(effects) != 1 or effects[0].get("op") != "create_token" or targets is not None:
        return None
    child, child_effects, child_targets, child_mechanics = compile_effect(match[2])
    if child is None or child_targets is None:
        return None
    try:
        consequence = ReflexiveTriggerProgram(child_effects, child_targets, child_mechanics,
            schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION)
        effect = {**effects[0], TOKEN_CREATION_REFLEXIVE_FIELD: consequence.to_dict()}
        coverage = (*mechanics, REFLEXIVE_PAYMENT_MECHANIC)
        owned = token_creation_reflexive_node_capabilities(
            effects=(effect,), target_schema=None, mechanic_ids=coverage,
        )
    except (KeyError, TypeError, ValueError):
        return None
    return ("fixed-token-creation-reflexive-v1", (effect,), None, coverage) if owned else None
