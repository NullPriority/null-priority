"""Independent closure of a recipient, controlled subject and source role."""
from collections.abc import Mapping
from ..recipient_control_model import (RECIPIENT_CONTROL_CAPABILITY,RECIPIENT_CONTROL_MECHANIC,
    GIVE_CONTROL_OPERATION,CHOOSE_CONTROL_RECIPIENT_OPERATION,validate_recipient_control_effect,
    GIVE_CONTROL_SET_OPERATION,validate_recipient_control_set_effect)
from .permanent_predicate_capability_shapes import direct_permanent_target_schema_is_closed,direct_target_predicate_capabilities


DAMAGE_DEALER_CONTROL_VARIANT = "combat_creature_damage_to_current_controller"
DAMAGE_DEALER_CONTROL_CAPABILITY = "continuous.control.combat_damage_dealer_recipient"


def damage_dealer_control_condition():
    return {"all": [
        {"field": "source_types", "op": "contains_any", "value": ["creature"]},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
        {"field": "target", "op": "eq", "value": "$source.controller"},
    ]}


def _damage_dealer_control_dependencies(effect, target_schema):
    validate_recipient_control_effect(effect)
    if (effect["schema_version"] != 4 or effect["card"] != "$source.zone_object"
            or effect["source"] != "$source" or target_schema is not None):
        raise ValueError("Damage dealer control must keep its original source incarnation")
    return (RECIPIENT_CONTROL_CAPABILITY, "continuous.control.fixed_resolution", DAMAGE_DEALER_CONTROL_CAPABILITY)


def _damage_dealer_control_program_dependencies(program, effect):
    from ..replacement.immutable import FrozenMap

    if ((program.event, program.active_zone) != ("damage.dealt", "battlefield")
            or program.cost_schema is not None or program.handlers
            or "one_or_more_event_batch" in program.coverage or "intervening_condition" in program.coverage
            or not isinstance(program.event_condition, Mapping)
            or FrozenMap(program.event_condition) != FrozenMap(damage_dealer_control_condition())
            or tuple(program.effects) != (effect,)):
        raise ValueError("Damage dealer control requires one distinct committed creature combat-damage occurrence")
    return (*_damage_dealer_control_dependencies(effect, program.target_schema),
            "trigger.event.normalized_damage", "trigger.effect.fixed_event", "trigger.placement.apnap")


def _player_schema(schema):
    return isinstance(schema,Mapping) and type(schema.get('count')) is int and any(schema=={'zones':['player'],'categories':['player'],'player_relation':relation,'count':1} for relation in ('any','opponent'))


def _random_opponent_player_schema(schema):
    if (not isinstance(schema, Mapping) or set(schema) != {'groups', 'random_target'}
            or type(schema['random_target']) is not bool or schema['random_target'] is not True):
        return False
    groups = schema['groups']
    if not isinstance(groups, (list, tuple)) or len(groups) != 1 or not isinstance(groups[0], Mapping):
        return False
    group = groups[0]
    return (group.get('id') == 'recipient' and type(group.get('count')) is int
            and dict(group) == {'id': 'recipient', 'zones': ['player'], 'categories': ['player'],
                                'player_relation': 'opponent', 'count': 1})


def recipient_control_node_capabilities(*,effects,target_schema,mechanic_ids):
    if len(effects)!=1 or not {RECIPIENT_CONTROL_MECHANIC,'cr-611-continuous-effects'}<=set(mechanic_ids):return ()
    effect=effects[0]
    if effect.get('op')==GIVE_CONTROL_SET_OPERATION:
        try:validate_recipient_control_set_effect(effect)
        except (TypeError,ValueError):return ()
        if (effect['controller']!='$target.0' or effect['source']!='$source' or effect['exclude_source']!='$source.zone_object'
                or 'cr-115-targets' not in mechanic_ids or not _player_schema(target_schema)):return ()
        return (RECIPIENT_CONTROL_CAPABILITY,'continuous.control.fixed_resolution','target.revalidate_resolution')
    if effect.get('op')==CHOOSE_CONTROL_RECIPIENT_OPERATION:
        if type(effect.get('schema_version')) is int and effect['schema_version'] in {2,3}:
            version=effect['schema_version'];opponent_only=version!=3
            expected={'op':CHOOSE_CONTROL_RECIPIENT_OPERATION,'schema_version':version,'player':'$controller','card':'$target.0','opponent_only':opponent_only}
            if (dict(effect)!=expected or type(effect['schema_version']) is not int or effect['opponent_only'] is not opponent_only
                    or 'cr-115-targets' not in mechanic_ids or not direct_permanent_target_schema_is_closed(target_schema)):return ()
            return tuple(sorted({RECIPIENT_CONTROL_CAPABILITY,'continuous.control.fixed_resolution','target.revalidate_resolution',
                *direct_target_predicate_capabilities(target_schema)}))
        expected={'op':CHOOSE_CONTROL_RECIPIENT_OPERATION,'schema_version':1,'player':'$controller','card':'$source.zone_object','opponent_only':True}
        if dict(effect)!=expected or type(effect.get('schema_version')) is not int or effect.get('opponent_only') is not True or target_schema is not None:return ()
        return (RECIPIENT_CONTROL_CAPABILITY,'continuous.control.fixed_resolution')
    if effect.get("schema_version") == 5:
        from .source_control_reflexive import source_control_reflexive_dependencies

        try:
            return source_control_reflexive_dependencies(effect, target_schema)
        except (TypeError, ValueError, KeyError):
            return ()
    try:validate_recipient_control_effect(effect)
    except (ValueError,TypeError):return ()
    if effect["schema_version"] == 4:
        try:
            return _damage_dealer_control_dependencies(effect, target_schema)
        except (ValueError, TypeError):
            return ()
    if effect['schema_version']==3:
        from ..player_maximum_model import PLAYER_MAXIMUM_CAPABILITY,PLAYER_MAXIMUM_MECHANIC
        if (effect['source']!='$source' or effect['card']!='$source.zone_object' or target_schema is not None
                or PLAYER_MAXIMUM_MECHANIC not in mechanic_ids):return ()
        return (RECIPIENT_CONTROL_CAPABILITY,'continuous.control.fixed_resolution',PLAYER_MAXIMUM_CAPABILITY)
    if effect['controller']!='$target.0' or effect['source']!='$source' or 'cr-115-targets' not in mechanic_ids:return ()
    required={RECIPIENT_CONTROL_CAPABILITY,'continuous.control.fixed_resolution','target.revalidate_resolution'}
    if effect['card']=='$source.zone_object':
        if _random_opponent_player_schema(target_schema):
            required.add('target.announcement.random_public_single')
            return tuple(sorted(required))
        return tuple(sorted(required)) if _player_schema(target_schema) else ()
    if effect['card']!='$target.1' or not isinstance(target_schema,Mapping) or set(target_schema)!={'groups'}:return ()
    groups=target_schema['groups']
    if not isinstance(groups,(list,tuple)) or len(groups)!=2 or any(not isinstance(g,Mapping) for g in groups):return ()
    if groups[0].get('id')!='recipient' or groups[1].get('id')!='permanent':return ()
    if not _player_schema({k:v for k,v in groups[0].items() if k!='id'}):return ()
    subject={k:v for k,v in groups[1].items() if k!='id'}
    if not direct_permanent_target_schema_is_closed(subject):return ()
    required.update(direct_target_predicate_capabilities(subject))
    return tuple(sorted(required))


