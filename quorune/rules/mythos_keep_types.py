"""Select the correct keeper chooser from this spell's committed B/R payment."""
from _quorune_rules_native import native_mythos_controller_chooses
from ..replacement.immutable import FrozenMap
from .keep_permanents_by_type import KeepPermanentsByType

CAPABILITY='choice.affected_player.mythos_paid_colors_keep_by_type'
FIELD='paid_br_keep_chooser_v1'
TEMPLATE='paid-br-nonland-keep-by-type-v1'
PAID_MODE='nonland_paid_controller_choice'
DEPENDENCIES=(CAPABILITY,'choice.affected_player.keep_by_permanent_type','choice.affected_player.fixed_sacrifice',
              'casting.payment.mana_unit_counts','zone.change.destination_replacement',
              'trigger.event.normalized_zone_change','trigger.placement.apnap')


def effect():return {**KeepPermanentsByType('nonland_self_choice').effect(),FIELD:1}


def runtime_dependencies(program):
    marked=CAPABILITY in getattr(program,'capability_dependencies',()) or any(FIELD in e for e in program.effects)
    if not marked:return ()
    if ((program.event,program.active_zone)!=('resolve','stack') or not program.ability_id.startswith('spell:')
            or len(program.effects)!=1 or FrozenMap(program.effects[0])!=FrozenMap(effect())
            or type(program.effects[0].get(FIELD)) is not int or program.target_schema is not None
            or program.cost_schema is not None or program.event_condition is not None or program.handlers
            or program.trigger_limit is not None):
        raise ValueError('Paid-color chooser requires the complete original nonland keep-and-sacrifice spell')
    return DEPENDENCIES


def node_capabilities(effects,target_schema,mechanics):
    if (target_schema is not None or len(effects)!=1 or type(effects[0].get(FIELD)) is not int
            or FrozenMap(effects[0])!=FrozenMap(effect())):return ()
    return DEPENDENCIES


def bind(host,item,raw):
    if FIELD not in raw:return raw
    program=host.semantics.get(item.semantic_key)
    if (item.kind not in {'spell','spell_copy'} or item.context.get('currently_resolving') is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not set(DEPENDENCIES)<=set(program.capability_dependencies)
            or FrozenMap(raw)!=FrozenMap(effect())):
        raise ValueError('Paid-color keeper requires its original trusted resolving spell')
    from .paid_mana_resolution import resolve_cast_mana_units
    from ..spell_mana_conditions import ManaSpentCondition
    black=resolve_cast_mana_units(host,ManaSpentCondition('B',1).reference(),item)
    red=resolve_cast_mana_units(host,ManaSpentCondition('R',1).reference(),item)
    mode=PAID_MODE if native_mythos_controller_chooses(black,red) else 'nonland_self_choice'
    return KeepPermanentsByType(mode).effect()
