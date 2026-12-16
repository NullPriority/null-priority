"""A single target and declared X shared by two ordered controller results."""
from .target_player_query_amounts import target_player_query_value_dependencies
from ..target_player_query_amount_model import (
    TARGET_PLAYER_QUERY_AMOUNT_MECHANIC, TargetPlayerQueryAmountSpec, graveyard_creature_count,
)
from ..replacement.immutable import thaw_value

BODY = ("you draw x cards and you lose x life, where x is the number of creature cards "
        "in target player's graveyard.")


def death_result(body):
    if " ".join(body.casefold().replace("’", "'").split()) != BODY:
        return None
    spec = TargetPlayerQueryAmountSpec(graveyard_creature_count(), schema_version=3)
    effects = (
        {"op": "draw", "player": "$controller", "count": spec.to_dict(), "private": True},
        {"op": "lose_life", "player": "$controller", "amount": spec.to_dict()},
    )
    schema = {"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1}
    return ("death-target-graveyard-draw-loss-v1", effects, schema,
            (TARGET_PLAYER_QUERY_AMOUNT_MECHANIC, "cr-115-targets", "cr-121-drawing-a-card", "cr-119-life"))


def dependencies(effects, schema):
    _, expected, target, _ = death_result(BODY)
    if (thaw_value(schema) != target or type(schema["count"]) is not int
            or thaw_value(effects) != list(expected) or effects[0]["private"] is not True):
        return ()
    try:
        for amount in (effects[0]["count"], effects[1]["amount"]):
            TargetPlayerQueryAmountSpec.from_dict(amount)
    except (TypeError, ValueError):
        return ()
    return (*target_player_query_value_dependencies(effects[0]["count"]), "zone.draw.library_to_hand",
            "life.change.effect", "target.revalidate_resolution", "trigger.placement.apnap")
