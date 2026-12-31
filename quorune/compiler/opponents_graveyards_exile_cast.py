"""Compile the complete opponent graveyard exile and cast instruction."""

from . import regex_working_set as re
from ..replacement.immutable import thaw_value
from ..rules.opponents_graveyards_exile_cast import (
    INSTRUCTION, MECHANIC, TARGET_INSTRUCTION, TARGET_TEMPLATE, TEMPLATE,
)

_TEXT = re.compile(
    r"Exile all opponents['’] graveyards\. You may cast spells from among those cards this turn, "
    r"and mana of any type can be spent to cast them\. At the beginning of the next end step, "
    r"if any of those cards remain exiled, return them to their owners['’] graveyards\.", re.I,
)
_TARGET_TEXT = re.compile(
    r"Exile target instant or sorcery card from an opponent['’]s graveyard\. "
    r"You may cast (?:it|that card) this turn, and mana of any type can be spent to cast "
    r"(?:it|that spell)\. If that spell would be put into a graveyard, exile it instead\.",
    re.I,
)


def opponents_graveyards_exile_cast_template(text):
    normalized = " ".join(text.split())
    if _TEXT.fullmatch(normalized) is not None:
        return TEMPLATE, (thaw_value(INSTRUCTION),), None, (MECHANIC,)
    if _TARGET_TEXT.fullmatch(normalized) is not None:
        from ..rules.graveyard_card_targets import targeted_graveyard_cast_instruction_schema

        return (
            TARGET_TEMPLATE,
            (thaw_value(TARGET_INSTRUCTION),),
            targeted_graveyard_cast_instruction_schema("opponent"),
            (MECHANIC, "cr-115-targets"),
        )
    return None
