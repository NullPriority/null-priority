"""A copied controlled token is doubled only when its current subtype is Squirrel."""
from collections.abc import Mapping
from ..native_rules import native
native_squirrel_token_copy_text = native.native_squirrel_token_copy_text
native_squirrel_token_copy_count = native.native_squirrel_token_copy_count
from ..replacement.immutable import FrozenMap
from ..token_copy_recipes import TokenCopyRecipeSpec,TokenCopyExceptionSpec
CAPABILITY='token.copy.target_squirrel_doubled'
MECHANIC='target-token-squirrel-doubled'
KIND='target_token_squirrel_copy_count'
AMOUNT={'kind':KIND,'schema_version':1}

def target_schema():return {'zones':['battlefield'],'categories':['permanent'],'count':1,'controller_relation':'you','token':True}
def effect():return {'op':'create_token','controller':'$controller','quantity':AMOUNT,
    'copy_spec':TokenCopyRecipeSpec(origin='target',exception=TokenCopyExceptionSpec()).to_dict()}
def template(text):
    if not native_squirrel_token_copy_text(' '.join(text.split())):return None
    return 'copy-controlled-token-squirrel-two-v1',(effect(),),target_schema(),(MECHANIC,)
def node_dependencies(effects,target_schema_,mechanics):
    if MECHANIC not in mechanics or len(effects)!=1 or FrozenMap(effects[0])!=FrozenMap(effect()) or FrozenMap(target_schema_ or {})!=FrozenMap(target_schema()):return ()
    return (CAPABILITY,'token.creation.fixed_copy','target.revalidate_resolution','trigger.placement.apnap')
def runtime_dependencies(program):
    if not any(isinstance(e.get('quantity'),Mapping) and e['quantity'].get('kind')==KIND for e in program.effects):return ()
    required=node_dependencies(program.effects,program.target_schema,set(program.coverage))
    condition={'all':[{'field':'player','op':'eq','value':'$source.controller'},{'field':'step','op':'eq','value':'end_step'}]}
    if not required or program.event!='step.begin' or program.active_zone!='battlefield' or FrozenMap(program.event_condition or {})!=FrozenMap(condition) or program.cost_schema is not None or program.handlers:
        raise ValueError('Conditional token copies require their original controlled end-step trigger')
    return required

def uses(value):return isinstance(value,Mapping) and value.get('kind')==KIND
def resolve(host,value,item):
    if FrozenMap(value)!=FrozenMap(AMOUNT) or len(item.targets)!=1 or item.context.get('targets_revalidated') is not True:
        raise ValueError('Token copy amount requires the original current target')
    card=host._resolve_object(item.controller,item.targets[0],zones={'battlefield'})
    if not card.is_token or card.controller!=item.controller or card.phased_out:raise ValueError('The target token changed')
    _,subtypes,_=host._type_parts(str(host._effective_card_data(card).get('type_line') or ''))
    return native_squirrel_token_copy_count(sorted(subtypes))
