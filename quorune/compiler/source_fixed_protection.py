from __future__ import annotations

"""One printed fixed color grants protection to the source incarnation."""

from . import regex_working_set as re

from ..rules.source_references import SourceReferenceSpec
from .source_protection_choices import source_color_protection_effect


MECHANIC = 'temporary-source-fixed-protection'
CAPABILITY = 'continuous.resolution.source_fixed_protection'


def source_fixed_protection_template(text, *, source_is_permanent, source_card_types, source_name):
    if source_is_permanent is not True or 'creature' not in {str(x).casefold() for x in source_card_types}:
        return None
    subject = rf'(?:this creature|{SourceReferenceSpec(source_name).regex_pattern})' if source_name else r'this creature'
    normalized = ' '.join(text.strip().split())
    match = re.fullmatch(rf'{subject} gains protection from (?P<color>white|blue|black|red|green) until end of turn\.?',
        normalized, re.I)
    if match is not None:
        effect = source_color_protection_effect(match['color'].title())
        return 'temporary-source-fixed-protection-v1', (effect,), None, (MECHANIC, 'protection', 'cr-611-continuous-effects')
    combo = re.fullmatch(
        rf'{subject} gains (?P<keyword>flying) and protection from '
        r'(?P<color1>white|blue|black|red|green) and from (?P<color2>white|blue|black|red|green) '
        r'until end of turn\.?',
        normalized, re.I,
    )
    if combo is not None:
        c1, c2 = combo['color1'].title(), combo['color2'].title()
        if c1 == c2:
            return None
        from ..ability_fragments import ability_fragment_to_dict, parse_protection_line
        fragments = parse_protection_line(f'Protection from {c1} and from {c2}')
        keyword = combo['keyword'].title()
        effect = {
            "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 7,
            "card": "$source.zone_object", "keywords": [keyword],
            "ability_fragments": [ability_fragment_to_dict(fragment) for fragment in fragments],
            "exclude_source": False, "printed_only": False,
        }
        return (
            'temporary-source-fixed-protection-v1', (effect,), None,
            (MECHANIC, 'protection', 'cr-611-continuous-effects', keyword.casefold()),
        )
    return None


def each_color_protection_template(text):
    from ..rules.temporary_ability_grant import (
        TEMPORARY_QUOTED_GRANT_MECHANIC, each_color_protection_instruction,
    )

    match = re.fullmatch(
        r"(?P<subject>target|each) creature you control gains protection from each color until end of turn\.",
        " ".join(text.split()), re.I,
    )
    if match is None:
        return None
    targeted = match["subject"].casefold() == "target"
    instruction, schema = each_color_protection_instruction(targeted=targeted)
    mechanics = (TEMPORARY_QUOTED_GRANT_MECHANIC, "protection", "cr-611-continuous-effects")
    return ("temporary-each-color-protection-v1", (instruction,), schema,
            (*mechanics, *(("cr-115-targets",) if targeted else ())))
