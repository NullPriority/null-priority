"""Compile a qualifying draw followed by the original creature wipe."""

from . import regex_working_set as re
from ..rules.creature_control_draw_wipe import (
    TEMPLATE, MECHANIC, DESTRUCTION_MECHANICS, draw_query, effects_for,
)


_DRAW_WIPE = re.compile(
    r"Each player who controls (?:a (?P<color>multicolored) creature|a creature with power "
    r"(?P<power>[0-9]+) or greater) draws a card\. Then destroy all creatures\.",
    re.I,
)


def creature_control_draw_wipe_template(text):
    from ..native_rules import native

    material = " ".join(text.split())
    if native.DestructionCompiler.is_target_creature_count_loss_then_wipe(material):
        from ..rules.target_player_query_amounts import (
            TARGET_CREATURE_LOSS_WIPE_MECHANIC, TARGET_CREATURE_LOSS_WIPE_TEMPLATE,
            creature_loss_wipe_effects, creature_loss_wipe_target_schema,
        )

        return (TARGET_CREATURE_LOSS_WIPE_TEMPLATE, creature_loss_wipe_effects(),
                creature_loss_wipe_target_schema(), (TARGET_CREATURE_LOSS_WIPE_MECHANIC, "cr-115-targets"))
    match = _DRAW_WIPE.fullmatch(material)
    if match is None:
        return None
    power = int(match["power"]) if match["power"] is not None else None
    return TEMPLATE, effects_for(draw_query(minimum_power=power)), None, (MECHANIC, *DESTRUCTION_MECHANICS)
