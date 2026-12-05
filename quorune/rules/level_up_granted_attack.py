"""Granted source-attack doubling with a subsequent current-or-LKI power check."""
from collections.abc import Mapping
from _quorune_rules_native import native_level_up_granted_attack,native_level_up_power_qualifies
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..counter_names import existing_counter_amount_descriptor
from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import ScalarAmountOrigin,ScalarEffectAmountSpec

CAPABILITY='ability.grant.attack_double_source_counter_power_draw'
MECHANIC='granted-attack-double-counter-power-draw'
TEMPLATE='granted-attack-double-source-counter-power-draw-v1'
FIELD='granted_power_threshold_v1'
DEPENDENCIES=(CAPABILITY,'counter.producer.named_doubling','counter.producer.fixed_effect',
              'quantity_expression.scalar_effect_amount','zone.draw.library_to_hand',
              'trigger.effect.fixed_event','trigger.placement.apnap')


def condition():return {'field':'card','op':'eq','value':'$source.ref'}


def effects():
    return ({'op':'place_counters','card':'$source.zone_object','counter':'+1/+1',
             'amount':existing_counter_amount_descriptor(),'source':'$source'},
            {'op':'draw','player':'$controller','count':1,'private':True,FIELD:{'schema_version':1,
                'threshold':10,'amount':ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE,characteristic='power').to_dict()}})


def runtime_dependencies(program):
    marked = (any(FIELD in effect for effect in program.effects)
              or program.provenance.get("template_id") == TEMPLATE
              or (program.event == "creature.attacks" and CAPABILITY in program.capability_dependencies))
    if not marked:return ()
    if ((program.event,program.active_zone)!=('creature.attacks','battlefield')
            or FrozenMap(program.event_condition or {})!=FrozenMap(condition())
            or tuple(FrozenMap(e) for e in program.effects)!=tuple(FrozenMap(e) for e in effects())
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or not program.ability_id.startswith('trigger:')
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE,MECHANIC}<=set(program.coverage)):
        raise ValueError('Granted attack doubling requires its original source and power-qualified private draw')
    return DEPENDENCIES


def node_capabilities(actual,target_schema,mechanics):
    if target_schema is not None or MECHANIC not in mechanics:return ()
    return DEPENDENCIES if tuple(FrozenMap(e) for e in actual)==tuple(FrozenMap(e) for e in effects()) else ()


def bind_draw(host,item,effect):
    raw=effect.get(FIELD)
    if raw is None:return effect
    program=host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not set(DEPENDENCIES)<=set(program.capability_dependencies)
            or item.context.get('currently_resolving') is not True or item.kind!='triggered_ability'):
        raise ValueError('Power-qualified draw requires its original trusted resolving trigger')
    if not isinstance(raw,Mapping) or FrozenMap(raw)!=FrozenMap(effects()[1][FIELD]):
        raise ValueError('Power-qualified draw changed its source or threshold')
    from ..scalar_effect_amounts import resolve_scalar_effect_amount
    power=resolve_scalar_effect_amount(host,raw['amount'],item,use_phased_source_lki=True)
    if not native_level_up_power_qualifies(power):return None
    return {key:value for key,value in effect.items() if key!=FIELD}
