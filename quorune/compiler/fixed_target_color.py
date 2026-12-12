"""Lower a fixed color setting for one spell or permanent."""

from . import regex_working_set as re

from ..resolution_characteristic_model import (
    CHARACTERISTIC_OPERATION, FIXED_TARGET_COLOR_MECHANIC, FIXED_TARGET_COLOR_VERSION,
    fixed_target_color_schema,
)


_COLORS = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}
_INSTRUCTION = re.compile(
    r"Target (?:spell or permanent|permanent or spell) becomes "
    r"(?P<color>white|blue|black|red|green|colorless)(?P<temporary> until end of turn)?\.?",
    re.IGNORECASE,
)


def fixed_target_color_template(text):
    if "the color of your choice" in text.casefold():
        selected = re.fullmatch(
            r"Target (creature|permanent|spell or permanent|permanent you control) becomes the color of your choice"
            r"( until end of turn)?\.", " ".join(text.split()), re.I,
        )
        if selected is None:
            return None
        from ..resolution_color_model import TARGET_COLOR_SCOPE_MECHANIC, targeted_color_choice
        from .direct_target import direct_permanent_target_spec

        subject = selected[1].casefold()
        if bool(selected[2]) == (subject == "permanent you control"):
            return None
        if subject == "spell or permanent":
            schema = fixed_target_color_schema()
        else:
            spec = direct_permanent_target_spec("target " + subject)
            if spec is None:
                return None
            schema = spec.to_target_schema()
        choice = targeted_color_choice("until_end_of_turn" if selected[2] else "zone_object")
        return ("target-color-choice-v1", (choice,), schema,
                (TARGET_COLOR_SCOPE_MECHANIC, "cr-611-continuous-effects", "cr-115-targets"))
    match = _INSTRUCTION.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    color = _COLORS.get(match["color"].casefold())
    effect = {"op": CHARACTERISTIC_OPERATION, "schema_version": FIXED_TARGET_COLOR_VERSION,
              "card": "$target.0", "colors": [color] if color else [],
              "duration": "until_end_of_turn" if match["temporary"] else "zone_object"}
    return ("fixed-spell-or-permanent-color-v1", (effect,), fixed_target_color_schema(),
            (FIXED_TARGET_COLOR_MECHANIC, "cr-611-continuous-effects", "cr-115-targets"))
