from __future__ import annotations

"""Closed spell taxes and source-face fixed generic target reductions."""

from . import regex_working_set as re
from ..native_rules import native
from ..stack_spell_targeting import StackSpellTargetPredicate
from ..targeted_spell_costs import TargetedSpellCostSpec,TargetedCostSubject,TARGETED_SPELL_COST_HANDLER,TARGETED_SPELL_COST_EVENT,TARGETED_SPELL_COST_CAPABILITY
from ..rules.source_references import SourceReferenceSpec
from ..targeted_spell_costs import SELF_TARGET_REDUCTION_CAPABILITY
from ..targeted_spell_costs import BATTLEFIELD_TARGET_REDUCTION_CAPABILITY, TARGETED_SPELL_LIFE_COST_CAPABILITY
from ..replacement.immutable import FrozenMap
from .direct_target import direct_permanent_target_spec,stack_target_schema
from .descriptor_template_common import descriptor_envelope


def _self_reduction_target_schema(subject):
    subject=' '.join(subject.casefold().split())
    if predicate := native.native_stack_power_reduction_predicate(subject):
        return StackSpellTargetPredicate(predicate).target_schema()
    if subject == 'attacking or tapped creature':
        creature = direct_permanent_target_spec('target creature')
        return {**creature.to_target_schema(), 'combat_state': 'attacking_or_tapped'}
    if subject == 'tapped permanent':
        from ..object_predicate import PermanentStatePredicateSpec
        return {'zones': ['battlefield'], 'categories': ['permanent'], 'count': 1,
                'state_predicate': PermanentStatePredicateSpec(tapped=True).to_dict()}
    direct=direct_permanent_target_spec('target '+subject)
    if direct is not None:return direct.to_target_schema()
    graveyard=re.fullmatch(r'creature card with mana value [0-9]+ or less',subject,re.I)
    if graveyard is not None:
        direct=direct_permanent_target_spec('target '+subject.replace(' card','',1))
        return {**direct.to_target_schema(),'zones':['graveyard'],'categories':['card']} if direct is not None else None
    if subject.casefold()=='creature spell':return stack_target_schema(categories=('spell',),types_any=('creature',))
    if subject.casefold()=='blue spell':return stack_target_schema(categories=('spell',),colors_any=('U',))
    if subject.casefold()=='instant or sorcery spell':return stack_target_schema(categories=('spell',),types_any=('instant','sorcery'))
    return None


def self_target_reduction_template(text):
    match=re.fullmatch(r'This spell costs (?P<cost>(?:\{(?:[1-9]\d*|[WUBRGC])\})+) less to cast if it targets (?P<subject>.+?)\.?',text.strip(),re.I)
    if match is None:return None
    subject=re.sub(r'^(?:a|an) ','',match['subject'],flags=re.I)
    schema=_self_reduction_target_schema(subject)
    if schema is None:return None
    cost_text=match['cost'].upper()
    if re.fullmatch(r'\{[1-9]\d*\}',cost_text):
        spec=TargetedSpellCostSpec(TargetedCostSubject.SPELL_TARGET,-int(cost_text[1:-1]),2,FrozenMap(schema))
        return 'self-target-fixed-generic-reduction-v2',descriptor_envelope(
            TARGETED_SPELL_COST_HANDLER,
            TARGETED_SPELL_COST_EVENT,
            modifier=spec.to_dict(),
        ),(TARGETED_SPELL_COST_CAPABILITY,SELF_TARGET_REDUCTION_CAPABILITY)
    if (schema.get('zones'), schema.get('categories'), schema.get('count')) != (['stack'], ['spell'], 1):
        return None
    from ..util import mana_cost_to_vector
    vec, complex_syms = mana_cost_to_vector(cost_text)
    if complex_syms:return None
    nonzero = {k: v for k, v in vec.items() if v > 0}
    if not nonzero:return None
    spec=TargetedSpellCostSpec(TargetedCostSubject.SPELL_TARGET,0,7,FrozenMap(schema),mana_reduction=FrozenMap(nonzero))
    return 'self-target-fixed-colored-reduction-v1',descriptor_envelope(
        TARGETED_SPELL_COST_HANDLER,
        TARGETED_SPELL_COST_EVENT,
        modifier=spec.to_dict(),
    ),(TARGETED_SPELL_COST_CAPABILITY,SELF_TARGET_REDUCTION_CAPABILITY)


