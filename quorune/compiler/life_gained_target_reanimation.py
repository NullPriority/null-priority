"""Existing scheduled trigger and reanimation using the live life history target gate."""

from _quorune_rules_native import native_life_gained_reanimation_body

from ..replacement.immutable import FrozenMap
from ..rules.life_gained_target_reanimation import (
    MECHANIC, REANIMATION_MECHANIC, TEMPLATE, end_step_life_gained_condition,
    life_gained_reanimation_effect, life_gained_reanimation_schema,
)


def life_gained_reanimation_trigger_result(binding, body):
    if ((binding.event.value, binding.active_zone) != ("step.begin", "battlefield") or body != binding.body
            or FrozenMap(binding.event_condition or {}) != FrozenMap(end_step_life_gained_condition())
            or not native_life_gained_reanimation_body(" ".join(body.split()))):
        return None
    return (TEMPLATE, (life_gained_reanimation_effect(),), life_gained_reanimation_schema(),
            (REANIMATION_MECHANIC, "cr-115-targets", MECHANIC))
