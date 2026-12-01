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



def guarded_loyalty_token_damage(text, ability, *, source_name, compile_effect):
    from ..rules.source_references import SourceReferenceSpec
    from ..rules.token_creation_reflexive import REFLEXIVE_OTHER_COLOR_FIELD
    from .public_query_effect_amounts import public_query_effect_amount_template

    match = re.fullmatch(
        r"(Create [^.]+\.) When you do, if you control a (white|blue|black|red|green) permanent other than (.+?), "
        r"(?:he|she|it) deals damage equal to the number of creatures you control to any target\.",
        " ".join(text.split()), re.I,
    )
    if match is None or not source_name or not SourceReferenceSpec(source_name).matches(match[3]) or ability.loyalty_delta != 0:
        return None
    parent, effects, targets, mechanics = compile_effect(match[1])
    if parent is None or len(effects) != 1 or effects[0].get("op") != "create_token" or targets is not None:
        return None
    damage = public_query_effect_amount_template(
        f"{source_name} deals damage equal to the number of creatures you control to any target.",
        source_name=source_name, compile_fixed=compile_effect,
    )
    if damage is None:
        return None
    _, child_effects, child_targets, child_mechanics = damage
    child = ReflexiveTriggerProgram(child_effects, child_targets, child_mechanics,
                                    schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION)
    color = dict(zip(("white", "blue", "black", "red", "green"), "WUBRG"))[match[2].casefold()]
    effect = {**effects[0], TOKEN_CREATION_REFLEXIVE_FIELD: child.to_dict(), REFLEXIVE_OTHER_COLOR_FIELD: color}
    return "fixed-guarded-loyalty-token-reflexive-v1", (effect,), None, (*mechanics, REFLEXIVE_PAYMENT_MECHANIC)
