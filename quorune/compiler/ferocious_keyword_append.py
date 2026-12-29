"""Compose the existing keyword leaves with one printed same-target Ferocious result."""

from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC, RESOLUTION_CONDITION_OPERATION
from ..rules.ferocious_keyword_append import (
    FATEFUL_HOUR_KEYWORD_TEMPLATE,
    FEROCIOUS_KEYWORD_TEMPLATE,
    INFUSION_KEYWORD_TEMPLATE,
    SPELL_MASTERY_KEYWORD_TEMPLATE,
    ferocious_keyword_append_capabilities,
)
from . import regex_working_set as re
from .public_state_queries import fixed_public_state_condition


_KEYWORD_APPEND = re.compile(
    r"(?P<prefix>Target creature gains double strike until end of turn\.) "
    r"Ferocious — That creature also (?P<child>gains trample until end of turn) "
    r"if (?P<condition>you control a creature with power 4 or greater)\.",
    re.I,
)
_SPELL_MASTERY_APPEND = re.compile(
    r"(?P<prefix>Creatures you control get \+[0-9]+/\+[0-9]+ until end of turn\.) "
    r"Spell mastery — If (?P<condition>there are two or more instant and/or sorcery cards in your graveyard), "
    r"those creatures also (?P<child>gain vigilance until end of turn)\."
    r"(?: \(Attacking doesn['’]t cause them to tap\.\))?",
    re.I,
)
_FATEFUL_HOUR_APPEND = re.compile(
    r"(?P<prefix>Creatures you control get \+[0-9]+/\+[0-9]+ until end of turn\.) "
    r"Fateful hour — If (?P<condition>you have 5 or less life), "
    r"those creatures (?P<child>gain indestructible until end of turn)\."
    r'(?: \(Damage and effects that say "destroy" don[\'’]t destroy them\.\))?',
    re.I,
)
_INFUSION_APPEND = re.compile(
    r"(?P<prefix>Put two \+1/\+1 counters on target creature\.) "
    r"Infusion — If (?P<condition>you gained life this turn), "
    r"that creature also gains trample and indestructible until end of turn\.",
    re.I,
)


def ferocious_keyword_append_template(text, *, source_name, compile_component):
    normalized = " ".join(text.split())
    child_effects = None
    child_mechanics = None
    match = _KEYWORD_APPEND.fullmatch(normalized)
    if match is not None:
        mandatory = compile_component(match["prefix"])
        conditional = compile_component("Target creature " + match["child"] + ".")
        template_id = FEROCIOUS_KEYWORD_TEMPLATE
    elif (match := _SPELL_MASTERY_APPEND.fullmatch(normalized)) is not None:
        mandatory = compile_component(match["prefix"])
        conditional = compile_component("Creatures you control " + match["child"] + ".")
        template_id = SPELL_MASTERY_KEYWORD_TEMPLATE
    elif (match := _FATEFUL_HOUR_APPEND.fullmatch(normalized)) is not None:
        mandatory = compile_component(match["prefix"])
        conditional = compile_component("Creatures you control " + match["child"] + ".")
        template_id = FATEFUL_HOUR_KEYWORD_TEMPLATE
    elif (match := _INFUSION_APPEND.fullmatch(normalized)) is not None:
        mandatory = compile_component(match["prefix"])
        first = compile_component("Target creature gains trample until end of turn.")
        second = compile_component("Target creature gains indestructible until end of turn.")
        if first[0] is None or second[0] is None or first[2] != second[2]:
            return None
        conditional = (first[0], (*first[1], *second[1]), first[2], tuple(dict.fromkeys((*first[3], *second[3]))))
        template_id = INFUSION_KEYWORD_TEMPLATE
    else:
        return None
    condition = fixed_public_state_condition(match["condition"], source_name=source_name)
    if mandatory[0] is None or conditional[0] is None or mandatory[2] != conditional[2] or condition is None:
        return None
    wrapper = {
        "op": RESOLUTION_CONDITION_OPERATION, "player": "$controller", "condition": condition.to_dict(),
        "effects": list(conditional[1]), "mechanic_ids": list(conditional[3]),
        "prefix_mechanic_ids": list(mandatory[3]),
    }
    effects = (*mandatory[1], wrapper)
    mechanics = tuple(dict.fromkeys((
        RESOLUTION_CONDITION_MECHANIC, *mandatory[3], *conditional[3],
    )))
    if not ferocious_keyword_append_capabilities(effects=effects, target_schema=mandatory[2], mechanic_ids=mechanics):
        return None
    return template_id, effects, mandatory[2], mechanics
