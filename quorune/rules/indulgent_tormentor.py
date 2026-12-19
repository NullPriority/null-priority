"""Indulgent Tormentor: draw a card unless target opponent sacrifices a creature or pays life."""

from __future__ import annotations

from collections.abc import Mapping

from ..replacement.immutable import thaw_value


CAPABILITY = "effect.unless.target_opponent_sacrifice_or_pay_life"
OPERATION = "draw_unless_opponent_sacrifice_or_pay_life"
MECHANIC = "draw-unless-opponent-sacrifice-or-pay-life"
HANDLER_ID = "choice.unless.opponent-sacrifice-or-pay-life.v1"
DEPENDENCIES = (
    CAPABILITY,
    "choice.affected_player.fixed_sacrifice",
    "life.change.effect",
    "zone.draw.library_to_hand",
    "target.revalidate_resolution",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)


def target_schema() -> dict[str, object]:
    return {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": "opponent",
        "count": 1,
    }


def effect_spec(*, life_amount: int = 3, draw_count: int = 1) -> dict[str, object]:
    return {
        "op": OPERATION,
        "schema_version": 1,
        "player": "$target.0",
        "drawer": "$controller",
        "life_amount": life_amount,
        "draw_count": draw_count,
    }


def bind(host, item, raw_effect: Mapping[str, object]) -> dict[str, object]:
    if raw_effect.get("op") != OPERATION:
        return dict(raw_effect)
    if (
        item.kind != "triggered_ability"
        or item.context.get("currently_resolving") is not True
        or len(item.targets) != 1
        or not isinstance(item.targets[0], str)
        or item.targets[0] not in host.state.players
    ):
        raise ValueError("Indulgent Tormentor trigger requires its revalidated target opponent")
    opponent = item.targets[0]
    life_amount = raw_effect.get("life_amount")
    draw_count = raw_effect.get("draw_count")
    if (
        type(life_amount) is not int or life_amount < 1
        or type(draw_count) is not int or draw_count < 1
    ):
        raise ValueError("Indulgent Tormentor amounts must be positive integers")
    return {
        "op": OPERATION,
        "schema_version": 1,
        "player": opponent,
        "drawer": item.controller,
        "life_amount": life_amount,
        "draw_count": draw_count,
    }


def validate_bound_effect(effect: Mapping[str, object]) -> dict[str, object]:
    data = thaw_value(effect)
    if (
        not isinstance(data, Mapping)
        or data.get("op") != OPERATION
        or type(data.get("schema_version")) is not int
        or data["schema_version"] != 1
        or type(data.get("player")) is not str
        or not data["player"]
        or type(data.get("drawer")) is not str
        or not data["drawer"]
        or type(data.get("life_amount")) is not int
        or data["life_amount"] < 1
        or type(data.get("draw_count")) is not int
        or data["draw_count"] < 1
    ):
        raise ValueError("Malformed bound Indulgent Tormentor effect")
    return dict(data)
