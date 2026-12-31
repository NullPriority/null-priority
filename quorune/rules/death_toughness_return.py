"""One optional owned creature card, bounded by its triggering death's sealed toughness."""
from collections.abc import Mapping
from ..native_rules import native
native_death_toughness_return_matches = native.native_death_toughness_return_matches
native_death_toughness_shape = native.native_death_toughness_shape
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap, thaw_value
from ..util import stable_json

CAPABILITY = 'target.card.toughness_less_than_death_occurrence'
MECHANIC = 'death-toughness-owned-graveyard-return'
PREDICATE = 'toughness_less_than_original_death'
TEMPLATE = 'controlled-death-lesser-toughness-hand-return-v1'
EVENT = 'permanent.graveyard'
DEPENDENCIES = (CAPABILITY, 'card.return.own_graveyard_to_owner_hand', 'target.revalidate_resolution', 'zone.change.destination_replacement',
                'trigger.effect.fixed_event', 'trigger.placement.apnap')


def death_toughness_condition():
    return {"any": [
        {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
        {"all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "types", "op": "contains_any", "value": ["creature"]},
        ]},
    ]}


def death_toughness_target_schema():
    return {'zones': ['graveyard'], 'categories': ['card'], 'owner_relation': 'you',
            'types_any': ['creature'], 'min': 0, 'max': 1, 'predicate': PREDICATE}


def death_toughness_return_effect():
    return {'op': 'return_graveyard_card_to_owner_hand', 'card': '$target.0'}


def death_toughness_node_capabilities(effects, schema, mechanics):
    if not native_death_toughness_shape(stable_json(thaw_value(effects)), stable_json([death_toughness_return_effect()]),
            stable_json(thaw_value(schema)), stable_json(death_toughness_target_schema()), list(mechanics)):
        return ()
    return DEPENDENCIES


def death_toughness_runtime_dependencies(program):
    schema = program.target_schema or {}
    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and schema.get('predicate') != PREDICATE):
        return ()
    required = death_toughness_node_capabilities(program.effects, schema, program.coverage)
    if (not required or (program.event, program.active_zone) != (EVENT, "battlefield")
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or program.provenance.get("template_id") != TEMPLATE
            or FrozenMap(program.event_condition or {}) != FrozenMap(death_toughness_condition())
            or not program.ability_id.startswith('trigger:') or program.cost_schema is not None or program.handlers):
        raise ValueError('Death toughness return requires its original controller creature death')
    return required


def bind_death_toughness_target(program, context):
    if not death_toughness_runtime_dependencies(program):
        return {}
    ref, toughness = context.get('card'), context.get('toughness')
    if (context.get('from') != 'battlefield' or context.get('to') != 'graveyard'
            or type(ref) is not str or not ref or (toughness is not None and type(toughness) is not int)
            or type(context.get('card_object_identity')) is not str or not context['card_object_identity']):
        raise ValueError('Death toughness return lost its committed occurrence and last-known toughness')
    return {"target_schema_override": {
        **thaw_value(program.target_schema),
        "resolution_condition": {"occurrence_ref": ref, "death_toughness": toughness},
    }}


def death_toughness_target_matches(host, row, condition):
    from ..object_query import exact_numeric_characteristic
    if (not isinstance(condition, Mapping) or set(condition) != {'occurrence_ref', 'death_toughness'}
            or type(condition['occurrence_ref']) is not str or not condition['occurrence_ref']
            or (condition['death_toughness'] is not None and type(condition['death_toughness']) is not int)):
        raise ValueError('Death toughness target needs its exact sealed occurrence')
    card = row.get('card')
    if (card is None or row.get('zone') != 'graveyard' or not card.is_card_object
            or condition["death_toughness"] is None):
        return False
    toughness = exact_numeric_characteristic(card, host._effective_card_data(card), 'toughness')
    return (type(toughness) is int and native_death_toughness_return_matches(
        card.ref, condition['occurrence_ref'], toughness, condition['death_toughness']))
