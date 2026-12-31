"""Bind the native dual-occurrence counter rule to the existing capability owner."""

from ..native_rules import native
ColorCastLandCounter = native.ColorCastLandCounter
native_color_cast_basic_land_entry_counter = native.native_color_cast_basic_land_entry_counter


CAPABILITY = "trigger.event.color_cast_or_basic_land_subtype_entry_counter"
MECHANIC = "color-cast-or-land-subtype-entry-counter"
DEPENDENCIES = (
    CAPABILITY, "trigger.subscription.fixed_multi_event", "trigger.event.normalized_spell_cast",
    "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "counter.producer.fixed_effect", "target.revalidate_resolution",
)

condition = ColorCastLandCounter.condition
effect = ColorCastLandCounter.effect
target_schema = ColorCastLandCounter.target_schema
runtime_dependencies = ColorCastLandCounter.runtime_dependencies


def parse(text):
    return native_color_cast_basic_land_entry_counter(text)
