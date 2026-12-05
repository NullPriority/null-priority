"""Sealed dying-object power for one controlled subtype on its controller's turn."""
from collections.abc import Mapping
from ..creature_subtypes import canonical_creature_subtype
from ..replacement.immutable import FrozenMap, thaw_value
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, SCALAR_REFERENCE_CONTEXT, ScalarAmountOrigin, ScalarEffectAmountSpec

CAPABILITY = 'trigger.event.own_turn_controlled_subtype_death_power_draw'


def death_condition(subtype):
    if canonical_creature_subtype(subtype) != subtype:
        raise ValueError('The dying creature needs its canonical printed subtype')
    return {'all': [
        {'field':'subtypes','op':'contains_any','value':[subtype]},
        {'field':'previous_controller','op':'eq','value':'$source.controller'},
        {'field':'source_controller_is_active_player','op':'eq','value':True},
    ]}


def death_draw_effect():
    return {'op':'draw', 'player':'$controller', 'count':ScalarEffectAmountSpec(
        ScalarAmountOrigin.EVENT_OBJECT, characteristic='power').to_dict(), 'private':True}


def runtime_dependencies(program):
    if CAPABILITY not in getattr(program, 'capability_dependencies', ()):
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    condition = thaw_value(program.event_condition)
    try:
        if set(condition) != {'all'} or len(condition['all']) != 3:
            raise ValueError
        subtypes = condition['all'][0]['value']
        if not isinstance(subtypes, list) or len(subtypes) != 1:
            raise ValueError
        subtype = subtypes[0]
        if (condition != death_condition(subtype) or (program.event, program.active_zone) != ('creature.dies', 'battlefield')
                or not program.ability_id.startswith('trigger:') or program.target_schema is not None
                or program.cost_schema is not None or program.handlers
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or tuple(FrozenMap(effect) for effect in program.effects) != (FrozenMap(death_draw_effect()),)):
            raise ValueError
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('Controlled subtype death draw requires its original turn, subtype and event power') from exc
    return (CAPABILITY, 'trigger.event.normalized_zone_change', 'trigger.placement.apnap',
            'zone.draw.library_to_hand', SCALAR_AMOUNT_CAPABILITY)


def capture_death_power_context(host, program, event, context):
    if not runtime_dependencies(program):
        return {}
    if (event != 'creature.dies' or context.get('from') != 'battlefield' or context.get('to') != 'graveyard'
            or type(context.get('card')) is not str or type(context.get('card_object_identity')) is not str
            or type(context.get('power')) is not int):
        raise ValueError('Subtype death draw lost its original signed power and incarnation')
    card = next((card for card in host.state.cards.values() if card.ref == context['card']), None)
    identity = context['card_object_identity']
    prefix = f"{card.object_id}@" if card is not None else ''
    if card is None or not identity.startswith(prefix) or not identity[len(prefix):].isdigit():
        raise ValueError('Subtype death draw lost its original public event object')
    snapshot = {'ref':card.ref, 'object_id':card.object_id, 'logical_object_id':context['card_object_identity'],
                'zone':'battlefield', 'power':context['power'], 'toughness':context.get('toughness'),
                'mana_value':context.get('mana_value')}
    return {SCALAR_REFERENCE_CONTEXT:{ScalarAmountOrigin.EVENT_OBJECT.value:snapshot}}
