"""Sealed self-cast X reveal and public graveyard partition contract."""
from collections.abc import Mapping
from _quorune_rules_native import native_turn_result_fields
from .dependency_validators import require_native_closed_turn_result
from ..replacement.immutable import FrozenMap
from .discover_capability_shapes import original_source_cast_condition
from .casting_additional_costs import announced_cost_x
from . import cast_x_nonland as single
from .rdup_5_common import is_closed_native_program

CAPABILITY = 'library.reveal_until.cast_x_creature_graveyard'
OPERATION = 'cast_x_creature_reveal_partition'
STATE_FIELD = 'cast_x_reveal_state_v1'
ORDER_FIELD = 'cast_x_reveal_graveyard_order_v1'
TEMPLATE = 'cast-x-creature-reveal-partition-v1'
DEPENDENCIES = (CAPABILITY, 'trigger.event.normalized_spell_cast', 'trigger.effect.fixed_event',
    'trigger.placement.apnap', 'library.select.reveal_until_controller',
    'zone.change.destination_replacement', 'zone.single_owner_move.fixed_destination')


def effect():
    return {'op': OPERATION, 'schema_version': 1, 'player': '$controller'}


def runtime_dependencies(program):
    if any(e.get('op') == single.OPERATION for e in program.effects):
        if CAPABILITY in program.capability_dependencies:
            raise ValueError('The nonland entry requires its original self-cast trigger')
        require_native_closed_turn_result(
            program, ("trigger:", "spell.cast", "stack"),
            ((single.effect(),), None, original_source_cast_condition()), (), None,
            'The nonland entry requires its original self-cast trigger',
        )
        return single.DEPENDENCIES
    if CAPABILITY not in program.capability_dependencies and not any(e.get('op') == OPERATION for e in program.effects):
        return ()
    require_native_closed_turn_result(
        program, ("trigger:", "spell.cast", "stack"),
        ((effect(),), None, original_source_cast_condition()), (), None,
        'The counted reveal requires its original self-cast trigger',
    )
    return DEPENDENCIES


def capture(host, source, program, event, context):
    if not runtime_dependencies(program):
        return None
    if (event != 'spell.cast' or source.zone != 'stack' or context.get('has_x_cost') is not True
            or context.get('card') != source.ref or context.get('object_id') != source.object_id
            or context.get('logical_object_id') != source.logical_object_id
            or context.get('controller') != source.controller):
        raise ValueError('Counted reveal requires the original committed self-cast')
    item = next((item for item in host.state.stack if item.ref == context.get('stack')), None)
    if item is None or (item.kind, item.card_object_id, item.controller) != ('spell', source.object_id, source.controller):
        raise ValueError('Counted reveal lost its original spell')
    return announced_cost_x(item.x_value)


def bind(host, item, raw):
    if raw.get('op') not in (OPERATION, single.OPERATION):
        return raw
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {'triggered_ability', 'triggered_ability_copy'}
            or item.context.get('currently_resolving') is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed(program) or raw.get('op') != program.effects[0].get('op')
            or type(item.x_value) is not int or item.x_value < 0
            or item.context.get('event') != 'spell.cast' or item.context.get('has_x_cost') is not True):
        raise ValueError('Counted reveal lost its trusted cast and sealed X')
    if raw.get('op') == single.OPERATION:
        bound = {**single.effect(), 'player': item.controller, 'amount': item.x_value}
        if FrozenMap(raw) == FrozenMap(single.effect()):
            return bound
        if ('revealed_permanent_state_v1' in raw and type(raw.get('amount')) is int
                and all(raw.get(key) == value for key, value in bound.items())):
            return raw
        raise ValueError('Nonland reveal lost its controller or cast X')
    bound = {**effect(), 'player': item.controller, 'stop_count': item.x_value}
    if FrozenMap(raw) == FrozenMap(effect()):
        return bound
    if (STATE_FIELD in raw and set(raw) <= (bound.keys() | {STATE_FIELD, ORDER_FIELD})
            and type(raw.get('stop_count')) is int
            and FrozenMap({key: value for key, value in raw.items() if key in bound}) == FrozenMap(bound)):
        return raw
    raise ValueError('Counted reveal continuation changed its original controller or sealed X')


def is_closed(program):
    return is_closed_native_program(runtime_dependencies, program)


def node_capabilities(effects, target_schema, mechanics):
    if (single.MECHANIC in mechanics
            and native_turn_result_fields(effects, target_schema, (single.effect(),), None)):
        return single.DEPENDENCIES
    if ('cast-x-creature-reveal-partition' in mechanics
            and native_turn_result_fields(effects, target_schema, (effect(),), None)):
        return DEPENDENCIES
    return ()
