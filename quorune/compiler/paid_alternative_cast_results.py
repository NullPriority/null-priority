"""Complete paid-Surge spell and self-entry results through existing owners."""
from copy import deepcopy
from . import regex_working_set as re
from ..paid_alternative_cast_model import (
    PAID_ALTERNATIVE_CAST_CAPABILITY as CAP,PAID_ALTERNATIVE_CAST_MECHANIC as MECHANIC,
    PAID_ALTERNATIVE_RESULT_VERSION as VERSION,PAID_ALTERNATIVE_ENTRY_CONDITION,PaidAlternativeCastRequirement,
    paid_alternative_opponent_draw_effect, paid_opponent_draw_exile_requirement,
)


_MASTERY_SOURCE_PRICE = "You may pay {1}{B} rather than pay this spell's mana cost."
_MASTERY_DRAW = "If the {1}{B} cost was paid, an opponent draws a card."
_MASTERY_EXILE = "Exile target creature or planeswalker."


def _normalized(text):
    return " ".join(text.casefold().split()).replace("’", "'")


def has_paid_opponent_draw_exile_source(text):
    return _normalized(text) == _normalized(" ".join((_MASTERY_SOURCE_PRICE, _MASTERY_DRAW, _MASTERY_EXILE)))


def prepare_paid_opponent_draw_exile_rows(rows):
    from .ir_model import SourceSpan

    if len(rows) != 3 or not has_paid_opponent_draw_exile_source(" ".join(row[1] for row in rows)):
        return rows
    price, draw, exile = rows
    return (price, (f"{draw[0]}\n{exile[0]}", f"{draw[1]} {exile[1]}",
                    SourceSpan(draw[2].start, exile[2].end, draw[2].line)))


def paid_opponent_draw_exile_spell_template(text):
    if _normalized(text) != _normalized(f"{_MASTERY_DRAW} {_MASTERY_EXILE}"):
        return None
    from .exile_templates import targeted_exile_effect_template
    from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC

    exile = targeted_exile_effect_template(_MASTERY_EXILE)
    draw_mechanics = ("cr-121-drawing-a-card",)
    wrapper = {
        "op": "apply_if_public_condition", "schema_version": VERSION, "player": "$controller",
        "condition": paid_opponent_draw_exile_requirement().to_dict(),
        "cast_fact": "$context.paid_alternative_cast",
        "effects": [paid_alternative_opponent_draw_effect()],
        "mechanic_ids": list(draw_mechanics), "prefix_mechanic_ids": [],
    }
    return ("fixed-paid-opponent-draw-before-exile-v1", (wrapper, *exile.effects), exile.target_schema,
            (MECHANIC, RESOLUTION_CONDITION_MECHANIC, *draw_mechanics, *exile.mechanics))


def paid_alternative_spell_result_template(text,*,compile_component):
    match=re.fullmatch(r"(?P<prefix>.+?\. )?If this spell's surge cost was paid, (?P<body>.+)",text.strip(),re.I)
    if match is None or re.search(r'\b(?:instead|additional|otherwise|if)\b',match['body'],re.I):return None
    result=compile_component(match['body'])
    prefix=compile_component(match['prefix'].strip()) if match['prefix'] else (None,(),None,())
    if (result[0] is None or not result[1] or result[2] is not None or prefix[2] is not None
            or match['prefix'] and prefix[0] is None or len(prefix[1])+1>8):return None
    wrapper={'op':'apply_if_public_condition','schema_version':VERSION,'player':'$controller',
        'condition':PaidAlternativeCastRequirement('surge').to_dict(),
        'cast_fact':'$context.paid_alternative_cast','effects':deepcopy(list(result[1])),
        'mechanic_ids':list(result[3]),'prefix_mechanic_ids':list(prefix[3])}
    from ..rules.paid_alternative_cast_facts import validate_paid_alternative_instruction
    try:validate_paid_alternative_instruction(wrapper)
    except (ValueError,TypeError,KeyError):return None
    from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC
    return ('fixed-paid-alternative-spell-result-v1',(*prefix[1],wrapper),None,
        tuple(dict.fromkeys((MECHANIC,RESOLUTION_CONDITION_MECHANIC,*prefix[3],*result[3]))))


def paid_alternative_entry_trigger_node(*,node_id,line,material_line,span,card_name,effect_template,
        trusted_mechanics,capability_registry,capability_profile,residuals):
    match=re.fullmatch(r'When (?P<source>.+?) enters, if its surge cost was paid, (?P<body>.+)',material_line.strip(),re.I)
    if match is None:return None
    from ..rules.source_references import SourceReferenceSpec,source_self_permanent_type
    if source_self_permanent_type(match['source']) is None and not SourceReferenceSpec(card_name).matches(match['source']):return None
    body=match['body']
    if re.match(r'it (?:deals|gets|gains) ',body,re.I):body=re.sub(r'^it ',card_name+' ',body,flags=re.I)
    from .fixed_public_characteristic_sets import fixed_public_characteristic_set_effect_template
    compiled=fixed_public_characteristic_set_effect_template(body) or effect_template(body,card_name=card_name)
    template,effects,target_schema,result_mechanics=compiled
    if template is None:return None
    effects=tuple({**effect,'predicate':{**effect['predicate'],'exclude_ref':'$source.zone_object'}}
        if effect.get('op')=='modify_all_matching_permanents_until_end_of_turn'
        and effect.get('predicate',{}).get('exclude_ref')=='$source' else effect for effect in effects)
    from .dependency_gate import dependency_gate
    mechanics=('cr-603-handling-triggered-abilities',MECHANIC,'fixed-typed-event-effect-trigger',*result_mechanics)
    gate=dependency_gate(mechanics=mechanics,effects=effects,target_schema=target_schema,
        trusted_mechanics=trusted_mechanics,capability_registry=capability_registry,
        capability_profile=capability_profile,explicit_capabilities=(CAP,))
    from .ir_model import OracleNode,append_residual
    residual_ids=()
    if gate.blockers:
        residual_ids=(append_residual(residuals,kind='dependency_contract',text=line,span=span,
            reason='Paid alternative entry needs its sealed cast fact and complete existing result owners',blockers=gate.blockers),)
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,
        active_zone='battlefield',event='permanent.enter.self',event_condition={'field':PAID_ALTERNATIVE_ENTRY_CONDITION,'op':'eq','value':'surge'},
        lowerable=True,exact=not residual_ids,template_id='fixed-paid-alternative-entry-v1',effects=effects,
        target_schema=target_schema,mechanics=mechanics,residual_ids=residual_ids,capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
