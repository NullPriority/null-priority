"""Sealed cast trigger for one revealed nonland permanent and a full shuffle."""
from .announced_permanent_reveal import CAPABILITY

OPERATION = "cast_x_nonland_entry"
MECHANIC = "cast-x-nonland-entry"
DEPENDENCIES = (
    CAPABILITY, "library.select.fixed_controller", "library.shuffle.fixed_controller",
    "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "zone.change.destination_replacement", "attachment.aura.simple_object", "attachment.aura.typed_restriction",
)


def effect():
    return {"op": OPERATION, "schema_version": 1, "player": "$controller"}
