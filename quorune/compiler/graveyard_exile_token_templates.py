"""Compile graveyard exile and typed token results."""

from ..graveyard_exile_token_model import (
    ANNOUNCED_COPY_SET_VERSION, COMMITTED_COMBAT_COPY_VERSION, ExiledCreatureCardPredicate, GraveyardExileCopyTokenSpec, GraveyardExileTokenSpec,
)
from ..rules.graveyard_card_targets import PublicGraveyardCardTargetKind, PublicGraveyardCardTargetSpec
from . import regex_working_set as re
from .token_templates import fixed_token_creation_effect_template


_CLAUSE = (
    r"Exile target card from (?:a|(?P<opponent>an opponent['’]s)) graveyard\. "
    r"(?P<predicate>If it was a creature card|If a creature card is exiled this way), "
    r"(?:you )?(?P<token>create [^\n]+)"
)


DESERT_COPY_BODY = (
    "Exile target creature card with mana value X from your graveyard. "
    "Create a token that's a copy of it, except it's a 4/4 black Zombie."
)


def announced_desert_copy_template(ability, text):
    from ..activation_x import DESERT_COPY_COST, validate_desert_copy_cost
    from ..rules.announced_graveyard_copy import owned_graveyard_creature_target_schema

    if ability.cost_text != DESERT_COPY_COST or text != DESERT_COPY_BODY:
        return None
    validate_desert_copy_cost(ability)
    return ("announced-graveyard-zombie-copy-v1", (GraveyardExileCopyTokenSpec().effect(),),
            owned_graveyard_creature_target_schema(),
            ("exile", "fixed-public-zone-move", "cr-115-targets", "cr-111-tokens", "cr-707-copying-objects"))


def graveyard_exile_token_template(text: str, *, cast_x_available: bool = False):
    material = " ".join(text.casefold().replace("’", "'").split()).removesuffix(".")
    if cast_x_available is True and material == (
        "exile x target creature cards from your graveyard. for each card exiled this way, "
        "create a token that's a copy of that card, except it's a 4/4 black zombie"
    ):
        from ..rules.graveyard_exile_tokens import graveyard_exile_copy_token_target_schema
        from .announced_target_sets import ANNOUNCED_TARGET_SET_MECHANIC

        recipe = GraveyardExileCopyTokenSpec(ANNOUNCED_COPY_SET_VERSION)
        return ("announced-graveyard-zombie-copy-set-v1", (recipe.effect(),),
                graveyard_exile_copy_token_target_schema(recipe), (
                    ANNOUNCED_TARGET_SET_MECHANIC, "exile", "fixed-public-zone-move",
                    "cr-115-targets", "cr-111-tokens", "cr-707-copying-objects",
                ))
    if material == (
        "exile up to one target creature card from a graveyard. if you exiled a card this way, "
        "create a token that's a copy of that card, except it's a 5/5 black demon"
    ):
        from ..rules.graveyard_exile_tokens import graveyard_exile_copy_token_target_schema

        recipe = GraveyardExileCopyTokenSpec(COMMITTED_COMBAT_COPY_VERSION)
        return ("graveyard-exile-demon-copy-token-v3", (recipe.effect(),),
                graveyard_exile_copy_token_target_schema(recipe), ("exile", "fixed-public-zone-move", "cr-115-targets", "cr-111-tokens"))
    if material == (
        "exile target creature card from a graveyard. create a token that's a copy of it, "
        "except it's a 4/4 black zombie"
    ):
        recipe = GraveyardExileCopyTokenSpec()
        target = PublicGraveyardCardTargetSpec(PublicGraveyardCardTargetKind.CREATURE_CARD, owner_relation="any")
        mechanics = ("exile", "fixed-public-zone-move", "cr-115-targets", "cr-111-tokens")
        return "graveyard-exile-zombie-copy-token-v2", (recipe.effect(),), target.to_target_schema(), mechanics
    match = re.fullmatch(_CLAUSE, text.strip(), re.IGNORECASE)
    if match is None:
        return None
    token = fixed_token_creation_effect_template(match['token'])
    if token is None or token.target_schema is not None:
        return None
    predicate = (ExiledCreatureCardPredicate.CREATURE_CARD
        if match['predicate'].casefold() == 'if it was a creature card'
        else ExiledCreatureCardPredicate.COMMITTED_CREATURE_CARD)
    try:
        recipe = GraveyardExileTokenSpec(predicate, token.effect)
    except (TypeError, ValueError):
        return None
    owner_relation = 'opponent' if match['opponent'] else 'any'
    target = PublicGraveyardCardTargetSpec(PublicGraveyardCardTargetKind.CARD, owner_relation=owner_relation)
    mechanics = ('exile', 'fixed-public-zone-move', 'cr-115-targets', *token.mechanics)
    return 'graveyard-exile-fixed-creature-token-v1', (recipe.effect(),), target.to_target_schema(), mechanics
