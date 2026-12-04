"""Compile the exact Plains alternative for an own-graveyard Landfall return."""

from ..rules.landfall_plains_return import (
    LAND_CONDITION, MECHANIC, TEMPLATE, landfall_return_effect, landfall_return_schema,
)


def landfall_plains_return_result(binding, body):
    if ((binding.event.value, binding.variant, binding.active_zone) != ("land.enter", "controlled_land", "battlefield")
            or LAND_CONDITION != binding.event_condition or body != binding.body
            or " ".join(body.split()).casefold() != (
                "you may return target nonland permanent card from your graveyard to your hand. "
                "if that land is a plains, you may return that nonland permanent card to the battlefield instead."
            )):
        return None
    return (TEMPLATE, (landfall_return_effect(),), landfall_return_schema(), (MECHANIC, "cr-115-targets")), False
