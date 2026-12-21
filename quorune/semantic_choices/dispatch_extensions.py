"""Choice handler extensions for additive semantic choice modules."""
from __future__ import annotations


def extension_choice_handlers():
    from .protection_choice_and_phyrexian_cast_burn import (
        PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_CHOICE_HANDLERS,
    )
    from .tahngarth_first_mate import TAHNGARTH_FIRST_MATE_CHOICE_HANDLERS

    return (
        *PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_CHOICE_HANDLERS,
        *TAHNGARTH_FIRST_MATE_CHOICE_HANDLERS,
    )
