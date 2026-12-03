"""Compile closed untargeted choices for announced token results."""

from . import regex_working_set as re
from ..fixed_token_production import FIXED_DISTRIBUTED_TOKEN_MECHANIC_ID
from ..rules.paired_token_creators import (
    PAIRED_TOKEN_QUANTITY, PAIRED_TOKEN_STATS, announced_token_offer_effects,
    paired_token_choice_effect, paired_token_node_capabilities,
)

PAIRED_TOKEN_TEMPLATE = "paired-announced-token-creation-v1"
_CHOICE = r"Choose an opponent\. You and that player each create "
_PAIRED = re.compile(
    rf"{_CHOICE}an? X/X (?P<size>[^.]+ creature token)\. "
    rf"{_CHOICE}X (?P<count>[^.]+ creature tokens)\.", re.IGNORECASE,
)


_TOKEN_OFFER = re.compile(
    r"(?:Tempting Offer \N{EM DASH} )?Create X "
    r"(?P<definition>(?P<creature>[^.]+? creature) tokens(?P<keywords> with [^.]+)?)\. "
    r"(?:Then )?each opponent may create (?:X (?P=definition)|(?:X|that many) of those tokens)\. "
    r"For each opponent who does, (?:you )?create (?:X (?P=definition)|(?:X|that many) of those tokens)\.",
    re.IGNORECASE,
)


def _announced_token_offer_template(normalized):
    from .token_templates import fixed_token_creation_effect_template

    match = _TOKEN_OFFER.fullmatch(normalized)
    if match is None:
        return None
    token = fixed_token_creation_effect_template(
        f"Create one {match['creature']} token{match['keywords'] or ''}.",
    )
    if token is None or token.target_schema is not None:
        return None
    effects = announced_token_offer_effects(token.effect)
    if not paired_token_node_capabilities(effects, None, None):
        return None
    mechanics = tuple(dict.fromkeys((*token.mechanics, FIXED_DISTRIBUTED_TOKEN_MECHANIC_ID)))
    return "announced-token-only-opponent-offer-v1", effects, None, mechanics


def paired_token_spell_compiler(compile_effect):
    def compile_paired_tokens(text, **context):
        normalized = " ".join(text.split())
        if offer := _announced_token_offer_template(normalized):
            return offer
        match = _PAIRED.fullmatch(normalized)
        if match is not None:
            from .token_templates import fixed_token_creation_effect_template

            size = fixed_token_creation_effect_template(f'Create a 2/2 {match["size"]}.')
            count = fixed_token_creation_effect_template(f'Create one {match["count"][:-1]}.')
            if (size is not None and size.target_schema is None
                    and count is not None and count.target_schema is None):
                effects = (
                    paired_token_choice_effect(size.effect, PAIRED_TOKEN_STATS),
                    paired_token_choice_effect(count.effect, PAIRED_TOKEN_QUANTITY),
                )
                if paired_token_node_capabilities(effects, None, None):
                    return (PAIRED_TOKEN_TEMPLATE, effects, None,
                            tuple(dict.fromkeys((*size.mechanics, *count.mechanics,
                                                FIXED_DISTRIBUTED_TOKEN_MECHANIC_ID))))
        return compile_effect(text, **context)

    return compile_paired_tokens
