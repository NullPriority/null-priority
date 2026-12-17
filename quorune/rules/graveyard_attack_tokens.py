"""Permanent attacking tokens scaled by the controller's graveyard."""
from collections.abc import Mapping

from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY, PUBLIC_QUERY_AMOUNT_KIND
from ..replacement.immutable import FrozenMap
from .attacking_token_results import ATTACKING_TOKEN_MECHANIC, ATTACKING_TOKEN_OPERATION, attacking_token_result_closure
from .graveyard_mobilize import creature_card_count


def effect():
    return {
        "op": ATTACKING_TOKEN_OPERATION, "player": "$controller",
        "quantity": creature_card_count().to_dict(), "name": "Wolf Token",
        "characteristics": {"type_line": "Token Creature — Wolf", "literal_token_name_version": 1,
                            "power": "2", "toughness": "2", "colors": ["G"]},
        "tapped": True, "token_entry_version": 1,
    }


def uses_count(value):
    return (isinstance(value, Mapping) and value.get("op") == ATTACKING_TOKEN_OPERATION
            and value.get("token_entry_version") == 1 and isinstance(value.get("quantity"), Mapping)
            and value["quantity"].get("kind") == PUBLIC_QUERY_AMOUNT_KIND)


def closure(value):
    if (type(value.get("token_entry_version")) is not int or value.get("tapped") is not True
            or FrozenMap(value) != FrozenMap(effect())):
        raise ValueError("Expected the controller's graveyard creature count and tapped attacking Wolves")
    required, mechanics = attacking_token_result_closure({**effect(), "quantity": 1})
    return (*required, PUBLIC_QUERY_AMOUNT_CAPABILITY), mechanics


def result_for(body):
    if " ".join(body.split()).casefold().replace("’", "'") != (
        "create a 2/2 green wolf creature token that's tapped and attacking "
        "for each creature card in your graveyard."
    ):
        return None
    value = effect()
    return ("graveyard-creature-attack-wolves-v1", (value,), None,
            (ATTACKING_TOKEN_MECHANIC, *sorted(closure(value)[1])))
