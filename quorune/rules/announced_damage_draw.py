"""One announced X, one damage target and one independent player draw target."""
from ..native_rules import native
native_explosion_two_targets = native.native_explosion_two_targets
native_turn_result_fields = native.native_turn_result_fields
from .dependency_validators import require_native_closed_turn_result
from ..query_effect_amount_model import CastXAmountSpec
from ..replacement.immutable import FrozenMap
from .rdup_5_common import is_closed_native_program
CAPABILITY='resolution.spell.announced_x_damage_and_player_draw'
MECHANIC='announced-x-damage-and-player-draw'
TEMPLATE='announced-x-damage-and-player-draw-v1'
DEPENDENCIES=(CAPABILITY,'quantity_expression.declared_effect_amount','damage.amount.positive',
    'damage.source.stack_current_or_lki','damage.result.multitype_permanent','damage.result.player_life',
    'zone.draw.library_to_hand','target.revalidate_resolution')

def target_schema():return {'groups':[
    {'id':'damage','zones':['player','battlefield'],'categories':['player','permanent'],'predicate':'damageable','count':1},
    {'id':'draw','zones':['player'],'categories':['player'],'player_relation':'any','count':1}]}
def effects():
    amount=CastXAmountSpec().to_dict()
    return ({'op':'damage','source':'$source','target':'$target.0','amount':amount},
            {'op':'draw','player':'$target.1','count':amount,'private':True})
def template(text):
    if not native_explosion_two_targets(' '.join(text.split())):return None
    return TEMPLATE,effects(),target_schema(),(MECHANIC,'declared-effect-amount','cr-115-targets')
def node_dependencies(effects_,schema,mechanics):
    if MECHANIC not in mechanics or not native_turn_result_fields(effects_, schema, effects(), target_schema()):
        return ()
    return DEPENDENCIES

def runtime_dependencies(program):
    if MECHANIC not in program.coverage and CAPABILITY not in program.capability_dependencies:return ()
    require_native_closed_turn_result(
        program, ('spell:', 'resolve', 'stack'), (effects(), target_schema(), None), (MECHANIC,), None,
        'Announced X damage and draw require the exact two target roles',
    )
    return DEPENDENCIES

def bind(host,item,raw):
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {'spell','spell_copy'} or item.context.get('currently_resolving') is not True
        or item.context.get('targets_revalidated') is not True or program is None or not host.semantic_program_is_current_trusted(program)
        or not runtime_dependencies(program) or len(item.targets)!=2):raise ValueError('X damage/draw lost its original revalidated spell')
    index=next((i for i,e in enumerate(effects()) if FrozenMap(e)==FrozenMap(raw)),None)
    if index is None:raise ValueError('X damage/draw instruction changed')
    target=item.targets[index]
    if target is None:return None
    amount=host._semantic_value(CastXAmountSpec().to_dict(),item)
    if type(amount) is not int or amount<0:raise ValueError('Announced X must be nonnegative')
    if not amount:return None
    return ({'op':'damage','source':host._semantic_value('$source',item),'target':target,'amount':amount} if index==0
            else {'op':'draw','player':target,'count':amount,'private':True})

def is_closed(program):
    return is_closed_native_program(runtime_dependencies, program)
