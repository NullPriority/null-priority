"""Recognize the complete Tempting Offer that repeats one draw and token pair."""

from . import regex_working_set as re
from .token_templates import fixed_token_creation_effect_template
from ..query_effect_amount_model import CastXAmountSpec
from ..rules.tempt_draw_token import ANNOUNCED_TOKEN_OFFER_VERSION, MECHANIC, all_effects, offer_node_capabilities


_PATTERN = re.compile(
    r"(?:Tempting Offer \N{EM DASH} )?Draw a card and (?P<token>create a .+?)\. "
    r"Then each opponent may draw a card and (?P=token)\. "
    r"For each opponent who does, you draw a card and you (?P=token)\.", re.I,
)


def tempt_draw_token_template(text):
    match = _PATTERN.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    token = fixed_token_creation_effect_template(match["token"] + ".")
    if token is None:
        return None
    _, children, schema, _mechanics = token.compiled()
    if schema is not None or len(children) != 1:
        return None
    effects = all_effects(children[0])
    if not offer_node_capabilities(effects=effects, target_schema=None, mechanic_ids=(MECHANIC,)):
        return None
    return "tempt-draw-and-token-v1", effects, None, (MECHANIC,)


def upkeep_treasure_offer_template(text):
    from ..fixed_token_production import treasure_token_effect
    from ..rules.tempt_draw_token import UPKEEP_TREASURE_OFFER_TEMPLATE, UPKEEP_TREASURE_OFFER_VERSION

    if " ".join(text.casefold().split()) != (
        "each opponent may create a treasure token. for each opponent who does, you create a treasure token."
    ):
        return None
    effects = all_effects(treasure_token_effect(1), version=UPKEEP_TREASURE_OFFER_VERSION)
    return UPKEEP_TREASURE_OFFER_TEMPLATE, effects, None, (MECHANIC,)


def tempt_announced_token_template(text):
    from ..native_rules import native
    tempting_announced_token_definition = native.tempting_announced_token_definition
    from .declared_effect_amounts import DECLARED_EFFECT_AMOUNT_MECHANIC

    token = tempting_announced_token_definition(" ".join(text.split()))
    if token is None or not token.casefold().endswith(" creature tokens with haste"):
        return None
    singular = token[:-len("tokens with haste")] + "token with haste"
    definition = fixed_token_creation_effect_template(f"Create a {singular}.")
    if definition is None or definition.target_schema is not None:
        return None
    effect = {**definition.effect, "quantity": CastXAmountSpec().to_dict()}
    effects = all_effects(effect, version=ANNOUNCED_TOKEN_OFFER_VERSION)
    mechanics = (MECHANIC, DECLARED_EFFECT_AMOUNT_MECHANIC, *definition.mechanics)
    if not offer_node_capabilities(effects=effects, target_schema=None, mechanic_ids=mechanics):
        return None
    return "tempt-announced-creature-token-v2", effects, None, mechanics
