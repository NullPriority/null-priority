"""Copy one revalidated low-mana-value instant or sorcery spell."""
from _quorune_rules_native import native_bounded_stack_copy, native_closed_turn_result, native_turn_result_fields
from ..stack_spell_copy_model import FixedStackSpellCopySpec,STACK_SPELL_COPY_MECHANIC,STACK_SPELL_COPY_CAPABILITY
CAPABILITY='stack.copy.instant_sorcery_mana_value_four'
MECHANIC='bounded-instant-sorcery-stack-copy'
TEMPLATE='copy-instant-sorcery-mana-value-four-v1'
DEPENDENCIES=(CAPABILITY,STACK_SPELL_COPY_CAPABILITY,'target.revalidate_resolution')

def target_schema():return {**FixedStackSpellCopySpec().target_schema,'mana_value_max':4}
def effects():return FixedStackSpellCopySpec().effects

def template(text):
    if not native_bounded_stack_copy(' '.join(text.split())):return None
    return TEMPLATE,effects(),target_schema(),(MECHANIC,STACK_SPELL_COPY_MECHANIC,'cr-115-targets')

def node_dependencies(effects_,schema,mechanics):
    if MECHANIC not in mechanics or not native_turn_result_fields(effects_, schema, effects(), target_schema()):
        return ()
    return DEPENDENCIES

def runtime_dependencies(program):
    marked=MECHANIC in program.coverage or CAPABILITY in program.capability_dependencies
    if not marked:return ()
    if not native_closed_turn_result(program, ('spell:', 'resolve', 'stack'),
            (effects(), target_schema(), None), (MECHANIC,), None):
        raise ValueError('Bounded stack copy requires one exact resolving spell and target')
    return DEPENDENCIES

def is_closed(program):
    try:required=runtime_dependencies(program)
    except (TypeError,ValueError,KeyError):return False
    return bool(required) and set(required)<=set(program.capability_dependencies)
