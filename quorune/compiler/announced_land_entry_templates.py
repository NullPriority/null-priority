"""Lower a shared announced quantity for ordered damage and owned land entry."""

from . import regex_working_set as re
from ..private_hand_entry_model import PRIVATE_HAND_COLLECTION_MECHANICS
from ..rules.announced_land_entry import (
    TEMPLATE, announced_land_entry_effect, announced_land_entry_node_capabilities,
)


_DAMAGE_AND_ENTRY = re.compile(
    r"(?P<damage>.+? deals X damage to (?:any target|target creature)\.) "
    r"(?:Then )?(?:you may )?put up to X land cards from your (?:hand and/or graveyard|graveyard and/or hand) "
    r"onto the battlefield tapped\.",
    re.I,
)


def announced_land_entry_spell_compiler(fallback):
    def compile_spell(text, **context):
        match = _DAMAGE_AND_ENTRY.fullmatch(" ".join(text.split()))
        if match is not None:
            template, damage, target, mechanics = fallback(match["damage"], **context)
            effects = (*damage, announced_land_entry_effect())
            if template is not None and announced_land_entry_node_capabilities(effects, target, None):
                return TEMPLATE, effects, target, (*mechanics, *PRIVATE_HAND_COLLECTION_MECHANICS)
        return fallback(text, **context)

    return compile_spell
