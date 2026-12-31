"""One affected opponent chooses their highest-mana creature or planeswalker."""
from collections.abc import Mapping
from ..native_rules import native
native_greatest_mana_eligible = native.native_greatest_mana_eligible
native_targeted_greatest_mana_sacrifice_body = native.native_targeted_greatest_mana_sacrifice_body
from ..replacement.immutable import FrozenMap, thaw_value
from ..power_sacrifice_model import (
    GREATEST_POWER_SACRIFICE_FIELD, TARGETED_GREATEST_MANA_VERSION as VERSION,
    _targeted_greatest_mana_player_schema as target_schema,
    parse_targeted_greatest_mana_effect as parse_effect, targeted_greatest_mana_effect as result_effect,
)
from .spell_closure_common import is_unconditional_direct_spell_program
CAPABILITY = 'choice.affected_player.target_opponent_greatest_mana_sacrifice'
MECHANIC = 'fixed-affected-player-sacrifice'
DEPENDENCIES = (CAPABILITY,'choice.affected_player.fixed_sacrifice','quantity_expression.public_query_effect_amount',
                'target.revalidate_resolution','zone.change.destination_replacement')


def template(text):
    if not native_targeted_greatest_mana_sacrifice_body(' '.join(text.split())):return None
    return ('target-opponent-greatest-mana-sacrifice-v1',(result_effect(),),target_schema(),
            (MECHANIC,'sacrifice','cr-115-targets'))


def node_capabilities(effect, schema):
    try:
        parse_effect(effect)
        if FrozenMap(schema)!=FrozenMap(target_schema()) or type(schema.get('count')) is not int:return ()
    except (TypeError,ValueError,KeyError):return ()
    return DEPENDENCIES


def ranked_references(rows, mana_values, prohibited):
    return tuple(native_greatest_mana_eligible([(row.ref,mana_values[row.ref],bool(prohibited(row))) for row in rows]))


def require_resolving_opponent(host, item, target):
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or CAPABILITY not in program.capability_dependencies or item.kind not in {'spell','spell_copy'}
            or item.context.get('currently_resolving') is not True or item.context.get('targets_revalidated') is not True
            or tuple(item.targets)!=(target,) or target not in host.active_seats or target==item.controller
            or len(item.modes)!=1):
        raise ValueError('Targeted greatest mana sacrifice requires the original selected mode and current opponent')
    modes=program.target_schema.get('modes',{})
    mode=modes.get(item.modes[0]) if isinstance(modes,Mapping) else None
    if not isinstance(mode,Mapping) or len(mode.get('effects',()))!=1:
        raise ValueError('Targeted greatest mana sacrifice lost its original selected mode')
    parse_effect(mode['effects'][0])
    return target


def runtime_dependencies(program):
    schema = thaw_value(getattr(program,'target_schema',None))
    modes = schema.get('modes') if isinstance(schema,dict) else None
    found=[]
    if isinstance(modes,dict):
        for definition in modes.values():
            if not isinstance(definition,dict):continue
            for candidate in definition.get('effects',()):
                if isinstance(candidate,dict) and isinstance(candidate.get(GREATEST_POWER_SACRIFICE_FIELD),dict) and candidate[GREATEST_POWER_SACRIFICE_FIELD].get('schema_version')==VERSION:
                    found.append((definition,candidate))
    if any(isinstance(e, Mapping) and "opponent_exile_greatest_mv" in e for e in getattr(program, "effects", ())):
        return ()
    if not found and CAPABILITY not in getattr(program,'capability_dependencies',()):return ()
    if (not is_unconditional_direct_spell_program(program) or program.effects
            or not isinstance(schema,dict) or type(schema.get('mode_count')) is not int or schema.get('mode_count')!=1 or len(found)!=1):
        raise ValueError('Targeted greatest mana sacrifice requires one original selected-mode spell')
    definition,candidate=found[0]
    mode_schema={key:value for key,value in definition.items() if key not in {'effects','mechanics'}}
    if not node_capabilities(candidate,mode_schema):
        raise ValueError('Targeted greatest mana sacrifice lost its exact opponent mode')
    return DEPENDENCIES
