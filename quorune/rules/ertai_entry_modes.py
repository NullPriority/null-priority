"""Two target families with one pre-attempt controller draw receipt."""
from collections.abc import Mapping
from _quorune_rules_native import native_ertai_entry_mode
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap

CAPABILITY='trigger.entry.optional_counter_or_destroy_controller_draw'
MECHANIC='entry-counter-or-destroy-controller-draw'
FIELD='ertai_target_controller_draw_v1'
RECEIPT='ertai_target_controller_receipt_v1'
DEPENDENCIES=(CAPABILITY,'choice.modal.optional_entry_target','choice.modal.fixed_nonrepeating','stack.counter.effect',
    'permanent.destroy.effect','target.revalidate_resolution','zone.draw.library_to_hand',
    'trigger.event.normalized_zone_change','trigger.effect.fixed_event','trigger.placement.apnap')


def mode_template(text):
    mode=native_ertai_entry_mode(' '.join(text.split()))
    if mode is None:return None
    if mode==1:
        from ..compiler.counter_templates import CounterTarget,TargetedCounterEffectTemplate
        template=TargetedCounterEffectTemplate(CounterTarget.SPELL_OR_ABILITY)
    else:
        from ..compiler.destruction_templates import targeted_destruction_effect_template
        template=targeted_destruction_effect_template('Destroy another target creature or planeswalker.')
    if template is None:return None
    name,effects,schema,mechanics=template.compiled()
    if len(effects)!=1 or schema is None:return None
    result=({**effects[0],FIELD:mode}, {'op':'draw','player':'$controller','count':1,'private':True,FIELD:mode})
    return f'entry-target-{mode}-controller-draw-v1',result,schema,(*mechanics,MECHANIC)


def expected_schema():
    texts=('Counter target spell, activated ability, or triggered ability. Its controller draws a card.',
           'Destroy another target creature or planeswalker. Its controller draws a card.')
    modes={}
    for i,text in enumerate(texts,1):
        result=mode_template(text)
        if result is None:raise ValueError('Targeted entry mode compiler is unavailable')
        _,effects,target,mechanics=result
        group={**target,'id':f'mode_{i}_target_1'}
        modes[f'mode_{i}']={'groups':[group],'effects':[dict(e) for e in effects],'mechanics':list(mechanics)}
    return {'mode_count':0,'min_modes':0,'max_modes':1,'modes':modes}


def runtime_dependencies(program):
    from .effect_shape_walkers import contains_nested_key
    marked=CAPABILITY in getattr(program,'capability_dependencies',()) or contains_nested_key((program.effects,program.target_schema),FIELD)
    if not marked:return ()
    if ((program.event,program.active_zone)!=('permanent.enter.self','battlefield')
            or not program.ability_id.startswith('trigger:') or program.effects or program.handlers
            or program.cost_schema is not None or program.trigger_limit is not None or program.event_condition is not None
            or FrozenMap(program.target_schema or {})!=FrozenMap(expected_schema())
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError('Entry controller draws require the original two optional target modes')
    return DEPENDENCIES


def bind(host,item,raw):
    mode=raw.get(FIELD)
    if mode is None:return raw
    program=host.semantics.get(item.semantic_key)
    if (type(mode) is not int or mode not in (1,2) or item.kind not in {'triggered_ability','triggered_ability_copy'}
            or item.context.get('currently_resolving') is not True or program is None
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies) or tuple(item.modes)!=(f'mode_{mode}',)):
        raise ValueError('Entry target-controller result lost its original selected mode')
    if raw.get('op')=='draw':
        receipt=item.context.get(RECEIPT)
        if not isinstance(receipt,Mapping) or receipt.get('mode')!=mode or type(receipt.get('controller')) is not str:
            raise ValueError('Entry draw lost the target controller immediately before the attempted operation')
        return {**{k:v for k,v in raw.items() if k!=FIELD},'player':receipt['controller']}
    if len(item.targets)!=1 or not item.targets[0] or item.context.get('targets_revalidated') is not True:
        raise ValueError('Entry target controller requires one currently legal target')
    ref=item.targets[0];snapshot=item.context.get('target_snapshots',{}).get(ref)
    if not isinstance(snapshot,Mapping):raise ValueError('Entry target lacks its original identity')
    from ..selection.target_query import target_identity_matches_snapshot
    if not target_identity_matches_snapshot(host,ref,snapshot):raise ValueError('Entry target changed incarnation')
    if mode==1:
        target=next((row for row in host.state.stack if row.ref==ref),None)
        if target is None or target.stack_id!=snapshot.get('stack_id'):raise ValueError('The targeted stack object changed')
        controller=target.controller
    else:
        card=host.state.cards.get(snapshot.get('object_id'))
        if card is None or card.zone!='battlefield' or card.phased_out:raise ValueError('The targeted permanent changed')
        controller=host._effective_card_data(card).get('controller',card.controller)
    if controller not in host.active_seats:raise ValueError('The target controller is no longer active')
    item.context[RECEIPT]={'mode':mode,'target':ref,'controller':controller}
    return {key:value for key,value in raw.items() if key!=FIELD}


def branch_capabilities(effects,target_schema,mechanics):
    if MECHANIC not in mechanics:return ()
    for text in ('Counter target spell, activated ability, or triggered ability. Its controller draws a card.',
                 'Destroy another target creature or planeswalker. Its controller draws a card.'):
        _,expected,schema,_=mode_template(text)
        if (tuple(FrozenMap(e) for e in effects)==tuple(FrozenMap(e) for e in expected)
                and FrozenMap(target_schema or {})==FrozenMap(schema)):
            return DEPENDENCIES
    return ()
