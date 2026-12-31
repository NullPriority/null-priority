from __future__ import annotations

"""Closed static devotion adjustments and existing current-quantity grammar."""

from . import regex_working_set as re

from ..devotion import DEVOTION_CAPABILITY, DEVOTION_EVENT, DEVOTION_MODIFIER_HANDLER
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .descriptor_template_common import descriptor_envelope


def fixed_devotion_increase_handler(text: str):
    match=re.fullmatch(rf'Your devotion to each color and each combination of colors is increased by (?P<amount>{FIXED_COUNT_PATTERN})\.?',text.strip(),re.I)
    if match is None:return None
    amount=fixed_number(match['amount'])
    if not 1<=amount<=10:return None
    return 'fixed-devotion-increase-v1', descriptor_envelope(
        DEVOTION_MODIFIER_HANDLER,
        DEVOTION_EVENT,
        amount=amount,
    ), (DEVOTION_CAPABILITY,)
