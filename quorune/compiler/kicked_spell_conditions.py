from __future__ import annotations

"""One fixed conditional result after an independently owned mandatory prefix."""

from copy import deepcopy
from . import regex_working_set as re

from ..resolution_conditions import (
    RESOLUTION_CONDITION_OPERATION, RESOLUTION_CONDITION_MECHANIC,
    CAST_FACT_CONDITION_MECHANIC, KickedCastCondition,
)


def _kicked_creature_set(text, compile_component):
    """Bind both parts to one resolution-time set of controlled creatures."""
    stats = r"get [+-]\d+/[+-]\d+"
    keyword = r"gain (?:first strike|trample)"
    match = re.fullmatch(
        rf"(?P<base>Creatures you control (?P<first>{stats}|{keyword}) until end of turn\.) "
        rf"If this spell was kicked, (?:those creatures also|they) (?P<second>{stats}|{keyword}) "
        r"until end of turn\.?",
        text.strip(), re.I,
    )
    if match is None:
        return None
    boost, grant = match["first"], match["second"]
    if boost.casefold().startswith("gain"):
        boost, grant = grant, boost
    if not boost.casefold().startswith("get") or not grant.casefold().startswith("gain"):
        return None
    normal = compile_component(match["base"])
    paid = compile_component(f"Creatures you control {boost} and {grant} until end of turn.")
    for result in (normal, paid):
        if (result[0] is None or result[2] is not None or len(result[1]) != 1
                or result[1][0].get("op") != "modify_all_matching_permanents_until_end_of_turn"):
            return None
    if normal[1][0]["predicate"] != paid[1][0]["predicate"]:
        return None
    from .kicked_self_replacement_templates import _kicked_condition_branches

    return _kicked_condition_branches(normal, paid, targeted=False)


def kicked_spell_condition_template(text: str, *, compile_component,source_name='source'):
    if (group := _kicked_creature_set(text, compile_component)) is not None:
        return group
    from .kicked_self_replacement_templates import kicked_additive_target_lifelink_template
    additive = kicked_additive_target_lifelink_template(text, compile_component=compile_component)
    if additive is not None:
        return additive
    from .kicked_target_replacements import kicked_target_replacement_template
    replacing=kicked_target_replacement_template(text,compile_component=compile_component)
    if replacing is not None:return replacing
    from .kicked_targets import kicked_target_template
    targeted=kicked_target_template(text,source_name=source_name,compile_component=compile_component)
    if targeted is not None:return targeted
    from ..rules.kicker_sac_land_prevention import compile_kicked_divided_prevention_clause
    divided = compile_kicked_divided_prevention_clause(text)
    if divided is not None:
        return divided
    from ..rules.half_life_kicked_gain import half_life_kicked_gain_template
    half_gain = half_life_kicked_gain_template(text)
    if half_gain is not None:
        return half_gain
    match = re.fullmatch(r'(?P<prefix>.+?\. )?If this spell was kicked, (?P<body>.+)', text.strip(), re.I)
    if match is None:
        return None
    body = match['body']
    if re.search(r'\b(?:instead|additional|this way|otherwise|if)\b', body, re.I):
        return None
    conditional = compile_component(body)
    prefix = compile_component((match['prefix'] or '').strip()) if match['prefix'] else (None, (), None, ())
    if conditional[0] is None or not conditional[1] or conditional[2] is not None or match['prefix'] and prefix[0] is None:
        return None
    from ..resolution_conditions import cast_fact_result_is_fixed
    if not cast_fact_result_is_fixed(conditional[1], conditional[3]) or len(prefix[1]) + len(conditional[1]) > 8:
        return None
    wrapper = {
        'op': RESOLUTION_CONDITION_OPERATION, 'schema_version': 2, 'player': '$controller',
        'condition': KickedCastCondition().to_dict(), 'cast_fact': '$context.kicked',
        'effects': deepcopy(list(conditional[1])), 'mechanic_ids': list(conditional[3]),
        'prefix_mechanic_ids': list(prefix[3]),
    }
    return ('fixed-kicked-spell-condition-v1', (*prefix[1], wrapper), prefix[2],
        tuple(dict.fromkeys((RESOLUTION_CONDITION_MECHANIC, CAST_FACT_CONDITION_MECHANIC, *prefix[3], *conditional[3]))))
