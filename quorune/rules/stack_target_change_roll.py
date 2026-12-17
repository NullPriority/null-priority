from __future__ import annotations

"""Resolve one power-adjusted d20 before the ordinary stack target choices."""

from ..public_characteristic_aggregate_model import CONTROLLED_CREATURES_POWER_QUERY, PublicCharacteristicAggregateSpec
from ..public_characteristic_aggregates import current_public_characteristic_aggregate
from ..stack_target_change_model import (
    COPY_AFTER_RETARGET,
    POWER_ADJUSTED_RETARGET_ROLL,
    OptionalStackTargetChangeSpec,
    matches_announced_stack_target,
    power_adjusted_retarget_roll,
)
from .night_shift_dice import roll_adjusted_game_die


_GREATEST_POWER = PublicCharacteristicAggregateSpec(
    "power", "maximum", "source_controller", CONTROLLED_CREATURES_POWER_QUERY,
)


def bind_power_adjusted_retarget_roll(host, item, effect, *, instruction_pointer):
    if (type(effect.get(POWER_ADJUSTED_RETARGET_ROLL)) is not int
            or dict(effect) != power_adjusted_retarget_roll()
            or item.kind not in {"spell", "spell_copy"}
            or item.context.get("currently_resolving") is not True
            or len(item.targets) != 1):
        raise ValueError("Power-adjusted target selection requires its exact resolving spell")
    target = next((row for row in host.state.stack if row.ref == item.targets[0] and row.ref != item.ref), None)
    if target is None or not matches_announced_stack_target(target):
        return None
    controller = item.controller
    modifier = current_public_characteristic_aggregate(host, controller, _GREATEST_POWER)
    occurrence = roll_adjusted_game_die(
        host, item, sides=20, count=1, instruction_pointer=instruction_pointer,
        adjustment=modifier, report_modifier=True,
    )
    result = max(0, occurrence.single_result)
    if not result:
        return None
    change, = OptionalStackTargetChangeSpec(True).effects
    change["stack"] = target.ref
    if result >= 15:
        change[COPY_AFTER_RETARGET] = True
    return change
