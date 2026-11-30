"""Compile the scoped graveyard-play and destination replacement pair."""

from . import regex_working_set as re
from ..replacement.immutable import thaw_value
from ..rules.owned_graveyard_turn_play import (
    INSTRUCTION, MECHANIC, TEMPLATE, ROOM_CAST_INSTRUCTION, ROOM_CAST_TEMPLATE,
)


_PRINTED = re.compile(r"Until end of turn, you may play lands and cast spells from your graveyard\."
                      r" If a card would be put into your graveyard from anywhere this turn, exile that card instead\.",
                      re.IGNORECASE)


def owned_graveyard_turn_play_template(text):
    if _PRINTED.fullmatch(" ".join(text.split())) is None:
        return None
    return TEMPLATE, (thaw_value(INSTRUCTION),), None, (MECHANIC,)


_ROOM_PRINTED = re.compile(
    r"You may cast spells from your graveyard this turn, and if a card would be put into "
    r"your graveyard from anywhere this turn, exile it instead\.", re.IGNORECASE,
)


def owned_graveyard_turn_cast_door_template(binding, body):
    from .room_bindings import OWN_DOOR_VARIANT

    if (binding.variant != OWN_DOOR_VARIANT or body != binding.body
            or _ROOM_PRINTED.fullmatch(" ".join(body.split())) is None):
        return None
    return ROOM_CAST_TEMPLATE, (thaw_value(ROOM_CAST_INSTRUCTION),), None, (MECHANIC,)
