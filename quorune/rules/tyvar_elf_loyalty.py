"""One optional Elf target receives counter, untap and deathtouch in order."""
from _quorune_rules_native import native_tyvar_elf_plus
from ..replacement.immutable import FrozenMap
CAPABILITY='activation.loyalty.optional_elf_counter_untap_deathtouch'
MECHANIC='loyalty-optional-elf-counter-untap-deathtouch'
TEMPLATE='loyalty-optional-elf-counter-untap-deathtouch-v1'
OPERATION='optional_elf_counter_untap_deathtouch'
DEPENDENCIES=(CAPABILITY,'counter.producer.fixed_effect','permanent.untap.effect',
              'continuous.resolution.fixed_characteristics_until_end_of_turn','target.revalidate_resolution')

def target_schema():return {'zones':['battlefield'],'categories':['permanent'],'subtypes_any':['elf'],'up_to':1}
def effect():return {'op':OPERATION,'schema_version':1,'cards':'$targets','player':'$controller'}
def template(text):
    if not native_tyvar_elf_plus(' '.join(text.split())):return None
    return TEMPLATE,(effect(),),target_schema(),(MECHANIC,)
def dependencies(effects,target_schema_,active_zone,cost_schema):
    if active_zone!='battlefield' or not cost_schema or type(cost_schema.get('loyalty_delta')) is not int or cost_schema['loyalty_delta']!=1:return ()
    if tuple(map(FrozenMap,effects))!=(FrozenMap(effect()),) or FrozenMap(target_schema_ or {})!=FrozenMap(target_schema()):return ()
    return DEPENDENCIES

def runtime_dependencies(program):
    if not any(row.get('op')==OPERATION for row in program.effects):return ()
    required=dependencies(program.effects,program.target_schema,program.active_zone,program.cost_schema)
    if (not required or program.event!='activate' or tuple(h.get('handler_id') for h in program.handlers)!=('activation.catalog.pinned.v1',)
        or program.provenance.get('template_id')!=TEMPLATE or program.event_condition is not None):
        raise ValueError('Optional Elf result requires its exact original +1 activation')
    return required


def is_closed(program):
    try: required=runtime_dependencies(program)
    except (TypeError,ValueError,KeyError):return False
    return bool(required) and set(required)<=set(program.capability_dependencies)
