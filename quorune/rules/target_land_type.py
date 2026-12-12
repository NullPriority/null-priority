"""Validate a chosen land instruction and delegate its layer-4 journal entry."""
from collections.abc import Mapping

from ..target_land_type_model import (
    TARGET_LAND_TYPE_OPERATION,TARGET_LAND_TYPE_CAPABILITY,TARGET_LAND_TYPE_MECHANIC,
    decode_target_land_type,target_land_type_schema_is_exact,TargetLandTypeSettingIntent,
    LIMITED_TARGET_LAND_TYPE_CAPABILITY, CONTROLLED_LAND_TYPE_CHOICE_VERSION, CONTROLLED_LAND_TYPE_CHOICE_CAPABILITY,
    CONTROLLED_LAND_TYPE_CHOICE_MECHANIC, is_controlled_land_type_choice,
)
from ..basic_type_setting_model import BASIC_TYPE_SETTING_CAPABILITY

_TARGET_LAND_TYPE_CAPABILITIES=(
    TARGET_LAND_TYPE_CAPABILITY,BASIC_TYPE_SETTING_CAPABILITY,
    'continuous.resolution.fixed_characteristics_until_end_of_turn','target.revalidate_resolution',
)


def _choice_capabilities(effect):
    if effect['schema_version'] == CONTROLLED_LAND_TYPE_CHOICE_VERSION:
        return (CONTROLLED_LAND_TYPE_CHOICE_CAPABILITY, BASIC_TYPE_SETTING_CAPABILITY,
                'continuous.resolution.fixed_characteristics_until_end_of_turn',
                'state_query.permanent.public_state_predicate')
    return (*_TARGET_LAND_TYPE_CAPABILITIES, LIMITED_TARGET_LAND_TYPE_CAPABILITY) if (
        effect['schema_version'] == 3
    ) else _TARGET_LAND_TYPE_CAPABILITIES


def target_land_type_node_capabilities(*,effects,target_schema,mechanic_ids):
    if len(effects) != 1:
        return ()
    effect, = effects
    try:
        decode_target_land_type(effect)
    except (TypeError, ValueError):
        return ()
    mechanics = set(mechanic_ids)
    if is_controlled_land_type_choice(effect):
        required = {CONTROLLED_LAND_TYPE_CHOICE_MECHANIC, 'cr-611-continuous-effects'}
        return _choice_capabilities(effect) if target_schema is None and required <= mechanics else ()
    if (not {TARGET_LAND_TYPE_MECHANIC, 'cr-115-targets'} <= mechanics
            or not target_land_type_schema_is_exact(target_schema, effects[0]['schema_version'] == 2)):
        return ()
    return _choice_capabilities(effects[0])


def _is_closed_controlled_land_scope(program, effect):
    from ..compiler.activated_costs import one_generic_activation_price_is_closed

    return (
        (program.event, program.active_zone) == ('activate', 'battlefield')
        and isinstance(program.cost_schema, Mapping)
        and (program.cost_schema.get('sacrifice_source') is True
             or one_generic_activation_price_is_closed(program.cost_schema))
        and program.target_schema is None and program.event_condition is None
        and tuple(program.effects) == (effect,)
    )


def target_land_type_runtime_dependencies(program):
    required=set()
    def visit(value):
        if isinstance(value,Mapping):
            if value.get('op')==TARGET_LAND_TYPE_OPERATION:
                decode_target_land_type(value)
                if value['schema_version'] == CONTROLLED_LAND_TYPE_CHOICE_VERSION:
                    if not _is_closed_controlled_land_scope(program, value):
                        raise ValueError('Controlled land type choice needs its original untargeted activation')
                elif not target_land_type_schema_is_exact(program.target_schema, value['schema_version'] == 2):
                    raise ValueError('Basic type choice lost its one current land target')
                required.update(_choice_capabilities(value))
            for child in value.values():visit(child)
        elif isinstance(value,(tuple,list)):
            for child in value:visit(child)
    visit((program.effects,program.handlers));return tuple(sorted(required))


def is_closed_target_land_type_program(program):
    required=target_land_type_node_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
    if required and CONTROLLED_LAND_TYPE_CHOICE_CAPABILITY in required:
        if not _is_closed_controlled_land_scope(program, program.effects[0]):
            return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def _require_controlled_land_activation(host, item, actor):
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (item is None or item.kind != 'activated_ability' or item.controller != actor or item.targets
            or item.context.get('currently_resolving') is not True or program is None
            or len(program.effects) != 1 or not is_controlled_land_type_choice(program.effects[0])
            or not is_closed_target_land_type_program(program)
            or not host.semantic_program_is_current_trusted(program)):
        raise ValueError('Controlled land type choice requires its original resolving activation')


def require_controlled_land_type_choice(host, item, effect):
    if is_controlled_land_type_choice(effect):
        _, actor = decode_target_land_type(effect, materialized=True)
        _require_controlled_land_activation(host, item, actor)


def apply_target_land_type(host,intent):
    from ..errors import GameRuleError
    from ..continuous_effect_state import ResolutionEffectSource,create_resolution_continuous_effect
    from ..continuous_effect_model import Layer,ContinuousOperation
    if not isinstance(intent,TargetLandTypeSettingIntent):
        raise GameRuleError('Basic land type setting needs its typed intent')
    if intent.actor not in host.active_seats:
        raise GameRuleError('The resolving basic type chooser is unavailable')
    if intent.controlled_land_set:
        item = next((entry for entry in host.state.stack if entry.ref == intent.source_stack_ref), None)
        try:
            _require_controlled_land_activation(host, item, intent.actor)
            if intent.source_object_id is not None and item.source_object_id != intent.source_object_id:
                raise ValueError('The controlled land choice changed its resolving source')
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        targets = _current_controlled_lands(host, intent.actor)
        if not targets:
            return None
    else:
        card = host.state.cards.get(intent.object_id)
        if (card is None or card.ref != intent.card_ref or card.logical_object_id != intent.logical_object_id
                or card.zone != 'battlefield' or card.phased_out or 'land' not in host._effective_type_parts(card)[0]):
            raise GameRuleError('The original land type recipient is unavailable')
        if intent.required_controller is not None and card.controller != intent.required_controller:
            raise GameRuleError('The original land is no longer controlled by the resolving player')
        targets = (card,)
    source=ResolutionEffectSource(intent.source_stack_ref,intent.source_object_id,
        intent.source_logical_object_id,intent.source_card_ref)
    effect=create_resolution_continuous_effect(host,source=source,targets=targets,layer=Layer.TYPE,sublayer='4',
        operations=(ContinuousOperation('set_basic_land_types',[intent.basic_type]),))
    if effect is None:raise GameRuleError('Basic land type setting requires the continuous journal')
    return effect


def _current_controlled_lands(host, controller):
    from ..object_predicate import ObjectQuerySpec
    from ..object_query import query_objects

    query = ObjectQuerySpec(zones=('battlefield',), types_all=('land',), controller=controller)
    rows = query_objects(host.affected_permanent_object_rows(controller), query)
    return tuple(host.state.cards[row.object_id] for row in rows)
