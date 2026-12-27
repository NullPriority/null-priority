"""Fail-closed compiler ownership for the represented discard-result draws."""
from ..discard_result_model import (
    DISCARD_TYPES_CAPABILITY, DISCARD_TYPES_TEMPLATE, DISCARD_TYPES_VERSION,
    discard_types_effects,
    DAMAGE_RECIPIENT_REFERENCE, DISCARD_RESULT_CAPABILITY, DISCARD_RESULT_EVENT_PLAYER_REFERENCES,
    DISCARD_RESULT_MECHANIC, DISCARD_RESULT_OPERATION, EVENT_PLAYER_DISCARD_RESULT_CAPABILITY,
    EVENT_PLAYER_DISCARD_RESULT_VERSION, SELECTED_LAND_DISCARD_RESULT_VERSION, SELECTED_LAND_DISCARD_FIELD,
    ORDERED_OPPONENTS_DISCARD_CAPABILITY, is_ordered_opponents_discard, validate_discard_draw,
)
from ..event_player_modifier_model import DEFENDING_PLAYER_REFERENCE
from .effect_shape_walkers import nested_effects
from .graveyard_arrival_order import GRAVEYARD_ARRIVAL_ORDER_CAPABILITY
from ..discard_result_model import FIXED_SUBSET_DISCARD_DRAW_CAPABILITY, FIXED_SUBSET_DISCARD_DRAW_MECHANIC
from ..discard_result_model import validate_fixed_subset_discard_draw
from ..discard_result_model import VARIABLE_SUBSET_DISCARD_DRAW_CAPABILITY, VARIABLE_SUBSET_DISCARD_DRAW_MECHANIC, validate_variable_subset_discard_draw
from .rdup_5_common import is_closed_node_capabilities_program
from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap


DISCARD_TYPES_DEPENDENCIES = (
    DISCARD_TYPES_CAPABILITY, DISCARD_RESULT_CAPABILITY, DECLARED_AMOUNT_CAPABILITY,
    "zone.draw.library_to_hand", GRAVEYARD_ARRIVAL_ORDER_CAPABILITY, "zone.change.destination_replacement",
    "token.creation.fixed_definition", "combat.block.flying",
)


def _discard_types_node_capabilities(effects, target_schema):
    if target_schema is not None or len(effects) != 2:
        return ()
    draw, discard = effects
    try:
        validate_discard_draw(discard)
        if (draw.get("private") is not True or CastXAmountSpec.from_dict(draw.get("count")) != CastXAmountSpec()
                or tuple(map(FrozenMap, effects)) != tuple(map(FrozenMap, discard_types_effects()))):
            return ()
    except (KeyError, TypeError, ValueError):
        return ()
    return DISCARD_TYPES_DEPENDENCIES


def is_closed_discard_types_program(program):
    return (
        DISCARD_RESULT_MECHANIC in program.coverage and "cr-121-drawing-a-card" in program.coverage
        and (program.event, program.active_zone, program.destination) == ("resolve", "stack", "graveyard")
        and program.ability_id.startswith("spell:") and not program.handlers
        and program.cost_schema is None and program.event_condition is None and program.trigger_limit is None
        and (program.provenance or {}).get("template_id") == DISCARD_TYPES_TEMPLATE
        and not (program.provenance or {}).get("granted_only")
        and bool(_discard_types_node_capabilities(program.effects, program.target_schema))
        and set(DISCARD_TYPES_DEPENDENCIES) <= set(program.capability_dependencies)
    )


