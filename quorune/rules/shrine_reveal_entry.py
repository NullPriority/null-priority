"""Reveal through the first Shrine, optionally enter it, then shuffle."""
from ..native_rules import native
native_reveal_shrine_entry_shuffle_text = native.native_reveal_shrine_entry_shuffle_text
c10_shrine_reveal_effect = native.c10_shrine_reveal_effect
c10_shrine_reveal_template = native.c10_shrine_reveal_template
c10_single_effect_node_dependencies = native.c10_single_effect_node_dependencies
c10_shrine_reveal_program_required = native.c10_shrine_reveal_program_required
c10_shrine_reveal_carrier_valid = native.c10_shrine_reveal_carrier_valid
from ..replacement.immutable import FrozenMap
CAPABILITY='library.reveal_until.optional_shrine_entry_shuffle'
MECHANIC='reveal-until-shrine-optional-entry-shuffle'
OPERATION='reveal_until_optional_shrine_entry'
DEPENDENCIES=(CAPABILITY,'library.select.reveal_until_controller','library.select.battlefield_controller',
    'library.shuffle.fixed_controller','zone.change.destination_replacement','trigger.placement.apnap')


def effect():return c10_shrine_reveal_effect()
def template(text):
    return c10_shrine_reveal_template(text, native_reveal_shrine_entry_shuffle_text, effect, MECHANIC)


def node_capabilities(*,effects,target_schema,mechanic_ids):
    return c10_single_effect_node_dependencies(effects, target_schema, mechanic_ids, MECHANIC,
        effect, FrozenMap, DEPENDENCIES)


def runtime_dependencies(program):
    if not c10_shrine_reveal_program_required(program, CAPABILITY, OPERATION):return ()
    required=node_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
    if not c10_shrine_reveal_carrier_valid(program, required):
        raise ValueError('Shrine reveal requires its original untargeted self-entry trigger')
    return required
