"""Compose the existing fixed removal with the exact paid Convoke follow-up."""

from ..native_rules import native
from ..rules.convoked_connive import MECHANIC, TEMPLATE, effects, target_schema


def convoked_connive_template(text):
    pieces = " ".join(text.split()).split(". ", 1)
    if (len(pieces) != 2 or pieces[0].casefold() != "destroy target creature or planeswalker"
            or not native.matches_convoked_connive_result(pieces[1])):
        return None
    return TEMPLATE, effects(), target_schema(), ("fixed-effect-clause-sequence", MECHANIC)
