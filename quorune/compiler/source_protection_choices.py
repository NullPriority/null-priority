from __future__ import annotations

"""One resolution-time color choice for the source creature incarnation."""

from . import regex_working_set as re

from ..ability_fragments import ability_fragment_to_dict, parse_protection_line
from ..rules.source_references import SourceReferenceSpec

MECHANIC = "temporary-source-protection-choice"
CAPABILITY = "continuous.resolution.source_protection_choice"
COLORS = (("W", "White"), ("U", "Blue"), ("B", "Black"), ("R", "Red"), ("G", "Green"))


def source_color_protection_effect(word):
    fragment, = parse_protection_line('Protection from ' + word)
    return {"op": "apply_source_characteristics_until_end_of_turn", "schema_version": 7,
        "card": "$source.zone_object", "keywords": [],
        "ability_fragments": [ability_fragment_to_dict(fragment)],
        "exclude_source": False, "printed_only": False}


def source_color_choice(bonus):
    from .fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate

    return {"op": "choose_option", "player": "$controller", "prompt": "Choose a color.",
            "options": [{"id": symbol, "label": word} for symbol, word in COLORS],
            "then_by_choice": {symbol: list(FixedSourceCharacteristicsTemplate(
                source_kind="creature", set_colors=(symbol,), power=bonus, toughness=bonus,
            ).effects) for symbol, _ in COLORS}}


def source_protection_choice_template(text, *, source_is_permanent, source_card_types, source_name):
    material = " ".join(text.strip().split())
    if source_is_permanent is False and material.casefold().startswith("choose a color. white creatures"):
        from ..native_rules import native
        OutcomeTemplates = native.OutcomeTemplates
        from ..rules.source_protection_choice_shapes import white_creature_protection_choice

        if OutcomeTemplates.white_creature_protection_spell_text(material):
            return ("white-creature-protection-choice-v1", (white_creature_protection_choice(),),
                    None, ("protection", "cr-611-continuous-effects"))
    if (
        source_is_permanent is False
        and material.casefold() == "choose a color. creatures you control gain protection from the chosen color until end of turn."
    ):
        from ..rules.source_protection_choice_shapes import white_creature_protection_choice

        return ("controlled-creature-protection-choice-v1", (white_creature_protection_choice(white_only=False),),
                None, ("protection", "cr-611-continuous-effects"))
    if source_is_permanent is not True or "creature" not in {str(value).casefold() for value in source_card_types}:
        return None
    subject = rf"(?:this creature|{SourceReferenceSpec(source_name).regex_pattern})" if source_name else r"this creature"
    color = re.fullmatch(rf"{subject} (?P<bonus>gets \+1/\+1 and )?becomes the color of your choice until end of turn\.",
                         material, re.I)
    if color:
        from .fixed_target_effect_sequences import FIXED_SOURCE_CHARACTERISTIC_MECHANIC

        choice = source_color_choice(1 if color["bonus"] else 0)
        return ("temporary-source-color-choice-v1", (choice,), None,
                (FIXED_SOURCE_CHARACTERISTIC_MECHANIC, "cr-611-continuous-effects"))
    if re.fullmatch(rf"{subject} gains protection from the color of your choice until end of turn\.?",
                    material, re.I) is None:
        return None
    branches = {}
    for symbol, word in COLORS:
        branches[symbol] = [source_color_protection_effect(word)]
    effect = {"op": "choose_option", "player": "$controller", "prompt": "Choose a protection color.",
        "options": [{"id": symbol, "label": word} for symbol, word in COLORS], "then_by_choice": branches}
    return "temporary-source-protection-choice-v1", (effect,), None, (MECHANIC, "protection", "cr-611-continuous-effects")
