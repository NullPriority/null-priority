"""Lower the represented added token batch after an announced-X minimum."""

from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC
from ..rules.announced_x_token_threshold import TEMPLATE, announced_x_token_threshold_effect


def announced_x_token_threshold_template(text):
    from ..native_rules import native
    native_announced_token_threshold_match = native.native_announced_token_threshold_match

    if not native_announced_token_threshold_match(text):
        return None
    return TEMPLATE, (announced_x_token_threshold_effect(),), None, (
        RESOLUTION_CONDITION_MECHANIC, "cr-111-tokens", "vigilance", "flying",
    )
