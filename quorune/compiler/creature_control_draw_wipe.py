"""Compile a qualifying draw followed by the original creature wipe."""

from . import regex_working_set as re
from ..rules.creature_control_draw_wipe import (
    TEMPLATE, MECHANIC, DESTRUCTION_MECHANICS, draw_query, effects_for,
)


_DRAW_WIPE = re.compile(
    r"Each player who controls (?:a (?P<color>multicolored) creature|a creature with power "
    r"(?P<power>[0-9]+) or greater) draws a card\. Then destroy all creatures\.",
    re.I,
)


def creature_control_draw_wipe_template(text):
    match = _DRAW_WIPE.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    power = int(match["power"]) if match["power"] is not None else None
    return TEMPLATE, effects_for(draw_query(minimum_power=power)), None, (MECHANIC, *DESTRUCTION_MECHANICS)
