"""Compile the exact independent return and resolving counter distribution."""

from . import regex_working_set as re
from ..rules.reanimation_counter_allocation import compiled_result


_REANIMATE_AND_DISTRIBUTE = re.compile(
    r"Return target permanent card from your graveyard to the battlefield, then distribute "
    r"four [+]1/[+]1 counters among any number of creatures and/or Vehicles target player controls[.]",
    re.I,
)


def reanimation_allocation_template(text):
    if _REANIMATE_AND_DISTRIBUTE.fullmatch(" ".join(text.split())):
        return compiled_result()
    return None