def recipient_control_runtime_dependencies(program):
    """Retain recipient authority from payloads even without coverage labels."""
    from ..unblocked_attacker_model import UNBLOCKED_ATTACKER_PLAYER
    from .event_player_result_shapes import unblocked_source_control_program_capabilities

    required=set()
    def visit(value,schema):
        if isinstance(value,Mapping):
            if 'target_schema' in value:schema=value['target_schema']
            if value.get('op')==GIVE_CONTROL_OPERATION:
                if value.get("schema_version") != 5:
                    validate_recipient_control_effect(value)
                if value["schema_version"] == 5:
                    from .source_control_reflexive import validate_source_control_reflexive_program

                    required.update(validate_source_control_reflexive_program(program))
                elif value["schema_version"] == 4:
                    required.update(_damage_dealer_control_program_dependencies(program, value))
                elif value["schema_version"] == 3:
                    from .player_maximum_shapes import player_maximum_control_dependencies
                    if value['source']!='$source' or value['card']!='$source.zone_object':
                        raise ValueError('Unique maximum control lost its original source role')
                    required.update(player_maximum_control_dependencies(program,value['controller']))
                elif value['schema_version']==2:
                    from ..target_controller_information import TARGET_CONTROLLER_INFORMATION_CAPABILITY
                    if value['source']!='$source' or value['card']!='$source.zone_object':
                        raise ValueError('Target-controller control requires its original source subject')
                    required.add(TARGET_CONTROLLER_INFORMATION_CAPABILITY)
                elif value["controller"] == UNBLOCKED_ATTACKER_PLAYER:
                    unblocked_control = unblocked_source_control_program_capabilities(program)
                    if not unblocked_control:
                        raise ValueError("Unblocked attacker control requires its original direct-player event result")
                    required.update(unblocked_control)
                elif value['source']!='$source' or value['controller']!='$target.0' or value['card'] not in {'$target.1','$source.zone_object'}:
                    raise ValueError('Recipient control payload lost its subject or recipient role')
                if value.get('schema_version') == 1 and value['card'] == '$source.zone_object' and _random_opponent_player_schema(schema):
                    required.add('target.announcement.random_public_single')
                required.add(RECIPIENT_CONTROL_CAPABILITY)
            elif value.get('op')==CHOOSE_CONTROL_RECIPIENT_OPERATION:
                version=value.get('schema_version')
                if type(version) is not int or version not in {1,2,3}:raise ValueError('Recipient control choice schema is unsupported')
                card='$target.0' if version in {2,3} else '$source.zone_object';opponent_only=version!=3
                expected={'op':CHOOSE_CONTROL_RECIPIENT_OPERATION,'schema_version':version,'player':'$controller','card':card,'opponent_only':opponent_only}
                if dict(value)!=expected or type(value['schema_version']) is not int or value['opponent_only'] is not opponent_only:
                    raise ValueError('Recipient control choice payload lost its bound scope')
                if version in {2,3} and not direct_permanent_target_schema_is_closed(schema):
                    raise ValueError('Target-subject control choice lost its closed permanent target schema')
                required.add(RECIPIENT_CONTROL_CAPABILITY)
            elif value.get('op')==GIVE_CONTROL_SET_OPERATION:
                validate_recipient_control_set_effect(value)
                if value['controller']!='$target.0' or value['source']!='$source' or value['exclude_source']!='$source.zone_object':
                    raise ValueError('Recipient control set lost its recipient or original source')
                if not _player_schema(schema):raise ValueError('Recipient control set lost its closed player target schema')
                required.add(RECIPIENT_CONTROL_CAPABILITY)
            for child in value.values():visit(child,schema)
        elif isinstance(value,(list,tuple)):
            for child in value:visit(child,schema)
    visit((program.effects,program.target_schema),program.target_schema)
    return tuple(sorted(required))
