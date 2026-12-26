"""Compile the exact Plains alternative for an own-graveyard Landfall return."""

from ..native_rules import native
native_land_entry_damage_mana_text = native.native_land_entry_damage_mana_text
native_plains_return_text = native.native_plains_return_text
from ..rules.landfall_plains_return import (
    LAND_CONDITION, LANDFALL_DAMAGE_MANA_MECHANIC, LANDFALL_DAMAGE_MANA_TEMPLATE,
    MECHANIC, TEMPLATE, landfall_return_effect, landfall_return_schema,
)


def landfall_plains_return_result(binding, body, *, card_name=None):
    if ((binding.event.value, binding.variant, binding.active_zone) != ("land.enter", "controlled_land", "battlefield")
            or LAND_CONDITION != binding.event_condition or body != binding.body):
        return None
    from . import regex_working_set as re
    from .public_event_binding_spec import public_event_source_subject

    mana = native_land_entry_damage_mana_text(body, re, public_event_source_subject, card_name)
    if mana is not None:
        return (LANDFALL_DAMAGE_MANA_TEMPLATE, mana, None, (LANDFALL_DAMAGE_MANA_MECHANIC, "cr-120-damage")), True
    if not native_plains_return_text(body):
        return None
    return (TEMPLATE, (landfall_return_effect(),), landfall_return_schema(), (MECHANIC, "cr-115-targets")), False