def _legacy_targeted_spell_cost_template(text,*,source_name):
    reduction=re.fullmatch(r'Spells(?P<caster> you cast| your opponents cast)? that target (?P<subject>.+?) cost \{(?P<amount>[1-9]\d*)\} less to cast\.?',text.strip(),re.I)
    if reduction is not None:
        subject=reduction['subject'].strip();relation={None:'any',' you cast':'source_controller',' your opponents cast':'source_opponents'}[reduction['caster'].casefold() if reduction['caster'] else None]
        if subject.casefold()=='this creature' or SourceReferenceSpec(source_name).matches(subject):
            kind=TargetedCostSubject.SOURCE;schema=None
        elif subject.casefold()=='a creature' and relation=='source_controller':
            kind=TargetedCostSubject.SPELL_TARGET;schema=FrozenMap({'zones':['battlefield'],'categories':['permanent'],'types_any':['creature'],'count':1})
        else:return None
        spec=TargetedSpellCostSpec(kind,-int(reduction['amount']),3,schema,relation)
        return 'targeted-fixed-spell-cost-v1',descriptor_envelope(
            TARGETED_SPELL_COST_HANDLER,
            TARGETED_SPELL_COST_EVENT,
            modifier=spec.to_dict(),
        ),(TARGETED_SPELL_COST_CAPABILITY,BATTLEFIELD_TARGET_REDUCTION_CAPABILITY)
    match=re.fullmatch(r'Spells your opponents cast that target (?P<subject>.+?) cost \{(?P<amount>[1-9]\d*)\} more to cast\.?',text.strip(),re.I)
    if match is None:return None
    subject=match['subject'].strip()
    if subject.casefold()=='one or more commanders you control':kind=TargetedCostSubject.CONTROLLED_COMMANDER
    elif subject.casefold()=='this creature' or SourceReferenceSpec(source_name).matches(subject):kind=TargetedCostSubject.SOURCE
    else:return None
    spec=TargetedSpellCostSpec(kind,int(match['amount']))
    return 'targeted-fixed-spell-cost-v1',descriptor_envelope(
        TARGETED_SPELL_COST_HANDLER,
        TARGETED_SPELL_COST_EVENT,
        modifier=spec.to_dict(),
    ),TARGETED_SPELL_COST_CAPABILITY


def _targeted_spell_life_cost_template(text, *, source_name):
    match = re.fullmatch(
        r"Spells your opponents cast that target (?P<subject>.+?) cost an additional 3 life to cast\.?",
        text.strip(), re.I,
    )
    if match is None:
        return None
    subject = match["subject"]
    if subject.casefold() != "this creature" and not SourceReferenceSpec(source_name).matches(subject):
        return None
    spec = TargetedSpellCostSpec(TargetedCostSubject.SOURCE, 0, 6, life=3)
    return ("targeted-fixed-spell-life-cost-v1", descriptor_envelope(
        TARGETED_SPELL_COST_HANDLER,
        TARGETED_SPELL_COST_EVENT,
        modifier=spec.to_dict(),
    ),
            (TARGETED_SPELL_COST_CAPABILITY, TARGETED_SPELL_LIFE_COST_CAPABILITY))


def targeted_spell_cost_template(text,*,source_name):
    from .public_target_spell_costs import public_target_spell_cost_template
    from .distinct_target_costs import distinct_target_cost_template
    return (_targeted_spell_life_cost_template(text, source_name=source_name)
        or _legacy_targeted_spell_cost_template(text,source_name=source_name)
        or public_target_spell_cost_template(text,source_name=source_name) or distinct_target_cost_template(text))
