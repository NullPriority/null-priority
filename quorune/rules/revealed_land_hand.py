"""Closed fixed public selection for a land and a creature subtype."""
from ..creature_subtypes import CREATURE_SUBTYPES

VERSION = 47


def descriptor(subtype, player="$controller"):
    if type(subtype) is not str or subtype not in CREATURE_SUBTYPES:
        raise ValueError("A creature subtype is required")
    return {"op": "fixed_library_selection", "schema_version": VERSION,
            "player": player, "look_count": 6, "hand_subtype": subtype}


def valid(effect, player="$controller"):
    subtype = effect.get("hand_subtype")
    return (type(subtype) is str and subtype in CREATURE_SUBTYPES
            and type(effect.get("schema_version")) is int and type(effect.get("look_count")) is int
            and dict(effect) == descriptor(subtype, player))
