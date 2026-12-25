from __future__ import annotations

"""Compile the complete colored-only optional life-cost declaration."""

from . import regex_working_set as re

from ..rules.optional_life_cost_model import (
    BLACK_PHYREXIAN_LIFE_CAPABILITY, BLACK_PHYREXIAN_LIFE_HANDLER,
    OPTIONAL_LIFE_COST_CAPABILITY, OPTIONAL_LIFE_COST_EVENT, OPTIONAL_LIFE_COST_HANDLER,
    BlackToPhyrexianLifeSpec, OptionalLifeColorReductionSpec,
)
from .descriptor_template_common import descriptor_envelope

_COLORS = {'white': 'W', 'blue': 'U', 'black': 'B', 'red': 'R', 'green': 'G'}
_DECLARATION = re.compile(
    r'^As an additional cost to cast (?P<color>white|blue|black|red|green) permanent spells, you may pay 2 life\. '
    r'Those spells cost \{(?P<symbol>[WUBRG])\} less to cast if you paid life this way\. '
    r'This effect reduces only the amount of (?P=color) mana you pay\.?$', re.IGNORECASE)
_BLACK_PHYREXIAN_DECLARATION = re.compile(
    r'^For each \{B\} in a cost, you may pay 2 life rather than pay that mana\.?$', re.IGNORECASE)


def optional_life_color_reduction_template(text):
    normalized = text.strip()
    if _BLACK_PHYREXIAN_DECLARATION.fullmatch(normalized):
        from ..rules.capabilities import load_default_capability_registry

        if load_default_capability_registry().capability(BLACK_PHYREXIAN_LIFE_CAPABILITY) is None:
            return None
        spec = BlackToPhyrexianLifeSpec()
        return ('black-to-phyrexian-life-v1',
            descriptor_envelope(
                BLACK_PHYREXIAN_LIFE_HANDLER,
                OPTIONAL_LIFE_COST_EVENT,
                requires_complete_card_program=True,
                cost=spec.to_dict(),
            ),
            (BLACK_PHYREXIAN_LIFE_CAPABILITY, 'casting.additional_cost.fixed_life_payment'))
    match = _DECLARATION.fullmatch(normalized)
    if match is None or _COLORS[match['color'].casefold()] != match['symbol'].upper():
        return None
    spec = OptionalLifeColorReductionSpec(match['symbol'].upper())
    return ('optional-life-colored-reduction-v1',
        descriptor_envelope(
            OPTIONAL_LIFE_COST_HANDLER,
            OPTIONAL_LIFE_COST_EVENT,
            requires_complete_card_program=True,
            cost=spec.to_dict(),
        ),
        (OPTIONAL_LIFE_COST_CAPABILITY, 'casting.additional_cost.fixed_life_payment'))
