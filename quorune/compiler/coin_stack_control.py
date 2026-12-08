"""Compile the closed printed-order stack coin outcome and optional retarget."""

from ..native_rules import native
from ..rules.coin_stack_control import TEMPLATE, instructions, target_schema


def coin_stack_control_template(text, *, source_is_permanent):
    if source_is_permanent is not False or not native.matches_coin_stack_control(text):
        return None
    return TEMPLATE, instructions(), target_schema(), ("cr-115-targets",)
