"""Existing scheduled trigger and reanimation using the live life history target gate."""

from ..native_rules import native
native_life_gained_reanimation_body = native.native_life_gained_reanimation_body
native_mandatory_life_gained_reanimation_body = native.native_mandatory_life_gained_reanimation_body

from ..controller_creature_keyword_absence import is_controller_end_step_schedule
from ..replacement.immutable import FrozenMap
from ..rules.life_gained_target_reanimation import (
    MANDATORY_TEMPLATE, MECHANIC, REANIMATION_MECHANIC, TEMPLATE, end_step_life_gained_condition,
    life_gained_reanimation_effect, life_gained_reanimation_schema,
)


def life_gained_reanimation_trigger_result(binding, body):
    if (binding.event.value, binding.active_zone) != ("step.begin", "battlefield") or body != binding.body:
        return None
    material = " ".join(body.split())
    mandatory = is_controller_end_step_schedule(binding.event_condition)
    if mandatory:
        if not native_mandatory_life_gained_reanimation_body(material):
            return None
    elif (FrozenMap(binding.event_condition or {}) != FrozenMap(end_step_life_gained_condition())
            or not native_life_gained_reanimation_body(material)):
        return None
    return (MANDATORY_TEMPLATE if mandatory else TEMPLATE, (life_gained_reanimation_effect(),),
            life_gained_reanimation_schema(mandatory=mandatory),
            (REANIMATION_MECHANIC, "cr-115-targets", MECHANIC))
