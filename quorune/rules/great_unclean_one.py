"""Great Unclean One: create tokens for each opponent with less life than you."""

from __future__ import annotations

from collections.abc import Mapping

from ..replacement.immutable import thaw_value
from ..rules.influence import opponents_for


CAPABILITY = "token.creation.per_opponent_less_life"
OPERATION = "create_tokens_per_opponent_less_life"
MECHANIC = "create-tokens-per-opponent-less-life"
HANDLER_ID = "choice.token.per-opponent-less-life.v1"
DEPENDENCIES = (
    CAPABILITY,
    "life.change.effect",
    "token.creation.fixed_definition",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

COLOR_CODES = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}


def token_effect_spec(
    *,
    name: str,
    power: str,
    toughness: str,
    color_code: str,
    subtype: str,
) -> dict[str, object]:
    return {
        "op": OPERATION,
        "schema_version": 1,
        "player": "$controller",
        "name": name,
        "power": power,
        "toughness": toughness,
        "color": color_code,
        "subtype": subtype,
    }


def opponents_with_less_life(query, controller: str) -> int:
    """Count active opponents whose current life total is strictly less than controller's."""
    controller_life = query.player_life(controller)
    team_groups = getattr(query, "team_groups", None)
    if team_groups:
        opponents = opponents_for(query.active_seats, controller, tuple(tuple(g) for g in team_groups))
    else:
        opponents = tuple(seat for seat in query.active_seats if seat != controller)
    return sum(1 for seat in opponents if query.player_life(seat) < controller_life)


def validate_token_effect(effect: Mapping[str, object]) -> dict[str, object]:
    data = thaw_value(effect)
    if (
        not isinstance(data, Mapping)
        or data.get("op") != OPERATION
        or type(data.get("schema_version")) is not int
        or data["schema_version"] != 1
        or any(
            type(data.get(field)) is not str or not data[field]
            for field in ("player", "name", "power", "toughness", "color", "subtype")
        )
        or data["color"] not in {"W", "U", "B", "R", "G"}
    ):
        raise ValueError("Malformed Great Unclean One token effect")
    return dict(data)