def discard_result_node_capabilities(*, effects, target_schema, mechanic_ids, **kwargs):
    if (DISCARD_RESULT_MECHANIC in mechanic_ids and "cr-121-drawing-a-card" in mechanic_ids
            and len(effects) == 2 and effects[1].get("schema_version") == DISCARD_TYPES_VERSION):
        return _discard_types_node_capabilities(effects, target_schema)
    if VARIABLE_SUBSET_DISCARD_DRAW_MECHANIC in mechanic_ids and target_schema is None and len(effects)==1:
        try:validate_variable_subset_discard_draw(effects[0])
        except (TypeError,ValueError):return ()
        if "retain_discard_mana" in effects[0]:
            from ..discard_result_model import RETAINED_DISCARD

            return (VARIABLE_SUBSET_DISCARD_DRAW_CAPABILITY, RETAINED_DISCARD)
        return (VARIABLE_SUBSET_DISCARD_DRAW_CAPABILITY,)
    if FIXED_SUBSET_DISCARD_DRAW_MECHANIC in mechanic_ids and target_schema is None and len(effects)==1:
        try:validate_fixed_subset_discard_draw(effects[0])
        except (TypeError,ValueError):return ()
        return (FIXED_SUBSET_DISCARD_DRAW_CAPABILITY,)
    if DISCARD_RESULT_MECHANIC not in mechanic_ids or target_schema is not None or len(effects) != 1:return ()
    try:validate_discard_draw(effects[0])
    except (ValueError, TypeError):return ()
    effect = effects[0]
    if effect['actor'] != '$controller':return ()
    if effect['schema_version'] == DISCARD_TYPES_VERSION:
        return ()
    if is_ordered_opponents_discard(effect):
        return (DISCARD_RESULT_CAPABILITY, ORDERED_OPPONENTS_DISCARD_CAPABILITY, GRAVEYARD_ARRIVAL_ORDER_CAPABILITY)
    if effect['schema_version'] == SELECTED_LAND_DISCARD_RESULT_VERSION:
        if SELECTED_LAND_DISCARD_FIELD in effect:
            return ()
        return (DISCARD_RESULT_CAPABILITY, GRAVEYARD_ARRIVAL_ORDER_CAPABILITY, VARIABLE_SUBSET_DISCARD_DRAW_CAPABILITY,
                'counter.producer.fixed_effect', 'zone.draw.library_to_hand')
    if effect['schema_version'] == EVENT_PLAYER_DISCARD_RESULT_VERSION:
        if tuple(effect['players']) in ((DEFENDING_PLAYER_REFERENCE,), (DAMAGE_RECIPIENT_REFERENCE,)):
            return (DISCARD_RESULT_CAPABILITY, EVENT_PLAYER_DISCARD_RESULT_CAPABILITY, GRAVEYARD_ARRIVAL_ORDER_CAPABILITY)
        return ()
    if effect['players'] not in ('all', ['$controller']):return ()
    if effect['reduction'] == 'greatest' and effect['players'] != 'all':return ()
    return (DISCARD_RESULT_CAPABILITY,)


def _uses_event_discard_result(effect):
    if effect.get('op') != DISCARD_RESULT_OPERATION:
        return False
    players = effect.get('players')
    return (effect.get('schema_version') == EVENT_PLAYER_DISCARD_RESULT_VERSION
            or isinstance(players, (list, tuple))
            and any(isinstance(player, str) and player in DISCARD_RESULT_EVENT_PLAYER_REFERENCES for player in players))


def has_exact_opponent_damage_event(program):
    from ..compiler.fixed_public_event_trigger_bindings import source_damage_incarnation_condition
    from ..replacement.immutable import FrozenMap

    expected = {"all": [
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "target", "op": "ne", "value": "$source.controller"},
        source_damage_incarnation_condition(),
    ]}
    return ((program.event, program.active_zone) == ("damage.dealt.self", "battlefield")
            and not program.handlers and program.cost_schema is None and program.trigger_limit is None
            and FrozenMap(program.event_condition or {}) == FrozenMap(expected))


def has_exact_damage_discard_order(program):
    from ..compiler.fixed_public_event_trigger_bindings import source_damage_incarnation_condition
    from ..replacement.immutable import FrozenMap

    if len(program.effects) != 2 or program.effects[0].get("op") != "choose_cards_apnap":
        return has_exact_opponent_damage_event(program)
    expected = {"all": [
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
        source_damage_incarnation_condition(),
    ]}
    return ((program.event, program.active_zone) == ("damage.dealt.self", "battlefield")
            and not program.handlers and program.cost_schema is None and program.trigger_limit is None
            and FrozenMap(program.event_condition or {}) == FrozenMap(expected)
            and program.event_condition["all"][1]["value"] is True)


