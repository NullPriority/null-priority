"""Reveal through the first Shrine, optionally enter it, then shuffle."""
from _quorune_rules_native import native_reveal_shrine_entry_shuffle_text
from ..replacement.immutable import FrozenMap
CAPABILITY='library.reveal_until.optional_shrine_entry_shuffle'
MECHANIC='reveal-until-shrine-optional-entry-shuffle'
OPERATION='reveal_until_optional_shrine_entry'
DEPENDENCIES=(CAPABILITY,'library.select.reveal_until_controller','library.select.battlefield_controller',
    'library.shuffle.fixed_controller','zone.change.destination_replacement','trigger.placement.apnap')


def effect():return {'op':OPERATION,'schema_version':1,'player':'$controller'}
def template(text):
    if not native_reveal_shrine_entry_shuffle_text(' '.join(text.split())):return None
    return 'reveal-first-shrine-optional-entry-shuffle-v1',(effect(),),None,(MECHANIC,)


def node_capabilities(*,effects,target_schema,mechanic_ids):
    if target_schema is None and MECHANIC in mechanic_ids and len(effects)==1 and FrozenMap(effects[0])==FrozenMap(effect()):return DEPENDENCIES
    return ()


def runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(e.get('op')==OPERATION for e in program.effects):return ()
    required=node_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
    if (not required or (program.event,program.active_zone)!=('permanent.enter.self','battlefield')
            or not program.ability_id.startswith('trigger:') or program.event_condition is not None
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError('Shrine reveal requires its original untargeted self-entry trigger')
    return required
