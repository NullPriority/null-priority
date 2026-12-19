"""Target opponent loses half their life rounded up; if kicked, controller gains the actual life lost."""

from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

from ..errors import GameRuleError
from ..fractional_quantity_model import HALF_LIFE_CAPABILITY, HALF_LIFE_MECHANIC, HALF_LIFE_OPERATION, HalfQuantitySpec
from ..life_state import LifeChange
from ..replacement.immutable import thaw_value
from ..resolution_conditions import CAST_FACT_CONDITION_CAPABILITY, CAST_FACT_CONDITION_MECHANIC

FIELD = "half_life_kicked_gain"
VERSION = 116
TEMPLATE = "half-player-life-kicked-gain-v1"
TARGET_OPPONENT = {
    "zones": ["player"],
    "categories": ["player"],
    "player_relation": "opponent",
    "count": 1,
}
DEPENDENCIES = (
    HALF_LIFE_CAPABILITY,
    "life.change.effect",
    "target.revalidate_resolution",
    CAST_FACT_CONDITION_CAPABILITY,
)
_RUNTIME_FIELDS = frozenset({"_runtime_source", "_replacement_selections", "reason"})
_PATTERN = re.compile(
    r"Target opponent loses half their life, rounded up\. "
    r"If this spell was kicked, you gain life equal to the life lost this way\.",
    re.IGNORECASE,
)


def half_life_kicked_gain_effect(
    *,
    player: str = "$target.0",
    cast_fact: str | bool = "$context.kicked",
) -> dict[str, Any]:
    return {
        "op": HALF_LIFE_OPERATION,
        "player": player,
        "amount": HalfQuantitySpec("up").to_dict(),
        "cast_fact": cast_fact,
        FIELD: {"schema_version": VERSION},
    }


def validate_half_life_kicked_gain(
    effect: Mapping[str, Any],
    *,
    materialized: bool = False,
) -> tuple[str, bool | str]:
    if (
        not isinstance(effect, Mapping)
        or set(effect) - _RUNTIME_FIELDS != {"op", "player", "amount", "cast_fact", FIELD}
        or effect.get("op") != HALF_LIFE_OPERATION
    ):
        raise ValueError("Half-life kicked gain descriptor is malformed")
    marker = effect.get(FIELD)
    if (
        not isinstance(marker, Mapping)
        or set(marker) != {"schema_version"}
        or type(marker.get("schema_version")) is not int
        or marker["schema_version"] != VERSION
    ):
        raise ValueError("Half-life kicked gain marker is malformed")
    fraction = HalfQuantitySpec.from_dict(effect.get("amount"))
    if fraction != HalfQuantitySpec("up"):
        raise ValueError("Half-life kicked gain requires rounded-up half quantity")
    player = effect.get("player")
    cast_fact = effect.get("cast_fact")
    if not materialized:
        if player != "$target.0" or cast_fact != "$context.kicked":
            raise ValueError("Half-life kicked gain requires $target.0 and $context.kicked")
    else:
        if type(player) is not str or not player or player.startswith("$"):
            raise ValueError("Resolved half-life kicked gain requires a bound player")
        if type(cast_fact) is not bool:
            raise ValueError("Resolved half-life kicked gain requires a boolean cast_fact")
    return player, cast_fact


def half_life_kicked_gain_template(text: str):
    if _PATTERN.fullmatch(" ".join(text.strip().split())) is None:
        return None
    return (
        TEMPLATE,
        (half_life_kicked_gain_effect(),),
        dict(TARGET_OPPONENT),
        (HALF_LIFE_MECHANIC, "cr-119-life", "cr-115-targets", CAST_FACT_CONDITION_MECHANIC),
    )


def half_life_kicked_gain_node_capabilities(
    effects,
    target_schema,
    mechanics,
) -> tuple[str, ...]:
    required_mechs = {HALF_LIFE_MECHANIC, "cr-119-life", "cr-115-targets", CAST_FACT_CONDITION_MECHANIC}
    if (
        len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or not required_mechs.issubset(mechanics)
        or thaw_value(target_schema) != TARGET_OPPONENT
    ):
        return ()
    try:
        validate_half_life_kicked_gain(effects[0])
    except (TypeError, ValueError):
        return ()
    return DEPENDENCIES


def apply_half_life_kicked_gain(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str,
) -> int:
    from ..effect_runtime.life_effects import _commit, _result

    try:
        player, kicked = validate_half_life_kicked_gain(effect, materialized=True)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if player not in host.active_seats:
        raise GameRuleError("Fractional life requires an active represented player")
    fraction = HalfQuantitySpec("up")
    loss_amount = fraction.amount(host.state.players[player].life)
    prepared_loss = _commit(host, (LifeChange(player, -loss_amount),), effect=effect, actor=actor, reason=reason)
    loss_result = _result(prepared_loss)
    actual_loss = loss_result.for_player(player).resolved_loss
    host._log(
        actor,
        "effect.life",
        "Fractional life loss resolved.",
        {
            "players": [player],
            "deltas": {player: loss_result.for_player(player).delta},
            "fraction": fraction.to_dict(),
            **loss_result.to_dict(),
        },
        importance=2,
        changed_players=list(loss_result.changed_players),
    )
    if kicked and actual_loss > 0:
        gain_effect = {"op": "life", "player": actor, "delta": actual_loss}
        prepared_gain = _commit(host, (LifeChange(actor, actual_loss),), effect=gain_effect, actor=actor, reason=reason)
        gain_result = _result(prepared_gain)
        host._log(
            actor,
            "effect.life",
            "Kicked half-life gain resolved.",
            {
                "players": [actor],
                "deltas": {actor: gain_result.for_player(actor).delta},
                "actual_life_lost": actual_loss,
                **gain_result.to_dict(),
            },
            importance=2,
            changed_players=list(gain_result.changed_players),
        )
    return actual_loss