def event_player_discard_result_runtime_dependencies(program):
    nodes = tuple(nested_effects((program.effects, getattr(program, 'handlers', ()))))
    if (DISCARD_TYPES_CAPABILITY in getattr(program, "capability_dependencies", ())
            or (getattr(program, "provenance", None) or {}).get("template_id") == DISCARD_TYPES_TEMPLATE
            or any(e.get("op") == DISCARD_RESULT_OPERATION and e.get("schema_version") == DISCARD_TYPES_VERSION
                   for e in nodes)):
        if not is_closed_discard_types_program(program):
            raise ValueError("Discarded types require the complete announced draw, selection and Spirit result")
        return DISCARD_TYPES_DEPENDENCIES
    if any("retain_discard_mana" in effect for effect in program.effects):
        from ..compiler.fixed_public_action_event_bindings import fixed_source_combat_damage_recipient_condition
        from ..discard_result_model import RETAINED_DISCARD

        required = discard_result_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage)
        if (RETAINED_DISCARD not in required or program.event != "damage.dealt"
                or program.active_zone != "battlefield" or program.cost_schema is not None or program.handlers
                or program.event_condition != fixed_source_combat_damage_recipient_condition("planeswalker")):
            raise ValueError("Discard mana requires original source combat damage")
        return (*required, "trigger.event.normalized_damage", "trigger.placement.apnap")
    from .affected_player_discard_capability_shapes import equipped_damage_discard_untap_runtime_dependencies

    if equipped := equipped_damage_discard_untap_runtime_dependencies(program):
        return equipped
    from ..whole_hand_discard_model import WHOLE_HAND_DISCARD_OPERATION

    whole = any(e.get("op") == WHOLE_HAND_DISCARD_OPERATION
                and DAMAGE_RECIPIENT_REFERENCE in (e.get("players") or ()) for e in nodes)
    if whole or (any(e.get("op") in {"draw", "create_token"} for e in nodes)
                 and any(e.get("op") == "choose_cards_apnap" and e.get("then") == "discard"
                         and DAMAGE_RECIPIENT_REFERENCE in (e.get("players") or ())
                         for e in nodes)):
        from .affected_player_discard_capability_shapes import fixed_context_player_discard_node_capabilities
        from .whole_hand_discard_shapes import whole_hand_discard_node_capabilities

        check = whole_hand_discard_node_capabilities if whole else fixed_context_player_discard_node_capabilities
        required = check(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if not required or not has_exact_damage_discard_order(program):
            raise ValueError("A damage discard trigger requires its original recipient and instruction order")
        return (*required, "trigger.event.normalized_damage", "trigger.placement.apnap")
    if any(is_ordered_opponents_discard(effect) for effect in nodes):
        required = discard_result_node_capabilities(effects=program.effects, target_schema=program.target_schema,
                                                    mechanic_ids=program.coverage)
        if (ORDERED_OPPONENTS_DISCARD_CAPABILITY not in required
                or (program.event, program.active_zone) != ("activate", "battlefield")
                or program.event_condition is not None or program.cost_schema is None):
            raise ValueError("Ordered opponents discard requires the complete battlefield activation")
        return required
    if any(effect.get('op') == DISCARD_RESULT_OPERATION
           and effect.get('schema_version') == SELECTED_LAND_DISCARD_RESULT_VERSION for effect in nodes):
        required = discard_result_node_capabilities(effects=program.effects,
            target_schema=program.target_schema, mechanic_ids=program.coverage)
        if (not required or (program.event, program.active_zone) != ('permanent.enter.self', 'battlefield')
                or program.event_condition is not None or program.cost_schema is not None or program.handlers):
            raise ValueError('Selected land discard requires the original untargeted entry resolution')
        return (*required, 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
    if not any(_uses_event_discard_result(effect) for effect in nodes):
        return ()
    from ..compiler.fixed_public_event_trigger_bindings import source_damage_incarnation_condition

    blocked_condition = {'field': 'card', 'op': 'eq', 'value': '$source.ref'}
    damage_condition = {'all': [
        {'field': 'target_kind', 'op': 'eq', 'value': 'player'}, source_damage_incarnation_condition(),
    ]}
    if program.event == 'creature.becomes_blocked':
        condition, player, trigger = blocked_condition, DEFENDING_PLAYER_REFERENCE, 'trigger.event.normalized_public_action'
    elif program.event == 'damage.dealt.self':
        condition, player, trigger = damage_condition, DAMAGE_RECIPIENT_REFERENCE, 'trigger.event.normalized_damage'
    else:
        raise ValueError('Event-player discard result has no matching source event')
    required = discard_result_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=(DISCARD_RESULT_MECHANIC,),
    )
    if (EVENT_PLAYER_DISCARD_RESULT_CAPABILITY not in required or program.active_zone != 'battlefield'
            or program.event_condition != condition or tuple(program.effects[0]['players']) != (player,)
            or getattr(program, 'cost_schema', None) is not None or getattr(program, 'handlers', ())):
        raise ValueError('Event-player discard result requires one exact untargeted occurrence and current hand')
    return (*required, trigger, 'trigger.placement.apnap')


def is_closed_discard_result_program(program):
    if DISCARD_TYPES_CAPABILITY in program.capability_dependencies:
        return is_closed_discard_types_program(program)
    return is_closed_node_capabilities_program(discard_result_node_capabilities, program)
