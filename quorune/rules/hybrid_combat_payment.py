"""Beginning-of-combat hybrid payment and this-combat blocked requirement."""
from collections.abc import Mapping
from _quorune_rules_native import native_hybrid_combat_child, native_hybrid_combat_payment_text
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap,thaw_value

CAPABILITY='combat.resolution.hybrid_double_power_must_be_blocked'
OPERATION='double_power_require_block_this_combat'
MECHANIC='hybrid-combat-double-power-block-requirement'
DEPENDENCIES=(CAPABILITY,'effect.choice.optional_hybrid_mana_payment','effect.choice.optional_fixed_mana_payment',
    'continuous.resolution.fixed_stat_multiplier','continuous.resolution.fixed_characteristics_until_end_of_turn',
    'combat.block.requirement_this_combat','target.revalidate_resolution','trigger.effect.fixed_event','trigger.placement.apnap')


def target_schema():
    from ..compiler.direct_target import direct_permanent_target_spec
    return direct_permanent_target_spec('target creature').to_target_schema()


def child():return {'op':OPERATION,'schema_version':1,'card':'$target.0'}


def validate_bound_child(effect):
    if not native_hybrid_combat_child(effect):
        from ..semantic_choices.model import SemanticChoiceError

        raise SemanticChoiceError('Combat payment requires its original bound creature')


def payment_effect():
    from ..compiler.fixed_effect_payment_templates import fixed_effect_payment_spec
    payment=fixed_effect_payment_spec('pay {2}{R/G}',allow_hybrid_mana=True)
    if payment is None:raise ValueError('Original hybrid cost cannot be represented')
    return {'op':'offer_optional_mana_payment','schema_version':2,'player':'$controller',
            'payment':payment.to_dict(),'effects':[child()]}


def child_capabilities(effects,target_schema,mechanic_ids):
    if (MECHANIC in mechanic_ids and len(effects)==1 and FrozenMap(effects[0])==FrozenMap(child())
            and FrozenMap(target_schema or {})==FrozenMap(globals()['target_schema']())):return DEPENDENCIES
    return ()


def runtime_dependencies(program):
    from .temporary_attack_requirements import created_token_combat_attack_condition
    marked=CAPABILITY in program.capability_dependencies or any(
        any(isinstance(v,Mapping) and v.get('op')==OPERATION for v in e.get('effects',())) for e in program.effects)
    if not marked:return ()
    if ((program.event,program.active_zone)!=('step.begin','battlefield') or not program.ability_id.startswith('trigger:')
            or FrozenMap(program.event_condition or {})!=FrozenMap(created_token_combat_attack_condition())
            or FrozenMap(program.target_schema or {})!=FrozenMap(target_schema()) or len(program.effects)!=1
            or FrozenMap(program.effects[0])!=FrozenMap(payment_effect()) or program.handlers
            or program.cost_schema is not None or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError('Combat payment must retain its original chosen target and fixed hybrid price')
    return DEPENDENCIES


def apply(host,effect,*,actor,reason):
    from ..blocking_requirement_model import ResolvedBlockingRequirement
    from ..combat_relationship_state import commit_blocking_requirement
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..resolution_characteristic_model import CHARACTERISTIC_OPERATION
    from .fixed_stat_multipliers import apply_fixed_stat_multiplier,STAT_MULTIPLIER_VERSION
    validate_bound_child({k: v for k, v in effect.items() if k not in {'_runtime_source', 'reason'}})
    target=effect.get('card')
    if target is None:return None
    card=host._resolve_object(actor,target,zones={'battlefield'})
    if card.phased_out or 'creature' not in host._effective_type_parts(card)[0]:return None
    apply_fixed_stat_multiplier(host,{'op':CHARACTERISTIC_OPERATION,'schema_version':STAT_MULTIPLIER_VERSION,
        'factor':2,'stat':'power','card':target,'_runtime_source':effect['_runtime_source']},actor=actor,reason=reason)
    commit_blocking_requirement(host.state.combat,requirement=ResolvedBlockingRequirement(host._next_ref('BR'),
        ContinuousObjectIdentity(card.object_id,card.logical_object_id),None))
    return target
