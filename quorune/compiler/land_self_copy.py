"""Compile the complete land-copy activation with its copiable exception."""

from ..rules.land_self_copy import (
    LAND_SELF_COPY_TEMPLATE, is_land_self_copy_cost, land_self_copy_effect, land_self_copy_target_schema,
)
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .activated_costs import activated_ability_cost


def land_self_copy_template(ability, *, source_name, text, public_timing):
    if (ability.zones != ("battlefield",) or public_timing is not None or ability.mana_ability
            or ability.sorcery_speed or ability.activation_conditions or ability.activation_limit is not None):
        return None
    source = SourceReferenceSpec(source_name).regex_pattern
    if (not re.fullmatch(rf"(?:{source}|this land) becomes a copy of target land, except it has this ability\.",
                        " ".join(text.split()), re.IGNORECASE)
            or not is_land_self_copy_cost(activated_ability_cost(ability))):
        return None
    return LAND_SELF_COPY_TEMPLATE, (land_self_copy_effect(),), land_self_copy_target_schema(), (
        "cr-115-targets",
    )
